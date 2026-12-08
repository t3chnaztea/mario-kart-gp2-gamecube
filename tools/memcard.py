#!/usr/bin/env python3
"""Inspect local memory-card evidence. No game or save data is bundled."""
import argparse
import json
from pathlib import Path
import sys
import zlib


def check_card(data):
    # USA card_pack at801D4C54 uses schema8049B310. First fields: three8-bit
    # APP-CODE markers,8-bit CHECKSUM,3-bit VERSION,1-bit COUNTRY.
    # refs/mkgp2-decomp/src/game/PlayerData_LoadFromCard.cpp:32-64.
    if len(data) != 69:
        raise ValueError('card track must contain exactly 69 bytes')
    if data[:3] != b'MKA':
        raise ValueError('card application markers do not match')
    if (sum(data) - data[3]) & 255 != data[3]:
        raise ValueError('card checksum does not match')
    if data[4] >> 5 != 2:
        raise ValueError('card must use format version 2')
    if not data[4] & 0x10:
        raise ValueError('card must use the USA country bit')
    bits = int.from_bytes(data, 'big')
    return {'bytes': 69, 'crc32': f'{zlib.crc32(data):08x}', 'version': 2,
            'plays_left': (bits >> (552 - 43)) & 63, 'checksum': data[3]}


SECTOR = 8192
FILE_BLOCKS = 11
SAVE_ID = b'GGPE02'
SAVE_NAME = b'MKGP2GC'


def checksum(data):
    words = [int.from_bytes(data[i:i + 2], 'big') for i in range(0, len(data), 2)]
    return tuple(0 if value == 65535 else value for value in
                 (sum(words) & 65535, sum(word ^ 65535 for word in words) & 65535))


def put_checksum(block, start, end, at):
    import struct
    struct.pack_into('>HH', block, at, *checksum(block[start:end]))


def good_checksum(block, start, end, at):
    import struct
    return struct.unpack_from('>HH', block, at) == checksum(block[start:end])


def formatted_card(size_mbit=4, seed=1):
    import struct
    if size_mbit not in (4, 8, 16, 32, 64, 128):
        raise ValueError('unsupported card size')
    raw = bytearray(b'\xff' * (size_mbit * 131072))
    header = bytearray(b'\xff' * SECTOR)
    header[:12] = bytes((seed + i) & 255 for i in range(12))
    struct.pack_into('>QIIIHHH', header, 12, 0, 0, 0, 0, 0, size_mbit, 0)
    put_checksum(header, 0, 0x1fc, 0x1fc)
    raw[:SECTOR] = header
    directory = bytearray(b'\xff' * SECTOR)
    struct.pack_into('>H', directory, 0x1ffa, 0)
    put_checksum(directory, 0, 0x1ffc, 0x1ffc)
    bat = bytearray(SECTOR)
    struct.pack_into('>HHH', bat, 4, 0, size_mbit * 16 - 5, 4)
    put_checksum(bat, 4, SECTOR, 0)
    raw[SECTOR:3 * SECTOR] = directory * 2
    raw[3 * SECTOR:5 * SECTOR] = bat * 2
    return raw


def meta_block(card, backup, sequence, backup_index=0):
    import struct
    block = bytearray(SECTOR)
    flags = 0x30000 | (0x101 if card else 0)
    struct.pack_into('>4sIIIIIII', block, 0, b'GP2M', 1, sequence, flags,
                     backup_index, 32768, zlib.crc32(backup), zlib.crc32(backup))
    if card:
        check_card(card)
        block[32:101] = card
    struct.pack_into('>I', block, SECTOR - 4, zlib.crc32(block[:-4]))
    return block


def save_contents(card=None, backup=None, seed=1):
    import hashlib
    import struct
    backup = bytes(b'\xff' * 32768) if backup is None else bytes(backup[:32768])
    if len(backup) != 32768:
        raise ValueError('backup needs 32768 or 65536 bytes')
    header = bytearray(SECTOR)
    header[:32] = b'Mario Kart Arcade GP 2'.ljust(32, b'\0')
    header[32:64] = b'Card and settings'.ljust(32, b'\0')
    struct.pack_into('>4sI', header, 64, b'GP2S', 1)
    header[72:88] = hashlib.sha256(str(seed).encode() + (card or b'') + backup).digest()[:16]
    struct.pack_into('>I', header, SECTOR - 4, zlib.crc32(header[:-4]))
    return header + meta_block(card, backup, 1) + meta_block(card, backup, 0) + backup * 2


def add_fixture_file(raw, identity, name, contents):
    """Build host fixtures only. Never used by the in-game write path."""
    import struct
    if len(identity) != 6 or not 1 <= len(name) <= 31 or len(contents) % SECTOR:
        raise ValueError('invalid fixture entry')
    directory = bytearray(raw[SECTOR:2 * SECTOR])
    bat = bytearray(raw[3 * SECTOR:4 * SECTOR])
    slots = [i for i in range(127) if directory[i * 64:i * 64 + 4] == b'\xff' * 4]
    free = [i for i in range(5, len(raw) // SECTOR) if struct.unpack_from('>H', bat, 10 + (i - 5) * 2)[0] == 0]
    count = len(contents) // SECTOR
    if not slots or len(free) < count:
        raise ValueError('no space')
    chain = free[:count]
    for i, block in enumerate(chain):
        raw[block * SECTOR:(block + 1) * SECTOR] = contents[i * SECTOR:(i + 1) * SECTOR]
        struct.pack_into('>H', bat, 10 + (block - 5) * 2, chain[i + 1] if i + 1 < count else 65535)
    entry = bytearray(b'\xff' * 64)
    entry[:6] = identity
    entry[7] = 0
    entry[8:40] = name.ljust(32, b'\0')
    struct.pack_into('>IIHHBBHH', entry, 0x28, 0, 0xffffffff, 0, 0, 4, 0, chain[0], count)
    struct.pack_into('>I', entry, 0x3c, 0 if identity == SAVE_ID and name == SAVE_NAME else 0xffffffff)
    directory[slots[0] * 64:(slots[0] + 1) * 64] = entry
    counter = (struct.unpack_from('>H', directory, 0x1ffa)[0] + 1) & 65535
    struct.pack_into('>H', directory, 0x1ffa, counter)
    struct.pack_into('>HHH', bat, 4, counter, len(free) - count, chain[-1])
    put_checksum(directory, 0, 0x1ffc, 0x1ffc)
    put_checksum(bat, 4, SECTOR, 0)
    raw[SECTOR:3 * SECTOR] = directory * 2
    raw[3 * SECTOR:5 * SECTOR] = bat * 2


def inspect_raw(raw):
    import struct
    if len(raw) % SECTOR or len(raw) < 64 * SECTOR or len(raw) > 2048 * SECTOR:
        raise ValueError('invalid raw card size')
    blocks = len(raw) // SECTOR
    header = raw[:SECTOR]
    if not good_checksum(header, 0, 0x1fc, 0x1fc) or int.from_bytes(header[0x22:0x24], 'big') * 16 != blocks:
        raise ValueError('invalid card header')
    def choose(numbers, start, end, at, counter_at):
        candidates = []
        for n in numbers:
            block = raw[n * SECTOR:(n + 1) * SECTOR]
            if good_checksum(block, start, end, at):
                candidates.append((n, block, int.from_bytes(block[counter_at:counter_at + 2], 'big')))
        if not candidates:
            raise ValueError('no valid directory/map copy')
        best = candidates[0]
        for item in candidates[1:]:
            if 0 < ((item[2] - best[2]) & 65535) < 32768:
                best = item
        return best[0], best[1], [n for n, _, _ in candidates]
    dn, directory, dv = choose((1, 2), 0, 0x1ffc, 0x1ffc, 0x1ffa)
    bn, bat, bv = choose((3, 4), 4, SECTOR, 0, 4)
    free = sum(int.from_bytes(bat[10 + (i - 5) * 2:12 + (i - 5) * 2], 'big') == 0 for i in range(5, blocks))
    if free != int.from_bytes(bat[6:8], 'big'):
        raise ValueError('free block count does not match map')
    used = set()
    files = []
    save = None
    for i in range(127):
        entry = directory[i * 64:(i + 1) * 64]
        if entry[:4] == b'\xff' * 4:
            continue
        block, length = struct.unpack_from('>HH', entry, 0x36)
        if not 0 < length <= blocks - 5:
            raise ValueError('invalid file length')
        chain = []
        for _ in range(length):
            if not 5 <= block < blocks or block in used:
                raise ValueError('file chain is invalid or overlaps another file')
            used.add(block)
            chain.append(block)
            block = int.from_bytes(bat[10 + (block - 5) * 2:12 + (block - 5) * 2], 'big')
        if block != 65535:
            raise ValueError('file chain has wrong length')
        name = entry[8:40].split(b'\0')[0]
        contents = b''.join(raw[n * SECTOR:(n + 1) * SECTOR] for n in chain)
        files.append({'identity': entry[:6].decode('ascii', 'replace'), 'name': name.decode('ascii', 'replace'), 'blocks': length, 'chain': chain})
        if entry[:6] == SAVE_ID and name == SAVE_NAME:
            if save is not None or length != FILE_BLOCKS:
                raise ValueError('duplicate or wrong-sized GP2 file')
            save = contents
    if len(used) + free != blocks - 5:
        raise ValueError('unreferenced allocated blocks')
    result = {'blocks': blocks, 'free_blocks': free, 'directory': dn, 'valid_directories': dv,
              'bat': bn, 'valid_maps': bv, 'files': files}
    if save is not None:
        if save[64:68] != b'GP2S' or int.from_bytes(save[68:72], 'big') != 1 or zlib.crc32(save[:SECTOR - 4]) != int.from_bytes(save[SECTOR - 4:SECTOR], 'big'):
            raise ValueError('invalid GP2 header')
        metas = []
        for index in range(2):
            p = save[(index + 1) * SECTOR:(index + 2) * SECTOR]
            if p[:4] != b'GP2M' or int.from_bytes(p[4:8], 'big') != 1 or zlib.crc32(p[:-4]) != int.from_bytes(p[-4:], 'big'):
                metas.append(None)
                continue
            sequence, flags, current, size, crc0, crc1 = struct.unpack_from('>IIIIII', p, 8)
            if size != 32768 or current > 1 or flags & ~0x30701 or not flags & (0x10000 << current):
                metas.append(None)
                continue
            try:
                card = check_card(p[32:101]) if flags & 1 else None
            except ValueError:
                metas.append(None)
                continue
            metas.append({'sequence': sequence, 'flags': flags, 'backup_index': current, 'backup_crc32': [crc0, crc1], 'card': card})
        valid = [i for i, meta in enumerate(metas) if meta is not None]
        if not valid:
            raise ValueError('both meta copies are invalid')
        chosen = valid[0]
        if len(valid) == 2 and 0 < ((metas[1]['sequence'] - metas[0]['sequence']) & 0xffffffff) < 0x80000000:
            chosen = 1
        current = metas[chosen]['backup_index']
        def backup_good(index):
            p = save[(3 + index * 4) * SECTOR:(7 + index * 4) * SECTOR]
            return zlib.crc32(p) == metas[chosen]['backup_crc32'][index]
        fallback = False
        if not backup_good(current):
            if not metas[chosen]['flags'] & (0x10000 << (current ^ 1)) or not backup_good(current ^ 1):
                raise ValueError('both backup copies are invalid')
            current ^= 1
            fallback = True
        result['save'] = {'metas': metas, 'selected_meta': chosen, 'backup_index': current, 'backup_fallback': fallback, 'card': metas[chosen]['card']}
        result['_contents'] = save
    return result

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', nargs='?', type=Path)
    parser.add_argument('--check-card', type=Path)
    parser.add_argument('--create', type=Path, help='create a new local raw card fixture; refuses existing paths')
    parser.add_argument('--import-card', type=Path, help='69-byte reader track to include in a new fixture')
    parser.add_argument('--backup', type=Path, help='operator backup for a new fixture')
    parser.add_argument('--other-files', type=int, default=0, choices=range(4))
    parser.add_argument('--export-card', type=Path)
    args = parser.parse_args()
    try:
        if args.check_card:
            print(json.dumps(check_card(args.check_card.read_bytes()), indent=2))
            print('PASS: 69-byte USA card checksum, application markers and version 2')
            return 0
        if args.create:
            raw = formatted_card()
            for i in range(args.other_files):
                add_fixture_file(raw, f'F{i:03d}ZZ'.encode(), f'fixture-{i}'.encode(), bytes([i + 1]) * SECTOR * (i + 1))
            if args.import_card:
                add_fixture_file(raw, SAVE_ID, SAVE_NAME, save_contents(args.import_card.read_bytes(), args.backup.read_bytes() if args.backup else None))
            inspect_raw(raw)
            with args.create.open('xb') as output:
                output.write(raw)
            path = args.create
        else:
            path = args.image
        if path is None:
            parser.error('provide an image, --create, or --check-card')
        result = inspect_raw(path.read_bytes())
        contents = result.pop('_contents', None)
        if args.export_card:
            if contents is None or result['save']['card'] is None:
                raise ValueError('no player card to export')
            at = (1 + result['save']['selected_meta']) * SECTOR + 32
            with args.export_card.open('xb') as output:
                output.write(contents[at:at + 69])
        print(json.dumps(result, indent=2))
    except (ValueError, OSError) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1
    print('PASS: raw card filesystem and available GP2 save CRCs validated')
    return 0


if __name__ == '__main__':
    sys.exit(main())
