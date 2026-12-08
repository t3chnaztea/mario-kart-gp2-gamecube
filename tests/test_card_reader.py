"""Run the actual freestanding reader C against framed serial traffic."""
from pathlib import Path
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


def packet(command, payload=b''):
    data = bytes([len(payload) + 6, command, 0, 0, 0]) + payload + b'\3'
    checksum = 0
    for byte in data:
        checksum ^= byte
    return b'\2' + data + bytes([checksum])


class ReaderTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.exe = Path(cls.temp.name) / 'reader'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-DGP2_MEMCARD',
                        '-DGP2_CARD_HOST', str(ROOT / 'shim/card_mem.c'),
                        str(ROOT / 'tests/card_reader_host.c'), '-o', str(cls.exe)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def run_reader(self, writes):
        script = []
        for data in writes:
            script.append('W ' + data.hex())
            script.extend(['R'] * 9)
        output = subprocess.run([self.exe], input='\n'.join(script) + '\n',
                                capture_output=True, text=True, check=True).stdout.splitlines()
        return [bytes.fromhex(''.join(output[i:i+9])) for i in range(0, len(output), 9)]

    def reply(self, raw):
        self.assertEqual(raw[0], 6)
        frame = raw[1:]
        self.assertEqual(frame[:1], b'\2')
        self.assertEqual(frame[1] + 2, len(frame))
        checksum = 0
        for byte in frame[1:]:
            checksum ^= byte
        self.assertEqual(checksum, 0)
        return frame

    def test_partial_frame_and_bad_checksum(self):
        p = packet(0x20)
        rows = self.run_reader([p[:3], p[3:] + b'\5', p[:-1] + bytes([p[-1] ^ 1])])
        self.assertEqual(rows[0], b'')
        self.assertEqual(self.reply(rows[1])[2:6], b'\x20\x30\x30\x30')
        self.assertEqual(rows[2], b'\x15')

    def test_no_card_capture_and_print_complete(self):
        rows = self.run_reader([packet(0x33, b'200') + b'\5', packet(0x7a, bytes(73)) + b'\5'])
        self.assertEqual(self.reply(rows[0])[3:6], b'004')
        self.assertEqual(self.reply(rows[1])[4:6], b'00')

    def test_write_eject_take_capture_and_read(self):
        track = bytes(range(69))
        rows = self.run_reader([packet(0xb0) + b'\5', packet(0x53, b'010' + track) + b'\5',
                                packet(0x80) + b'\5', packet(0x20) + b'\5', packet(0x20) + b'\5',
                                packet(0x33, b'200') + b'\5', packet(0x33, b'010') + b'\5'])
        self.assertEqual(self.reply(rows[0])[3:6], b'100')
        self.assertEqual(self.reply(rows[2])[3], ord('4'))
        self.assertEqual(self.reply(rows[3])[3], ord('4'))
        self.assertEqual(self.reply(rows[4])[3], ord('0'))
        self.assertEqual(self.reply(rows[5])[3], ord('1'))
        self.assertEqual(self.reply(rows[6])[6:-2], track)

    def test_three_tracks_fit_and_preserve_track_order(self):
        data = bytes(range(207))
        rows = self.run_reader([packet(0xb0)+b'\5', packet(0x53, b'016'+data)+b'\5',
                                packet(0x33, b'016')+b'\5', packet(0x33, b'015')+b'\5'])
        self.assertEqual(self.reply(rows[2])[6:-2], data)
        self.assertEqual(self.reply(rows[3])[6:-2], data[69:])

    def test_invalid_write_does_not_replace_card(self):
        track = bytes(range(69))
        rows = self.run_reader([packet(0xb0)+b'\5', packet(0x53, b'010'+track)+b'\5',
                                packet(0x53, b'010bad')+b'\5', packet(0x33, b'010')+b'\5'])
        self.assertEqual(self.reply(rows[3])[6:-2], track)
