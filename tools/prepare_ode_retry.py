#!/usr/bin/env python3
"""Add original banner metadata to a verified local port build for hardware.

This is a separate container-only diagnostic. It is not the accepted release.
"""
import argparse
import ast
import hashlib
import json
from pathlib import Path
import re
import shutil
import struct
import tomllib

from inspect_image import dol_size, u32, EXPECTED_MD5

ROOT = Path(__file__).resolve().parents[1]
FAILED_SHA = 'abce4165b54e8e9c7ee7f8d509f2ea348fcbe1dc41d1c5d90a381b9036d4311d'
BNR_BYTES = 0x1960


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def align(value):
    return (value + 511) & ~511


def banner():
    """BNR1 with project-authored pixels and text; no game artwork or font."""
    source = (ROOT / 'shim/panel.c').read_text()
    def table(name):
        s = source.split('static const uint8_t ' + name)[1].split('= {', 1)[1].split('};', 1)[0]
        return [ast.literal_eval('[' + row + ']') for row in re.findall(r'\{([^{}]+)\}', s)]
    font = dict(zip('ABCDEFGHIJKLMNOPQRSTUVWXYZ', table('letters')))
    font.update(zip('0123456789', table('digits')))
    font[' '] = [0] * 5
    pixels = [[(48, 35, 85) for x in range(96)] for y in range(32)]
    for label, x, y, scale, color in [('MK GP2', 13, 3, 2, (255, 245, 214)),
                                     ('GAMECUBE', 24, 20, 1, (199, 173, 255))]:
        for i, char in enumerate(label):
            for col, bits in enumerate(font[char]):
                for row in range(7):
                    if bits & (1 << row):
                        for dy in range(scale):
                            for dx in range(scale):
                                pixels[y + row * scale + dy][x + (i * 6 + col) * scale + dx] = color
    for y in range(28, 32):
        for x in range(96):
            pixels[y][x] = (117, 96, 174) if (x // 4 + y // 4) % 2 else (71, 55, 123)
    data = bytearray(BNR_BYTES)
    data[:4] = b'BNR1'
    for y in range(32):
        for x in range(96):
            r, g, b = pixels[y][x]
            value = 0x8000 | ((r >> 3) << 10) | ((g >> 3) << 5) | (b >> 3)
            offset = 0x20 + ((y // 4) * 24 + x // 4) * 32 + ((y % 4) * 4 + x % 4) * 2
            struct.pack_into('>H', data, offset, value)
    offset = 0x1820
    fields = [(32, 'Mario Kart Arcade GP 2'), (32, 'TECH NASTY'),
              (64, 'Mario Kart Arcade GP 2 for GameCube'), (64, 'Unofficial fan port'),
              (128, 'Experimental GameCube port\nNormal boot. Hypervisor off.')]
    for length, text in fields:
        raw = text.encode('ascii')
        if len(raw) >= length:
            raise ValueError('banner text does not fit')
        data[offset:offset + len(raw)] = raw
        offset += length
    return bytes(data)


def add_banner_entry(fst, banner_offset):
    if len(fst) < 12 or fst[0] != 1:
        raise ValueError('invalid FST root')
    count = u32(fst, 8)
    if not 1 <= count <= len(fst) // 12:
        raise ValueError('invalid FST entry count')
    entries, names = fst[:count * 12], fst[count * 12:]
    for i in range(1, count):
        offset = u32(fst, i * 12) & 0xffffff
        if offset >= len(names) or b'\0' not in names[offset:]:
            raise ValueError('invalid FST name')
        if names[offset:].split(b'\0', 1)[0].lower() == b'opening.bnr':
            raise ValueError('FST already contains a banner')
    if len(names) >= 0x1000000:
        raise ValueError('FST name offset does not fit')
    # Append a root child. Existing entry indices and directory end indices stay put.
    result = bytearray(entries)
    struct.pack_into('>I', result, 8, count + 1)
    result.extend(struct.pack('>III', len(names), banner_offset, BNR_BYTES))
    result.extend(names)
    result.extend(b'opening.bnr\0')
    result.extend(bytes(align(len(result)) - len(result)))
    return bytes(result)


def prepare(image, output):
    input_sha = sha(image)
    base_manifest = None
    if input_sha != FAILED_SHA:
        # New shim builds must carry the patcher's matching normal-build record.
        manifest_path = image.with_suffix('.manifest.json')
        base_manifest = json.loads(manifest_path.read_text())
        if (base_manifest.get('output_sha256') != input_sha or
            base_manifest.get('input_md5') != EXPECTED_MD5 or
            base_manifest.get('milestone') != 'M5 hardware test candidate' or
            not base_manifest.get('compiler_build')):
            raise ValueError('input lacks a matching normal port-build manifest')
    output = output.resolve()
    if not output.is_relative_to(ROOT / 'build') or output == image.resolve():
        raise ValueError('retry output must be a separate image in build/')
    with image.open('rb') as f:
        header = f.read(0x2440)
        f.seek(u32(header, 0x424))
        fst = f.read(u32(header, 0x428))
        f.seek(u32(header, 0x420))
        head = f.read(0x100)
        f.seek(u32(header, 0x420))
        original_dol = f.read(dol_size(head))
    bnr = banner()
    banner_offset = align(image.stat().st_size)
    fst_offset = align(banner_offset + len(bnr))
    expanded = add_banner_entry(fst, banner_offset)
    rows = tomllib.loads((ROOT / 'patches/ode-container.toml').read_text())['patch']
    calculated = {0x424: fst_offset, 0x428: len(expanded), 0x42c: len(expanded)}
    for row in rows:
        if row['original_word'] != u32(header, row['address']):
            raise ValueError('guarded container patch does not match layout')
        if base_manifest is None and row['new_word'] != calculated[row['address']]:
            raise ValueError('recorded candidate layout changed')
        row['new_word'] = calculated[row['address']]
    temporary = output.with_suffix('.iso.part')
    with image.open('rb') as src, temporary.open('xb') as dst:
        shutil.copyfileobj(src, dst, 4 << 20)
        dst.write(bytes(banner_offset - dst.tell()))
        dst.write(bnr)
        dst.write(bytes(fst_offset - dst.tell()))
        dst.write(expanded)
        for row in rows:
            dst.seek(row['address'])
            dst.write(struct.pack('>I', row['new_word']))
    temporary.replace(output)
    with output.open('rb') as f:
        f.seek(u32(header, 0x420))
        if f.read(len(original_dol)) != original_dol:
            raise ValueError('container preparation changed game or shim code')
    record = {'kind': 'container-only hardware preparation; not a console pass', 'input_sha256': input_sha,
              'output_sha256': sha(output), 'bytes': output.stat().st_size,
              'banner_offset': banner_offset, 'banner_bytes': len(bnr),
              'fst_offset': fst_offset, 'fst_bytes': len(expanded),
              'old_entries': u32(fst, 8), 'new_entries': u32(expanded, 8),
              'dol_sha256': hashlib.sha256(original_dol).hexdigest(), 'dol_unchanged': True,
              'header_patches': rows, 'console_result': None}
    if base_manifest is not None:
        record['base_manifest'] = base_manifest
        record['compiler_build'] = base_manifest['compiler_build']
    output.with_suffix('.manifest.json').write_text(json.dumps(record, indent=2) + '\n')
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT / 'dist/gp2-gc.iso')
    parser.add_argument('--output', type=Path, default=ROOT / 'build/gp2-gc-ode-retry.iso')
    args = parser.parse_args()
    try:
        result = prepare(args.input, args.output)
    except (ValueError, OSError) as error:
        raise SystemExit(f'FAIL: {error}')
    print('PASS: retry container has opening.bnr, sector-aligned FST/EOF and unchanged DOL')
    print('SHA256:', result['output_sha256'])
