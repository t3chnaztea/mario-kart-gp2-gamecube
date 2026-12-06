"""Evidence checks must use PCM, not nonzero WAV headers, and preserve sources."""
import array
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from run_port import analog_byte, drive_commands, snapshot_audio


class AudioEvidenceTests(unittest.TestCase):
    def make_dump(self, root, pcm):
        source = root / 'user/Dump/Audio/test_dspdump.wav'
        source.parent.mkdir(parents=True)
        with wave.open(str(source), 'wb') as stream:
            stream.setparams((2, 2, 32028, 0, 'NONE', 'not compressed'))
            stream.writeframes(pcm)
        return source

    def test_live_header_finalization_preserves_pcm_and_source(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            pcm = array.array('h', [321, -321] * 10000).tobytes()
            source = self.make_dump(root, pcm)
            live = bytearray(source.read_bytes())
            struct.pack_into('<I', live, 4, 0)
            struct.pack_into('<I', live, 40, 0)
            source.write_bytes(live)
            self.assertTrue(snapshot_audio(root / 'user', root))
            self.assertEqual(source.read_bytes(), live)
            with wave.open(str(root / ('attract-' + source.name))) as result:
                self.assertEqual(result.readframes(result.getnframes()), pcm)

    def test_nonzero_header_does_not_count_as_sound(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = self.make_dump(root, bytes(80000))
            before = source.read_bytes()
            self.assertFalse(snapshot_audio(root / 'user', root))
            self.assertEqual(source.read_bytes(), before)


class ControllerDriverTests(unittest.TestCase):
    def test_inverse_analog_conversion_matches_lsb_extended_board_values(self):
        self.assertEqual(analog_byte(0), 0)
        self.assertEqual(analog_byte(0x7fff), 127)
        self.assertEqual(analog_byte(0x8000), 128)
        self.assertEqual(analog_byte(0x80ff), 128)
        self.assertEqual(analog_byte(0xffff), 255)

    def sample(self, lap, x, z):
        def word(value):
            return struct.pack('>f', value).hex()
        return (f'DRIVE: w=60 lap={lap} node=0 goal=0 x=00000000 z=00000000 tx={word(x)} tz={word(z)}\n'
                'AXIS: w=60 m00=3f800000 m02=00000000 m20=00000000 m22=3f800000\n')

    def test_initial_negative_lap_cannot_look_like_a_finished_race(self):
        result = drive_commands(self.sample(0xffffffff, 0, 100), 0)
        self.assertEqual(result['lap'], -1)
        self.assertFalse(result['goal'])

    def test_straight_ahead_requests_centered_steering_and_full_gas(self):
        result = drive_commands(self.sample(0, 0, 100), 0)
        self.assertEqual(result['steer'], 0)
        self.assertEqual(result['gas'], 1)
        self.assertIsNone(drive_commands(self.sample(0, 0, 100), 60))

    def test_mirrored_world_x_uses_the_games_steering_sign(self):
        result = drive_commands(self.sample(0, -10, 100), 0)
        self.assertGreater(result['steer'], 0)
        self.assertLess(result['steer'], 1)


if __name__ == '__main__':
    unittest.main()
