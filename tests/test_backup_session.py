import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from backup_session import IdleBackupObservation, TICKS_PER_SECOND


def stats(seconds, writes, flushes):
    ticks = 10**15 + seconds * TICKS_PER_SECOND
    return f'BACKUP: writes={writes} flushes={flushes} dirty=0 time_hi={ticks >> 32:08x} time_lo={ticks & 0xffffffff:08x} retrace={seconds * 60}\n'


class IdleEvidenceTests(unittest.TestCase):
    def test_keyboard_input_is_rejected_before_attract(self):
        gate = IdleBackupObservation(1800)
        with self.assertRaisesRegex(RuntimeError, 'non-neutral'):
            gate.update('PAD: connected=1 buttons=0180 x=128 gas=0 brake=0\n', 0)

    def test_boot_time_does_not_count_toward_thirty_minutes(self):
        gate = IdleBackupObservation(1800)
        data = stats(0, 0, 0)
        self.assertFalse(gate.update(data, 0))
        data += 'RUN: wait=1300 state=4 cup=8 round=0 start=0 end=0\n' + stats(60, 10, 1)
        self.assertFalse(gate.update(data, 60))
        data += 'MC: backup ok seq=3\n' + stats(1800, 42, 2)
        self.assertFalse(gate.update(data, 1800))
        data += stats(1860, 45, 2)
        self.assertTrue(gate.update(data, 1860))
        self.assertEqual(gate.result()['native_backup_writes'], 35)
        self.assertTrue(gate.result()['passed'])

    def test_accelerated_native_clock_does_not_skip_host_wait(self):
        gate = IdleBackupObservation(1800)
        data = 'RUN: wait=1 state=4 cup=8 round=0 start=0 end=0\n' + stats(0, 1, 0)
        gate.update(data, 0)
        data += stats(1800, 1, 0)
        self.assertFalse(gate.update(data, 100))

    def test_more_than_three_flushes_or_counter_log_disagreement_fail(self):
        for flushes, lines in ((4, 4), (2, 1)):
            gate = IdleBackupObservation(1800)
            data = 'RUN: wait=1 state=4 cup=8 round=0 start=0 end=0\n' + stats(0, 1, 0)
            gate.update(data, 0)
            data += 'MC: backup ok seq=2\n' * lines + stats(1800, 100, flushes)
            self.assertTrue(gate.update(data, 1800))
            self.assertFalse(gate.result()['passed'])


class TimeAttackInputTests(unittest.TestCase):
    def test_confirmation_waits_for_capture_with_b_held(self):
        from backup_session import TimeAttackSelection
        gate = TimeAttackSelection()
        self.assertIn('PRESS B', gate.update(11, {}))
        self.assertFalse(gate.allow_confirm)
        gate.update(11, {'time-attack-mode': 'mode.png'})
        self.assertTrue(gate.allow_confirm)
        self.assertEqual(gate.update(13, {}), ['RELEASE B'])
        self.assertTrue(gate.done)
