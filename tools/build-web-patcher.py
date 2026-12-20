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
# Optional variants, off by default. Filled from tools/variant-hashes.mjs after review.
OUTPUTS = {
    'arcade+prompts': {'bytes': 508657664, 'sha256': 'b471f6470b77187cd7a71413ea8fc6abe28e521456c8bf45afa95fac2983f613'},
    'doubledash': {'bytes': 508657664, 'sha256': '2311f1492e7c9d6d79a92c36f61b54a95dd842f092ab0a96969f8197254ffa8b'},
    'doubledash+prompts': {'bytes': 508657664, 'sha256': '3162180de4ffa7d8cf20aa83d8a78df80a8653b4720ea2ebd5bb7ec205f7df1b'},
    'arcade+memcard': {'bytes': 508657664, 'sha256': '387124c5a3ac6325085f91a575ecd2f74bc7ddfa1843349f3bc918a8d1eb38bf'},
    'arcade+prompts+memcard': {'bytes': 508657664, 'sha256': '56ae8c2abe1dc625c3b997f742ac7ccf31aacbe472dfbd44fbc97175887a3d0c'},
    'doubledash+memcard': {'bytes': 508657664, 'sha256': '636d73407a86c04aed024f6a231a6e953e66da6c8ec84a02618d0f145516bcea'},
    'doubledash+prompts+memcard': {'bytes': 508657664, 'sha256': '90145a574474c941fcdb8068363ef2006ee133b321319fd74f786e167ce1749c'},
}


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
    common_rows = list(rows)
    rows += tomllib.loads((ROOT / 'patches/no-card.toml').read_text())['patch']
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
    dd = record.get('doubledash')
    if not dd or dd['outputs'] != {p: digest(ROOT / 'build/shim' / p) for p in ('shim-doubledash.bin', 'loader-doubledash.bin')}:
        raise ValueError('Double Dash shim missing or changed; run tools/build-shim.sh')
    layout = {}
    for name in ('shim', 'loader'):
        data = (ROOT / f'build/shim/{name}-doubledash.bin').read_bytes()
        layout[name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                        'base64': base64.b64encode(data).decode('ascii')}
    layout['shim']['runtimeBytes'] = dd['layout']['runtime_bytes']
    recipe['layouts'] = {'doubledash': layout}
    card_variants = {}
    for key in ('memcard', 'doubledash-memcard'):
        variant = record.get(key)
        names = tuple(f'{name}-{key}.bin' for name in ('shim', 'loader'))
        if not variant or variant['outputs'] != {p: digest(ROOT / 'build/shim' / p) for p in names}:
            raise ValueError(f'{key} shim missing or changed; run tools/build-shim.sh')
        code = {}
        for name, filename in zip(('shim', 'loader'), names):
            data = (ROOT / 'build/shim' / filename).read_bytes()
            code[name] = {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
                          'base64': base64.b64encode(data).decode('ascii')}
        code['shim']['runtimeBytes'] = variant['layout']['runtime_bytes']
        card_variants[key] = code
    card_rows = common_rows + tomllib.loads((ROOT / 'patches/memcard.toml').read_text())['patch']
    recipe['memcard'] = dict(card_variants['memcard'],
        layouts={'doubledash': card_variants['doubledash-memcard']},
        patches=[{k: row[k] for k in ('space', 'address', 'original_word', 'new_word')} for row in card_rows])
    import prompts
    recipe['prompts'] = {name: prompts.recipe(name) for name in prompts.LAYOUTS}
    recipe['outputs'] = OUTPUTS
    from prepare_ode_retry import banner
    art = bytearray(banner())
    text = b'Experimental GameCube port\nSingle player. Clean Boot required.'
    art[-128:] = text.ljust(128, b'\0')
    recipe['banner'] = {'bytes': len(art), 'sha256': hashlib.sha256(art).hexdigest(),
                        'base64': base64.b64encode(art).decode('ascii')}
    recipe['sourceHashes'] = {p: digest(ROOT / p) for p in sources + ['tools/prompts.py', 'tools/glyphs.py', 'tools/tpl.py']}
    site = ROOT / 'build/web-patcher'
    site.mkdir(parents=True, exist_ok=True)
    for name in ('index.html', 'style.css', 'favicon.svg', 'app.mjs', 'worker.mjs', 'container.mjs', 'engine.mjs', 'sha256.mjs',
                 'prompts.mjs', 'diagnose.mjs', 'patcher-errors.js', 'vendor/pako.esm.mjs', 'vendor/pako-LICENSE'):
        (site / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / 'web' / name, site / name)
    shutil.copyfile(ROOT / 'docs/media/banner.svg', site / 'banner.svg')
    (site / 'recipe.json').write_text(json.dumps(recipe, sort_keys=True, separators=(',', ':')) + '\n')
    (site / '.nojekyll').write_text('')
    print('PASS: browser patcher staged at build/web-patcher; only project-built shim/loader, numeric patch rows and own prompt art')


if __name__ == '__main__':
    try:
        stage()
    except (ValueError, OSError, KeyError) as error:
        sys.exit(f'FAIL: {error}')
