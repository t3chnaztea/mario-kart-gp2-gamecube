"""Read-only MC5 idle evidence. Both native time and host time must span30min."""
import re

TICKS_PER_SECOND = 40500000
STATS = re.compile(r'BACKUP: writes=(\d+) flushes=(\d+) dirty=(\d+) time_hi=([0-9a-f]{8}) time_lo=([0-9a-f]{8}) retrace=(\d+)')


class IdleBackupObservation:
    def __init__(self, seconds):
        self.seconds = seconds
        self.start = self.end = None
        self.started_at = None
        self.host_seconds = 0
        self.commit_lines = 0

    def update(self, data, now):
        for buttons, x, gas, brake in re.findall(r'PAD: connected=\d buttons=([0-9a-f]+) x=(\d+) gas=(\d+) brake=(\d+)', data):
            if (int(buttons, 16) & ~0x80) or int(x) != 128 or int(gas) or int(brake):
                raise RuntimeError('idle controller received non-neutral input')
        attract = re.search(r'RUN: wait=\d+ state=4 ', data)
        if not attract:
            return False
        rows = list(STATS.finditer(data, attract.end()))
        if not rows:
            return False

        def record(match):
            writes, flushes, dirty, hi, lo, retrace = match.groups()
            return {'writes': int(writes), 'flushes': int(flushes), 'dirty': int(dirty),
                    'ticks': (int(hi, 16) << 32) | int(lo, 16), 'retrace': int(retrace),
                    'offset': match.end()}

        if self.start is None:
            self.start = record(rows[0])
            self.started_at = now
        latest = record(rows[-1])
        self.host_seconds = now - self.started_at
        if self.host_seconds < self.seconds or latest['ticks'] - self.start['ticks'] < self.seconds * TICKS_PER_SECOND:
            return False
        self.end = latest
        self.commit_lines = data[self.start['offset']:latest['offset']].count('MC: backup ok ')
        return True

    def result(self):
        if self.end is None:
            return {'passed': False, 'host_seconds': self.host_seconds, 'start': self.start, 'end': None}
        flushes = (self.end['flushes'] - self.start['flushes']) & 0xffffffff
        writes = (self.end['writes'] - self.start['writes']) & 0xffffffff
        return {'passed': flushes == self.commit_lines and flushes <= 3,
                'host_seconds': self.host_seconds,
                'native_seconds': (self.end['ticks'] - self.start['ticks']) / TICKS_PER_SECOND,
                'backup_flushes': flushes, 'backup_commit_lines': self.commit_lines,
                'native_backup_writes': writes, 'start': self.start, 'end': self.end}


class OperatorVolumeSession:
    """Normal test/service buttons only. SpeakerTest_Page owns the setting."""
    def __init__(self, change):
        self.change = change
        self.phase = 'attract'
        self.events = []
        self.capture = None
        self.ready_at = 0
        self.reboot_flush = False

    @property
    def done(self):
        return self.phase == 'complete'

    allow_menus = allow_drive = False

    def label(self, label):
        return label

    def pulses(self, start, button, count):
        steps = []
        for i in range(count):
            steps += [(start + i, 'PRESS ' + button), (start + i + .4, 'RELEASE ' + button)]
        return steps

    def schedule(self, now, steps):
        self.events.extend((now + delay, command) for delay, command in steps)

    def update(self, data, now, goal, screens):
        commands = []
        while self.events and self.events[0][0] <= now:
            commands.append(self.events.pop(0)[1])
        if self.phase == 'attract' and re.search(r'RUN: wait=\d+ state=4 ', data):
            commands.append('PRESS Z'); self.phase = 'enter_test'
        if self.phase == 'enter_test' and 'BB: retail warm reboot test=1' in data:
            commands.append('RELEASE Z'); self.phase = 'test_boot'
        if self.phase == 'test_boot' and 'enter test mode' in data:
            # Main cursor EXIT10 -> GAME OPTIONS0 -> I/O1 -> MONITOR2 -> SOUND3.
            self.schedule(now, self.pulses(1, 'X', 4) + [(6, 'PRESS Z'), (10, 'RELEASE Z')])
            self.ready_at = now + 11; self.phase = 'open_sound'
        if self.phase == 'open_sound' and now >= self.ready_at and not self.events:
            self.capture = 'sound-before' if self.change else 'sound-cold'
            self.phase = 'capture_before'
        if self.phase == 'capture_before' and self.capture in screens:
            self.capture = None
            if not self.change:
                self.phase = 'complete'
            else:
                # Speaker cursor EXIT7 -> VOLUME0; default12 increments to13.
                self.schedule(now, self.pulses(.5, 'X', 1) + [(2, 'PRESS Z'), (6, 'RELEASE Z')])
                self.ready_at = now + 7; self.phase = 'change_sound'
        if self.phase == 'change_sound' and now >= self.ready_at and not self.events:
            self.capture = 'sound-changed'; self.phase = 'capture_changed'
        if self.phase == 'capture_changed' and self.capture in screens:
            self.capture = None
            # Speaker cursor0 ->1 ->6 ->EXIT7. Returning preserves top cursor3.
            steps = self.pulses(.5, 'X', 3) + [(4, 'PRESS Z'), (8, 'RELEASE Z')]
            steps += self.pulses(10, 'X', 7) + [(19, 'PRESS Z')]
            self.schedule(now, steps); self.phase = 'leave_test'
        if self.phase == 'leave_test' and 'BB: retail warm reboot test=0' in data:
            commands.append('RELEASE Z'); self.events.clear(); self.phase = 'wait_attract'
        if self.phase == 'wait_attract':
            tail = data[data.rfind('BB: retail warm reboot test=0'):]
            self.reboot_flush = 'MC: backup ok ' in tail
            if re.search(r'RUN: wait=\d+ state=4 ', tail):
                self.phase = 'complete'
        return commands

    def result(self):
        return {'passed': self.done and (not self.change or self.reboot_flush),
                'phase': self.phase, 'changed': self.change, 'warm_exit_backup_commit': self.reboot_flush}


class TimeAttackSelection:
    """clFlowClass selects TA while normal cancel/B is held at confirmation."""
    def __init__(self):
        self.phase = 'waiting'
        self.capture = None

    @property
    def done(self):
        return self.phase == 'complete'

    @property
    def allow_confirm(self):
        return self.phase != 'hold'

    def update(self, state, screens):
        commands = []
        if self.phase == 'waiting' and state == 11:
            self.phase = 'hold'; self.capture = 'time-attack-mode'
            commands = ['RELEASE R', 'SET R 0', 'PRESS B']
        elif self.phase in ('hold', 'confirm'):
            if state != 11:
                if self.phase == 'hold':
                    raise RuntimeError('class selection advanced before time-attack capture')
                self.phase = 'complete'; self.capture = None; commands = ['RELEASE B']
            elif 'time-attack-mode' in screens:
                self.phase = 'confirm'
        return commands
