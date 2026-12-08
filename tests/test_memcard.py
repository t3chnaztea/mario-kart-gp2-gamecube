import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from memcard import check_card


class CardFormatTests(unittest.TestCase):
    def valid_card(self):
        data = bytearray(69)
        data[:3] = b'MKA'
        data[4] = 0x50
        data[3] = sum(data) & 255
        return bytes(data)

    def test_synthetic_card(self):
        self.assertEqual(check_card(self.valid_card())['version'], 2)

    def test_rejects_bad_size_markers_checksum_version_and_country(self):
        data = self.valid_card()
        for value in (data[:-1], data + b'\0'):
            with self.assertRaises(ValueError): check_card(value)
        for pos in (0, 3, 4, 12):
            bad = bytearray(data)
            bad[pos] ^= 1
            with self.assertRaises(ValueError): check_card(bad)
        for flags in (0x10, 0x40):
            bad = bytearray(data)
            bad[4], bad[3] = flags, 0
            bad[3] = sum(bad) & 255
            with self.assertRaises(ValueError): check_card(bad)
