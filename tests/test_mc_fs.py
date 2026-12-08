"""Run the same C used on the console against generated, asset-free cards."""
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from memcard import (SECTOR, SAVE_ID, SAVE_NAME, formatted_card, add_fixture_file,
                     save_contents, inspect_raw, put_checksum)


class FilesystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.exe = Path(cls.temp.name) / 'filesystem'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-DGP2_MC_HOST',
                        str(ROOT / 'shim/mc_fs.c'), str(ROOT / 'tests/mc_fs_host.c'),
                        '-o', str(cls.exe)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def card(self):
        card = bytearray(69)
        card[:3] = b'MKA'
        card[4] = 0x50
        card[3] = sum(card) & 255
        return card

    def fixture(self, others=0):
        raw = formatted_card()
        for i in range(others):
            add_fixture_file(raw, f'F{i:03d}ZZ'.encode(), f'fixture-{i}'.encode(), bytes([i + 1]) * SECTOR * (i + 1))
        add_fixture_file(raw, SAVE_ID, SAVE_NAME, save_contents(self.card()))
        return raw

    def run_c(self, raw):
        path = Path(self.temp.name) / 'card.raw'
        path.write_bytes(raw)
        before = hashlib.sha256(raw).hexdigest()
        result = json.loads(subprocess.run([self.exe, path], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), before)
        return result

    def test_empty_card(self):
        raw = formatted_card()
        self.assertEqual(self.run_c(raw)['result'], 0)
        self.assertEqual(inspect_raw(raw)['free_blocks'], 59)

    def test_load_profile_and_backup(self):
        result = self.run_c(self.fixture())
        self.assertEqual(result['result'], 1)
        self.assertEqual(result['card_crc32'], f'{zlib.crc32(self.card()):08x}')
        self.assertEqual(result['backup_crc32'], f'{zlib.crc32(bytes([255]) * 32768):08x}')
        self.assertEqual(result['sequence'], 1)

    def test_three_other_files_remain_unchanged(self):
        raw = self.fixture(3)
        self.assertEqual(self.run_c(raw)['result'], 1)
        report = inspect_raw(raw)
        self.assertEqual(len(report['files']), 4)
        for i, entry in enumerate(report['files'][:3]):
            contents = b''.join(raw[b * SECTOR:(b + 1) * SECTOR] for b in entry['chain'])
            self.assertEqual(contents, bytes([i + 1]) * SECTOR * (i + 1))

    def test_directory_copy_order_does_not_choose_an_older_empty_directory(self):
        raw = self.fixture()
        raw[2 * SECTOR:3 * SECTOR] = formatted_card()[SECTOR:2 * SECTOR]
        self.assertEqual(self.run_c(raw)['directory'], 1)
        raw[SECTOR:3 * SECTOR] = raw[2 * SECTOR:3 * SECTOR] + raw[SECTOR:2 * SECTOR]
        result = self.run_c(raw)
        self.assertEqual((result['result'], result['directory']), (1, 2))

    def test_one_corrupt_meta_falls_back(self):
        raw = self.fixture()
        raw[6 * SECTOR + 40] ^= 1
        result = self.run_c(raw)
        self.assertEqual((result['result'], result['sequence'], result['meta_fallback']), (1, 0, 1))
        self.assertEqual(inspect_raw(raw)['save']['selected_meta'], 1)

    def test_both_corrupt_metas_refuse_to_load(self):
        raw = self.fixture()
        for block in (6, 7):
            raw[block * SECTOR + 40] ^= 1
        self.assertEqual(self.run_c(raw)['result'], -3)
        with self.assertRaisesRegex(ValueError, 'both meta'):
            inspect_raw(raw)

    def test_checksum_valid_shared_chain_is_rejected(self):
        raw = self.fixture(1)
        for block in (1, 2):
            directory = bytearray(raw[block * SECTOR:(block + 1) * SECTOR])
            directory[0x36:0x3a] = directory[64 + 0x36:64 + 0x3a]
            put_checksum(directory, 0, 0x1ffc, 0x1ffc)
            raw[block * SECTOR:(block + 1) * SECTOR] = directory
        self.assertEqual(self.run_c(raw)['result'], -2)

    def test_backup_fallback_survives_both_meta_records_pointing_at_same_copy(self):
        raw = self.fixture()
        raw[8 * SECTOR + 50] ^= 1
        result = self.run_c(raw)
        self.assertEqual((result['result'], result['backup_fallback']), (1, 1))
        self.assertTrue(inspect_raw(raw)['save']['backup_fallback'])

    def test_directory_counter_wrap(self):
        raw = self.fixture()
        old = bytearray(formatted_card()[SECTOR:2 * SECTOR])
        struct.pack_into('>H', old, 0x1ffa, 65535)
        put_checksum(old, 0, 0x1ffc, 0x1ffc)
        current = bytearray(raw[SECTOR:2 * SECTOR])
        struct.pack_into('>H', current, 0x1ffa, 0)
        put_checksum(current, 0, 0x1ffc, 0x1ffc)
        raw[SECTOR:3 * SECTOR] = old + current
        self.assertEqual((self.run_c(raw)['result'], self.run_c(raw)['directory']), (1, 2))

    def test_checksum_valid_active_entry_with_zero_block_fields_is_invalid(self):
        raw = formatted_card()
        for block in (1, 2):
            directory = bytearray(raw[block * SECTOR:(block + 1) * SECTOR])
            directory[:64] = bytes(64)
            directory[:6] = b'BADFZZ'
            put_checksum(directory, 0, 0x1ffc, 0x1ffc)
            raw[block * SECTOR:(block + 1) * SECTOR] = directory
        self.assertEqual(self.run_c(raw)['result'], -2)
