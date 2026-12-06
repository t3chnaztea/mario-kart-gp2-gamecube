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
OUTPUT_SHA = '9a3b6fdfb0b9a79be15179f18a5f6ac69aeda114ef6b94b035c5257064307134'


def stage():
    record = json.loads((ROOT / 'build/shim/build.json').read_text())
    sources = ['tools/build-shim.sh', 'sources.lock.json']
    sources += sorted(str(p.relative_to(ROOT)) for p in (ROOT / 'shim').iterdir() if p.is_file())
    if record['source_hashes'] != {p: digest(ROOT / p) for p in sources}:
        raise ValueError('stale shim sources; rebuild before staging')
    if record['outputs'] != {p: digest(ROOT / 'build/shim' / p) for p in ('shim.bin', 'loader.bin')}:
        raise ValueError('compiled shim bytes changed')
    rows = []
    for milestone in range(1, 6):
        rows += tomllib.loads((ROOT / f'patches/m{milestone}.toml').read_text())['patch']
    recipe = {
        'format': 1,
        'input': {'bytes': 503316480, 'sha256': INPUT_SHA, 'md5': EXPECTED_MD5},
        'output': {'bytes': 508657664, 'sha256': OUTPUT_SHA, 'filename': 'gp2-gc.iso'},
        'patches': [{k: row[k] for k in ('space', 'address', 'original_word', 'new_word')} for row in rows],
    }
    for name in ('shim', 'loader'):
        data = (ROOT / f'build/shim/{name}.bin').read_bytes()
        recipe[name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                        'base64': base64.b64encode(data).decode('ascii')}
    recipe['shim']['runtimeBytes'] = record['layout']['runtime_bytes']
    from prepare_ode_retry import banner
    art = bytearray(banner())
    text = b'Experimental GameCube port\nSingle player. Clean Boot required.'
    art[-128:] = text.ljust(128, b'\0')
    recipe['banner'] = {'bytes': len(art), 'sha256': hashlib.sha256(art).hexdigest(),
                        'base64': base64.b64encode(art).decode('ascii')}
    recipe['sourceHashes'] = {p: digest(ROOT / p) for p in sources}
    site = ROOT / 'build/web-patcher'
    site.mkdir(parents=True, exist_ok=True)
    for name in ('index.html', 'style.css', 'favicon.svg', 'app.mjs', 'worker.mjs', 'container.mjs', 'engine.mjs', 'sha256.mjs'):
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
