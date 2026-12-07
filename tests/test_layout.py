import json
import struct
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from run_port import (DOUBLEDASH_COIN_PIPE, PEDAL_STAGES, PEDAL_STAGES_DOUBLEDASH, PedalProbe,
                      race_smoke_evidence, translate_layout)


class LayoutTranslation(unittest.TestCase):
    def test_arcade_passes_commands_through(self):
        for command in ('PRESS R', 'SET R 0.7', 'SET L 0.1', 'PRESS Y', 'SET MAIN 0.2 0.5', 'PRESS D_UP'):
            self.assertEqual(translate_layout(command, 'arcade'), [command])

    def test_doubledash_maps_pedals_to_a_and_b(self):
        cases = {'PRESS R': 'PRESS A', 'RELEASE R': 'RELEASE A', 'PRESS L': 'PRESS B',
                 'RELEASE L': 'RELEASE B', 'SET R 1.000000': 'PRESS A', 'SET R 0.101961': 'RELEASE A',
                 'SET R 0': 'RELEASE A', 'SET L 0.705882': 'PRESS B', 'SET L 0.101961': 'RELEASE B'}
        for arcade, doubledash in cases.items():
            self.assertEqual(translate_layout(arcade, 'doubledash'), [doubledash])

    def test_doubledash_leaves_other_inputs(self):
        for command in ('SET MAIN 0.2 0.5', 'PRESS D_UP', 'RELEASE D_UP', 'PRESS X', 'PRESS START', 'PRESS Z'):
            self.assertEqual(translate_layout(command, 'doubledash'), [command])

    def test_drive_gas_presses_a(self):
        # drive_commands sends origin+30+gas*150 with gas >= 0.5.
        self.assertEqual(translate_layout(f'SET R {105 / 255:.6f}', 'doubledash'), ['PRESS A'])

    def test_coin_pipe_is_not_the_screenshot_hotkey(self):
        self.assertNotEqual(DOUBLEDASH_COIN_PIPE, 'D_UP')


class DoubleDashProbe(unittest.TestCase):
    def log(self, frame, gas, brake):
        bits = [struct.pack('>f', v).hex() for v in (gas, brake)]
        return f'INPUT: w={frame} gas={bits[0]} brake={bits[1]}\n'

    def test_probe_walks_digital_stages(self):
        probe = PedalProbe(stages=PEDAL_STAGES_DOUBLEDASH)
        frame = 100
        commands = probe.update('', frame)
        for stage in PEDAL_STAGES_DOUBLEDASH:
            sent = [t for c in commands for t in translate_layout(c, 'doubledash')]
            self.assertFalse([c for c in sent if c.endswith((' R', ' L'))])
            press = [c for c in sent if c.startswith('PRESS ')]
            self.assertEqual(press, (['PRESS A'] if stage[3] else []) + (['PRESS B'] if stage[4] else []))
            frame += 12
            commands = probe.update(self.log(frame, stage[5], stage[6]), frame)
        self.assertTrue(probe.passed)
        self.assertEqual([r['stage'] for r in probe.results], [s[0] for s in PEDAL_STAGES_DOUBLEDASH])

    def test_smoke_requires_layout_stage_names(self):
        pedals = [{'stage': s[0], 'passed': True} for s in PEDAL_STAGES_DOUBLEDASH]
        check = 'game throttle and brake respond to press and release'
        self.assertTrue(race_smoke_evidence('', [], pedals, PEDAL_STAGES_DOUBLEDASH)['checks'][check])
        self.assertFalse(race_smoke_evidence('', [], pedals, PEDAL_STAGES)['checks'][check])


class ShimSource(unittest.TestCase):
    def test_doubledash_mapping_is_compile_time_only(self):
        source = (ROOT / 'shim/jvs.c').read_text()
        self.assertIn('#ifdef GP2_LAYOUT_DOUBLEDASH', source)
        self.assertIn('-DGP2_LAYOUT_DOUBLEDASH', (ROOT / 'tools/build-shim.sh').read_text())

    def test_patcher_rejects_unknown_layout(self):
        result = subprocess.run([sys.executable, str(ROOT / 'tools/patch.py'), '--layout', 'snes'],
                                capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)

    @unittest.skipUnless((ROOT / 'build/shim/build.json').exists(), 'shim not built')
    def test_build_record_lists_both_layouts(self):
        record = json.loads((ROOT / 'build/shim/build.json').read_text())
        self.assertEqual(set(record['outputs']), {'shim.bin', 'loader.bin'})
        self.assertEqual(set(record['doubledash']['outputs']), {'shim-doubledash.bin', 'loader-doubledash.bin'})
        self.assertLessEqual(record['doubledash']['layout']['runtime_bytes'], 0x40000)


if __name__ == '__main__':
    unittest.main()
