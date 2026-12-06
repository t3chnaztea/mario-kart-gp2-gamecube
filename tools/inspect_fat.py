#!/usr/bin/env python3
"""Read a FAT32 partition's actual cluster chain. Never opens it for writing.

--device must be a partition (its first sector is the FAT32 BPB), not a whole
partitioned disk. JSON contains metadata and hashes, never game payload bytes.
"""
import argparse
from functools import lru_cache
import hashlib
import json
import os
from pathlib import Path
import stat
import struct
import sys


class FatError(ValueError):
    pass


def u16(data, offset):
    return struct.unpack_from('<H', data, offset)[0]


def u32(data, offset):
    return struct.unpack_from('<I', data, offset)[0]


class Reader:
    def __init__(self, path):
        self.fd = os.open(path, os.O_RDONLY | getattr(os, 'O_CLOEXEC', 0))
        info = os.fstat(self.fd)
        self.capacity = info.st_size if stat.S_ISREG(info.st_mode) else None
        self.limit = self.capacity
        self.sector_size = 512

    def close(self):
        os.close(self.fd)

    def read(self, offset, length):
        if offset < 0 or length < 0 or (self.limit is not None and offset + length > self.limit):
            raise FatError('read outside partition bounds')
        if not length:
            return b''
        # Raw devices can require sector-aligned offsets and lengths.
        start = offset // self.sector_size * self.sector_size
        end = (offset + length + self.sector_size - 1) // self.sector_size * self.sector_size
        data = os.pread(self.fd, end - start, start)
        if len(data) != end - start:
            raise FatError(f'truncated partition read at byte {start}')
        return data[offset - start:offset - start + length]


class FAT32:
    def __init__(self, reader, max_clusters=1000000):
        self.reader = reader
        self.max_clusters = max_clusters
        boot = reader.read(0, 512)
        if boot[510:512] != b'\x55\xaa':
            raise FatError('missing FAT boot-sector signature; use a partition device')
        self.bps = u16(boot, 11)
        self.spc = boot[13]
        self.reserved = u16(boot, 14)
        self.fats = boot[16]
        self.total_sectors = u32(boot, 32)
        self.fat_sectors = u32(boot, 36)
        flags = u16(boot, 40)
        self.root_cluster = u32(boot, 44)
        self.hidden_sectors = u32(boot, 28)
        if self.bps not in (512, 1024, 2048, 4096) or not self.spc or self.spc > 128 or self.spc & (self.spc - 1):
            raise FatError('invalid FAT sector/cluster size')
        if not self.reserved or not self.fats or not self.fat_sectors or not self.total_sectors:
            raise FatError('invalid FAT32 geometry')
        if u16(boot, 17) or u16(boot, 19) or u16(boot, 22) or u16(boot, 42):
            raise FatError('unsupported FAT32 BPB fields/version')
        self.data_sector = self.reserved + self.fats * self.fat_sectors
        self.cluster_count = (self.total_sectors - self.data_sector) // self.spc
        if not 65525 <= self.cluster_count < 0x0fffffee:
            raise FatError('BPB does not describe a supported FAT32 volume')
        self.cluster_bytes = self.bps * self.spc
        self.last_cluster = self.cluster_count + 1
        if self.fat_sectors * self.bps < (self.cluster_count + 2) * 4:
            raise FatError('FAT is too short for the data region')
        size = self.total_sectors * self.bps
        if reader.capacity is not None and size > reader.capacity:
            raise FatError('BPB partition size exceeds source length')
        reader.limit = size
        reader.sector_size = self.bps
        self.mirrored = not flags & 0x80
        self.active_fat = 0 if self.mirrored else flags & 15
        if self.active_fat >= self.fats:
            raise FatError('active FAT index outside FAT count')
        self.check_cluster(self.root_cluster)

    def check_cluster(self, cluster):
        if not 2 <= cluster <= self.last_cluster:
            raise FatError(f'cluster outside data region: {cluster}')

    @lru_cache(maxsize=1024)
    def fat_sector(self, fat, sector):
        return self.reader.read((self.reserved + fat * self.fat_sectors + sector) * self.bps, self.bps)

    def next_cluster(self, cluster):
        self.check_cluster(cluster)
        sector, offset = divmod(cluster * 4, self.bps)
        value = u32(self.fat_sector(self.active_fat, sector), offset) & 0x0fffffff
        if self.mirrored:
            for fat in range(1, self.fats):
                if u32(self.fat_sector(fat, sector), offset) & 0x0fffffff != value:
                    raise FatError(f'mirrored FAT disagreement at cluster {cluster}')
        return value

    def chain(self, first):
        cluster, seen = first, set()
        while True:
            self.check_cluster(cluster)
            if cluster in seen:
                raise FatError(f'cluster-chain loop at {cluster}')
            if len(seen) >= self.max_clusters:
                raise FatError('cluster traversal limit exceeded')
            seen.add(cluster)
            yield cluster
            cluster = self.next_cluster(cluster)
            if cluster >= 0x0ffffff8:
                return
            if cluster == 0x0ffffff7:
                raise FatError('bad cluster in file chain')
            if cluster < 2 or cluster >= 0x0ffffff0:
                raise FatError('free or reserved cluster in file chain')

    def sector_for_cluster(self, cluster):
        self.check_cluster(cluster)
        return self.data_sector + (cluster - 2) * self.spc

    @staticmethod
    def checksum(name):
        result = 0
        for byte in name:
            result = (((result & 1) << 7) + (result >> 1) + byte) & 255
        return result

    def directory(self, first):
        parts, expected, last, checksum = {}, 0, 0, None
        for cluster in self.chain(first):
            data = self.reader.read(self.sector_for_cluster(cluster) * self.bps, self.cluster_bytes)
            for start in range(0, len(data), 32):
                entry = data[start:start + 32]
                if entry[0] == 0:
                    return
                if entry[0] == 0xe5:
                    parts, expected = {}, 0
                    continue
                if entry[11] == 0x0f:
                    sequence = entry[0] & 31
                    if entry[0] & 0x40:
                        parts, expected, last, checksum = {}, sequence, sequence, entry[13]
                    if not 1 <= sequence <= 20 or sequence != expected or entry[13] != checksum or entry[12] or u16(entry, 26):
                        parts, expected = {}, 0
                        continue
                    parts[sequence] = entry[1:11] + entry[14:26] + entry[28:32]
                    expected -= 1
                    continue
                long_name = None
                if parts and not expected and self.checksum(entry[:11]) == checksum:
                    units = struct.unpack('<' + 'H' * (last * 13), b''.join(parts[n] for n in range(1, last + 1)))
                    units = units[:units.index(0)] if 0 in units else units
                    if 0xffff not in units:
                        try:
                            long_name = struct.pack('<' + 'H' * len(units), *units).decode('utf-16le')
                        except UnicodeDecodeError:
                            pass
                parts, expected = {}, 0
                if entry[11] & 8:
                    continue
                raw = entry[:11]
                if raw[0] == 5:
                    raw = b'\xe5' + raw[1:]
                base = raw[:8].decode('cp437').rstrip(' ')
                extension = raw[8:].decode('cp437').rstrip(' ')
                name = long_name or base + ('.' + extension if extension else '')
                if name in ('.', '..'):
                    continue
                yield {'name': name, 'directory': bool(entry[11] & 16),
                       'first_cluster': ((u16(entry, 20) << 16) | u16(entry, 26)) & 0x0fffffff,
                       'size': u32(entry, 28)}

    def lookup(self, path):
        components = [part for part in path.split('/') if part]
        if not components or len(components) > 64 or any(part in ('.', '..') for part in components):
            raise FatError('use a complete path inside the FAT32 partition')
        cluster = self.root_cluster
        for index, part in enumerate(components):
            matches = [entry for entry in self.directory(cluster) if entry['name'].casefold() == part.casefold()]
            if len(matches) != 1:
                raise FatError(f'path component has {len(matches)} matches: {part}')
            entry = matches[0]
            if index != len(components) - 1:
                if not entry['directory']:
                    raise FatError('non-directory path component')
                cluster = entry['first_cluster']
        if entry['directory']:
            raise FatError('target is a directory')
        return entry

    def extents(self, entry):
        clusters = list(self.chain(entry['first_cluster']))
        if len(clusters) * self.cluster_bytes < entry['size']:
            raise FatError('file chain ends before logical EOF')
        spans = []
        for index, cluster in enumerate(clusters):
            if spans and cluster == clusters[index - 1] + 1:
                spans[-1]['clusters'] += 1
            else:
                spans.append({'logical_offset': index * self.cluster_bytes,
                              'first_cluster': cluster, 'clusters': 1,
                              'physical_sector': self.sector_for_cluster(cluster)})
        for span in spans:
            span['allocated_bytes'] = span['clusters'] * self.cluster_bytes
            span['file_bytes'] = max(0, min(span['allocated_bytes'], entry['size'] - span['logical_offset']))
        return spans

    def file_read(self, entry, extents, offset, length):
        if offset < 0 or length < 0 or offset + length > entry['size']:
            raise FatError('requested file range exceeds logical EOF')
        output = bytearray()
        for span in extents:
            start = max(offset, span['logical_offset'])
            end = min(offset + length, span['logical_offset'] + span['file_bytes'])
            if start < end:
                physical = span['physical_sector'] * self.bps + start - span['logical_offset']
                output.extend(self.reader.read(physical, end - start))
        if len(output) != length:
            raise FatError('file extent coverage is incomplete')
        return bytes(output)


def inspect(device, path, max_clusters=1000000, max_fst_bytes=64 << 20):
    reader = Reader(device)
    try:
        volume = FAT32(reader, max_clusters)
        entry = volume.lookup(path)
        if entry['size'] < 0x430:
            raise FatError('file is too short for a GameCube disc header')
        extents = volume.extents(entry)
        header = volume.file_read(entry, extents, 0, 0x430)
        if struct.unpack_from('>I', header, 0x1c)[0] != 0xc2339f3d:
            raise FatError('target lacks GameCube disc magic')
        fst_offset, fst_size, fst_max = struct.unpack_from('>III', header, 0x424)
        if not 12 <= fst_size <= max_fst_bytes or fst_max < fst_size:
            raise FatError('invalid or oversized FST length')
        fst = volume.file_read(entry, extents, fst_offset, fst_size)
        covering = [index for index, span in enumerate(extents)
                    if span['logical_offset'] < fst_offset + fst_size and
                    fst_offset < span['logical_offset'] + span['file_bytes']]
        return {'result': 'PASS', 'read_only': True, 'device': str(device), 'path': path,
                'geometry': {'bytes_per_sector': volume.bps, 'sectors_per_cluster': volume.spc,
                             'cluster_bytes': volume.cluster_bytes, 'total_sectors': volume.total_sectors,
                             'data_first_sector': volume.data_sector, 'root_cluster': volume.root_cluster,
                             'bpb_hidden_sectors': volume.hidden_sectors, 'active_fat': volume.active_fat,
                             'mirrored_fats': volume.mirrored},
                'file': entry, 'extent_count': len(extents),
                'file_extent_count': sum(span['file_bytes'] > 0 for span in extents),
                'allocated_chain_contiguous': len(extents) == 1,
                'disc_id': header[:6].decode('ascii', errors='backslashreplace'),
                'disc_header_sha256': hashlib.sha256(header).hexdigest(),
                'physical_sector_origin': 'relative to start of this FAT32 partition',
                'extents': extents,
                'fst': {'offset': fst_offset, 'size': fst_size, 'maximum_size': fst_max,
                        'sha256': hashlib.sha256(fst).hexdigest(), 'extent_indices': covering,
                        'starts_in_extent': covering[0]}}
    finally:
        reader.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--device', type=Path, required=True)
    parser.add_argument('--path', default='/Mario Kart Arcade GP 2 (GC port).iso')
    parser.add_argument('--max-clusters', type=int, default=1000000)
    parser.add_argument('--max-fst-bytes', type=int, default=64 << 20)
    args = parser.parse_args()
    try:
        if args.max_clusters <= 0 or args.max_fst_bytes < 12:
            raise FatError('invalid traversal limit')
        result = inspect(args.device, args.path, args.max_clusters, args.max_fst_bytes)
    except (OSError, ValueError, struct.error) as error:
        print(json.dumps({'result': 'FAIL', 'read_only': True, 'error': str(error)}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
