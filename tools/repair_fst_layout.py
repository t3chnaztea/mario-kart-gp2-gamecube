#!/usr/bin/env python3
"""Prepare a guarded, prefix-only repair of the measured two-extent baseline.

Only local build/ output is written. No device, FAT, or removable-media writes.
The GameCube executable and every FST-referenced file must remain byte-identical.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import struct

from inspect_image import dol_size

ROOT = Path(__file__).resolve().parents[1]
SOURCE_SHA = '2a163b9978f470fab7149cf4850a5450b537f498e98e6217cd6788e0dc22d964'
LOW_FST = 0x51fc00
ORIGINAL_FST_SIZE = 0x4846b
FST_SIZE = 0x48600
OLD_FST = 0x1e511200


def digest_stream(source, offset, length):
    value = hashlib.sha256()
    source.seek(offset)
    while length:
        block = source.read(min(4 << 20, length))
        if not block:
            raise ValueError('truncated input while hashing')
        value.update(block)
        length -= len(block)
    return value.hexdigest()


def digest_range(path, offset, length):
    with Path(path).open('rb') as source:
        return digest_stream(source, offset, length)


def digest(path):
    return digest_range(path, 0, Path(path).stat().st_size)


def parse_fst(data):
    if len(data) < 12 or data[0] != 1:
        raise ValueError('invalid FST root')
    count = struct.unpack_from('>I', data, 8)[0]
    if not 1 <= count <= len(data) // 12:
        raise ValueError('invalid FST entry count')
    names, files = [], []
    base = count * 12
    for index in range(count):
        word, start, end = struct.unpack_from('>III', data, index * 12)
        offset = word & 0xffffff
        if offset >= len(data) - base:
            raise ValueError('FST name offset outside table')
        finish = data.find(b'\0', base + offset)
        if finish < 0:
            raise ValueError('unterminated FST name')
        names.append(data[base + offset:finish])
        if word >> 24:
            if not (0 <= start < max(1, index) and index < end <= count):
                raise ValueError('invalid directory bounds')
        else:
            files.append((index, start, end))
    return count, names, files


def compact_window(fst, original_window, original_declared_size):
    """Share exact NUL-terminated name suffixes. Retain the untouched window tail.

    SDK dvdfs.c:38,44,145,234,491 uses stringbase+24bitoffset directly. The root
    name is unused; normalize it to empty. All nonroot name bytes remain exact.
    """
    count, names, _ = parse_fst(fst)
    table = bytearray(b'\0')
    offsets = {b'': 0}
    shared = 0
    for name in sorted(set(names[1:]) - {b''}, key=lambda value: (-len(value), value)):
        offset = table.find(name + b'\0')
        if offset < 0:
            offset = len(table)
            table.extend(name + b'\0')
        else:
            shared += 1
        if offset > 0xffffff:
            raise ValueError('name offset exceeds 24 bits')
        offsets[name] = offset
    entries = bytearray(fst[:count * 12])
    for index in range(count):
        word = struct.unpack_from('>I', entries, index * 12)[0]
        name = b'' if index == 0 else names[index]
        struct.pack_into('>I', entries, index * 12, (word & 0xff000000) | offsets[name])
    prefix = bytes(entries + table)
    if not 0 <= original_declared_size <= len(original_window) or len(prefix) > original_declared_size:
        raise ValueError('compact prefix exceeds original declared FST slot')
    result = prefix + original_window[len(prefix):]
    after_count, after_names, _ = parse_fst(result)
    if after_count != count or after_names[0] != b'' or after_names[1:] != names[1:]:
        raise ValueError('name roundtrip changed')
    for index in range(count):
        if result[index * 12] != fst[index * 12] or result[index * 12 + 4:index * 12 + 12] != fst[index * 12 + 4:index * 12 + 12]:
            raise ValueError('entry flags or other fields changed')
        offset = struct.unpack_from('>I', result, index * 12)[0] & 0xffffff
        if count * 12 + offset + 255 > len(result):
            raise ValueError('name lacks Swiss255-byte read headroom')
    if result[original_declared_size:] != original_window[original_declared_size:]:
        raise ValueError('bytes beyond original FST slot changed')
    return result, {'entry_count': count, 'compact_prefix_bytes': len(prefix),
                    'shared_suffixes': shared, 'root_name_normalized_empty': True,
                    'nonroot_names_identical': True, 'entry_ids_flags_other_words_identical': True,
                    'unknown_tail_bytes_preserved': len(result) - original_declared_size}


def guarded_cutoff(files, dol_end, fst_offset, fst_size, cluster_bytes, first_extent_bytes):
    if cluster_bytes <= 0 or cluster_bytes & (cluster_bytes - 1):
        raise ValueError('invalid cluster size')
    for _, offset, size in files:
        if size and offset < fst_offset + fst_size and fst_offset < offset + size:
            raise ValueError('replacement FST overlaps a referenced file')
    required = max([dol_end, fst_offset + fst_size] + [offset + size for _, offset, size in files])
    cutoff = (required + cluster_bytes - 1) & ~(cluster_bytes - 1)
    if cutoff > first_extent_bytes:
        raise ValueError('required prefix extends past the measured first extent')
    return cutoff


def verify_unchanged_spans(source, output, cutoff, patches):
    with source.open('rb') as first, output.open('rb') as second:
        cursor = 0
        for offset, length in sorted(patches) + [(cutoff, 0)]:
            first.seek(cursor)
            second.seek(cursor)
            remaining = offset - cursor
            while remaining:
                size = min(4 << 20, remaining)
                a, b = first.read(size), second.read(size)
                if len(a) != size or a != b:
                    raise ValueError('undeclared output bytes changed')
                remaining -= size
            cursor = offset + length


def prepare(image, fat_report, output):
    image, output = image.resolve(), output.resolve()
    if not output.is_relative_to(ROOT / 'build') or output == image:
        raise ValueError('output must be a separate local build/ image')
    if output.exists() and os.path.samefile(image, output):
        raise ValueError('output aliases source')
    if digest(image) != SOURCE_SHA:
        raise ValueError('source is not the recorded booting baseline')
    mapping = json.loads(fat_report.read_text())
    with image.open('rb') as source:
        header = source.read(0x2440)
        fst_offset, fst_size, fst_max = struct.unpack_from('>III', header, 0x424)
        if (fst_offset, fst_size, fst_max) != (OLD_FST, FST_SIZE, FST_SIZE):
            raise ValueError('unexpected baseline FST header')
        source.seek(fst_offset)
        fst = source.read(fst_size)
        source.seek(LOW_FST)
        original_window = source.read(fst_size)
        dol_offset = struct.unpack_from('>I', header, 0x420)[0]
        source.seek(dol_offset)
        dol_bytes = dol_size(source.read(0x100))
    if (mapping.get('result') != 'PASS' or mapping.get('read_only') is not True or
        mapping.get('path') != '/Mario Kart Arcade GP 2 (GC port).iso' or
        mapping.get('file', {}).get('size') != image.stat().st_size or
        mapping.get('disc_header_sha256') != hashlib.sha256(header[:0x430]).hexdigest()):
        raise ValueError('FAT report does not match the baseline header/size')
    recorded_fst = mapping.get('fst', {})
    if (recorded_fst.get('offset'), recorded_fst.get('size'), recorded_fst.get('maximum_size'), recorded_fst.get('sha256')) != (
            fst_offset, fst_size, fst_max, hashlib.sha256(fst).hexdigest()):
        raise ValueError('FAT report does not match baseline FST')
    geometry, first_extent = mapping['geometry'], mapping['extents'][0]
    cluster_bytes = geometry['bytes_per_sector'] * geometry['sectors_per_cluster']
    if (cluster_bytes != geometry['cluster_bytes'] or first_extent['logical_offset'] != 0 or
        first_extent['first_cluster'] != mapping['file']['first_cluster'] or
        first_extent['allocated_bytes'] != first_extent['clusters'] * cluster_bytes or
        first_extent['file_bytes'] != min(first_extent['allocated_bytes'], image.stat().st_size) or
        first_extent['physical_sector'] != geometry['data_first_sector'] + (first_extent['first_cluster'] - 2) * geometry['sectors_per_cluster']):
        raise ValueError('inconsistent measured first extent')
    repaired, summary = compact_window(fst, original_window, ORIGINAL_FST_SIZE)
    count, _, files = parse_fst(fst)
    cutoff = guarded_cutoff(files, dol_offset + dol_bytes, LOW_FST, fst_size,
                            cluster_bytes, first_extent['file_bytes'])
    if cutoff >= image.stat().st_size:
        raise ValueError('repair does not discard the fragmented tail')
    if dol_offset < LOW_FST + fst_size and LOW_FST < dol_offset + dol_bytes:
        raise ValueError('replacement FST overlaps relocated DOL')
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_suffix('.iso.part')
    with image.open('rb') as source, temporary.open('xb') as dest:
        remaining = cutoff
        while remaining:
            block = source.read(min(4 << 20, remaining))
            if not block:
                raise ValueError('truncated baseline image')
            dest.write(block)
            remaining -= len(block)
        dest.seek(0x424)
        dest.write(struct.pack('>I', LOW_FST))
        dest.seek(LOW_FST)
        dest.write(repaired[:summary['compact_prefix_bytes']])
    patches = [(0x424, 4), (LOW_FST, summary['compact_prefix_bytes'])]
    verify_unchanged_spans(image, temporary, cutoff, patches)
    old_dol = digest_range(image, dol_offset, dol_bytes)
    if old_dol != digest_range(temporary, dol_offset, dol_bytes):
        raise ValueError('DOL changed')
    file_hashes = []
    with image.open('rb') as source, temporary.open('rb') as candidate:
        for index, offset, size in files:
            if offset + size > cutoff:
                raise ValueError('referenced file would be truncated')
            before = digest_stream(source, offset, size)
            if before != digest_stream(candidate, offset, size):
                raise ValueError(f'file entry {index} changed')
            file_hashes.append({'entry': index, 'offset': offset, 'bytes': size, 'sha256': before})
    temporary.replace(output)
    report = {'kind': 'header-only FST layout repair of old booting executable',
              'input_sha256': SOURCE_SHA, 'output_sha256': digest(output), 'output_bytes': cutoff,
              'fat_report_sha256': digest(fat_report), 'fst_offset': LOW_FST, 'fst_bytes': fst_size,
              'fst_sha256': hashlib.sha256(repaired).hexdigest(), 'fst_maximum_unchanged': True,
              'dol_sha256': old_dol, 'dol_bytes': dol_bytes, 'dol_unchanged': True,
              'all_referenced_files_unchanged': True, 'file_hashes': file_hashes,
              'undeclared_prefix_bytes_unchanged': True, 'header_patch': {
                  'address': 0x424, 'original_word': OLD_FST, 'new_word': LOW_FST,
                  'source': 'refs/swiss-gc/cube/swiss/source/gcm.c:54-71',
                  'why': 'Move FST into original safe slot so the fragmented tail can be discarded.'},
              'patch_spans': [{'offset': offset, 'bytes': length} for offset, length in patches],
              'compaction': summary, 'expected_post_write_map': {
                  'extent_count': 1, 'first_cluster': first_extent['first_cluster'],
                  'physical_sector': first_extent['physical_sector'], 'clusters': cutoff // cluster_bytes,
                  'file_size': cutoff, 'fst_offset': LOW_FST,
                  'fst_sha256': hashlib.sha256(repaired).hexdigest()},
              'console_result': None}
    output.with_suffix('.manifest.json').write_text(json.dumps(report, indent=2) + '\n')
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, required=True)
    parser.add_argument('--fat-report', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = prepare(args.input, args.fat_report, args.output)
    except (OSError, ValueError, KeyError, IndexError, struct.error) as error:
        raise SystemExit(f'FAIL: {error}')
    print('PASS: compact FST fits original slot; unknown bytes, DOL and all file contents preserved')
    print('PASS: repaired image ends inside measured contiguous prefix; raw FAT not written')
    print('SHA256:', result['output_sha256'])
