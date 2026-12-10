#!/usr/bin/env python3
"""Build the USA-only GameCube port image. Never modifies the source image."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tomllib

from inspect_image import EXPECTED_MD5, addr_to_offset, dol_size, parse_dol, u32

ROOT = Path(__file__).resolve().parents[1]
SHIM_BASE = 0x81760000
SHIM_BUDGET = 0x40000
LOAD_BASE = 0x806F0000


def digest(path, algorithm='sha256'):
    value = hashlib.new(algorithm)
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(4 << 20), b''):
            value.update(chunk)
    return value.hexdigest()


def apply_word(data, offset, original, new):
    if offset is None or offset < 0 or offset + 4 > len(data):
        raise ValueError('patch lies outside its input')
    actual = u32(data, offset)
    if actual != original:
        raise ValueError(f'original word mismatch at {offset:#x}: {actual:08x} != {original:08x}')
    struct.pack_into('>I', data, offset, new)


def add_shim(dol, blob, loader, runtime_size=None):
    info = parse_dol(dol)
    runtime_size = len(blob) if runtime_size is None else runtime_size
    if not blob or len(blob) > runtime_size or runtime_size > SHIM_BUDGET:
        raise ValueError('empty or oversized shim')
    if not loader or len(loader) > 0x100:
        raise ValueError('loader exceeds its fixed 256-byte slot')
    payload = loader + bytes(0x100 - len(loader)) + blob
    payload += bytes((-len(payload)) % 32)
    if LOAD_BASE + len(payload) > 0x80700000:
        raise ValueError('serialized shim exceeds the production apploader window')
    regions = [(s['addr'], s['size']) for s in info['sections']]
    regions.append((info['bss_addr'], info['bss_size']))
    for address, size in regions:
        if size and address < SHIM_BASE + runtime_size and SHIM_BASE < address + size:
            raise ValueError('shim overlaps the original executable or BSS')
        if size and address < LOAD_BASE + len(payload) and LOAD_BASE < address + size:
            raise ValueError('loader overlaps the original executable or BSS')
    slot = next((i for i in range(7) if u32(dol, 0x90 + i * 4) == 0), None)
    if slot is None:
        raise ValueError('no free DOL text section')
    offset = (len(dol) + 31) & ~31
    dol.extend(b'\0' * (offset - len(dol)))
    dol.extend(payload)
    for base, value in [(0, offset), (0x48, LOAD_BASE), (0x90, len(payload))]:
        struct.pack_into('>I', dol, base + slot * 4, value)
    return slot


LAYOUTS = ('arcade', 'doubledash')


def build(image, output, di_selftest=False, fault_test=None, *, layout='arcade', prompts=False, memcard=False, finalize=True):
    if digest(image, 'md5') != EXPECTED_MD5:
        raise ValueError('unsupported image MD5')
    output = output.resolve()
    if not any(output.is_relative_to(ROOT / folder) for folder in ['build', 'dist']):
        raise ValueError('output must be under build/ or dist/')
    if output == image.resolve() or (output.exists() and os.path.samefile(image, output)):
        raise ValueError('output aliases the original image')
    record = json.loads((ROOT / 'build/shim/build.json').read_text())
    compiler_sources = ['tools/build-shim.sh', 'sources.lock.json']
    compiler_sources += sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'shim').iterdir() if p.is_file())
    if record['source_hashes'] != {p: digest(ROOT / p) for p in compiler_sources}:
        raise ValueError('shim sources changed; run tools/build-shim.sh before patching')
    if record['outputs'] != {p: digest(ROOT / 'build/shim' / p) for p in ('shim.bin', 'loader.bin')}:
        raise ValueError('compiled shim bytes changed; run tools/build-shim.sh before patching')
    if layout not in LAYOUTS:
        raise ValueError('unknown controller layout')
    if (layout != 'arcade' or prompts or memcard) and (di_selftest or fault_test):
        raise ValueError('diagnostic images use the default options')
    key = ('doubledash-' if layout == 'doubledash' else '') + 'memcard' if memcard else layout
    suffix = '' if key == 'arcade' else '-' + key
    variant = record if key == 'arcade' else record.get(key)
    if not variant:
        raise ValueError(f'no {layout} shim build; run tools/build-shim.sh before patching')
    names = (f'shim{suffix}.bin', f'loader{suffix}.bin')
    if variant['outputs'] != {p: digest(ROOT / 'build/shim' / p) for p in names}:
        raise ValueError('compiled shim bytes changed; run tools/build-shim.sh before patching')
    controller_layout = layout
    blob = bytearray((ROOT / 'build/shim' / names[0]).read_bytes())
    loader = (ROOT / 'build/shim' / names[1]).read_bytes()
    layout = variant['layout']
    if layout['data_bytes'] != len(blob) or layout['runtime_bytes'] != len(blob) + layout['bss_bytes']:
        raise ValueError('compiled shim layout is inconsistent')
    rows = tomllib.loads((ROOT / 'patches/m1.toml').read_text())['patch']
    if (ROOT / 'patches/m2.toml').exists():
        rows += tomllib.loads((ROOT / 'patches/m2.toml').read_text())['patch']
    if (ROOT / 'patches/m3.toml').exists():
        rows += tomllib.loads((ROOT / 'patches/m3.toml').read_text())['patch']
    if (ROOT / 'patches/m4.toml').exists():
        rows += tomllib.loads((ROOT / 'patches/m4.toml').read_text())['patch']
    rows += tomllib.loads((ROOT / 'patches/m5.toml').read_text())['patch']
    option_table = ROOT / ('patches/memcard.toml' if memcard else 'patches/no-card.toml')
    rows += tomllib.loads(option_table.read_text())['patch']
    if prompts:
        import prompts as prompt_patch
        rows += prompt_patch.dol_rows(controller_layout)
    if fault_test:
        if di_selftest:
            raise ValueError('choose only one diagnostic mode')
        rows += tomllib.loads((ROOT / f'patches/fault-{fault_test}.toml').read_text())['patch']
    if di_selftest:
        rows += tomllib.loads((ROOT / 'patches/di-selftest.toml').read_text())['patch']
    with image.open('rb') as f:
        header = f.read(0x2440)
        old_offset = u32(header, 0x420)
        f.seek(old_offset)
        dol_header = f.read(0x100)
        f.seek(old_offset)
        dol = bytearray(f.read(dol_size(dol_header)))
    info = parse_dol(dol)
    seen = set()
    image_rows = []
    for row in rows:
        key = row['space'], row['address']
        if key in seen:
            raise ValueError('duplicate patch')
        seen.add(key)
        if row['space'] == 'dol':
            apply_word(dol, addr_to_offset(info, row['address']), row['original_word'], row['new_word'])
        elif row['space'] == 'shim':
            if not fault_test:
                raise ValueError('shim word patches are diagnostic only')
            apply_word(blob, row['address'] - SHIM_BASE, row['original_word'], row['new_word'])
        elif row['space'] == 'dol_header':
            if row['address'] >= 0x100:
                raise ValueError('DOL header patch out of bounds')
            apply_word(dol, row['address'], row['original_word'], row['new_word'])
        elif row['space'] == 'image':
            with image.open('rb') as f:
                f.seek(row['address'])
                actual = f.read(4)
            if len(actual) != 4 or struct.unpack('>I', actual)[0] != row['original_word']:
                raise ValueError(f'image original word mismatch at {row["address"]:#x}')
            image_rows.append(row)
        else:
            raise ValueError('unknown patch address space')
    slot = add_shim(dol, blob, loader, layout['runtime_bytes'])
    new_offset = next(r['new_word'] for r in image_rows if r['address'] == 0x420)
    padding = new_offset - image.stat().st_size
    if not 0 <= padding <= 0x10000:
        raise ValueError('relocated DOL must follow the original image with bounded zero padding')
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(output.name + '.part')
    with image.open('rb') as src, temporary.open('xb') as dst:
        shutil.copyfileobj(src, dst, 4 << 20)
        dst.write(bytes(padding))
        dst.write(dol)
        for row in image_rows:
            dst.seek(row['address'])
            dst.write(struct.pack('>I', row['new_word']))
    prompt_files = None
    if finalize and not (di_selftest or fault_test):
        from retail_container import finalize as finalize_container
        finalize_container(temporary, memcard=memcard)
    # Match the browser order. The legacy container retains an unedited FST
    # prefix in its padding, so drawing prompts before finalizing changes it.
    if prompts:
        prompt_files = prompt_patch.apply_to_image(temporary, controller_layout)
    temporary.replace(output)
    result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=ROOT, capture_output=True, text=True)
    sources = ['tools/patch.py', 'tools/inspect_image.py', 'tools/build-shim.sh', 'sources.lock.json']
    sources += sorted(str(p.relative_to(ROOT)) for folder in ('shim', 'patches')
                      for p in (ROOT / folder).iterdir() if p.is_file())
    if finalize and not (di_selftest or fault_test):
        sources += ['tools/retail_container.py', 'tools/prepare_ode_retry.py']
    manifest = {'milestone': 'isolated DI selftest' if di_selftest else ('forced fault ' + fault_test if fault_test else 'M5 hardware test candidate'),
                'input_md5': EXPECTED_MD5,
                'source_commit': result.stdout.strip() if result.returncode == 0 else None,
                'source_hashes': {p: digest(ROOT / p) for p in sources},
                'compiler_build': record,
                'shim_sha256': hashlib.sha256(blob).hexdigest(), 'shim_bytes': len(blob),
                'shim_runtime_bytes': layout['runtime_bytes'], 'shim_bss_bytes': layout['bss_bytes'],
                'shim_base': hex(SHIM_BASE), 'shim_budget': SHIM_BUDGET,
                'dol_text_slot': slot, 'dol_image_offset': hex(new_offset),
                'output_sha256': digest(output), 'output_bytes': output.stat().st_size,
                'patches': rows}
    if controller_layout != 'arcade':
        manifest['controller_layout'] = controller_layout
    if memcard:
        manifest['memory_card'] = True
    if prompts:
        manifest['button_prompts'] = prompt_files
        manifest['source_hashes'].update({p: digest(ROOT / p) for p in ('tools/prompts.py', 'tools/glyphs.py', 'tools/tpl.py')})
    serialized = json.dumps(manifest, indent=2) + '\n'
    (ROOT / 'build/build-manifest.json').write_text(serialized)
    output.with_suffix('.manifest.json').write_text(serialized)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--input', type=Path, default=ROOT / 'private/GGPE02.iso')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--di-selftest', action='store_true', help='isolated diagnostic image; no gameplay')
    parser.add_argument('--fault-test', choices=('cpu', 'board'), help='forced terminal fault diagnostic; no gameplay')
    parser.add_argument('--layout', choices=LAYOUTS, default='arcade',
                        help='controller layout; doubledash = A gas, B brake, X/Y item, D-pad Up coin')
    parser.add_argument('--prompts', action='store_true', help='GameCube button prompts in place of arcade cabinet prompts')
    parser.add_argument('--memcard', action='store_true', help='optional memory card support (beta)')
    args = parser.parse_args()
    try:
        output = args.output or ROOT / (f'build/gp2-fault-{args.fault_test}.iso' if args.fault_test else 'build/gp2-di-selftest.iso' if args.di_selftest else 'dist/gp2-gc.iso')
        manifest = build(args.input, output, args.di_selftest, args.fault_test, layout=args.layout, prompts=args.prompts, memcard=args.memcard)
    except (ValueError, OSError) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1
    print(f'PASS: port image built; shim {manifest["shim_bytes"]} bytes')
    print('SHA256:', manifest['output_sha256'])
    return 0


if __name__ == '__main__':
    sys.exit(main())
