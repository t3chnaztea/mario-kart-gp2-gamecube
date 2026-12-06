import hashlib
import importlib.util
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / 'tools/inspect_fat.py'
SPEC = importlib.util.spec_from_file_location('inspect_fat', TOOL)
fat = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fat)
TITLE = 'Mario Kart Arcade GP 2 (GC port).iso'


def directory_record(name, short, first, size):
    encoded = list(struct.unpack('<' + 'H' * (len(name.encode('utf-16le')) // 2), name.encode('utf-16le')))
    if len(encoded) % 13:
        encoded.append(0)
    while len(encoded) % 13:
        encoded.append(0xffff)
    chunks = [encoded[i:i + 13] for i in range(0, len(encoded), 13)]
    result = bytearray()
    for index in range(len(chunks), 0, -1):
        entry = bytearray(32)
        entry[0] = index | (0x40 if index == len(chunks) else 0)
        entry[11] = 0x0f
        entry[13] = fat.FAT32.checksum(short)
        raw = struct.pack('<13H', *chunks[index - 1])
        entry[1:11], entry[14:26], entry[28:32] = raw[:10], raw[10:22], raw[22:]
        result.extend(entry)
    entry = bytearray(32)
    entry[:11] = short
    entry[11] = 0x20
    struct.pack_into('<H', entry, 20, first >> 16)
    struct.pack_into('<H', entry, 26, first & 65535)
    struct.pack_into('<I', entry, 28, size)
    return result + entry


class Fixture:
    clusters = 65525  # The FAT32 minimum; image is sparse except touched sectors.
    bps = 512
    reserved = 32
    fat_sectors = ((clusters + 2) * 4 + 511) // 512
    data_sector = reserved + fat_sectors
    total_sectors = data_sector + clusters

    def __init__(self, path, chain):
        self.path, self.chain = path, chain
        self.payload = bytearray(4096)
        self.payload[:6] = b'GGPE02'
        struct.pack_into('>I', self.payload, 0x1c, 0xc2339f3d)
        self.fst = bytes((n * 7) & 255 for n in range(1280))
        struct.pack_into('>III', self.payload, 0x424, 1536, len(self.fst), len(self.fst))
        self.payload[1536:1536 + len(self.fst)] = self.fst
        boot = bytearray(512)
        boot[:3] = b'\xeb\x58\x90'
        struct.pack_into('<H', boot, 11, 512)
        boot[13] = 1
        struct.pack_into('<H', boot, 14, self.reserved)
        boot[16] = 1
        struct.pack_into('<I', boot, 32, self.total_sectors)
        struct.pack_into('<I', boot, 36, self.fat_sectors)
        struct.pack_into('<I', boot, 44, 2)
        boot[82:90] = b'FAT32   '
        boot[510:512] = b'\x55\xaa'
        with path.open('w+b') as stream:
            stream.truncate(self.total_sectors * 512)
            stream.write(boot)
            def link(cluster, successor):
                stream.seek(self.reserved * 512 + cluster * 4)
                stream.write(struct.pack('<I', successor))
            link(0, 0x0ffffff8)
            link(1, 0x0fffffff)
            link(2, 0x0fffffff)
            link(100, 0x0fffffff)
            for index, cluster in enumerate(chain):
                link(cluster, chain[index + 1] if index + 1 < len(chain) else 0x0fffffff)
                stream.seek(self.sector(cluster) * 512)
                stream.write(self.payload[index * 512:(index + 1) * 512])
            root = directory_record('._' + TITLE, b'_GP2GA~1ISO', 100, 4096)
            root += directory_record(TITLE, b'GP2GAM~1ISO', chain[0], 4096)
            assert len(root) < 512
            stream.seek(self.sector(2) * 512)
            stream.write(root)

    def sector(self, cluster):
        return self.data_sector + cluster - 2

    def link(self, cluster, successor):
        with self.path.open('r+b') as stream:
            stream.seek(self.reserved * 512 + cluster * 4)
            stream.write(struct.pack('<I', successor))


class InspectorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)

    def tearDown(self):
        self.temporary.cleanup()

    def test_same_file_bytes_have_different_actual_cluster_extents(self):
        contiguous = Fixture(self.root / 'contiguous.fat', list(range(3, 11)))
        fragmented = Fixture(self.root / 'fragmented.fat', [3, 4, 20, 21, 40, 41, 50, 51])
        first = fat.inspect(contiguous.path, '/' + TITLE)
        second = fat.inspect(fragmented.path, '/' + TITLE)
        self.assertEqual(first['file']['name'], TITLE)
        self.assertEqual(first['extent_count'], 1)
        self.assertEqual(second['extent_count'], 4)
        self.assertEqual(second['fst']['extent_indices'], [1, 2])
        self.assertEqual(first['fst']['sha256'], hashlib.sha256(contiguous.fst).hexdigest())
        self.assertEqual(second['fst']['sha256'], first['fst']['sha256'])
        self.assertEqual(second['extents'][1]['physical_sector'], fragmented.sector(20))
        self.assertEqual(second['extents'][1]['logical_offset'], 1024)
        self.assertEqual(sum(e['file_bytes'] for e in second['extents']), 4096)

    def test_bad_long_name_checksum_cannot_match_appledouble_or_short_alias(self):
        image = Fixture(self.root / 'bad-lfn.fat', list(range(3, 11)))
        with image.path.open('r+b') as stream:
            root = image.sector(2) * 512
            offset = len(directory_record('._' + TITLE, b'_GP2GA~1ISO', 100, 4096))
            stream.seek(root + offset + 13)
            stream.write(b'\x00')
        with self.assertRaisesRegex(fat.FatError, '0 matches'):
            fat.inspect(image.path, '/' + TITLE)

    def test_chain_loop_is_rejected(self):
        image = Fixture(self.root / 'loop.fat', list(range(3, 11)))
        image.link(10, 3)
        with self.assertRaisesRegex(fat.FatError, 'loop'):
            fat.inspect(image.path, '/' + TITLE)

    def test_out_of_range_cluster_and_short_chain_are_rejected(self):
        image = Fixture(self.root / 'outside.fat', list(range(3, 11)))
        image.link(4, image.clusters + 20)
        with self.assertRaisesRegex(fat.FatError, 'outside data region'):
            fat.inspect(image.path, '/' + TITLE)
        image.link(4, 0x0fffffff)
        with self.assertRaisesRegex(fat.FatError, 'before logical EOF'):
            fat.inspect(image.path, '/' + TITLE)

    def test_bpb_partition_boundary_and_fst_range_are_rejected(self):
        image = Fixture(self.root / 'bounds.fat', list(range(3, 11)))
        with image.path.open('r+b') as stream:
            stream.seek(image.sector(5) * 512 + 0x24)
            stream.write(struct.pack('>I', 4000))  # Header0x424 is in file cluster5.
        with self.assertRaisesRegex(fat.FatError, 'logical EOF'):
            fat.inspect(image.path, '/' + TITLE)
        with image.path.open('r+b') as stream:
            stream.truncate(1024)
        with self.assertRaisesRegex(fat.FatError, 'exceeds source length'):
            fat.inspect(image.path, '/' + TITLE)

    def test_read_only_open_and_json_cli(self):
        image = Fixture(self.root / 'readonly.fat', list(range(3, 11)))
        actual_open = os.open
        with patch.object(fat.os, 'open', wraps=actual_open) as operation:
            fat.inspect(image.path, '/' + TITLE)
            for call in operation.call_args_list:
                self.assertEqual(call.args[1] & os.O_ACCMODE, os.O_RDONLY)
                self.assertFalse(call.args[1] & (os.O_CREAT | os.O_TRUNC))
        result = subprocess.run([sys.executable, str(TOOL), '--device', str(image.path), '--path', '/' + TITLE],
                                capture_output=True, text=True, check=True)
        record = json.loads(result.stdout)
        self.assertEqual(record['result'], 'PASS')
        self.assertTrue(record['read_only'])
        self.assertEqual(record['extent_count'], 1)


if __name__ == '__main__':
    unittest.main()
