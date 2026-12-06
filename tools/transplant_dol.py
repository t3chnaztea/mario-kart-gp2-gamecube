#!/usr/bin/env python3
"""Transplant a built DOL into the measured fixed-size, low-FST container.

Only local build/ files are written. The output keeps the baseline's length,
disc header, DOL offset and FST layout. The owned opening.bnr may move if the
replacement DOL needs its slot; no other asset may move or change.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct

ROOT = Path(__file__).resolve().parents[1]
BASELINE_SHA = '8c914016825c443a3d68262c5d20d70dc8bb480358c89fb9bfaf8780b7bf1a1c'


def word(data, offset):
    return struct.unpack_from('>I', data, offset)[0]


def overlap(a, b):
    return a[1] > a[0] and b[1] > b[0] and a[0] < b[1] and b[0] < a[1]


def hash_stream(stream, offset, length):
    result = hashlib.sha256()
    stream.seek(offset)
    while length:
        block = stream.read(min(4 << 20, length))
        if not block:
            raise ValueError('truncated source while hashing')
        result.update(block)
        length -= len(block)
    return result.hexdigest()


def digest(path):
    with path.open('rb') as stream:
        return hash_stream(stream, 0, path.stat().st_size)


def dol_info(header, available):
    if len(header) < 0x100:
        raise ValueError('short DOL header')
    sections = []
    for index in range(18):
        offset, address, size = (word(header, base + index * 4) for base in (0, 0x48, 0x90))
        if not size:
            continue
        if offset < 0x100 or offset + size > available or offset & 3:
            raise ValueError('DOL section exceeds input or overlaps its header')
        if address < 0x80000000 or address + size > 0x81800000 or address & 3:
            raise ValueError('DOL section lies outside retail24MiB RAM')
        for other in sections:
            if overlap((offset, offset + size), (other['offset'], other['offset'] + other['size'])):
                raise ValueError('overlapping DOL file sections')
            if overlap((address, address + size), (other['address'], other['address'] + other['size'])):
                raise ValueError('overlapping DOL memory sections')
        sections.append({'index': index, 'offset': offset, 'address': address, 'size': size})
    entry = word(header, 0xe0)
    if entry & 3 or not any(s['index'] < 7 and s['address'] <= entry < s['address'] + s['size'] for s in sections):
        raise ValueError('DOL entrypoint is not in a text section')
    bss, bss_size = word(header, 0xd8), word(header, 0xdc)
    if bss_size and not (0x80000000 <= bss <= bss + bss_size <= 0x81800000):
        raise ValueError('DOL BSS lies outside retail24MiB RAM')
    # Original SDK DOL BSS spans some initialized data sections. Do not reject
    # that legitimate convention; only section-to-section overlap is forbidden.
    return {'bytes': max(s['offset'] + s['size'] for s in sections),
            'entrypoint': entry, 'bss_address': bss, 'bss_bytes': bss_size,
            'sections': sections}


def assets(fst, total_bytes):
    if len(fst) < 12 or fst[0] != 1:
        raise ValueError('invalid FST root')
    count = word(fst, 8)
    if not 1 <= count <= len(fst) // 12:
        raise ValueError('invalid FST count')
    base, files = count * 12, []
    for index in range(count):
        name_word, offset, size = struct.unpack_from('>III', fst, index * 12)
        name_offset = name_word & 0xffffff
        if name_offset >= len(fst) - base:
            raise ValueError('FST name outside string table')
        end = fst.find(b'\0', base + name_offset)
        if end < 0:
            raise ValueError('unterminated FST name')
        name = fst[base + name_offset:end]
        if name_word >> 24:
            if not (0 <= offset < max(1, index) and index < size <= count):
                raise ValueError('invalid FST directory bounds')
        else:
            if offset + size > total_bytes:
                raise ValueError('FST file exceeds baseline EOF')
            files.append({'index': index, 'name': name, 'offset': offset, 'bytes': size})
    return files


def layout_plan(header, fst, total_bytes, old_dol_bytes, new_dol_bytes):
    dol_offset, fst_offset, fst_bytes, fst_max = struct.unpack_from('>IIII', header, 0x420)
    if word(header, 0x1c) != 0xc2339f3d or fst_bytes != len(fst) or fst_max < fst_bytes:
        raise ValueError('invalid baseline container header')
    if fst_offset + fst_bytes > total_bytes:
        raise ValueError('FST exceeds baseline EOF')
    new_span = (dol_offset, dol_offset + new_dol_bytes)
    if new_dol_bytes < 0x100 or new_span[1] > total_bytes:
        raise ValueError('replacement DOL exceeds fixed container')
    if overlap(new_span, (0, 0x2440)) or overlap(new_span, (fst_offset, fst_offset + fst_bytes)):
        raise ValueError('replacement DOL overlaps disc header or FST')
    files = assets(fst, total_bytes)
    banners = [a for a in files if a['name'] == b'opening.bnr']
    if len(banners) != 1 or not banners[0]['bytes']:
        raise ValueError('baseline needs exactly one nonempty owned opening.bnr')
    banner = banners[0]
    old_banner = banner['offset']
    new_banner = old_banner
    if overlap(new_span, (old_banner, old_banner + banner['bytes'])):
        new_banner = (new_span[1] + 511) & ~511
    banner_span = (new_banner, new_banner + banner['bytes'])
    if banner_span[1] > total_bytes:
        raise ValueError('replacement DOL and banner do not fit fixed container')
    if overlap(banner_span, new_span) or overlap(banner_span, (0, 0x2440)) or overlap(banner_span, (fst_offset, fst_offset + fst_bytes)):
        raise ValueError('banner overlaps protected container data')
    for asset in files:
        if asset is banner or not asset['bytes']:
            continue
        span = (asset['offset'], asset['offset'] + asset['bytes'])
        if overlap(new_span, span) or overlap(banner_span, span):
            raise ValueError('replacement DOL/banner overlaps another game asset')
    return {'dol_offset': dol_offset, 'old_dol_bytes': old_dol_bytes,
            'new_dol_bytes': new_dol_bytes, 'fst_offset': fst_offset,
            'fst_bytes': fst_bytes, 'banner_index': banner['index'],
            'banner_bytes': banner['bytes'], 'old_banner_offset': old_banner,
            'new_banner_offset': new_banner,
            'banner_word_offset': fst_offset + banner['index'] * 12 + 4,
            'files': files}


def allowed_ranges(plan):
    ranges = [(plan['dol_offset'], plan['dol_offset'] + max(plan['old_dol_bytes'], plan['new_dol_bytes']))]
    if plan['new_banner_offset'] != plan['old_banner_offset']:
        ranges.extend([(plan['old_banner_offset'], plan['old_banner_offset'] + plan['banner_bytes']),
                       (plan['new_banner_offset'], plan['new_banner_offset'] + plan['banner_bytes']),
                       (plan['banner_word_offset'], plan['banner_word_offset'] + 4)])
    merged = []
    for start, end in sorted(ranges):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def check_unchanged(source, candidate, total, allowed):
    with source.open('rb') as first, candidate.open('rb') as second:
        cursor = 0
        for start, end in allowed + [(total, total)]:
            first.seek(cursor)
            second.seek(cursor)
            length = start - cursor
            while length:
                size = min(4 << 20, length)
                a, b = first.read(size), second.read(size)
                if len(a) != size or a != b:
                    raise ValueError('undeclared container bytes changed')
                length -= size
            cursor = end


def prepare(baseline, newbase, output):
    baseline, newbase, output = baseline.resolve(), newbase.resolve(), output.resolve()
    if not output.is_relative_to(ROOT / 'build') or output in (baseline, newbase):
        raise ValueError('output must be a separate local build/ image')
    if output.exists() and any(os.path.samefile(output, path) for path in (baseline, newbase)):
        raise ValueError('output aliases an input')
    if digest(baseline) != BASELINE_SHA:
        raise ValueError('baseline SHA does not match measured low-FST container')
    total = baseline.stat().st_size
    with baseline.open('rb') as source:
        header = source.read(0x2440)
        dol_offset, fst_offset, fst_size = struct.unpack_from('>III', header, 0x420)
        source.seek(fst_offset)
        fst = source.read(fst_size)
        source.seek(dol_offset)
        old_info = dol_info(source.read(0x100), total - dol_offset)
    with newbase.open('rb') as source:
        new_header = source.read(0x2440)
        if new_header[:6] != header[:6] or word(new_header, 0x1c) != 0xc2339f3d:
            raise ValueError('new base has a different disc identity')
        new_offset = word(new_header, 0x420)
        source.seek(new_offset)
        new_info = dol_info(source.read(0x100), newbase.stat().st_size - new_offset)
        source.seek(new_offset)
        replacement = source.read(new_info['bytes'])
        if len(replacement) != new_info['bytes']:
            raise ValueError('replacement DOL is truncated')
    plan = layout_plan(header, fst, total, old_info['bytes'], new_info['bytes'])
    with baseline.open('rb') as source:
        source.seek(plan['old_banner_offset'])
        banner = source.read(plan['banner_bytes'])
    if len(banner) != plan['banner_bytes']:
        raise ValueError('baseline banner is truncated')
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.iso.part')
    with baseline.open('rb') as source, temporary.open('xb') as dest:
        shutil.copyfileobj(source, dest, 4 << 20)
        dest.seek(plan['dol_offset'])
        dest.write(replacement)
        if plan['new_banner_offset'] != plan['old_banner_offset']:
            dest.seek(plan['new_banner_offset'])
            dest.write(banner)
            dest.seek(plan['banner_word_offset'])
            dest.write(struct.pack('>I', plan['new_banner_offset']))
    if temporary.stat().st_size != total:
        raise ValueError('output length changed')
    changed_fst = bytearray(fst)
    if plan['new_banner_offset'] != plan['old_banner_offset']:
        struct.pack_into('>I', changed_fst, plan['banner_index'] * 12 + 4, plan['new_banner_offset'])
    with temporary.open('rb') as candidate:
        if candidate.read(len(header)) != header:
            raise ValueError('disc header changed')
        candidate.seek(fst_offset)
        if candidate.read(fst_size) != changed_fst:
            raise ValueError('FST changed beyond the owned banner offset word')
        if hash_stream(candidate, dol_offset, len(replacement)) != hashlib.sha256(replacement).hexdigest():
            raise ValueError('transplanted DOL differs from new base')
    hashes = []
    with baseline.open('rb') as source, temporary.open('rb') as candidate:
        for asset in plan['files']:
            new_asset_offset = plan['new_banner_offset'] if asset['index'] == plan['banner_index'] else asset['offset']
            before = hash_stream(source, asset['offset'], asset['bytes'])
            if hash_stream(candidate, new_asset_offset, asset['bytes']) != before:
                raise ValueError(f'game asset {asset["index"]} changed')
            hashes.append({'entry': asset['index'], 'bytes': asset['bytes'], 'sha256': before,
                           'old_offset': asset['offset'], 'new_offset': new_asset_offset})
    allowed = allowed_ranges(plan)
    check_unchanged(baseline, temporary, total, allowed)
    temporary.replace(output)
    record = {'kind': 'fixed-size DOL transplant', 'baseline_sha256': BASELINE_SHA,
              'new_base_sha256': digest(newbase), 'output_sha256': digest(output),
              'output_bytes': total, 'fixed_size': True, 'disc_header_unchanged': True,
              'dol_offset': dol_offset, 'new_dol_sha256': hashlib.sha256(replacement).hexdigest(),
              'old_dol': old_info, 'new_dol': new_info,
              'old_banner_offset': plan['old_banner_offset'], 'new_banner_offset': plan['new_banner_offset'],
              'banner_bytes': plan['banner_bytes'], 'banner_entry': plan['banner_index'],
              'fst_offset': fst_offset, 'fst_bytes': fst_size,
              'fst_ids_names_and_other_fields_unchanged': True,
              'all_referenced_assets_unchanged': True, 'asset_hashes': hashes,
              'undeclared_bytes_unchanged': True,
              'allowed_change_ranges': [{'offset': a, 'bytes': b - a} for a, b in allowed],
              'source_hashes': {'tools/transplant_dol.py': digest(Path(__file__))},
              'console_result': None}
    output.with_suffix('.manifest.json').write_text(json.dumps(record, indent=2) + '\n')
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--newbase', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        record = prepare(args.baseline, args.newbase, args.output)
    except (OSError, ValueError, KeyError, IndexError, struct.error) as error:
        raise SystemExit(f'FAIL: {error}')
    print('PASS: DOL transplanted; fixed container header/size and all asset hashes preserved')
    print('SHA256:', record['output_sha256'])
