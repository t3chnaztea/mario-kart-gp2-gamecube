import hashlib
import json
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch as mock_patch

from test_dolphin_g0 import g0
from patch import SHIM_BASE, SHIM_BUDGET, LOAD_BASE, add_shim, apply_word
import patch as patcher


class PatcherTests(unittest.TestCase):
    def test_complete_build_is_deterministic_and_preserves_source(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            for folder in ('private', 'patches', 'build/shim', 'shim', 'tools'):
                (root / folder).mkdir(parents=True)
            image = bytearray(0x3000)
            struct.pack_into('>I', image, 0x420, 0x2500)
            struct.pack_into('>I', image, 0x444, 0x03000000)
            for offset, value in ((0, 0x100), (0x48, 0x80003100), (0x90, 0x20)):
                struct.pack_into('>I', image, 0x2500 + offset, value)
            source = root / 'private/source.iso'
            source.write_bytes(image)
            (root / 'build/shim/shim.bin').write_bytes(b'synthetic shim')
            (root / 'build/shim/loader.bin').write_bytes(b'synthetic loader')
            (root / 'patches/m1.toml').write_text('''
[[patch]]
space = "image"
address = 0x420
original_word = 0x2500
new_word = 0x3040
[[patch]]
space = "image"
address = 0x444
original_word = 0x03000000
new_word = 0x01800000
''')
            (root / 'patches/m5.toml').write_text('patch = []\n')
            (root / 'patches/no-card.toml').write_text('patch = []\n')
            for name in ('tools/patch.py', 'tools/inspect_image.py', 'tools/build-shim.sh',
                         'shim/main.c', 'shim/entry.S', 'shim/loader.S', 'shim/link.ld',
                         'sources.lock.json'):
                (root / name).write_text('synthetic source\n')
            inputs = ['tools/build-shim.sh', 'sources.lock.json']
            inputs += sorted(str(p.relative_to(root)) for p in (root / 'shim').iterdir())
            record = {'source_hashes': {p: patcher.digest(root / p) for p in inputs},
                      'outputs': {p: patcher.digest(root / 'build/shim' / p)
                                  for p in ('shim.bin', 'loader.bin')}}
            record['layout'] = {'data_bytes': 14, 'bss_bytes': 0, 'runtime_bytes': 14}
            (root / 'build/shim/build.json').write_text(json.dumps(record))
            with mock_patch.object(patcher, 'ROOT', root), mock_patch.object(
                    patcher, 'EXPECTED_MD5', hashlib.md5(image).hexdigest()):
                first = patcher.build(source, root / 'build/first.iso', finalize=False)
                second = patcher.build(source, root / 'build/second.iso', finalize=False)
                (root / 'shim/main.c').write_text('changed source\n')
                with self.assertRaisesRegex(ValueError, 'shim sources changed'):
                    patcher.build(source, root / 'build/stale.iso')
                self.assertFalse((root / 'build/stale.iso').exists())
            self.assertEqual(first['output_sha256'], second['output_sha256'])
            self.assertEqual((root / 'build/first.iso').read_bytes(),
                             (root / 'build/second.iso').read_bytes())
            self.assertEqual(source.read_bytes(), image)
            self.assertEqual((root / 'build/first.iso').read_bytes()[0x3000:0x3040], bytes(64))

    def test_wrong_original_word_leaves_input_unchanged(self):
        value = bytearray.fromhex('12345678')
        with self.assertRaisesRegex(ValueError, 'original word mismatch'):
            apply_word(value, 0, 0xDEADBEEF, 0)
        self.assertEqual(value, bytes.fromhex('12345678'))

    def test_shim_does_not_replace_existing_section_or_entry(self):
        dol = bytearray(0x120)
        for offset, value in [(0, 0x100), (0x48, 0x80003100), (0x90, 0x20), (0xE0, 0x80003154)]:
            struct.pack_into('>I', dol, offset, value)
        original = bytes(dol[0x100:])
        self.assertEqual(add_shim(dol, b'our shim', b'loader'), 1)
        self.assertEqual(struct.unpack_from('>I', dol, 0xE0)[0], 0x80003154)
        self.assertEqual(dol[0x100:0x120], original)
        self.assertEqual(struct.unpack_from('>I', dol, 0x4C)[0], LOAD_BASE)

    def test_shim_collision_and_budget_are_rejected(self):
        dol = bytearray(0x100)
        struct.pack_into('>II', dol, 0xD8, SHIM_BASE, 0x100)
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            add_shim(dol, b'our shim', b'loader')
        with self.assertRaisesRegex(ValueError, 'oversized'):
            add_shim(bytearray(0x100), b'x' * (SHIM_BUDGET + 1), b'loader')

    def test_noload_bss_is_included_in_collision_and_budget_checks(self):
        dol = bytearray(0x120)
        for offset, value in [(0, 0x100), (0x48, SHIM_BASE + 0x3000), (0x90, 0x20)]:
            struct.pack_into('>I', dol, offset, value)
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            add_shim(dol, b'our shim', b'loader', 0x4000)
        with self.assertRaisesRegex(ValueError, 'oversized'):
            add_shim(bytearray(0x100), b'our shim', b'loader', SHIM_BUDGET + 1)


if __name__ == '__main__':
    unittest.main()
