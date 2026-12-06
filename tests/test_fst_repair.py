import importlib.util
from pathlib import Path
import struct
import sys
import unittest

TOOL = Path(__file__).resolve().parents[1] / 'tools/repair_fst_layout.py'
sys.path.insert(0, str(TOOL.parent))
SPEC = importlib.util.spec_from_file_location('repair_fst_layout', TOOL)
repair = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(repair)


class FSTRepairTests(unittest.TestCase):
    def sample(self):
        # Root's original offset0 points at a filename, but root name is unused.
        names = b'long-example.dat\0dir\0example.dat\0x.dat\0'
        name_offsets = [0, 17, 21, 33]
        entries = [(0x01000000, 0, 5), (0x01000000 | name_offsets[1], 0, 4),
                   (name_offsets[0], 0x10000, 17), (name_offsets[2], 0x20000, 23),
                   (name_offsets[3], 0x30000, 0)]
        data = b''.join(struct.pack('>III', *entry) for entry in entries) + names
        return data + bytes(1024 - len(data))

    def test_suffix_names_ids_and_directory_relationships_survive(self):
        old = self.sample()
        count, names, _ = repair.parse_fst(old)
        window = bytes((index * 37) & 255 for index in range(1024))
        new, report = repair.compact_window(old, window, 619)
        after_count, after_names, _ = repair.parse_fst(new)
        self.assertEqual(after_count, count)
        self.assertEqual(after_names, [b''] + names[1:])
        for index in range(count):
            self.assertEqual(new[index * 12], old[index * 12])
            self.assertEqual(new[index * 12 + 4:index * 12 + 12], old[index * 12 + 4:index * 12 + 12])
        a = struct.unpack_from('>I', new, 2 * 12)[0] & 0xffffff
        b = struct.unpack_from('>I', new, 3 * 12)[0] & 0xffffff
        self.assertEqual(b, a + len(b'long-'))
        self.assertGreater(report['shared_suffixes'], 0)

    def test_all405_unknown_tail_bytes_are_preserved(self):
        window = bytes(range(256)) * 4
        new, report = repair.compact_window(self.sample(), window, 619)
        self.assertEqual(report['unknown_tail_bytes_preserved'], 405)
        self.assertEqual(new[619:], window[619:])
        prefix = report['compact_prefix_bytes']
        self.assertEqual(new[prefix:], window[prefix:])
        with self.assertRaisesRegex(ValueError, 'exceeds original'):
            repair.compact_window(self.sample(), window, 64)

    def test_file_overlap_and_prefix_boundary_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'overlaps'):
            repair.guarded_cutoff([(1, 1000, 100)], 100, 900, 512, 512, 4096)
        with self.assertRaisesRegex(ValueError, 'measured first extent'):
            repair.guarded_cutoff([(1, 3000, 1000)], 100, 900, 512, 512, 3584)
        self.assertEqual(repair.guarded_cutoff([(1, 3000, 1000)], 100, 900, 512, 512, 4096), 4096)

    def test_corrupt_name_offsets_terminators_and_directory_bounds_are_rejected(self):
        old = bytearray(self.sample())
        struct.pack_into('>I', old, 24, 0xffffff)
        with self.assertRaisesRegex(ValueError, 'outside table'):
            repair.compact_window(bytes(old), bytes(1024), 619)
        old = bytearray(self.sample())
        old[60:] = b'x' * (len(old) - 60)
        with self.assertRaisesRegex(ValueError, 'unterminated'):
            repair.compact_window(bytes(old), bytes(1024), 619)
        old = bytearray(self.sample())
        struct.pack_into('>I', old, 20, 99)
        with self.assertRaisesRegex(ValueError, 'directory bounds'):
            repair.compact_window(bytes(old), bytes(1024), 619)


if __name__ == '__main__':
    unittest.main()
