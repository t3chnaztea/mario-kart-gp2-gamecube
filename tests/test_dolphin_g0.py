"""Check source preservation and diagnostic hardware used by G0 captures."""
import hashlib
from contextlib import nullcontext
from pathlib import Path
import struct
import socket
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import dolphin_g0 as g0


class CaptureSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        (self.root / 'private').mkdir()
        self.output = self.root / 'build'
        self.output.mkdir()
        # Synthetic DOL: separate four-byte sections, no extracted game data.
        image = bytearray(0x2000)
        struct.pack_into('>I', image, 0x420, 0x1000)
        struct.pack_into('>I', image, 0x444, 0x03000000)
        for i, (address, (_, word)) in enumerate(g0.SITES.items()):
            struct.pack_into('>I', image, 0x1000 + i * 4, 0x100 + i * 4)
            struct.pack_into('>I', image, 0x1048 + i * 4, address)
            struct.pack_into('>I', image, 0x1090 + i * 4, 4)
            struct.pack_into('>I', image, 0x1100 + i * 4, word)
        self.source = self.root / 'private/GGPE02.iso'
        self.source.write_bytes(image)
        self.original = bytes(image)
        self.root_patch = patch.object(g0, 'ROOT', self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

    def test_bi2_copy_changes_only_memory_field(self):
        with patch.object(g0, 'EXPECTED_MD5', hashlib.md5(self.original).hexdigest()):
            copy = g0.prepare_image('bi2-24', self.output).read_bytes()
        self.assertEqual(self.source.read_bytes(), self.original)
        self.assertEqual(copy[:0x444], self.original[:0x444])
        self.assertEqual(copy[0x448:], self.original[0x448:])
        self.assertEqual(copy[0x444:0x448], bytes.fromhex('01800000'))

    def test_wrong_image_does_not_create_copy(self):
        with self.assertRaisesRegex(RuntimeError, 'unsupported source'):
            g0.prepare_image('bi2-24', self.output)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_wrong_instruction_does_not_create_copy(self):
        corrupt = bytearray(self.original)
        corrupt[0x1100] ^= 1
        self.source.write_bytes(corrupt)
        with patch.object(g0, 'EXPECTED_MD5', hashlib.md5(corrupt).hexdigest()):
            with self.assertRaisesRegex(RuntimeError, 'original word'):
                g0.prepare_image('bi2-24', self.output)
        self.assertEqual(list(self.output.iterdir()), [])

    def test_camera_serves_jpeg_then_closes_listener(self):
        with g0.camera_server(self.output) as port:
            url = f'http://127.0.0.1:{port}/img.jpg'
            with urllib.request.urlopen(url, timeout=2) as response:
                self.assertEqual(response.headers['Content-Type'], 'image/jpeg')
                self.assertEqual(response.read(), (self.output / 'camera.jpg').read_bytes())
        with self.assertRaises(urllib.error.URLError):
            urllib.request.urlopen(url, timeout=1)

    def test_startup_disables_telemetry_and_keeps_redirects_out_of_cli(self):
        args = SimpleNamespace(mode='native-48', name='startup', seconds=1, trace=False,
                               trace_di=False, camera=True, pipe=True, segaboot=None, video=False,
                               native_trace=False, keyboard=True)
        observed = []

        def start(command, **_):
            ini = (self.root / 'build/evidence/g0/startup/user/Config/Dolphin.ini').read_text()
            self.assertIn('Enabled = False', ini)
            self.assertIn('PermissionAsked = True', ini)
            self.assertIn('TriforceIPRedirections = 192.168.29.104-107:80=127.0.0.1:', ini)
            self.assertFalse(any('TriforceIPRedirections' in arg for arg in command))
            pad = (self.root / 'build/evidence/g0/startup/user/Config/GCPadNew.ini').read_text()
            self.assertIn('Quartz/0/Keyboard & Mouse:W', pad)
            self.assertIn('Quartz/0/Keyboard & Mouse:Left Arrow', pad)
            observed.append(command)
            return SimpleNamespace(pid=123, returncode=0, poll=lambda: 0)

        with patch.object(g0, 'EXPECTED_MD5', hashlib.md5(self.original).hexdigest()), \
                patch.object(g0.subprocess, 'Popen', side_effect=start), patch('builtins.print'):
            # JPEG generation uses subprocess.run, which also calls Popen.
            with patch.object(g0, 'camera_server', return_value=nullcontext(12345)):
                self.assertEqual(g0.run(args), 0)
        self.assertEqual(len(observed), 1)

    def test_debugger_accepts_memory_that_starts_with_error_letter(self):
        remote = g0.Remote.__new__(g0.Remote)
        with patch.object(remote, 'query', return_value='EB80EB80'):
            self.assertEqual(remote.read(0x81600000, 4), bytes.fromhex('eb80eb80'))
        with patch.object(remote, 'query', return_value='E00'):
            with self.assertRaisesRegex(RuntimeError, 'Debugger read failed'):
                remote.read(0x90001234, 4)

    def test_debugger_keeps_adjacent_packets_and_acknowledges_each(self):
        client, server = socket.socketpair()
        self.addCleanup(client.close)
        self.addCleanup(server.close)
        client.settimeout(1)
        server.settimeout(1)
        remote = g0.Remote.__new__(g0.Remote)
        remote.sock, remote.buffer, remote.cursor, remote.pending_ack = client, b'', 0, b''
        server.sendall(b'+$OK#9a$1234#ca')
        self.assertEqual(remote.receive(), 'OK')
        self.assertEqual(remote.receive(), '1234')
        remote.send('c')
        self.assertEqual(server.recv(32), b'++$c#63')


if __name__ == '__main__':
    unittest.main()
