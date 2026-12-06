#!/usr/bin/env python3
"""Copy one verified GP2 image and REQUEST contiguous allocation on macOS.

The filesystem can ignore F_ALLOCATECONTIG for large requests. This tool checks
the copied bytes, NOT the actual FAT chain. Its receipt cannot certify a CubeODE
boot. Existing image survives until the staged file passes uncached readback.
"""
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[1]
TITLE = 'Mario Kart Arcade GP 2 (GC port).iso'


def digest(path, uncached=False):
    with Path(path).open('rb') as stream:
        if uncached:
            fcntl.fcntl(stream.fileno(), fcntl.F_NOCACHE, 1)
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def allocate_contiguous(fd, size):
    # Darwin sys/fcntl.h:fstore_t. F_ALLOCATECONTIG|F_ALLOCATEALL, F_PEOFPOSMODE.
    # fcntl(2) explicitly allows ignoring CONTIG for very large fst_length.
    # F_PREALLOCATE does not set the logical file length. Keep fd open through
    # the write, because unused preallocation can be released at close.
    request = struct.pack('=IIqqq', 6, 3, 0, size, 0)
    response = fcntl.fcntl(fd, 42, request)
    allocated = struct.unpack('=IIqqq', response)[4]
    if allocated < size:
        raise ValueError(f'allocation short: {allocated} < {size}')
    return allocated


def copy_image(image, card, receipt):
    image, card = image.resolve(), card.resolve()
    if sys.platform != 'darwin' or not card.is_mount():
        raise ValueError('requires macOS and an existing mounted card')
    if not any(image.is_relative_to(ROOT / folder) for folder in ('build', 'dist')):
        raise ValueError('source must be a built image under build/ or dist/')
    expected = json.loads(image.with_suffix('.manifest.json').read_text())['output_sha256']
    if digest(image) != expected:
        raise ValueError('source image does not match its build manifest')
    if shutil.disk_usage(card).free < image.stat().st_size:
        raise ValueError('not enough free space to stage a complete copy')
    target = card / TITLE
    staging = card / '.gp2-contiguous.iso.partial'
    previous = digest(target, True) if target.exists() else None
    protected = [card / name for name in ('boot.iso', 'boot.bin',
                 'swiss/settings/global.ini', 'swiss/settings/game/GGPE.ini')]
    before = {str(p.relative_to(card)): digest(p) for p in protected if p.is_file()}
    with image.open('rb') as source, staging.open('xb') as output:
        allocated = allocate_contiguous(output.fileno(), image.stat().st_size)
        shutil.copyfileobj(source, output, 4 << 20)
        output.flush()
        os.fsync(output.fileno())
        fcntl.fcntl(output.fileno(), fcntl.F_FULLFSYNC)
    if digest(staging, True) != expected:
        raise ValueError('staged card readback mismatch; existing image preserved')
    subprocess.run(['xattr', '-c', str(staging)], check=True)
    os.replace(staging, target)
    if digest(target, True) != expected:
        raise ValueError('final card readback mismatch')
    after = {str(p.relative_to(card)): digest(p) for p in protected if p.is_file()}
    if before != after:
        raise ValueError('protected Swiss files changed')
    # Back up and remove only AppleDouble files for this copy. Their ISO suffix
    # otherwise lets Swiss offer a metadata file as another disc image.
    sidecars = []
    receipt.parent.mkdir(parents=True, exist_ok=True)
    for name in ('._' + TITLE, '._' + staging.name):
        sidecar = card / name
        if sidecar.exists():
            data = sidecar.read_bytes()
            if data[:4] != bytes.fromhex('00051607'):
                raise ValueError('unexpected file at GP2 AppleDouble path; preserved')
            (receipt.parent / (name + '.backup')).write_bytes(data)
            sidecar.unlink()
            sidecars.append(name)
    record = {'timestamp': datetime.now(timezone.utc).isoformat(),
              'result': 'COPY_BYTES_VERIFIED_LAYOUT_UNMEASURED', 'target': str(target), 'sha256': expected,
              'previous_sha256': previous, 'bytes': image.stat().st_size,
              'allocation': {'method': 'Darwin F_PREALLOCATE', 'flags': 6,
                             'contiguous_requested': True, 'all_requested': True,
                             'contiguity_verified': False, 'actual_fragment_count': None,
                             'bytes_allocated': allocated},
              'full_uncached_staging_and_final_readbacks': True,
              'protected_before': before, 'protected_after': after,
              'appledouble_backed_up_and_removed': sidecars,
              'console_result': None}
    receipt.write_text(json.dumps(record, indent=2) + '\n')
    return record


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--image', type=Path, required=True)
    parser.add_argument('--card', type=Path, required=True)
    parser.add_argument('--receipt', type=Path, required=True)
    args = parser.parse_args()
    try:
        result = copy_image(args.image, args.card, args.receipt)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        raise SystemExit(f'FAIL: {error}')
    print('PASS: staged and final card image bytes match')
    print('UNVERIFIED: actual FAT fragment count; accepted allocation request does not prove contiguity')
    print('PASS: Swiss settings and boot files unchanged')
