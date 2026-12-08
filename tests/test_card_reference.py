import struct
import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from run_card_reference import card_backup


class CardReferenceBackupTests(unittest.TestCase):
    def record(self):
        data = bytearray(b'\xff' * 65536)
        data[0x400:0x408] = b'MARIO KA'
        data[0x40c:0x6e2c] = bytes(0x6a20)
        struct.pack_into('>HH', data, 0x408, 0x6a20 // 4, 0)
        return bytes(data)

    def test_only_card_settings_and_checksum_change(self):
        original = self.record()
        updated = card_backup(original)
        self.assertEqual(updated[0x42f:0x431], b'\1\1')
        self.assertEqual(struct.unpack_from('>H', updated, 0x40a)[0], 2)
        self.assertEqual([i for i,(a,b) in enumerate(zip(original,updated)) if a!=b], [0x40b,0x42f,0x430])
        self.assertEqual(card_backup(updated),updated)

    def test_refuses_invalid_backup(self):
        original = self.record()
        for pos in (0x400,0x408,0x40a,0x1000):
            bad = bytearray(original)
            bad[pos] ^= 1
            with self.assertRaises(ValueError): card_backup(bad)
        with self.assertRaises(ValueError): card_backup(original[:-1])


class CardReplyTests(unittest.TestCase):
    def frame(self, payload):
        raw = bytearray([2, len(payload)+6, 0x33, 0x31, 0x30, 0x30])
        raw.extend(payload)
        raw.append(3)
        checksum = 0
        for byte in raw[1:]: checksum ^= byte
        raw.append(checksum)
        return bytes(raw)

    def test_accepts_complete_track_and_empty_status(self):
        from run_card_reference import reply_payload
        payload = bytes(range(69))
        self.assertEqual(reply_payload(self.frame(payload)),payload)
        self.assertEqual(reply_payload(self.frame(b'')),b'')

    def test_partial_or_damaged_reply_is_not_a_loaded_track(self):
        from run_card_reference import reply_payload
        frame = self.frame(bytes(range(69)))
        for size in range(len(frame)):
            self.assertIsNone(reply_payload(frame[:size]))
        for index in (0,1,2,5,10,len(frame)-2,len(frame)-1):
            damaged = bytearray(frame)
            damaged[index] ^= 1
            self.assertIsNone(reply_payload(damaged))
