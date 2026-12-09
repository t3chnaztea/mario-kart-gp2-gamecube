import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
from card_session import CardRamSession


class CardSessionTests(unittest.TestCase):
    def test_post_race_item_menu_gets_normal_confirmation(self):
        session = CardRamSession()
        commands = session.update('RUN: wait=900 state=27 cup=7 round=0 start=1 end=1\n', 1, True, {})
        self.assertIn('PRESS R', commands)
        self.assertFalse(session.allow_drive)

    def test_timeout_no_continue_does_not_wait_for_sampled_end_flag(self):
        session = CardRamSession()
        commands = session.update('RUN: wait=900 state=45 cup=7 round=1 start=1 end=0\n', 1, True, {})
        self.assertIn('RELEASE R', commands)
        self.assertNotIn('PRESS R', commands)
        self.assertEqual([command for _, command in session.events],
                         ['SET MAIN 1 0.5', 'PRESS R', 'RELEASE R'])

    def test_first_win_selects_no_continuation(self):
        session = CardRamSession()
        commands = session.update('RUN: wait=900 state=45 cup=7 round=0 start=1 end=1\n', 1, True, {})
        self.assertNotIn('PRESS R', commands)
        self.assertIn((1.4, 'SET MAIN 1 0.5'), session.events)

    def test_transition_to_test_menu_does_not_request_a_card_screenshot(self):
        session = CardRamSession()
        session.phase = 'second'
        self.assertEqual(session.label('card-check'), 'card-check-second')
        session.phase = 'enter_test'
        self.assertIsNone(session.label('card-check'))
        session.phase = 'wait_test'
        self.assertIsNone(session.label('card-check'))

    def saved_session(self):
        session = CardRamSession()
        data = ('RUN: wait=900 state=45 cup=1 round=1 start=1 end=1\n'
                'CARD: write 69 crc=12345678 track=0\nCARD: eject\nCARD: taken\n')
        session.update(data, 1, True, {})
        return session, data

    def test_wrong_second_read_is_rejected(self):
        session, data = self.saved_session()
        with self.assertRaisesRegex(RuntimeError, 'second-game card CRC'):
            session.update(data + 'CARD: read 69 crc=87654321\n', 2, True,
                           {'card-check-second': 'second.png'})
        self.assertFalse(session.done)

    def test_old_read_cannot_satisfy_warm_restart(self):
        session, data = self.saved_session()
        data += 'CARD: read 69 crc=12345678\n'
        screens = {'card-check-second': 'second.png'}
        session.update(data, 2, True, screens)
        data += 'BB: retail warm reboot test=1\nenter test mode\n'
        session.update(data, 3, True, screens)
        session.update(data, 20, True, screens)
        screens['game-options'] = 'options.png'
        session.update(data, 21, True, screens)
        data += 'BB: retail warm reboot test=0\n'
        session.update(data, 40, True, screens)
        screens['card-check-warm'] = 'warm.png'
        session.update(data, 41, True, screens)
        self.assertFalse(session.done)
        session.update(data + 'CARD: read 69 crc=12345678\n', 42, True, screens)
        self.assertTrue(session.done)


class FiveGamesTests(unittest.TestCase):
    def test_requires_five_distinct_ejections(self):
        from card_session import CardFiveGames
        session = CardFiveGames()
        data = 'RUN: wait=900 state=45 cup=1 round=0 start=1 end=1\n'
        for game in range(1, 6):
            data += 'RESULT: scene created wait=900 object=80000000\n'
            session.update(data, game * 10, True, {})
            self.assertFalse(session.allow_drive)
            self.assertFalse(session.done)
            data += 'CARD: write 69 crc=12345678 track=0\nCARD: eject\nCARD: taken\n'
            session.update(data, game * 10 + 1, True, {})
            self.assertEqual(session.taken, game)
            self.assertEqual(session.done, game == 5)
            self.assertEqual(session.allow_drive, game < 5)
        self.assertTrue(session.result()['passed'])


class CommitSessionTests(unittest.TestCase):
    def test_backup_gate_requires_a_commit_after_the_player_save(self):
        from card_session import CardCommitSession
        session = CardCommitSession(wait_backup=True)
        data = ('MC: backup ok seq=2 crc=12345678 writes=5 flushes=1\n'
                'CARD: write 69 crc=87654321 track=0\n'
                'MC: commit ok seq=3 waits=109 frames=186\n')
        session.update(data, 0, True, {})
        self.assertFalse(session.done)
        session.update(data + 'MC: backup ok seq=4 crc=12345678 writes=6 flushes=2\n', 1, True, {})
        self.assertTrue(session.done)
        self.assertTrue(session.result()['passed'])
    def test_requires_a_durable_commit_within240frames(self):
        from card_session import CardCommitSession
        data = 'RUN: wait=900 state=45 cup=7 round=0 start=1 end=1\nCARD: write 69 crc=12345678 track=0\n'
        for line, passed in (('', False), ('MC: commit ok seq=2 waits=231 frames=231\n', True),
                             ('MC: commit ok seq=2 waits=241 frames=241\n', False)):
            session = CardCommitSession()
            session.update(data + line, 1, True, {})
            self.assertEqual(session.done, bool(line))
            self.assertEqual(session.result()['passed'], passed)
    def test_neutral_inputs_after_goal_do_not_confirm_another_race(self):
        from card_session import CardCommitSession
        session = CardCommitSession()
        self.assertEqual(session.update('', 0, True, {}),
                         ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5'])
        self.assertEqual(session.update('', 10, True, {}), [])
        self.assertFalse(session.allow_menus)
        self.assertFalse(session.allow_drive)

    def test_rank_prompt_is_confirmed_but_input_stops_when_write_starts(self):
        from card_session import CardCommitSession
        session = CardCommitSession()
        self.assertEqual(session.label('card-check'), 'card-check')
        data = 'RESULT: scene created wait=900 object=80000000\n'
        self.assertIn('PRESS R', session.update(data, 0, True, {}))
        data += 'CARD: write 69 crc=12345678 track=0\n'
        self.assertIn('RELEASE R', session.update(data, .1, True, {}))
        self.assertEqual(session.update(data, 10, True, {}), [])
