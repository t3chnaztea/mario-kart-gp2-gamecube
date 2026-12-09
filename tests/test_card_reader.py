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

    def backend_script(self, busy_polls, complete):
        track = bytes(range(69))
        scripts = ['W ' + (packet(0xb0) + b'\5').hex()] + ['R'] * 9 + ['P 1']
        scripts += ['W ' + (packet(0x53, b'010' + track) + b'\5').hex()] + ['R'] * 9
        for i in range(busy_polls - 1):
            scripts += ['W 05'] + ['R'] * 9
        if complete:
            scripts += ['P 0', 'W 05'] + ['R'] * 9
        scripts += ['C']
        lines = subprocess.run([self.exe], input='\n'.join(scripts) + '\n', capture_output=True,
                               text=True, check=True).stdout.splitlines()
        count = int(lines.pop())
        replies = [bytes.fromhex(''.join(lines[i:i+9])) for i in range(0, len(lines), 9)]
        return replies, count

    def test_write_reports_running_until_backend_finishes_and_queues_once(self):
        replies, count = self.backend_script(2, True)
        self.assertEqual(self.reply(replies[1])[5], ord('3'))
        self.assertEqual(self.reply(b'\6' + replies[2])[5], ord('3'))
        self.assertEqual(self.reply(b'\6' + replies[3])[5], ord('0'))
        self.assertEqual(count, 1)

    def test_late_backend_returns_ram_success_after_four_busy_polls(self):
        replies, count = self.backend_script(6, False)
        statuses = [self.reply(replies[1])[5]] + [self.reply(b'\6' + r)[5] for r in replies[2:]]
        self.assertEqual(statuses, list(b'333300'))
        self.assertEqual(count, 1)
