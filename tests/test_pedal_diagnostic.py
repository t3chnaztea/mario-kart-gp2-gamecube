import json
from pathlib import Path
import struct
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from pedal_diagnostic import PedalDiagnostic, input_samples, legacy_pressure


def word(value):
    return struct.pack('>f', value).hex()


def sample(frame, right, left, gas, brake, speed=46, origin=0, assist=0):
    return (f'INPUT: w={frame} b=0080 r={right} l={left} or={origin} ol={origin} ov=1 '
            f'steer=00000000 gas={word(gas)} brake={word(brake)} speed={word(speed)} assist={int(assist)}\n')


class DiagnosticTests(unittest.TestCase):
    def run_stages(self, mode, origin=0, wrong_brake=False):
        probe = PedalDiagnostic(origin, mode)
        commands = probe.update('', 100)
        self.assertFalse(any('MAIN' in command for command in commands))
        log = ''
        for index, (_, right, left) in enumerate(probe.stages):
            start = 100 + index * 180
            gas, brake = ((1 if index != 1 else 0), 0)
            if mode == 'legacy':
                gas, brake = legacy_pressure(right), legacy_pressure(left)
            if wrong_brake:
                brake = .5
            # Bad transition values must not affect final60-VI medians.
            log += sample(start + 6, right, left, .8, .8, origin=origin)
            for frame in range(start + 120, start + 181, 6):
                log += sample(frame, right, left, gas, brake, origin=origin, assist=index == 1)
            self.assertEqual(probe.update(log, start + 174), [])
            probe.update(log, start + 180)
        return probe

    def test_fixed_observes_each_pedal_stage_without_speed_assertion(self):
        for origin in (0, 20, 70):
            probe = self.run_stages('fixed', origin)
            self.assertTrue(probe.done and probe.passed)
            self.assertEqual(len(probe.results), 3)
            self.assertTrue(all(row['medians']['speed'] == 46 for row in probe.results))
            self.assertTrue(probe.results[1]['assist_active_samples'])
            json.dumps(probe.results, allow_nan=False)

    def test_legacy_records_raised_idle_pressure(self):
        probe = self.run_stages('legacy')
        self.assertTrue(probe.passed)
        self.assertEqual(probe.results[0]['medians']['brake'], .28125)
        self.assertEqual(probe.results[1]['medians']['gas'], .28125)
        self.assertEqual(probe.results[2]['medians']['brake'], 0)

    def test_bad_fixed_input_fails_after_collecting_all_stages(self):
        probe = self.run_stages('fixed', wrong_brake=True)
        self.assertTrue(probe.done)
        self.assertFalse(probe.passed)

    def test_absent_and_nonfinite_telemetry_cannot_pass(self):
        probe = PedalDiagnostic()
        probe.update('', 100)
        for end in (340, 580, 820):
            probe.update(sample(end - 60, 180, 26, float('nan'), 0), end)
        self.assertTrue(probe.done)
        self.assertFalse(probe.passed)
        self.assertEqual(input_samples(sample(1, 180, 26, float('inf'), 0)), [])

    def test_invalid_configuration_and_backwards_frames(self):
        for value in (-1, 71, 1.5, True):
            with self.assertRaises(ValueError):
                PedalDiagnostic(value)
        with self.assertRaises(ValueError):
            PedalDiagnostic(mode='unknown')
        probe = PedalDiagnostic()
        probe.update('', 100)
        with self.assertRaises(ValueError):
            probe.update('', 99)


if __name__ == '__main__':
    unittest.main()
