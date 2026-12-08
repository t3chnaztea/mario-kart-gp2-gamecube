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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check-card', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = check_card(args.check_card.read_bytes())
    except (ValueError, OSError) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    print('PASS: 69-byte USA card checksum, application markers and version 2')
    return 0


if __name__ == '__main__':
    sys.exit(main())
