"""Bounded normal-controller pedal experiment. Reads telemetry; never writes RAM."""
import math
import re
import statistics
import struct


def input_samples(data):
    """Decode compact INPUT records, retaining one complete finite sample per VI."""
    samples = {}
    aliases = {'b': 'buttons', 'r': 'rawr', 'l': 'rawl',
               'or': 'originr', 'ol': 'originl', 'ov': 'originvalid'}
    for line in data.splitlines():
        if 'INPUT: ' not in line:
            continue
        fields = dict(re.findall(r'(\w+)=([0-9a-f]+)', line.split('INPUT: ', 1)[1]))
        for short, long in aliases.items():
            if short not in fields and long in fields:
                fields[short] = fields[long]
        try:
            row = {key: int(fields[key]) for key in ('w', 'r', 'l', 'or', 'ol', 'ov', 'assist')}
            row['b'] = int(fields['b'], 16)
            for key in ('steer', 'gas', 'brake', 'speed'):
                if len(fields[key]) != 8:
                    raise ValueError('float word must contain eight hex digits')
                row[key] = struct.unpack('>f', bytes.fromhex(fields[key]))[0]
                if not math.isfinite(row[key]):
                    raise ValueError('non-finite input sample')
            if any(not 0 <= row[key] <= 255 for key in ('r', 'l', 'or', 'ol')):
                raise ValueError('pad byte out of range')
            if row['ov'] not in (0, 1) or row['assist'] not in (0, 1):
                raise ValueError('invalid boolean')
        except (KeyError, ValueError, struct.error):
            continue
        samples[row['w']] = row
    return [samples[frame] for frame in sorted(samples)]


def legacy_pressure(raw):
    value = (raw << 8) | (255 if raw & 1 else 0)
    return min(1.0, max(0.0, (value - 0x800) / 0x4000))


class PedalDiagnostic:
    """Three180-VI stages. Medians use the final60 VI, not transition samples.

    Caller starts this only in a player race and keeps steering independently.
    ``done`` means all stages finished; ``passed`` also requires observed inputs.
    Speed is evidence only. No particular hardware speed is assumed or proven.
    """
    stage_frames = 180
    sample_frames = 60
    minimum_samples = 10

    def __init__(self, origin=0, mode='fixed'):
        if isinstance(origin, bool) or not isinstance(origin, int) or not 0 <= origin <= 70:
            raise ValueError('origin must be an integer from0 through70')
        if mode not in ('fixed', 'legacy'):
            raise ValueError('mode must be fixed or legacy')
        self.origin = origin
        self.mode = mode
        rest, full = origin + 26, min(255, origin + 180)
        self.stages = (('R full, L rest', full, rest),
                       ('R released, L rest', rest, rest),
                       ('R full, L zero', full, 0))
        self.results = []
        self.frame = None
        self._last_frame = -1

    @property
    def done(self):
        return len(self.results) == len(self.stages)

    @property
    def passed(self):
        return self.done and all(result['passed'] for result in self.results)

    def _commands(self, frame):
        self.frame = frame
        _, right, left = self.stages[len(self.results)]
        return ['RELEASE R', 'RELEASE L', f'SET R {right / 255:.6f}', f'SET L {left / 255:.6f}']

    def _result(self, rows, frame):
        name, right, left = self.stages[len(self.results)]
        medians = {key: statistics.median(row[key] for row in rows) if rows else None
                   for key in ('gas', 'brake', 'speed', 'r', 'l', 'or', 'ol')}
        expected = ((0.0 if len(self.results) == 1 else 1.0), 0.0)
        if self.mode == 'legacy':
            expected = (legacy_pressure(right), legacy_pressure(left))
        enough = len(rows) >= self.minimum_samples
        checks = {'ten final-window game samples': enough,
                  'game gas matches commanded stage': enough and abs(medians['gas'] - expected[0]) <= .03,
                  'game brake matches commanded stage': enough and abs(medians['brake'] - expected[1]) <= .03,
                  'raw right input observed': enough and (abs(medians['r'] - right) <= 1 or
                      (len(self.results) != 1 and right <= medians['r'] <= 255)),
                  'raw left input observed': enough and abs(medians['l'] - left) <= 1}
        if self.mode == 'fixed':
            checks['origin captured and matches experiment'] = enough and all(
                row['ov'] == 1 and row['or'] == self.origin and row['ol'] == self.origin for row in rows)
        return {'stage': name, 'mode': self.mode, 'configured_origin': self.origin,
                'start_frame': self.frame, 'scheduled_end_frame': self.frame + self.stage_frames,
                'completed_frame': frame, 'sample_count': len(rows),
                'sample_first_frame': rows[0]['w'] if rows else None,
                'sample_last_frame': rows[-1]['w'] if rows else None,
                'requested_raw_r': right, 'requested_raw_l': left,
                'expected_game_gas': expected[0], 'expected_game_brake': expected[1],
                'medians': medians, 'assist_active_samples': sum(row['assist'] for row in rows),
                'assist_values': sorted({row['assist'] for row in rows}),
                'checks': checks, 'passed': all(checks.values())}

    def update(self, data, frame):
        if frame < self._last_frame:
            raise ValueError('VI frame counter moved backwards')
        self._last_frame = frame
        if self.done:
            return []
        if self.frame is None:
            return self._commands(frame)
        end = self.frame + self.stage_frames
        if frame < end:
            return []
        rows = [row for row in input_samples(data) if end - self.sample_frames <= row['w'] <= end]
        if len(rows) < self.minimum_samples and frame < end + self.sample_frames:
            return []
        self.results.append(self._result(rows, frame))
        return [] if self.done else self._commands(frame)
