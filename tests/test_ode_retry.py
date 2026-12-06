import struct
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from prepare_ode_retry import add_banner_entry, banner, BNR_BYTES


class ContainerTests(unittest.TestCase):
    def sample(self):
        # Root, directory, child, root sibling. Names and all IDs must survive.
        entries = [(0x01000000, 0, 4), (0x01000001, 0, 3),
                   (5, 0x8000, 12), (7, 0x9000, 24)]
        return b''.join(struct.pack('>III', *e) for e in entries) + b'\0dir\0x\0y\0'

    def test_existing_ids_names_and_directory_bounds_survive(self):
        old = self.sample()
        result = add_banner_entry(old, 0x10000)
        self.assertEqual(struct.unpack_from('>I', result, 8)[0], 5)
        self.assertEqual(result[12:48], old[12:48])
        self.assertEqual(result[60:60 + len(old) - 48], old[48:])
        name, offset, length = struct.unpack_from('>III', result, 48)
        self.assertEqual(result[60 + name:].split(b'\0')[0], b'opening.bnr')
        self.assertEqual((offset, length), (0x10000, BNR_BYTES))
        self.assertEqual(len(result) % 512, 0)

    def test_reject_bad_root_and_duplicate(self):
        with self.assertRaises(ValueError):
            add_banner_entry(b'\0' * 12, 0x10000)
        fst = add_banner_entry(self.sample(), 0x10000)
        with self.assertRaisesRegex(ValueError, 'already contains'):
            add_banner_entry(fst, 0x20000)

    def test_original_banner_has_complete_standard_layout(self):
        data = banner()
        self.assertEqual(len(data), 0x1960)
        self.assertEqual(data[:4], b'BNR1')
        self.assertEqual(data[0x1820:].split(b'\0')[0], b'Mario Kart Arcade GP 2')
        self.assertEqual(data[0x1840:].split(b'\0')[0], b'TECH NASTY')
        self.assertEqual(data[0x1860:].split(b'\0')[0], b'Mario Kart Arcade GP 2 for GameCube')
        words = struct.unpack('>3072H', data[0x20:0x1820])
        self.assertTrue(all(w & 0x8000 for w in words))
        self.assertGreater(len(set(words)), 3)


if __name__ == '__main__':
    unittest.main()
