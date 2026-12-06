"""A failed contiguous-allocation request must never fall back to fragments."""
import importlib.util
from pathlib import Path
import struct
import tempfile
import hashlib
import json
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('copy_to_ode', Path(__file__).resolve().parents[1] / 'tools/copy_to_ode.py')
copy = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(copy)


class AllocationTests(unittest.TestCase):
    def test_allocation_failure_preserves_existing_disc(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            image = root / 'build/test.iso'
            image.parent.mkdir()
            image.write_bytes(b'new build')
            image.with_suffix('.manifest.json').write_text(json.dumps(
                {'output_sha256': hashlib.sha256(image.read_bytes()).hexdigest()}))
            card = root / 'card'
            card.mkdir()
            target = card / copy.TITLE
            target.write_bytes(b'known booting disc')
            def digest(path, uncached=False):
                return hashlib.sha256(Path(path).read_bytes()).hexdigest()
            with patch.object(copy, 'ROOT', root), patch.object(copy.sys, 'platform', 'darwin'), \
                 patch.object(Path, 'is_mount', return_value=True), patch.object(copy, 'digest', digest), \
                 patch.object(copy, 'allocate_contiguous', side_effect=OSError('no contiguous space')), \
                 patch.object(copy.os, 'replace') as replace:
                with self.assertRaises(OSError):
                    copy.copy_image(image, card, root / 'receipt.json')
                replace.assert_not_called()
            self.assertEqual(target.read_bytes(), b'known booting disc')

    def test_requests_the_entire_file_contiguously_or_fails(self):
        size = 508925952
        response = struct.pack('=IIqqq', 6, 3, 0, size, 508952576)
        with patch.object(copy.fcntl, 'fcntl', return_value=response) as operation:
            self.assertEqual(copy.allocate_contiguous(7, size), 508952576)
            operation.assert_called_once_with(7, 42, struct.pack('=IIqqq', 6, 3, 0, size, 0))
        with patch.object(copy.fcntl, 'fcntl', side_effect=OSError('no contiguous space')) as operation:
            with self.assertRaises(OSError):
                copy.allocate_contiguous(7, size)
            self.assertEqual(operation.call_count, 1)
        with patch.object(copy.fcntl, 'fcntl', return_value=struct.pack('=IIqqq', 6, 3, 0, size, 1024)):
            with self.assertRaisesRegex(ValueError, 'allocation short'):
                copy.allocate_contiguous(7, size)


if __name__ == '__main__':
    unittest.main()
