#!/usr/bin/env python3
"""Write Python prompt outputs and browser packages for tests/test_web_prompts.mjs --integration."""
import json
from pathlib import Path
import struct
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
import prompts

out = ROOT / 'build/button-ui/crosscheck'
out.mkdir(parents=True, exist_ok=True)
with open(ROOT / 'private/GGPE02.iso', 'rb') as f:
    header = f.read(0x440)
    fst, size = struct.unpack_from('>II', header, 0x424)
    f.seek(fst)
    files = prompts.fst_entries(f.read(size))

    def read_file(name):
        _, offset, length = files[name]
        f.seek(offset)
        return f.read(length)
    for layout in prompts.LAYOUTS:
        (out / f'{layout}.json').write_text(json.dumps(prompts.recipe(layout)))
        for name, data in prompts.replacements(read_file, layout).items():
            (out / f'{layout}-{name}').write_bytes(data)
print('PASS: Python prompt outputs written')
