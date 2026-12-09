"""MC1 RAM-card gate through normal inputs. No game-memory writes."""
import re


class CardRamSession:
    def __init__(self):
        self.phase = 'first'
        self.events = []
        self.saved_crc = None
        self.second_read = self.warm_read = None
        self.next_pulse = 0
        self.reads_before_warm = 0
        self.capture = None

    @property
    def done(self):
        return self.phase == 'complete'

    @property
    def allow_menus(self):
        return self.phase in ('first', 'second', 'warm_load')

    @property
    def allow_drive(self):
        return self.phase == 'first'

    def label(self, label):
        if label == 'card-check':
            suffix = {'first': 'first', 'second': 'second', 'warm_load': 'warm'}.get(self.phase)
            return label + '-' + suffix if suffix else None
        return label

    def schedule(self, now, steps):
        self.events.extend((now + delay, command) for delay, command in steps)

    def update(self, data, now, goal, screens):
        commands = []
        while self.events and self.events[0][0] <= now:
            commands.append(self.events.pop(0)[1])
        states = re.findall(r'RUN: wait=(\d+) state=(\d+) cup=\d+ round=(\d+) start=(\d+) end=(\d+)', data)
        frame, state, round_, start, end = map(int, states[-1]) if states else (0, 0, 0, 0, 0)
        writes = re.findall(r'CARD: write 69 crc=([0-9a-f]{8}) track=0', data)
        reads = re.findall(r'CARD: read 69 crc=([0-9a-f]{8})', data)
        if self.phase == 'first' and goal:
            self.phase = 'wait_eject'
            commands += ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
        if self.phase == 'wait_eject':
            if state in {2, 4, 9, 11, 13, 15, 19, 21, 27, 37, 45} and now >= self.next_pulse:
                # MC2 observed normal NO selection after the first GP win.
                # Exit at that result instead of driving a forced continuation.
                # Re-arm the wheel, select right, then confirm. The input pump
                # resets direction when a popup activates (clCGameKP.cpp:2274).
                # A held pedal must not confirm YES before that direction tick.
                if state == 45:
                    commands += ['RELEASE R', 'SET MAIN 0.5 0.5']
                    self.schedule(now, [(0.4, 'SET MAIN 1 0.5'), (0.8, 'PRESS R'), (0.9, 'RELEASE R')])
                else:
                    commands += ['SET MAIN 0.5 0.5', 'PRESS R']
                    self.schedule(now, [(0.25, 'RELEASE R')])
                self.next_pulse = now + 2
            if writes and 'CARD: eject' in data and 'CARD: taken' in data:
                self.saved_crc = writes[-1]
                self.phase = 'second'
                self.events.clear()
                commands += ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
        if self.phase == 'second' and reads and 'card-check-second' in screens:
            if reads[-1] != self.saved_crc:
                raise RuntimeError('second-game card CRC differs from the saved RAM card')
            self.second_read = reads[-1]
            self.reads_before_warm = len(reads)
            self.phase = 'enter_test'
            commands += ['RELEASE R', 'SET R 0', 'PRESS Z']
        if self.phase == 'enter_test' and 'BB: retail warm reboot test=1' in data:
            commands.append('RELEASE Z')
            self.phase = 'wait_test'
        if self.phase == 'wait_test' and 'enter test mode' in data:
            # Main cursor starts on EXIT. One service pulse selects GAME OPTIONS.
            # CardCreate_Page.cpp:5792 and clTestMode constructor: pageState=10.
            self.schedule(now, [(1, 'PRESS X'), (1.4, 'RELEASE X'),
                                (2, 'PRESS Z'), (6, 'RELEASE Z')])
            # shim/pad.c:73 applies its two-second test-switch hold in the
            # operator pages too. A short Z pulse never selects an entry.
            self.next_pulse = now + 7
            self.phase = 'open_options'
        if self.phase == 'open_options' and now >= self.next_pulse and not self.events:
            self.capture = 'game-options'
            self.phase = 'capture_options'
        if self.phase == 'capture_options' and 'game-options' in screens:
            # Options cursor starts on EXIT. Return without changing settings.
            # Both card flags are ON, so the main menu skips no entries.
            steps = [(0.5, 'PRESS Z'), (4.5, 'RELEASE Z')]
            for i in range(10):
                steps += [(5.5 + i, 'PRESS X'), (5.9 + i, 'RELEASE X')]
            steps += [(16, 'PRESS Z')]
            self.schedule(now, steps)
            self.capture = None
            self.phase = 'leave_test'
        if self.phase == 'leave_test' and 'BB: retail warm reboot test=0' in data:
            commands += ['RELEASE Z', 'SET MAIN 0.5 0.5']
            self.events.clear()
            self.phase = 'warm_load'
        if self.phase == 'warm_load' and len(reads) > self.reads_before_warm and 'card-check-warm' in screens:
            if reads[-1] != self.saved_crc:
                raise RuntimeError('warm-restart card CRC differs from the saved RAM card')
            self.warm_read = reads[-1]
            self.phase = 'complete'
        return commands

    def result(self):
        return {'passed': self.done, 'phase': self.phase, 'saved_crc32': self.saved_crc,
                'second_read_crc32': self.second_read, 'warm_read_crc32': self.warm_read}


class CardFiveGames:
    """MC2: five separate play sessions, each saved and ejected, on one card."""
    def __init__(self):
        self.phase = 'menus'
        self.game = 1
        self.events = []
        self.next_pulse = 0
        self.taken = 0
        self.result_count = 0
        self.capture = None

    @property
    def done(self):
        return self.phase == 'complete'

    @property
    def allow_menus(self):
        return self.phase == 'menus'

    @property
    def allow_drive(self):
        return self.phase == 'menus'

    def label(self, label):
        return f'{label}-game-{self.game}' if label == 'card-check' else label

    def update(self, data, now, goal, screens):
        commands = []
        while self.events and self.events[0][0] <= now:
            commands.append(self.events.pop(0)[1])
        results = data.count('RESULT: scene created ')
        if self.phase == 'menus' and ((self.game == 1 and goal) or results > self.result_count):
            self.phase = 'post_result'
            commands += ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
        states = re.findall(r'RUN: wait=(\d+) state=(\d+) cup=\d+ round=(\d+) start=(\d+) end=(\d+)', data)
        state, round_ = (int(states[-1][1]), int(states[-1][2])) if states else (0, 0)
        if self.phase == 'post_result' and now >= self.next_pulse:
            if state in {2, 4, 9, 11, 13, 15, 19, 21, 27, 37, 45}:
                if state == 45:
                    commands += ['RELEASE R', 'SET MAIN 0.5 0.5']
                    self.events += [(now + .4, 'SET MAIN 1 0.5'),
                                    (now + .8, 'PRESS R'), (now + .9, 'RELEASE R')]
                else:
                    commands += ['SET MAIN 0.5 0.5', 'PRESS R']
                    self.events.append((now + .25, 'RELEASE R'))
                self.next_pulse = now + 2
        taken = data.count('CARD: taken')
        if taken > self.taken:
            self.taken = taken
            self.result_count = results
            self.events.clear()
            commands += ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
            if taken >= 5:
                self.phase = 'complete'
            else:
                self.game = taken + 1
                self.phase = 'menus'
        return commands

    def result(self):
        return {'passed': self.done, 'phase': self.phase, 'finished_sessions': self.taken}


class CardCommitSession(CardRamSession):
    """MC4 stops after one race and its durable commit. Cold boot follows."""
    def __init__(self, wait_backup=False, capture_results=False):
        super().__init__()
        self.commit = None
        self.wait_backup = wait_backup
        self.backup_commit = None
        self.capture_results = capture_results
        self.result_captures = 0
        self.next_capture = 0

    def label(self, label):
        # This session loads once. The CLI's load check uses the plain label.
        return label

    def update(self, data, now, goal, screens):
        commands = []
        while self.events and self.events[0][0] <= now:
            commands.append(self.events.pop(0)[1])
        if self.phase == 'first' and goal:
            self.phase = 'wait_commit'
            commands = ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
        writes = re.findall(r'CARD: write 69 crc=([0-9a-f]{8}) track=0', data)
        if self.capture_results and self.phase == 'wait_commit' and not writes and 'RESULT: scene created ' in data:
            if self.capture and self.capture in screens:
                self.capture = None
                self.next_capture = now + 2
            if self.capture is None and now >= self.next_capture:
                self.result_captures += 1
                self.capture = f'time-attack-result-{self.result_captures:03d}'
        if self.phase == 'wait_commit' and not writes and 'RESULT: scene created ' in data and now >= self.next_pulse:
            # Native rank/item choices can wait indefinitely before card_save.
            # Confirm those through the normal pad, then stop all input as
            # soon as the write starts so no later course is selected.
            commands.append('PRESS R')
            self.schedule(now, [(0.25, 'RELEASE R')])
            self.next_pulse = now + 2
        if writes and self.events:
            self.events.clear()
            commands += ['RELEASE R', 'SET R 0']
        commits = re.findall(r'MC: commit ok seq=(\d+) waits=(\d+) frames=(\d+)', data)
        if commits:
            self.commit = dict(zip(('sequence', 'waits', 'frames'), map(int, commits[-1])))
        backups = re.findall(r'MC: backup ok seq=(\d+) crc=([0-9a-f]{8}) writes=(\d+) flushes=(\d+)', data)
        if self.commit and backups:
            seq, crc, writes_, flushes = backups[-1]
            if 0 < ((int(seq) - self.commit['sequence']) & 0xffffffff) < 0x80000000:
                self.backup_commit = {'sequence': int(seq), 'crc32': crc, 'writes': int(writes_), 'flushes': int(flushes)}
        if self.phase == 'wait_commit' and writes and self.commit:
            self.saved_crc = writes[-1]
            if not self.wait_backup or self.backup_commit:
                self.phase = 'complete'
        return commands

    def result(self):
        return {'passed': self.done and self.commit is not None and self.commit['frames'] < 240,
                'phase': self.phase, 'saved_crc32': self.saved_crc, 'commit': self.commit,
                'backup_commit': self.backup_commit}
