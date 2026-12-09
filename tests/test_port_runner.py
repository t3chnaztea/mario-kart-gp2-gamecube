"""Evidence checks must use PCM, not nonzero WAV headers, and preserve sources."""
import array
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from run_port import analog_byte, drive_commands, race_smoke_evidence, snapshot_audio, PedalProbe, PEDAL_STAGES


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
    def smoke_sample(self):
        log = ('PAD: connected=1 buttons=0000 x=140 gas=65 brake=0\n'
               'RUN: wait=100 state=44 cup=7 round=0 start=1 end=0\n'
               'DRIVE: w=106 lap=0 node=1 goal=0 x=00000000 z=3f800000\n'
               'DRIVE: w=112 lap=0 node=2 goal=0 x=3f800000 z=40000000\n')
        controls = [{'frame': 106, 'lap': 0, 'goal': 0, 'gas': 1,
                     'commands': ['SET MAIN 0.6 0.5', 'SET R 0.3']},
                    {'frame': 112, 'lap': 0, 'goal': 0, 'gas': 1,
                     'commands': ['SET MAIN 0.7 0.5', 'SET R 0.3']}]
        return log, controls

    def test_smoke_accepts_a_moving_player_race_without_finishing_laps(self):
        log, controls = self.smoke_sample()
        pedals = [{'stage': s[0], 'passed': True} for s in PEDAL_STAGES]
        self.assertTrue(race_smoke_evidence(log, controls, pedals)['passed'])
        self.assertFalse(race_smoke_evidence(log, controls)['passed'])

    def test_pedal_probe_requires_delayed_game_values_for_each_stage(self):
        probe = PedalProbe()
        frame = 100
        self.assertIn('SET R 0.101961', probe.update('', frame))
        for stage in PEDAL_STAGES:
            gas, brake = [struct.pack('>f', v).hex() for v in stage[-2:]]
            old = f'INPUT: w={frame} buttons=0000 gas={gas} brake={brake}'
            self.assertEqual(probe.update(old, frame + 6), [])
            self.assertEqual(len(probe.results), PEDAL_STAGES.index(stage))
            frame += 12
            log = f'INPUT: w={frame} buttons=0000 gas={gas} brake={brake}'
            probe.update(log, frame)
        self.assertTrue(probe.passed)

    def test_pedal_probe_rejects_a_brake_that_stays_pressed(self):
        probe = PedalProbe()
        probe.update('', 100)
        with self.assertRaisesRegex(RuntimeError, 'released'):
            probe.update('INPUT: w=220 buttons=0000 gas=00000000 brake=3e900000', 220)

    def test_smoke_rejects_attract_countdown_and_commands_without_motion(self):
        log, controls = self.smoke_sample()
        self.assertFalse(race_smoke_evidence(log.replace('state=44', 'state=4'), controls)['passed'])
        self.assertFalse(race_smoke_evidence(log.replace('lap=0', 'lap=4294967295'), controls)['passed'])
        self.assertFalse(race_smoke_evidence(log.replace('node=2', 'node=1'), controls)['passed'])
        self.assertFalse(race_smoke_evidence(log, [])['passed'])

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

    def test_native_lap_limit_is_observed_with_legacy_three_lap_default(self):
        data = self.sample(2, 0, 100)
        self.assertEqual(drive_commands(data, 0)['required_laps'], 3)
        data = data.replace('m22=3f800000', 'm22=3f800000 expected=2')
        self.assertEqual(drive_commands(data, 0)['required_laps'], 2)

    def test_initial_negative_lap_cannot_look_like_a_finished_race(self):
        result = drive_commands(self.sample(0xffffffff, 0, 100), 0)
        self.assertEqual(result['lap'], -1)
        self.assertFalse(result['goal'])

    def test_straight_ahead_requests_centered_steering_and_full_gas(self):
        result = drive_commands(self.sample(0, 0, 100), 0)
        self.assertEqual(result['steer'], 0)
        self.assertEqual(result['gas'], 1)
        self.assertIn(f'SET R {180 / 255:.6f}', result['commands'])
        self.assertIsNone(drive_commands(self.sample(0, 0, 100), 60))

    def test_stored_origin_moves_raw_commands_without_changing_requested_pressure(self):
        result = drive_commands(self.sample(0, 0, 100), 0, origin=40)
        self.assertIn(f'SET R {220 / 255:.6f}', result['commands'])
        probe = PedalProbe(origin=40)
        self.assertIn(f'SET L {66 / 255:.6f}', probe.update('', 100))

    def test_mirrored_world_x_uses_the_games_steering_sign(self):
        result = drive_commands(self.sample(0, -10, 100), 0)
        self.assertGreater(result['steer'], 0)
        self.assertLess(result['steer'], 1)


if __name__ == '__main__':
    unittest.main()
