#!/usr/bin/env python3
"""Run a bounded retail-24-MiB port test without allocation tracing or frame recording."""
import argparse
import array
import hashlib
import json
import math
import os
import re
from pathlib import Path
import subprocess
import struct
import socket
import tempfile
import time
import wave

ROOT = Path(__file__).resolve().parents[1]


def analog_byte(target):
    """Nearest 8-bit pad value under Dolphin's LSB-extension rule."""
    return min(range(256), key=lambda v: (abs(((v << 8) | (255 if v & 1 else 0)) - target), abs(v - 128)))


def drive_commands(data, last_wait, origin=0):
    """Track-following controller inputs from read-only game telemetry."""
    observations = {}
    for line in data.splitlines()[-40:]:
        if 'DRIVE: ' in line or 'AXIS: ' in line:
            fields = dict(re.findall(r'(\w+)=([0-9a-f]+)', line.split('OSREPORT]:')[-1]))
            if 'w' not in fields:
                continue
            observations.setdefault(int(fields['w']), {}).update(fields)
    complete = [w for w, f in observations.items() if w > last_wait and all(
        k in f for k in ('x', 'z', 'tx', 'tz', 'm00', 'm02', 'm20', 'm22'))]
    if not complete:
        return None
    w = max(complete)
    fields = observations[w]
    def value(name):
        result = struct.unpack('>f', bytes.fromhex(fields[name]))[0]
        if not math.isfinite(result):
            raise RuntimeError('non-finite driving telemetry')
        return result
    dx, dz = -(value('tx') - value('x')), value('tz') - value('z')
    local_x = value('m00') * dx + value('m02') * dz
    local_z = value('m20') * dx + value('m22') * dz
    steer = max(-1.0, min(1.0, math.degrees(math.atan2(local_x, local_z)) / 13.0))
    gas = 1.0 - 0.5 * abs(steer)
    # clInputJAMMA.cpp: center32767/range20480; pedal center2048/range16384.
    axis = (analog_byte(32767 + steer * 20480) - 128) / 254 + 0.5
    trigger = min(255, origin + 30 + gas * 150) / 255
    lap = int(fields['lap'])
    if lap >= 0x80000000:
        lap -= 0x100000000  # PathEntry.lap starts at -1 before the start line.
    return {'frame': w, 'lap': lap, 'node': int(fields['node']),
            'goal': int(fields['goal']), 'required_laps': int(fields.get('expected', '3')), 'steer': steer, 'gas': gas,
            'commands': ['RELEASE R', f'SET MAIN {axis:.6f} 0.5', f'SET R {trigger:.6f}']}


def race_motion_evidence(data, driving):
    """Player race and movement. This alone cannot prove pedal response."""
    states = re.findall(r'RUN: wait=(\d+) state=(\d+) cup=\d+ round=\d+ start=(\d+) end=(\d+)', data)
    frame, state, started, ended = map(int, states[-1]) if states else (0, 0, 0, 0)
    if state == 44 and started == 1 and ended == 0:
        for row in reversed(states):
            f, s, a, e = map(int, row)
            if (s, a, e) != (44, 1, 0):
                break
            frame = f
    poses = []
    for row in re.findall(r'DRIVE: ([^\n]+)', data):
        fields = dict(re.findall(r'(\w+)=([0-9a-f]+)', row))
        if not all(k in fields for k in ('w', 'lap', 'node', 'goal', 'x', 'z')):
            continue
        if int(fields['w']) >= frame and 0 <= int(fields['lap']) < 0x80000000 and not int(fields['goal']):
            poses.append(fields)
    controls = [o for o in driving if o['frame'] >= frame and o['lap'] >= 0 and not o['goal']]
    steering = {c for o in controls for c in o['commands'] if c.startswith('SET MAIN ')}
    checks = {
        'active player race started': state == 44 and started == 1 and ended == 0,
        'native controller connected': 'PAD: connected=1 ' in data,
        'steering and throttle commands sent': len(steering) >= 2 and any(o['gas'] > 0 for o in controls),
        'kart moves through the track': len({(p['x'], p['z']) for p in poses}) >= 2 and len({p['node'] for p in poses}) >= 2,
    }
    return {'passed': all(checks.values()), 'checks': checks, 'frame': frame,
            'state': state, 'observations': len(poses), 'control_updates': len(controls)}


# Include trigger jitter below the origin-relative deadzone, analog travel and
# digital-only clicks. Each stage observes the GAME's converted input floats.
PEDAL_STAGES = (
    ('released', 26, 26, False, False, 0, 0),
    ('R half analog', 105, 26, False, False, .5, 0),
    ('R full analog', 180, 26, False, False, 1, 0),
    ('R digital click', 26, 26, True, False, 1, 0),
    ('R released', 26, 26, False, False, 0, 0),
    ('L half analog', 26, 105, False, False, 0, .5),
    ('L full analog', 26, 180, False, False, 0, 1),
    ('L digital click', 26, 26, False, True, 0, 1),
    ('L released', 26, 26, False, False, 0, 0),
)

# Double Dash layout: digital A gas and B brake. The arcade-form commands
# below pass through translate_layout() on their way to the pipe.
PEDAL_STAGES_DOUBLEDASH = (
    ('released', 26, 26, False, False, 0, 0),
    ('A pressed', 26, 26, True, False, 1, 0),
    ('A released', 26, 26, False, False, 0, 0),
    ('B pressed', 26, 26, False, True, 0, 1),
    ('B released', 26, 26, False, False, 0, 0),
)
LAYOUT_PEDAL_STAGES = {'arcade': PEDAL_STAGES, 'doubledash': PEDAL_STAGES_DOUBLEDASH}
# Pipe button that drives the game's D-pad Up (the coin button) in doubledash
# runs. The pipe's own D_UP stays reserved for the screenshot hotkey.
DOUBLEDASH_COIN_PIPE = 'D_DOWN'
DIGITAL_THRESHOLD = 60 / 255


def translate_layout(command, layout):
    """Map one arcade-layout runner command to the chosen controller layout."""
    if layout == 'arcade':
        return [command]
    words = command.split()
    button = {'R': 'A', 'L': 'B'}
    if len(words) == 2 and words[0] in ('PRESS', 'RELEASE') and words[1] in button:
        return [f'{words[0]} {button[words[1]]}']
    if len(words) == 3 and words[0] == 'SET' and words[1] in button:
        return [('PRESS ' if float(words[2]) >= DIGITAL_THRESHOLD else 'RELEASE ') + button[words[1]]]
    return [command]


class PedalProbe:
    def __init__(self, origin=0, stages=PEDAL_STAGES):
        self.origin = origin
        self.stages = stages
        self.frame = None
        self.results = []

    @property
    def passed(self):
        return len(self.results) == len(self.stages)

    def update(self, data, frame):
        if self.passed:
            return []
        if self.frame is not None:
            matches = re.findall(r'INPUT: w=(\d+).*? gas=([0-9a-f]{8}) brake=([0-9a-f]{8})', data)
            sample = matches[-1] if matches else None
            if sample and int(sample[0]) >= self.frame + 12:
                gas, brake = [struct.unpack('>f', bytes.fromhex(v))[0] for v in sample[1:]]
                stage = self.stages[len(self.results)]
                if all(math.isfinite(v) and abs(v - want) <= .03
                       for v, want in zip((gas, brake), stage[-2:])):
                    self.results.append({'stage': stage[0], 'frame': int(sample[0]),
                                         'gas': gas, 'brake': brake, 'passed': True})
                    self.frame = None
                elif frame >= self.frame + 120:
                    raise RuntimeError(f'pedal response failed: {stage[0]}, gas={gas}, brake={brake}')
            if self.frame is not None:
                return []
        if self.passed:
            return []
        _, right, left, r_click, l_click, _, _ = self.stages[len(self.results)]
        right, left = min(255, right + self.origin), min(255, left + self.origin)
        self.frame = frame
        return ['RELEASE R', 'RELEASE L', f'SET R {right / 255:.6f}',
                f'SET L {left / 255:.6f}'] + (['PRESS R'] if r_click else []) + (['PRESS L'] if l_click else [])


def race_smoke_evidence(data, driving, pedals=(), stages=PEDAL_STAGES):
    result = race_motion_evidence(data, driving)
    result['checks']['game throttle and brake respond to press and release'] = (
        [r.get('stage') for r in pedals] == [s[0] for s in stages] and
        all(r.get('passed') for r in pedals))
    result['pedals'] = list(pedals)
    result['passed'] = all(result['checks'].values())
    return result


def snapshot_audio(user, output):
    """Finalize a copied live WAV header; preserve every captured PCM byte."""
    evidence = []
    for source in (user / 'Dump/Audio').glob('*.wav'):
        with source.open('rb') as stream:
            raw = stream.read(source.stat().st_size)
        if raw[:4] != b'RIFF' or raw[8:12] != b'WAVE':
            raise RuntimeError('audio dump is not RIFF/WAVE')
        cursor = 12
        while cursor + 8 <= len(raw) and raw[cursor:cursor + 4] != b'data':
            cursor += 8 + struct.unpack_from('<I', raw, cursor + 4)[0]
            cursor += cursor & 1
        if cursor + 8 > len(raw):
            raise RuntimeError('audio dump has no PCM data chunk')
        fixed = bytearray(raw)
        struct.pack_into('<I', fixed, 4, len(fixed) - 8)
        struct.pack_into('<I', fixed, cursor + 4, len(fixed) - cursor - 8)
        target = output / ('attract-' + source.name)
        target.write_bytes(fixed)
        with wave.open(str(target)) as audio:
            if audio.getsampwidth() != 2:
                raise RuntimeError('expected 16-bit Dolphin PCM')
            samples = array.array('h', audio.readframes(audio.getnframes()))
            evidence.append({'source': str(source.relative_to(output)), 'copy': target.name,
                             'source_prefix_sha256': hashlib.sha256(raw).hexdigest(),
                             'copy_sha256': hashlib.sha256(fixed).hexdigest(),
                             'header_change': 'RIFF and data lengths finalized for captured prefix only',
                             'frames': audio.getnframes(), 'rate': audio.getframerate(),
                             'peak': max(map(abs, samples), default=0),
                             'nonzero_samples': sum(x != 0 for x in samples)})
    (output / 'audio-snapshot.json').write_text(json.dumps(evidence, indent=2) + '\n')
    return any('dspdump' in e['copy'] and e['nonzero_samples'] > 10000 for e in evidence)


def poison_bss(remote, layout, deadline, process):
    """Prove the entry loader clears nonzero RAM before starting the game."""
    def stopped_at(address):
        remote.send('c')
        while process.poll() is None and time.monotonic() < deadline:
            try:
                stop = remote.receive()
                break
            except socket.timeout:
                continue
        else:
            raise RuntimeError('entry-loader breakpoint timed out')
        if not stop.startswith(('T', 'S')) or int(remote.query('p40'), 16) != address:
            raise RuntimeError('entry-loader stopped at an unexpected instruction')

    start = 0x81760000 + layout['data_bytes']
    size = layout['bss_bytes']
    if not size or size > 0x40000:
        raise RuntimeError('invalid BSS poison range')
    first, last = layout['shim_bss_begin'], layout['shim_load_ready']
    remote.query('?')
    if remote.query(f'Z0,{first:x},4') != 'OK':
        raise RuntimeError('could not arm entry-loader breakpoint')
    stopped_at(first)
    for offset in range(0, size, 1024):
        length = min(1024, size - offset)
        address = start + offset
        if remote.query(f'M{address:x},{length:x}:' + 'a5' * length) != 'OK':
            raise RuntimeError('could not poison shim BSS')
        if remote.read(address, length) != b'\xa5' * length:
            raise RuntimeError('BSS poison write did not take effect')
    remote.query(f'z0,{first:x},4')
    if remote.query(f'Z0,{last:x},4') != 'OK':
        raise RuntimeError('could not arm loader-completion breakpoint')
    stopped_at(last)
    for offset in range(0, size, 1024):
        length = min(1024, size - offset)
        if remote.read(start + offset, length) != bytes(length):
            raise RuntimeError('entry loader left nonzero shim BSS')
    remote.query(f'z0,{last:x},4')
    remote.send('c')
    return {'passed': True, 'address': hex(start), 'bytes': size,
            'before': 'all 0xA5, verified through debugger',
            'after': 'all zero after loader stores and cache flush, verified through debugger'}


def snapshot_backup(remote, layout, output):
    """Read the emulator's RAM backup for an original-image reference profile."""
    address = layout['backup_address']
    if not 0x81760000 <= address <= 0x81760000 + layout['runtime_bytes'] - 0x10000:
        raise RuntimeError('backup snapshot lies outside the shim')
    # Stop at the native VI tail reached through our trampoline. This gives
    # a stable stopped CPU context; asynchronous Ctrl-C reads failed in the
    # captured attempts, so use the normal breakpoint path proven by BSS tests.
    breakpoint = 0x8025e944
    if remote.query(f'Z0,{breakpoint:x},4') != 'OK':
        raise RuntimeError('could not arm operator-backup snapshot breakpoint')
    stopped = remote.receive()
    if not stopped.startswith(('T', 'S')):
        raise RuntimeError('debugger did not stop for backup snapshot')
    data = b''.join(remote.read(address + i, 1024) for i in range(0, 0x10000, 1024))
    (output / 'backup-ram.bin').write_bytes(data)
    (output / 'backup-snapshot.json').write_text(json.dumps(
        {'address': hex(address), 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
         'source': 'emulated EXI backup after full startup; operator settings only'}, indent=2) + '\n')
    remote.query(f'z0,{breakpoint:x},4')
    remote.send('c')
    return True


def seed_backup(remote, image, layout, source, output):
    manifest = json.loads(image.with_suffix('.manifest.json').read_text())
    suffix = ('-doubledash' if manifest.get('controller_layout') == 'doubledash' else '') + ('-memcard' if manifest.get('memory_card') else '')
    # Both read functions are linked in all builds; take symbols for the actual layout.
    symbols_path = ROOT / 'build/shim' / ('shim' + suffix + '.symbols')
    if not 0x81760000 <= layout['backup_address'] <= 0x817a0000 - 0x10000:
        raise RuntimeError('backup seed lies outside the shim')
    symbols = {p[2]: int(p[0], 16) for line in symbols_path.read_text().splitlines() if len(p := line.split()) == 3}
    addresses = [symbols['shim_exi_read_reg'], symbols['shim_exi_read_block']]
    for address in addresses:
        if remote.query(f'Z0,{address:x},4') != 'OK':
            raise RuntimeError('could not arm first backup-read breakpoint')
    remote.send('c')
    if not remote.receive().startswith(('T', 'S')):
        raise RuntimeError('first backup read did not stop')
    payload = source.read_bytes()
    base = layout['backup_address']
    for offset in range(0, len(payload), 1024):
        chunk = payload[offset:offset + 1024]
        if remote.query(f'M{base + offset:x},{len(chunk):x}:' + chunk.hex()) != 'OK':
            raise RuntimeError('operator backup seed failed')
        if remote.read(base + offset, len(chunk)) != chunk:
            raise RuntimeError('operator backup seed readback differs')
    for address in addresses:
        remote.query(f'z0,{address:x},4')
    (output / 'backup-seed.json').write_text(json.dumps({'sha256': hashlib.sha256(payload).hexdigest(), 'address': hex(base), 'bytes': len(payload), 'scope': 'shim operator backup only, before first read'}) + '\n')
    remote.send('c')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', required=True)
    parser.add_argument('--seconds', type=int, default=30)
    parser.add_argument('--image', type=Path, default=ROOT / 'dist/gp2-gc.iso')
    parser.add_argument('--poison-bss', action='store_true', help='verify loader zeroing against nonzero emulated RAM')
    parser.add_argument('--pipe', action='store_true', help='map a retail controller to user/Pipes/port')
    parser.add_argument('--script', type=Path, help='JSON list of {seconds, command} pipe events')
    parser.add_argument('--dump-audio', action='store_true')
    parser.add_argument('--snapshot-audio-at', type=float, help='save a live PCM prefix before a warm restart')
    parser.add_argument('--video-backend', choices=('Metal', 'Null'), help='Null is for CPU/audio checks only')
    parser.add_argument('--drive', action='store_true', help='drive through the normal controller from read-only track telemetry')
    parser.add_argument('--backup-snapshot', action='store_true', help='export RAM operator settings for the unpatched reference')
    parser.add_argument('--idle-seconds', type=int, help='MC5: no-input attract interval, measured by host and native clocks')
    parser.add_argument('--operator-volume', choices=('change', 'check'), help='MC5: normal test-menu volume change or cold check')
    parser.add_argument('--menus', action='store_true', help='pulse gas to confirm default menu choices after attract starts')
    parser.add_argument('--menu-coin', action='store_true', help='send one virtual coin before menu pulses for reference parity')
    parser.add_argument('--finish-race', action='store_true', help='require three laps, a goal and a captured results screen, then exit')
    parser.add_argument('--memcard', type=Path, help='raw memory card in slot A')
    parser.add_argument('--memcard-b', type=Path, help='raw memory card in slot B')
    parser.add_argument('--card', choices=('create', 'load'), help='script the optional card flow through normal controller inputs')
    parser.add_argument('--card-five-games', action='store_true', help='MC2: finish five separate games on one RAM card')
    parser.add_argument('--backup-seed', type=Path, help='seed only the shim operator backup before its first read')
    parser.add_argument('--rtc', type=int, help='fixed Unix clock for seeded-backup tests')
    parser.add_argument('--card-commit', action='store_true', help='finish one race and require its durable memory-card commit')
    parser.add_argument('--card-backup', action='store_true', help='MC5: also wait for the subsequent operator-backup commit')
    parser.add_argument('--time-attack', action='store_true', help='select TA through normal held-B class-screen confirmation')
    parser.add_argument('--card-session', action='store_true', help='MC1: after the race, verify eject, another game, test-menu restart and RAM-card reload')
    parser.add_argument('--race-smoke', action='store_true', help='stop after a player race starts with steering/throttle and kart movement')
    parser.add_argument('--trigger-origin', type=int, choices=range(71), metavar='0..70',
                        help='simulate a stored trigger origin through Dolphin\'s X+Y+Start controller command')
    parser.add_argument('--pedal-diagnostic', choices=('fixed', 'legacy'),
                        help='measure game pedals and speed with a simulated released-trigger offset')
    parser.add_argument('--layout', choices=('arcade', 'doubledash'), default='arcade',
                        help='controller layout built into --image; translates runner inputs')
    parser.add_argument('--expect', action='append', default=[], help='required log substring; repeat as needed')
    parser.add_argument('--expect-fault', choices=('cpu', 'board'), help='verify and capture an intentional terminal panel')
    args = parser.parse_args()
    for raw_card in (args.memcard, args.memcard_b):
        if raw_card is None:
            continue
        if not raw_card.is_file() or raw_card.stat().st_size not in tuple(n * 131072 for n in (4, 8, 16, 32, 64, 128)):
            parser.error('memory card must be an existing raw image of a supported size')
        if raw_card.samefile(ROOT / 'private/GGPE02.iso') or raw_card.resolve().is_relative_to((ROOT / 'refs').resolve()):
            parser.error('source image and reference files are read-only')
    if args.card:
        args.menus = True
    if args.card_commit and (not (args.card and args.finish_race) or args.card_session or args.card_five_games):
        parser.error('--card-commit requires --card create|load --finish-race without another session')
    if args.card_backup and not (args.card_commit and (args.memcard or args.memcard_b)):
        parser.error('--card-backup requires --card-commit and a raw memory card')
    if args.time_attack and not (args.card and (args.finish_race or args.race_smoke)):
        parser.error('--time-attack requires a card flow and race smoke or finish')
    if args.card_five_games and (not (args.card == 'create' and args.finish_race) or args.card_session):
        parser.error('--card-five-games requires --card create --finish-race without --card-session')
    if args.backup_seed and len(args.backup_seed.read_bytes()) != 65536:
        parser.error('--backup-seed needs a full 64 KiB operator image')
    if args.card_session and not (args.card == 'create' and args.finish_race):
        parser.error('--card-session requires --card create --finish-race')
    if args.race_smoke and args.finish_race:
        parser.error('choose the race-start check or full race, not both')
    if args.race_smoke:
        args.drive = args.menus = True
    if args.pedal_diagnostic:
        if args.race_smoke or args.finish_race:
            parser.error('the pedal diagnostic is a separate bounded race check')
        args.drive = args.menus = True
    if args.trigger_origin is not None:
        args.pipe = True
        if args.layout != 'arcade':
            parser.error('trigger-origin checks apply to the arcade layout only')
    if args.pedal_diagnostic and args.layout != 'arcade':
        parser.error('the pedal diagnostic applies to the arcade layout only')
    if args.expect_fault:
        args.pipe = True
    if args.finish_race:
        args.drive = True
    if args.script or args.drive or args.menus:
        args.pipe = True
    if args.operator_volume:
        if args.card or args.script or args.drive or args.menus or args.expect_fault or args.backup_seed:
            parser.error('--operator-volume is a separate normal-pad service session')
        args.pipe = True
    if args.idle_seconds is not None:
        if args.idle_seconds <= 0 or args.seconds < args.idle_seconds + 120:
            parser.error('--idle-seconds needs a positive interval plus at least120seconds startup allowance')
        if args.pipe or args.backup_snapshot or args.expect_fault or args.backup_seed:
            parser.error('--idle-seconds requires an idle controller and no debugger')
    if args.menu_coin and not args.menus:
        parser.error('--menu-coin requires --menus')
    if args.snapshot_audio_at is not None:
        args.dump_audio = True
        if args.snapshot_audio_at <= 0 or args.snapshot_audio_at >= args.seconds:
            parser.error('audio snapshot must fall within the run')
    events = json.loads(args.script.read_text()) if args.script else []
    if any(not isinstance(e['seconds'], (int, float)) or e['seconds'] < 0 or
           not isinstance(e['command'], str) or '\n' in e['command'] for e in events):
        parser.error('invalid pipe script event')
    events.sort(key=lambda e: e['seconds'])
    if Path(args.name).name != args.name or args.name in ('.', '..') or args.seconds <= 0:
        parser.error('use a single directory name and positive timeout')
    output = ROOT / 'build/evidence/port' / args.name
    output.mkdir(parents=True, exist_ok=False)
    runner_source = Path(__file__).read_bytes()
    (output / 'runner.py').write_bytes(runner_source)
    user = output / 'user'
    config = user / 'Config'
    config.mkdir(parents=True)
    (config / 'Dolphin.ini').write_text('[Analytics]\nEnabled = False\nPermissionAsked = True\n')
    if args.idle_seconds is not None:
        # A missing pad INI installs live keyboard defaults. An explicitly
        # nonexistent device keeps the emulated pad neutral even while the
        # operator uses their keyboard or other tests send normal pad inputs.
        (config / 'GCPadNew.ini').write_text('[GCPad1]\nDevice = Idle/0/Unmapped\n')
    pipe_fd = None
    if args.pipe:
        pipe = user / 'Pipes/port'
        pipe.parent.mkdir()
        os.mkfifo(pipe)
        mappings = {f'Buttons/{b}': f'Button {b.upper()}' for b in ('A', 'B', 'X', 'Y', 'Z', 'Start')}
        if args.layout == 'doubledash':
            mappings['D-Pad/Up'] = f'Button {DOUBLEDASH_COIN_PIPE}'
        mappings.update({'Triggers/L': 'Button L', 'Triggers/R': 'Button R',
                         'Triggers/L-Analog': 'Axis L +', 'Triggers/R-Analog': 'Axis R +',
                         'Main Stick/Left': 'Axis MAIN X -', 'Main Stick/Right': 'Axis MAIN X +',
                         'Main Stick/Up': 'Axis MAIN Y +', 'Main Stick/Down': 'Axis MAIN Y -'})
        (config / 'GCPadNew.ini').write_text('[GCPad1]\nDevice = Pipe/0/port\n' +
            ''.join(f'{k} = `{v}`\n' for k, v in mappings.items()))
        # Pinned Dolphin HotkeyManager.cpp: General/Take Screenshot.
        # This virtual button is not mapped to any game control.
        (config / 'Hotkeys.ini').write_text(
            '[Hotkeys]\nDevice = Pipe/0/port\nGeneral/Take Screenshot = `Button D_UP`\n')
        (output / 'script.json').write_text(json.dumps(events, indent=2) + '\n')
    (config / 'Logger.ini').write_text(
        '[Options]\nWriteToFile = True\nWriteToConsole = False\nVerbosity = ' + ('5' if args.expect_fault else '4') + '\n'
        '[Logs]\nBOOT = True\nCORE = True\nMI = True\nOSREPORT = True\nOSREPORT_HLE = True\n' +
        ('VIDEOINTERFACE = True\nVIDEO = True\n' if args.expect_fault else ''))
    command = ['/Applications/Dolphin.app/Contents/MacOS/Dolphin', '-u', str(user),
               '-b', '-e', str(args.image.resolve())]
    if args.expect_fault:
        # Present.cpp skips frame dumping for duplicate XFBs. A CPU fault
        # panel is static, so keep presenting it for the screenshot request.
        command.extend(['-C', 'Graphics.Hacks.SkipDuplicateXFBs=False', '-C', 'Graphics.Hacks.ImmediateXFBEnable=False',
                        '-C', 'Graphics.Hacks.XFBToTextureEnable=False',
                        '-C', 'Graphics.Hacks.DeferEFBCopies=False'])
    if args.video_backend:
        command.extend(['-v', args.video_backend])
    settings = {'Core.SIDevice0': '6', 'Core.SerialPort1': '255', 'Core.SlotA': '255',
                'Core.SlotB': '255', 'Core.MMU': 'True', 'Core.RAMOverrideEnable': 'True',
                'Core.MEM1Size': '25165824', 'Core.EnableCheats': 'False',
                'Interface.UsePanicHandlers': 'False', 'Interface.ConfirmStop': 'False'}
    for slot, raw_card in (('A', args.memcard), ('B', args.memcard_b)):
        if raw_card:
            # 2609b GetMemcardPath always inserts/replaces the game's region.
            # Use aliases in this owned profile, never rename the requested file.
            prefix = user / 'GC' / ('slot-' + slot)
            prefix.parent.mkdir(parents=True, exist_ok=True)
            aliases = []
            for region in ('USA', 'JAP', 'EUR', 'DEV'):
                alias = prefix.with_name(prefix.name + '.' + region + '.raw')
                alias.symlink_to(raw_card.resolve())
                aliases.append(str(alias))
            (output / ('memcard-' + slot + '.json')).write_text(json.dumps(
                {'requested': str(raw_card.resolve()), 'aliases': aliases,
                 'sha256_before': hashlib.sha256(raw_card.read_bytes()).hexdigest()}, indent=2) + '\n')
            settings['Core.Slot' + slot] = '1'  # EXIDeviceType::MemoryCard
            settings['Core.MemoryCardSize'] = '-1'  # no size suffix in canonical path
            settings['Core.Memcard' + slot + 'Path'] = str(prefix) + '.raw'
    if args.rtc is not None:
        settings['Core.EnableCustomRTC'] = 'True'
        settings['Core.CustomRTCValue'] = str(args.rtc)
    settings['Input.BackgroundInput'] = 'True'
    settings['Display.Fullscreen'] = 'False'
    if args.card:
        settings['Display.RenderWindowAutoSize'] = 'True'
    settings['General.HotkeysRequireFocus'] = 'False'
    if args.dump_audio:
        settings['DSP.DumpAudio'] = 'True'
    for key, value in settings.items():
        command.extend(['-C', f'Dolphin.{key}={value}'])
    required = ['(GGPE02)', 'gp2-gc ', 'Memory 24 MB',
                'Arena : 0x806ecbe0 - 0x81760000'] + args.expect
    (output / 'command.json').write_text(json.dumps(command, indent=2) + '\n')
    logfile = user / 'Logs/dolphin.log'
    data = ''
    remote = None
    debug_error = None
    debug_result = None
    audio_result = None
    backup_result = False
    backup_resumed_at = None
    last_drive_wait = 0
    driving = []
    origin = args.trigger_origin or 0
    origin_started = False
    origin_ready = args.trigger_origin is None
    pedal_stages = LAYOUT_PEDAL_STAGES[args.layout]
    pedal_probe = PedalProbe(origin, pedal_stages)

    def write(fd, payload):
        text = payload.decode()
        lines = [t for line in text.splitlines() for t in translate_layout(line, args.layout)]
        return os.write(fd, ('\n'.join(lines) + '\n').encode())
    diagnostic = None
    if args.pedal_diagnostic:
        from pedal_diagnostic import PedalDiagnostic
        diagnostic = PedalDiagnostic(origin=origin, mode=args.pedal_diagnostic)
    menu_started = False
    menu_next = 0.0
    menu_release = None
    race_goal = None
    result_state = None
    result_ready_at = None
    result_capture_at = None
    result_capture_released = False
    result_screenshot = None
    screenshot_log_end = None
    post_capture_heap = False
    fault_ready_at = None
    fault_screenshot = None
    fault_dumped = False
    fault_symbols = {}
    card_screens = {}
    card_capture = None
    card_session = None
    ta_selection = None
    if args.time_attack:
        from backup_session import TimeAttackSelection
        ta_selection = TimeAttackSelection()
        (output / 'backup_session.py').write_bytes((ROOT / 'tools/backup_session.py').read_bytes())
    if args.operator_volume:
        from backup_session import OperatorVolumeSession
        card_session = OperatorVolumeSession(args.operator_volume == 'change')
        (output / 'backup_session.py').write_bytes((ROOT / 'tools/backup_session.py').read_bytes())
    idle_observation = None
    if args.idle_seconds is not None:
        from backup_session import IdleBackupObservation
        idle_observation = IdleBackupObservation(args.idle_seconds)
        (output / 'backup_session.py').write_bytes((ROOT / 'tools/backup_session.py').read_bytes())
    if args.card_session or args.card_five_games or args.card_commit:
        (output / 'card_session.py').write_bytes((ROOT / 'tools/card_session.py').read_bytes())
    if args.card_session:
        from card_session import CardRamSession
        card_session = CardRamSession()
    if args.card_commit:
        from card_session import CardCommitSession
        card_session = CardCommitSession(wait_backup=args.card_backup, capture_results=args.time_attack)
    if args.card_five_games:
        from card_session import CardFiveGames
        card_session = CardFiveGames()
    with tempfile.TemporaryDirectory(prefix='gp2-port-') as temporary, (output / 'console.log').open('w') as console:
        if args.poison_bss or args.backup_snapshot or args.expect_fault or args.backup_seed:
            command.extend(['-C', 'Dolphin.Interface.DebugModeEnabled=True',
                            '-C', f'Dolphin.General.GDBSocket={temporary}/debug.sock'])
            (output / 'command.json').write_text(json.dumps(command, indent=2) + '\n')
        process = subprocess.Popen(command, stdout=console, stderr=subprocess.STDOUT)
        began = time.monotonic()
        deadline = began + args.seconds
        sent = []
        try:
            if args.poison_bss or args.backup_snapshot or args.expect_fault or args.backup_seed:
                from dolphin_g0 import Remote
                manifest = json.loads(args.image.with_suffix('.manifest.json').read_text())
                variant = ('doubledash-' if manifest.get('controller_layout') == 'doubledash' else '') + 'memcard' if manifest.get('memory_card') else manifest.get('controller_layout', 'arcade')
                layout = (manifest['compiler_build'] if variant == 'arcade' else manifest['compiler_build'][variant])['layout']
                remote = Remote(f'{temporary}/debug.sock', deadline, process)
                if args.poison_bss:
                    debug_result = poison_bss(remote, layout, deadline, process)
                else:
                    remote.query('?')
                    if args.expect_fault:
                        fault_symbols = {p[2]: int(p[0], 16) for line in (ROOT / 'build/shim/shim.symbols').read_text().splitlines()
                                         if len(p := line.split()) == 3}
                        address = fault_symbols['shim_panel_stopped']
                        if remote.query(f'Z0,{address:x},4') != 'OK':
                            raise RuntimeError('could not arm terminal panel breakpoint')
                    if args.backup_seed:
                        seed_backup(remote, args.image, layout, args.backup_seed, output)
                    else:
                        remote.send('c')
            while process.poll() is None and time.monotonic() < deadline:
                if args.snapshot_audio_at is not None and audio_result is None and time.monotonic() - began >= args.snapshot_audio_at:
                    audio_result = snapshot_audio(user, output)
                if args.pipe and pipe_fd is None:
                    try:
                        pipe_fd = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
                    except OSError as exc:
                        if exc.errno != 6:  # ENXIO: Dolphin has not opened its reader yet.
                            raise
                while pipe_fd is not None and events and time.monotonic() - began >= events[0]['seconds']:
                    event = events.pop(0)
                    write(pipe_fd, (event['command'] + '\n').encode())
                    sent.append({'seconds': time.monotonic() - began, 'command': event['command']})
                if logfile.exists():
                    data = logfile.read_text(errors='replace')
                    if args.backup_snapshot and not backup_result and re.search(r'RUN: .* state=4 ', data):
                        backup_result = snapshot_backup(remote, layout, output)
                        backup_resumed_at = time.monotonic()
                    states = re.findall(r'RUN: wait=(\d+) state=(\d+)', data[-65536:])
                    frame, state = map(int, states[-1]) if states else (0, 0)
                    now = time.monotonic()
                    if idle_observation and idle_observation.update(data, now):
                        break
                    if card_session and pipe_fd is not None:
                        for text in card_session.update(data, now, race_goal is not None, card_screens):
                            write(pipe_fd, (text + '\n').encode())
                            sent.append({'seconds': now - began, 'frame': frame,
                                         'command': text, 'card_session_phase': card_session.phase})
                        if card_session.done and (not args.card_commit or post_capture_heap):
                            break
                    if ta_selection and pipe_fd is not None:
                        commands = ta_selection.update(state, card_screens)
                        for text in commands:
                            write(pipe_fd, (text + '\n').encode())
                            sent.append({'seconds': now - began, 'frame': frame, 'state': state,
                                         'command': text, 'time_attack_phase': ta_selection.phase})
                        if 'RELEASE R' in commands:
                            menu_release = None
                        if card_session and not ta_selection.done:
                            card_session.capture = ta_selection.capture
                    if args.card or args.operator_volume:
                        if card_capture:
                            label, requested, previous, pressed = card_capture
                            if pressed is None and now - requested >= (4 if label.startswith('card-check') else 1.5):
                                write(pipe_fd, b'PRESS D_UP\n')
                                pressed = now
                                card_capture = (label, requested, previous, pressed)
                            if pressed is not None and now - pressed >= 0.25:
                                write(pipe_fd, b'RELEASE D_UP\n')
                                for capture in sorted((user / 'ScreenShots').rglob('*.png')):
                                    if capture in previous:
                                        continue
                                    png = capture.read_bytes()
                                    if (len(png) >= 32 and png[:8] == b'\x89PNG\r\n\x1a\n' and
                                        png.endswith(b'IEND\xaeB`\x82') and
                                        struct.unpack('>I', png[16:20])[0] >= 320):
                                        target = output / f'{"card" if args.card else "operator"}-{label}.png'
                                        target.write_bytes(png)
                                        card_screens[label] = target.name
                                        card_capture = None
                                        break
                            if card_capture and now - requested > 10:
                                raise RuntimeError(f'Dolphin did not finish the {label} screenshot')
                        flow = re.findall(r'CARD FLOW: wait=(\d+) stage=(\d+) page=(\d+)', data)
                        if flow and state == 9 and pipe_fd is not None:
                            card_wait, stage, page = map(int, flow[-1])
                            label = 'name-entry' if stage == 2 else 'card-check' if stage == 3 else None
                            if label and card_session:
                                label = card_session.label(label)
                            if label and label not in card_screens and card_capture is None:
                                previous = set((user / 'ScreenShots').rglob('*.png'))
                                card_capture = (label, now, previous, None)
                        requested_capture = ta_selection.capture if ta_selection and ta_selection.capture else card_session.capture if card_session else None
                        if (requested_capture and
                            requested_capture not in card_screens and card_capture is None):
                            previous = set((user / 'ScreenShots').rglob('*.png'))
                            card_capture = (requested_capture, now, previous, None)
                    if not origin_ready and pipe_fd is not None:
                        if not origin_started:
                            commands = [f'SET R {origin / 255:.6f}', f'SET L {origin / 255:.6f}',
                                        'PRESS X', 'PRESS Y', 'PRESS START']
                            write(pipe_fd, ('\n'.join(commands) + '\n').encode())
                            sent.extend({'seconds': now - began, 'command': c} for c in commands)
                            origin_started = True
                        if f'PAD ORIGIN: left={origin} right={origin} valid=1' in data:
                            commands = ['RELEASE X', 'RELEASE Y', 'RELEASE START']
                            write(pipe_fd, ('\n'.join(commands) + '\n').encode())
                            sent.extend({'seconds': now - began, 'command': c} for c in commands)
                            origin_ready = True
                    if (args.menus and origin_ready and pipe_fd is not None and
                        (card_session is None or card_session.allow_menus)):
                        if menu_release is not None and now >= menu_release[0]:
                            cmd = 'RELEASE ' + menu_release[1]
                            write(pipe_fd, (cmd + '\n').encode())
                            sent.append({'seconds': now - began, 'frame': frame, 'state': state, 'command': cmd})
                            menu_release = None
                        if not menu_started and state == 4:
                            menu_started = True
                            if args.menu_coin:
                                coin = 'Y' if args.layout == 'arcade' else DOUBLEDASH_COIN_PIPE
                                write(pipe_fd, f'PRESS {coin}\n'.encode())
                                sent.append({'seconds': now - began, 'frame': frame, 'state': state, 'command': f'PRESS {coin}'})
                                menu_release = (now + 0.25, coin)
                                menu_next = now + 1
                        if (menu_started and menu_release is None and now >= menu_next and
                            state in {2,4,9,11,13,15,19,21,23,25,27,37,38} and
                            (not ta_selection or ta_selection.allow_confirm) and
                            (not last_drive_wait or (card_session and card_session.allow_menus)) and
                            card_capture is None):
                            write(pipe_fd, b'PRESS R\n')
                            sent.append({'seconds': now - began, 'frame': frame, 'state': state, 'command': 'PRESS R'})
                            menu_release = (now + 0.25, 'R')
                            menu_next = now + 2
                    if (args.drive and origin_ready and pipe_fd is not None and
                        (card_session is None or card_session.allow_drive)):
                        observation = drive_commands(data, last_drive_wait, origin)
                        if observation:
                            last_drive_wait = observation['frame']
                            if observation['goal'] and observation['lap'] >= observation['required_laps']:
                                race_goal = observation
                                observation['commands'] = ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
                            if args.race_smoke and (pedal_probe.frame is not None or pedal_probe.results or
                                                  race_motion_evidence(data, driving)['passed']):
                                observation['commands'] = pedal_probe.update(data, last_drive_wait)
                                observation['pedal_probe'] = True
                            if diagnostic and (observation['lap'] >= 0 or diagnostic.frame is not None):
                                steering = [c for c in observation['commands'] if c.startswith('SET MAIN ')]
                                observation['commands'] = steering + diagnostic.update(data, last_drive_wait)
                            for command_text in observation['commands']:
                                write(pipe_fd, (command_text + '\n').encode())
                                sent.append({'seconds': time.monotonic() - began,
                                             'frame': last_drive_wait, 'command': command_text})
                            driving.append(observation)
                    if diagnostic and diagnostic.done:
                        break
                    if args.race_smoke and race_smoke_evidence(data, driving, pedal_probe.results, pedal_stages)['passed']:
                        if result_capture_at is None:
                            write(pipe_fd, b'PRESS D_UP\n')
                            result_capture_at = now
                        if now - result_capture_at >= 0.25:
                            write(pipe_fd, b'RELEASE D_UP\n')
                            captures = [p for p in (user / 'ScreenShots').rglob('*.png')
                                        if p.stat().st_mtime >= time.time() - (now - result_capture_at) - 0.1]
                            if captures:
                                result_screenshot = str(max(captures, key=lambda p: p.stat().st_mtime).relative_to(output))
                                break
                    # clResult keeps sync state45; 46/47 are not a reliable
                    # results identifier. The guarded factory hook observes
                    # the real result scene without changing its behavior.
                    if args.finish_race and race_goal and not post_capture_heap and 'RESULT: scene created ' in data:
                        if result_ready_at is None:
                            result_ready_at = now + 3.0
                            result_state = state
                        if now >= result_ready_at and result_capture_at is None:
                            write(pipe_fd, b'PRESS D_UP\n')
                            result_capture_at = now
                        if result_capture_at is not None and now - result_capture_at >= 0.25:
                            if not result_capture_released:
                                write(pipe_fd, b'RELEASE D_UP\n')
                                result_capture_released = True
                            captures = list((user / 'ScreenShots').rglob('*.png'))
                            captures = [p for p in captures if p.stat().st_mtime >= time.time() - (now - result_capture_at) - 0.1]
                            if captures and result_screenshot is None:
                                result_screenshot = str(max(captures, key=lambda p: p.stat().st_mtime).relative_to(output))
                                screenshot_log_end = len(data)
                            # The exact counter lives in the shim. Require a
                            # report after the saved results frame, so late
                            # results allocations cannot fall outside evidence.
                            if (screenshot_log_end is not None and 'HEAP: ' in data[screenshot_log_end:] and
                                (not args.card or 'CARD: write 69 crc=' in data)):
                                post_capture_heap = True
                                if card_session is None:
                                    break
                    if args.expect_fault and 'PANEL: ready ' in data:
                        if not fault_dumped:
                            stop = remote.receive()
                            if not stop.startswith(('T', 'S')):
                                raise RuntimeError('terminal panel breakpoint not reached')
                            raw = b''.join(remote.read(0x81600000 + i, min(1024, 640 * 480 * 2 - i))
                                           for i in range(0, 640 * 480 * 2, 1024))
                            (output / 'framebuffer.yuyv').write_bytes(raw)
                            registers = struct.unpack('>38I', remote.read(fault_symbols['shim_panel_registers'], 152))
                            logs = remote.read(fault_symbols['saved_lines'], 20 * 128)
                            (output / 'panel-memory.json').write_text(json.dumps(
                                {'registers': [f'{v:08x}' for v in registers],
                                 'logs': [logs[i:i+128].split(b'\0')[0].decode('ascii', errors='replace')
                                          for i in range(0, len(logs), 128)],
                                 'chroma_values': sorted(set(raw[1::2])),
                                 'luma_values': sorted(set(raw[::2]))}, indent=2) + '\n')
                            address = fault_symbols['shim_panel_stopped']
                            remote.query(f'z0,{address:x},4')
                            remote.send('c')
                            fault_dumped = True
                        if fault_ready_at is None:
                            fault_ready_at = now
                        if now - fault_ready_at >= 1 and fault_screenshot is None:
                            write(pipe_fd, b'PRESS D_UP\n')
                            fault_screenshot = ''
                        if now - fault_ready_at >= 2:
                            captures = [p for p in (user / 'ScreenShots').rglob('*.png')
                                        if p.stat().st_mtime >= time.time() - (now - fault_ready_at) - 0.1]
                            if captures:
                                write(pipe_fd, b'RELEASE D_UP\n')
                                fault_screenshot = str(max(captures, key=lambda p: p.stat().st_mtime).relative_to(output))
                                break
                        # CPU-only static screens emit no GX frame-end event.
                        # FrameDumper.cpp flushes their pending readback on stop.
                        if now - fault_ready_at >= 4:
                            write(pipe_fd, b'RELEASE D_UP\n')
                            break
                    if (args.expect and not args.expect_fault and not args.race_smoke and all(token in data for token in required) and
                        (backup_resumed_at is None or time.monotonic() - backup_resumed_at >= 0.5)):
                        break
                time.sleep(0.1)
        except (OSError, RuntimeError, EOFError) as exc:
            debug_error = str(exc)
            (output / 'runner-error.txt').write_text(debug_error + '\n')
        finally:
            if remote and process.poll() is None:
                # Let Qt process the queued paused/running notifications before
                # tearing down the presenter (RenderWidget.cpp:60,585).
                try:
                    remote.send('c')
                    time.sleep(0.5)
                except OSError:
                    pass
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
            if remote:
                remote.sock.close()
            if pipe_fd is not None:
                os.close(pipe_fd)
            if args.pipe:
                (output / 'inputs.json').write_text(json.dumps(sent, indent=2) + '\n')
            if args.drive:
                (output / 'driving.json').write_text(json.dumps(driving, indent=2) + '\n')
    if logfile.exists():
        data = logfile.read_text(errors='replace')
    (output / 'dolphin.log').write_text(data)
    checks = {token: token in data for token in required}
    with args.image.open('rb') as image:
        image.seek(0x424)
        fst_offset, fst_size = struct.unpack('>II', image.read(8))
        image.seek(fst_offset)
        fst = image.read(fst_size)
    count = struct.unpack_from('>I', fst, 8)[0]
    names = fst[count * 12:]
    file_names = [names[struct.unpack_from('>I', fst, i * 12)[0] & 0xffffff:].split(b'\0')[0]
                  for i in range(1, count) if fst[i * 12] == 0]
    checks['retail volume metadata (boot.gc present, boot.id absent)'] = (
        b'boot.gc' in file_names and b'boot.id' not in file_names)
    checks['no unhandled command'] = 'UNHANDLED:' not in data or args.expect_fault == 'board'
    checks['no SDK exception'] = 'Unhandled Exception' not in data or args.expect_fault == 'cpu'
    checks['no reported test or allocation failure'] = 'FAIL:' not in data
    checks['Dolphin exited cleanly'] = process.returncode == 0
    checks['runner completed without error'] = debug_error is None
    if args.trigger_origin is not None:
        checks['stored trigger origin read through normal controller protocol'] = origin_ready
    if diagnostic:
        checks['controlled pedal diagnostic completed'] = diagnostic.passed
        (output / 'pedal-diagnostic.json').write_text(json.dumps(
            {'origin': origin, 'mode': args.pedal_diagnostic,
             'passed': diagnostic.passed, 'results': diagnostic.results}, indent=2) + '\n')
    if args.expect_fault:
        if fault_ready_at is not None:
            captures = [p for p in (user / 'ScreenShots').rglob('*.png')
                        if p.stat().st_mtime >= time.time() - (time.monotonic() - fault_ready_at) - 0.1]
            if captures:
                fault_screenshot = str(max(captures, key=lambda p: p.stat().st_mtime).relative_to(output))
        panel = re.search(r'PANEL: ready cpu=(\d) pc=([0-9a-f]+) dar=([0-9a-f]+) logs=(\d+) retraces=(\d+)', data)
        checks['expected terminal fault panel captured'] = bool(panel and fault_screenshot and
            int(panel[1]) == (args.expect_fault == 'cpu') and int(panel[4]) == 20 and int(panel[5]) >= 2)
        memory_path = output / 'panel-memory.json'
        memory = json.loads(memory_path.read_text()) if memory_path.exists() else {}
        regs = memory.get('registers', [])
        saved = memory.get('logs', [])
        checks['fault framebuffer preserves chroma and binary luma'] = (
            memory.get('chroma_values') == [128] and memory.get('luma_values') == [16, 235])
        checks['fault snapshot retains the last 20 complete log lines'] = (
            len(saved) == 20 and (
                saved == [f'FAULT TEST LOG {i:02d}' for i in range(7, 25)] + ['Unhandled Exception 2', '']
                if args.expect_fault == 'cpu' else
                saved == [f'FAULT TEST LOG {i:02d}' for i in range(6, 25)] +
                         ['UNHANDLED: BB SI opcode value=0000007f']))
        if args.expect_fault == 'cpu':
            checks['CPU fault preserves saved register markers and actual fault PC'] = (
                len(regs) == 38 and regs[14] == '14141414' and regs[15] == '15151515' and
                regs[31] == '31313131' and int(regs[36], 16) == fault_symbols.get('shim_panel_test_fault_pc'))
            checks['actual CPU DSI reached SDK fatal path'] = bool(panel and panel[3] == '90001234' and 'Unhandled Exception' in data)
        else:
            checks['board failure snapshot preserves command argument'] = len(regs) == 38 and regs[4] == '0000007f'
            checks['actual unsupported SI command reached terminal panel'] = 'UNHANDLED: BB SI opcode value=0000007f' in data
        (output / 'fault-panel.json').write_text(json.dumps(
            {'kind': args.expect_fault, 'screenshot': fault_screenshot,
             'panel': panel.groupdict() if panel else None,
             'message': panel[0] if panel else None}, indent=2) + '\n')
    if args.script:
        checks['all scripted inputs sent'] = not events
    if args.snapshot_audio_at is not None:
        checks['captured attract audio contains nonzero DSP PCM'] = audio_result is True
    if args.backup_snapshot:
        checks['exported operator backup after full startup'] = backup_result
    if idle_observation:
        idle_result = idle_observation.result()
        checks['bounded attract interval, at most3 backup flushes and native write count'] = idle_result['passed']
        (output / 'idle-backup.json').write_text(json.dumps(idle_result, indent=2) + '\n')
    if args.operator_volume:
        volume_result = card_session.result()
        checks['operator volume session and bounded warm flush'] = volume_result['passed']
        (output / 'volume-session.json').write_text(json.dumps(volume_result, indent=2) + '\n')
        (output / 'operator-screens.json').write_text(json.dumps(card_screens, indent=2) + '\n')
    if ta_selection:
        checks['time attack selected through native class screen'] = ta_selection.done and 'time-attack-mode' in card_screens
        checks['native time attack prerace scene reached'] = bool(re.search(r'RUN: wait=\d+ state=38 ', data))
    if args.card:
        checks['card name entry reached' if args.card == 'create' else 'saved card check reached'] = (
            'name-entry' in card_screens if args.card == 'create' else 'card-check' in card_screens)
        checks['software card dispensed' if args.card == 'create' else 'software card read'] = (
            'CARD: dispense' in data if args.card == 'create' else 'CARD: read 69 crc=' in data)
        if args.finish_race:
            checks['result card written'] = 'CARD: write 69 crc=' in data
        minima = [int(v) for v in re.findall(r'HEAP: minimum=(\d+)', data)]
        checks['card session heap exceeds 512 KiB'] = bool(minima) and min(minima) > 524288
        (output / 'card-screens.json').write_text(json.dumps(card_screens, indent=2) + '\n')
        if card_session:
            session_result = card_session.result()
            checks['durable memory card commit' if args.card_commit else 'five separate saved/ejected games' if args.card_five_games else 'RAM card survives eject, another game and test-menu warm restart'] = session_result['passed']
            (output / 'card-session.json').write_text(json.dumps(session_result, indent=2) + '\n')
            if args.card_five_games:
                from memcard import check_card
                dumps = re.findall(r'CARD: track=0 offset=0 data=([0-9a-f]+).*?CARD: track=0 offset=24 data=([0-9a-f]+).*?CARD: track=0 offset=48 data=([0-9a-f]+)', data, re.S)
                lives = [check_card(bytes.fromhex(''.join(parts)))['plays_left'] for parts in dumps]
                checks['five games keep the original plays-left value'] = len(lives) >= 5 and set(lives) == {50}
                (output / 'plays-left.json').write_text(json.dumps(lives) + '\n')
            chunks = re.findall(r'CARD: track=0 offset=(\d+) data=([0-9a-f]+)', data)
            track = bytearray(69)
            found = set()
            for offset, hexdata in chunks:
                offset, chunk = int(offset), bytes.fromhex(hexdata)
                if offset in (0, 24, 48) and offset + len(chunk) <= 69:
                    track[offset:offset + len(chunk)] = chunk
                    found.add(offset)
            checks['saved track dumped from RAM'] = found == {0, 24, 48}
            if checks['saved track dumped from RAM']:
                (output / 'ram-card.bin').write_bytes(track)
                from memcard import check_card
                try:
                    card_format = check_card(track)
                    checks['RAM track checksum, markers and version match'] = (args.card_five_games or card_format['crc32'] == session_result['saved_crc32'])
                    (output / 'ram-card.json').write_text(json.dumps(card_format, indent=2) + '\n')
                except ValueError:
                    checks['RAM track checksum, markers and version match'] = False
    if args.race_smoke:
        smoke = race_smoke_evidence(data, driving, pedal_probe.results, pedal_stages)
        smoke['checks']['race-start screenshot captured'] = result_screenshot is not None
        smoke['passed'] = all(smoke['checks'].values())
        smoke['screenshot'] = result_screenshot
        checks.update(smoke['checks'])
        (output / 'race-smoke.json').write_text(json.dumps(smoke, indent=2) + '\n')
    if args.finish_race:
        minima = [int(v) for v in re.findall(r'HEAP: minimum=(\d+)', data)]
        failed = [int(v) for v in re.findall(r'allocations=\d+ failures=(\d+)', data)]
        race_checks = {'native player goal observed' if race_goal and race_goal.get('required_laps', 3) != 3 else 'three-lap player goal observed': race_goal is not None,
                       'results scene reached and captured': result_screenshot is not None,
                       'heap checkpoint follows saved results frame': post_capture_heap,
                       'heap low-water mark exceeds 256 KiB': bool(minima) and min(minima) > 256 * 1024,
                       'zero failed allocations': bool(failed) and max(failed) == 0}
        checks.update(race_checks)
        (output / 'race-result.json').write_text(json.dumps(
            {'passed': all(race_checks.values()), 'checks': race_checks, 'goal': race_goal,
             'result_state': result_state, 'screenshot': result_screenshot,
             'minimum_free_payload': min(minima) if minima else None,
             'allocation_failures': max(failed) if failed else None}, indent=2) + '\n')
    if args.poison_bss:
        checks['loader cleared deliberately poisoned BSS'] = debug_result is not None and debug_error is None
        (output / 'bss-initialization.json').write_text(json.dumps(
            debug_result or {'passed': False, 'error': debug_error}, indent=2) + '\n')
    from patch import digest
    build = json.loads(args.image.with_suffix('.manifest.json').read_text())
    actual_sha = digest(args.image)
    checks['image matches build manifest'] = actual_sha == build['output_sha256']
    (output / 'build-manifest.json').write_text(json.dumps(build, indent=2) + '\n')
    result = {'checks': checks, 'passed': all(checks.values()), 'returncode': process.returncode,
              'image_sha256': actual_sha, 'mode': 'retail GameCube, 24 MiB',
              'controller_layout': args.layout,
              'runner_sha256': hashlib.sha256(runner_source).hexdigest(),
              'runner_error': debug_error}
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    for token, passed in checks.items():
        print(('PASS: ' if passed else 'FAIL: ') + token)
    print('PASS: requested port checkpoints in retail GameCube mode at 24 MiB' if result['passed'] else
          'FAIL: port checkpoints; inspect ' + str(output / 'dolphin.log'))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
