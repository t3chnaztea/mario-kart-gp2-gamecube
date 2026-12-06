#!/usr/bin/env python3
"""Stage the browser patcher locally. Never copies game data into the site."""
import base64
import hashlib
import json
from pathlib import Path
import shutil
import sys
import tomllib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from inspect_image import EXPECTED_MD5
from patch import digest

INPUT_SHA = 'a7aba11a4fcb8c03dd3dcc529c07184a6bffe04201c958f3b388fed6bcfc642f'
OUTPUT_SHA = 'abce4165b54e8e9c7ee7f8d509f2ea348fcbe1dc41d1c5d90a381b9036d4311d'


def stage():
    record = json.loads((ROOT / 'build/shim/build.json').read_text())
    sources = ['tools/build-shim.sh', 'sources.lock.json']
    sources += sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'shim').iterdir() if p.is_file())
    if record['source_hashes'] != {p: digest(ROOT / p) for p in sources}:
        raise ValueError('stale shim sources; rebuild before staging')
    if record['outputs'] != {p: digest(ROOT / 'build/shim' / p) for p in ('shim.bin', 'loader.bin')}:
        raise ValueError('compiled shim bytes changed')
    acceptance = json.loads((ROOT / 'build/evidence/m4/acceptance.json').read_text())
    if not acceptance['passed'] or acceptance['image_sha256'] != OUTPUT_SHA:
        raise ValueError('the browser recipe must target the accepted build')
    candidate = json.loads((ROOT / 'dist/gp2-gc.manifest.json').read_text())
    rows = []
    for milestone in range(1, 6):
        rows += tomllib.loads((ROOT / f'patches/m{milestone}.toml').read_text())['patch']
    if rows != candidate['patches'] or record != candidate['compiler_build']:
        raise ValueError('patch recipe no longer matches the tested image')
    if candidate['output_sha256'] != OUTPUT_SHA:
        raise ValueError('unexpected image hash')
    recipe = {
        'format': 1,
        'input': {'bytes': 503316480, 'sha256': INPUT_SHA, 'md5': EXPECTED_MD5},
        'output': {'bytes': candidate['output_bytes'], 'sha256': OUTPUT_SHA, 'filename': 'gp2-gc.iso'},
        'patches': [{k: row[k] for k in ('space', 'address', 'original_word', 'new_word')} for row in rows],
    }
    for name in ('shim', 'loader'):
        data = (ROOT / f'build/shim/{name}.bin').read_bytes()
        recipe[name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                        'base64': base64.b64encode(data).decode('ascii')}
    recipe['shim']['runtimeBytes'] = record['layout']['runtime_bytes']
    recipe['sourceHashes'] = {p: digest(ROOT / p) for p in sources}
    site = ROOT / 'build/web-patcher'
    site.mkdir(parents=True, exist_ok=True)
    for name in ('index.html', 'style.css', 'favicon.svg', 'app.mjs', 'worker.mjs', 'engine.mjs', 'sha256.mjs'):
        shutil.copyfile(ROOT / 'web' / name, site / name)
    shutil.copyfile(ROOT / 'docs/media/banner.svg', site / 'banner.svg')
    (site / 'recipe.json').write_text(json.dumps(recipe, sort_keys=True, separators=(',', ':')) + '\n')
    (site / '.nojekyll').write_text('')
    print('PASS: browser patcher staged at build/web-patcher; only project-built shim/loader and numeric patch rows')


if __name__ == '__main__':
    try:
        stage()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f'FAIL: {error}')
