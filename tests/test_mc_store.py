"""Flash transaction and crash tests use the console's actual queue C."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from memcard import (SECTOR, SAVE_ID, SAVE_NAME, formatted_card, add_fixture_file,
                     save_contents, inspect_raw)


class StoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.exe = Path(cls.temp.name) / 'store'
        subprocess.run(['cc', '-std=c11', '-Wall', '-Wextra', '-Werror', '-DGP2_MC_HOST',
                        str(ROOT / 'shim/mc_fs.c'), str(ROOT / 'shim/mc_store.c'),
                        str(ROOT / 'tests/mc_store_host.c'), '-o', str(cls.exe)], check=True)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def card(self):
        card = bytearray(69)
        card[:3] = b'MKA'
        card[4:6] = bytes([0x56, 0x40])
        card[3] = sum(card) & 255
        return card

    def fixture(self, others=0, saved=True):
        raw = formatted_card()
        for i in range(others):
            add_fixture_file(raw, f'F{i:03d}ZZ'.encode(), f'fixture-{i}'.encode(), bytes([i + 1]) * SECTOR * (i + 1))
        if saved:
            add_fixture_file(raw, SAVE_ID, SAVE_NAME, save_contents(self.card()))
        return raw

    def execute(self, raw, mode, cutoff=0, failure=0):
        path = Path(self.temp.name) / 'in.raw'
        output = Path(self.temp.name) / 'out.raw'
        path.write_bytes(raw)
        result = json.loads(subprocess.run([self.exe, path, output, str(mode), str(cutoff), str(failure)],
                                           text=True, capture_output=True, check=True).stdout)
        self.assertLessEqual(result['max_commands_per_frame'], 1)
        self.assertEqual(path.read_bytes(), raw)
        return output.read_bytes(), result

    def test_creation_publishes_eleven_blocks_after_data(self):
        raw, result = self.execute(self.fixture(saved=False), 0)
        report = inspect_raw(raw)
        self.assertEqual(report['save']['metas'][0]['sequence'], 1)
        self.assertIsNone(report['save']['card'])
        self.assertEqual(report['files'][0]['blocks'], 11)
        chain = report['files'][0]['chain']
        self.assertEqual(raw[chain[0] * SECTOR:chain[0] * SECTOR + 32].split(b'\0')[0], b'Mario Kart Arcade GP 2')
        self.assertEqual(result['durable'], 0)

    def test_profile_commit_is_under240frames(self):
        raw, result = self.execute(self.fixture(), 1)
        report = inspect_raw(raw)
        self.assertEqual(report['save']['metas'][1]['sequence'], 2)
        self.assertEqual((result['generation'], result['durable']), (1, 1))
        self.assertLess(result['frames'], 240)
        self.assertEqual(result['erases'], 1)
        self.assertEqual(result['programs'], 3)
        metadata = report['files'][0]['chain'][2] * SECTOR
        self.assertEqual(raw[metadata + 239:metadata + SECTOR - 4], b'\xff' * (SECTOR - 243))
        self.assertNotEqual(report['save']['metas'][0]['card']['crc32'], report['save']['metas'][1]['card']['crc32'])

    def test_two_cold_processes_preserve_previous_meta(self):
        first, _ = self.execute(self.fixture(), 1)
        c1 = inspect_raw(first)['save']['card']['crc32']
        second, result = self.execute(first, 2)
        report = inspect_raw(second)
        self.assertEqual(result['sequence'], 3)
        self.assertEqual(report['save']['metas'][1]['card']['crc32'], c1)
        self.assertNotEqual(report['save']['card']['crc32'], c1)

    def test_commit_stays_under240retraces_when_game_ticks_at30hz(self):
        _, result = self.execute(self.fixture(), 55)
        self.assertEqual(result['durable'], 1)
        self.assertLess(result['retraces'], 240)

    def test_create_and_save_preserve_three_other_files(self):
        before = self.fixture(3, saved=False)
        after, result = self.execute(before, 4)
        self.assertEqual(result['durable'], 1)
        old = inspect_raw(before)
        new = inspect_raw(after)
        self.assertEqual(new['files'][:3], old['files'])
        for entry in old['files']:
            for b in entry['chain']:
                self.assertEqual(after[b * SECTOR:(b + 1) * SECTOR], before[b * SECTOR:(b + 1) * SECTOR])
        self.assertEqual(result['sequence'], 2)

    def test_full_card_never_erases_or_programs(self):
        before = formatted_card()
        add_fixture_file(before, b'FULLZZ', b'fixture-full', bytes([7]) * SECTOR * 49)
        after, result = self.execute(before, 1)
        self.assertEqual(after, before)
        self.assertEqual((result['erases'], result['programs'], result['durable']), (0, 0, 0))

    def test_power_cuts_during_metadata_keep_old_or_complete_new_card(self):
        before = self.fixture(3)
        old_crc = inspect_raw(before)['save']['card']['crc32']
        complete, _ = self.execute(before, 8)
        new_crc = inspect_raw(complete)['save']['card']['crc32']
        for cutoff in (1, 67, 100, 101, 120, 180, 229):
            with self.subTest(command=cutoff):
                raw, _ = self.execute(before, 8, cutoff=cutoff)
                self.assertIn(inspect_raw(raw)['save']['card']['crc32'], (old_crc, new_crc))
                for entry in inspect_raw(before)['files'][:3]:
                    for b in entry['chain']:
                        self.assertEqual(raw[b * SECTOR:(b + 1) * SECTOR], before[b * SECTOR:(b + 1) * SECTOR])

    def test_partial_last_page_failure_keeps_old_meta(self):
        before = self.fixture()
        after, result = self.execute(before, 3, failure=3)
        self.assertEqual(result['failed'], 1)
        self.assertEqual(inspect_raw(after)['save']['card']['crc32'], inspect_raw(before)['save']['card']['crc32'])
        self.assertEqual(result['durable'], 0)

    def test_no_card_commands_during_race_then_resumes(self):
        after, result = self.execute(self.fixture(), 99)
        self.assertEqual(result['durable'], 1)
        self.assertGreaterEqual(result['frames'], 200)
        self.assertIsNotNone(inspect_raw(after)['save']['card'])

    def test_foreign_card_and_foreign_file_never_written(self):
        for mode in (77, 78):
            with self.subTest(mode=mode):
                _, result = self.execute(self.fixture(), mode)
                self.assertEqual((result['erases'], result['programs'], result['durable']), (0, 0, 0))

    def pattern(self):
        return bytes((i * 17 + 5) & 255 for i in range(32768))

    def selected_backup(self, raw):
        r = inspect_raw(raw)
        first = 3 + r['save']['backup_index'] * 4
        return r['_contents'][first * SECTOR:(first + 4) * SECTOR]

    def test_backup_flush_and_cold_load_use_actual_c(self):
        after, result = self.execute(self.fixture(3), 100)
        self.assertEqual((result['backup_flushes'], result['backup_durable'], result['erases']), (1, 1, 5))
        self.assertEqual(self.selected_backup(after), self.pattern())
        again, cold = self.execute(after, 110)
        self.assertEqual(again, after)
        self.assertEqual(cold['loaded_backup_crc'], zlib.crc32(self.pattern()))
        for e in inspect_raw(self.fixture(3))['files'][:3]:
            for n in e['chain']:
                self.assertEqual(after[n * SECTOR:(n + 1) * SECTOR], self.fixture(3)[n * SECTOR:(n + 1) * SECTOR])

    def test_identical_backup_write_is_deduplicated_before_erase(self):
        before = self.fixture()
        after, result = self.execute(before, 101)
        self.assertEqual(after, before)
        self.assertEqual((result['backup_flushes'], result['erases'], result['backup_durable']), (0, 0, 1))

    def test_regular_flush_rate_limit_and_64bit_clock(self):
        _, limited = self.execute(self.fixture(), 102)
        self.assertEqual((limited['backup_flushes'], limited['backup_generation'], limited['backup_durable']), (1, 2, 1))
        _, expired = self.execute(self.fixture(), 106)
        self.assertEqual((expired['backup_flushes'], expired['backup_durable']), (2, 2))

    def test_warm_force_bypasses_rate_quiet_and_reader_wait(self):
        after, result = self.execute(self.fixture(), 103)
        self.assertEqual((result['backup_flushes'], result['backup_durable']), (2, 2))
        expected = bytearray(self.pattern()); expected[13] ^= 1
        self.assertEqual(self.selected_backup(after), expected)

    def test_busy_reader_and_continuous_writes_delay_flush(self):
        _, busy = self.execute(self.fixture(), 105)
        self.assertEqual(busy['backup_flushes'], 1)
        self.assertGreater(busy['frames'], 300)
        before = self.fixture()
        after, active = self.execute(before, 104)
        self.assertEqual(after, before)
        self.assertEqual(active['backup_flushes'], 0)

    def test_player_commit_preempts_backup_within240retraces(self):
        after, result = self.execute(self.fixture(), 107)
        self.assertEqual((result['durable'], result['backup_flushes']), (1, 1))
        self.assertTrue(0 < result['card_delay'] < 240)
        self.assertEqual(self.selected_backup(after), self.pattern())

    def test_backup_power_cuts_and_partial_crc_page_preserve_previous_backup(self):
        before = self.fixture(3)
        for cutoff in (1, 100, 120, 250, 400, 600, 620):
            with self.subTest(cutoff=cutoff):
                after, _ = self.execute(before, 108, cutoff=cutoff)
                self.assertIn(self.selected_backup(after), (b'\xff' * 32768, self.pattern()))
        after, failed = self.execute(before, 108, failure=259)
        self.assertEqual(failed['failed'], 1)
        self.assertEqual(self.selected_backup(after), b'\xff' * 32768)

    def test_backup_fallback_survives_repeated_card_only_commits(self):
        raw, _ = self.execute(self.fixture(), 103)
        raw, _ = self.execute(raw, 1)
        raw, _ = self.execute(raw, 2)
        r = inspect_raw(raw); current = r['save']['backup_index']
        block = r['files'][0]['chain'][3 + current * 4]
        raw = bytearray(raw); raw[block * SECTOR] ^= 1
        _, cold = self.execute(raw, 110)
        self.assertEqual(cold['loaded_backup_fallback'], 1)
        self.assertEqual(cold['loaded_backup_crc'], zlib.crc32(self.pattern()))

    def test_background_backup_pauses_during_race(self):
        after, result = self.execute(self.fixture(), 111)
        self.assertEqual(result['backup_flushes'], 1)
        self.assertEqual(self.selected_backup(after), self.pattern())

    def test_new_file_then_backup_and_full_card_refusal(self):
        raw, result = self.execute(self.fixture(saved=False), 112)
        self.assertEqual((len(inspect_raw(raw)['files']), result['backup_flushes']), (1, 1))
        self.assertEqual(self.selected_backup(raw), self.pattern())
        full = formatted_card(); add_fixture_file(full, b'FULLZZ', b'full', b'\x07' * SECTOR * 49)
        after, result = self.execute(full, 113)
        self.assertEqual(after, full)
        self.assertEqual(result['erases'], 0)

    def test_result_exception_survives_backup_publication_in_progress(self):
        _, result = self.execute(self.fixture(), 115)
        self.assertEqual(result['durable'], 1)
        self.assertEqual((result['backup_flushes'], result['backup_durable']), (2, 2))

    def test_repair_after_fallback_keeps_good_copy_on_power_cut(self):
        raw, _ = self.execute(self.fixture(), 103)
        r = inspect_raw(raw); current = r['save']['backup_index']
        block = r['files'][0]['chain'][3 + current * 4]
        raw = bytearray(raw); raw[block * SECTOR] ^= 1
        partial, result = self.execute(raw, 116, cutoff=200)
        self.assertGreater(result['programs'], 0)
        self.assertEqual(self.selected_backup(partial), self.pattern())
