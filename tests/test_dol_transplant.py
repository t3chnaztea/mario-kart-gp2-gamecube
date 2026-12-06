import hashlib
import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

TOOL = Path(__file__).resolve().parents[1] / 'tools/transplant_dol.py'
SPEC = importlib.util.spec_from_file_location('transplant_dol', TOOL)
transplant = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(transplant)


def dol(size, fill=0x44):
    data = bytearray(size)
    struct.pack_into('>I', data, 0, 0x100)
    struct.pack_into('>I', data, 0x48, 0x80003100)
    struct.pack_into('>I', data, 0x90, size - 0x100)
    struct.pack_into('>I', data, 0xe0, 0x80003100)
    data[0x100:] = bytes([fill]) * (size - 0x100)
    return data


def image():
    data = bytearray(0x10000)
    data[:6] = b'GGPE02'
    struct.pack_into('>I', data, 0x1c, 0xc2339f3d)
    struct.pack_into('>IIII', data, 0x420, 0x3000, 0x2800, 0x200, 0x200)
    fst = b''.join(struct.pack('>III', *entry) for entry in (
        (0x01000000, 0, 3), (1, 0x3400, 0x80), (13, 0x7000, 0x40)))
    fst += b'\0opening.bnr\0game.bin\0'
    data[0x2800:0x2800 + len(fst)] = fst
    data[0x3000:0x3300] = dol(0x300)
    data[0x3400:0x3480] = b'BNR1' + b'b' * 124
    data[0x7000:0x7040] = b'g' * 64
    return data


class TransplantTests(unittest.TestCase):
    def run_build(self, new_size):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        original = image()
        baseline, newbase, output = root / 'baseline.iso', root / 'newbase.iso', root / 'build/output.iso'
        baseline.write_bytes(original)
        updated = image()
        updated[0x3000:0x3000 + new_size] = dol(new_size, 0x4e)
        newbase.write_bytes(updated)
        expected = hashlib.sha256(original).hexdigest()
        with patch.object(transplant, 'ROOT', root), patch.object(transplant, 'BASELINE_SHA', expected):
            record = transplant.prepare(baseline, newbase, output)
        return original, output.read_bytes(), record

    def test_growth_relocates_only_banner_and_preserves_fixed_container(self):
        original, candidate, record = self.run_build(0x900)
        self.assertEqual(len(candidate), len(original))
        self.assertEqual(candidate[:0x2440], original[:0x2440])
        self.assertEqual(record['old_banner_offset'], 0x3400)
        self.assertEqual(record['new_banner_offset'], 0x3a00)
        self.assertEqual(candidate[0x3a00:0x3a80], original[0x3400:0x3480])
        self.assertEqual(candidate[0x7000:0x7040], original[0x7000:0x7040])
        expected_fst = bytearray(original[0x2800:0x2a00])
        struct.pack_into('>I', expected_fst, 16, 0x3a00)
        self.assertEqual(candidate[0x2800:0x2a00], expected_fst)
        self.assertTrue(record['all_referenced_assets_unchanged'])
        self.assertEqual(len(record['asset_hashes']), 2)
        self.assertEqual(candidate[0x3000:0x3900], dol(0x900, 0x4e))

    def test_growth_before_banner_does_not_change_any_fst_byte(self):
        original, candidate, record = self.run_build(0x380)
        self.assertEqual(record['new_banner_offset'], 0x3400)
        self.assertEqual(candidate[0x2800:0x2a00], original[0x2800:0x2a00])
        self.assertEqual(candidate[0x3400:0x3480], original[0x3400:0x3480])

    def test_asset_overlap_and_missing_banner_space_are_rejected(self):
        baseline = image()
        header, fst = baseline[:0x2440], baseline[0x2800:0x2a00]
        with self.assertRaisesRegex(ValueError, 'another game asset'):
            transplant.layout_plan(header, fst, len(baseline), 0x300, 0x5000)
        with self.assertRaisesRegex(ValueError, 'do not fit'):
            transplant.layout_plan(header, fst, len(baseline), 0x300, 0xd000)

    def test_bad_section_bounds_or_entrypoint_are_rejected(self):
        value = dol(0x300)
        with self.assertRaisesRegex(ValueError, 'exceeds input'):
            transplant.dol_info(value[:256], 0x200)
        struct.pack_into('>I', value, 0xe0, 0x80003000)
        with self.assertRaisesRegex(ValueError, 'entrypoint'):
            transplant.dol_info(value[:256], len(value))
        value = dol(0x300)
        struct.pack_into('>I', value, 0x48, 0x81800000)
        with self.assertRaisesRegex(ValueError, 'outside retail'):
            transplant.dol_info(value[:256], len(value))

    def test_baseline_hash_and_output_location_guards(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            baseline, newbase = root / 'baseline.iso', root / 'new.iso'
            baseline.write_bytes(image())
            newbase.write_bytes(image())
            with patch.object(transplant, 'ROOT', root):
                with self.assertRaisesRegex(ValueError, 'baseline SHA'):
                    transplant.prepare(baseline, newbase, root / 'build/output.iso')
                with self.assertRaisesRegex(ValueError, 'separate local build'):
                    transplant.prepare(baseline, newbase, baseline)


if __name__ == '__main__':
    unittest.main()
