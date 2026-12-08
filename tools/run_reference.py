#!/usr/bin/env python3
"""Replay recorded port controls on the unchanged USA Triforce reference.

Menu commands retain their measured time offsets from attract entry. Race
commands retain their VI-wait offsets from the first driving sample. No game
memory, register or instruction is written. Debugger breakpoints observe the
native VI return and results factory. All pad commands are copied verbatim.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import tempfile
import time

from dolphin_g0 import Remote
from inspect_image import EXPECTED_MD5
from patch import digest
from run_port import drive_commands

ROOT = Path(__file__).resolve().parents[1]
VI = 0x8025e990
RESULT = 0x80247c40
REPORTS = (0x8002ce3c, 0x8002ce8c)


def decode_globals(scene_memory, race_memory):
    """Decode two small USA global ranges, with explicit address differences."""
    if len(scene_memory) != 16 or len(race_memory) != 0x108:
        raise ValueError('incomplete global snapshot')
    return {'cup': struct.unpack_from('>I', scene_memory, 0)[0],
            'state': struct.unpack_from('>I', scene_memory, 12)[0],
            'start': race_memory[0],
            'end': race_memory[0x806d0ee9 - 0x806d0ec0],
            'round': struct.unpack_from('>I', race_memory, 0x806d0ef8 - 0x806d0ec0)[0],
            'paths': struct.unpack_from('>I', race_memory, 0x806d0fc4 - 0x806d0ec0)[0]}


def observe_drive(remote, paths, frame):
    """Read the same pure lookups as shim telemetry, without calling game code.

    Primary layouts: PathManager.cpp/PathCursor.c, KartItem.c:2341,
    clNormal3D.cpp:662 and types/HSD_JObj.h. USA CarObject getter is lwz3,44(3).
    At native VI return the preceding rendered root matrix is already valid.
    """
    def read(address, size):
        if not 0x806ecbe0 <= address <= 0x81800000 - size:
            raise RuntimeError(f'driving pointer outside RAM: {address:08x}')
        return remote.read(address, size)
    def pointer(address):
        return struct.unpack('>I', read(address, 4))[0]
    info = read(paths, 0xa8)
    total, points = struct.unpack_from('>I', info)[0], struct.unpack_from('>I', info, 12)[0]
    node = struct.unpack_from('>i', info, 0x14)[0]
    if not 2 <= total <= 4096 or not -1 <= node <= total:
        raise RuntimeError('invalid course path snapshot')
    car = struct.unpack('>I', remote.read(0x805d2740, 4))[0]
    kart = pointer(car + 0x2c)
    model = pointer(kart)
    matrix = pointer(model + 0x18)
    if not matrix:
        matrix = pointer(model + 0x2c) + 0x44
    transform = read(matrix, 48)
    waypoint = read(points + ((node + 1) % total) * 16, 16)
    words = [transform[i:i + 4].hex() for i in range(0, 48, 4)]
    lap = struct.unpack_from('>i', info, 0x60)[0]
    goal = read(kart + 0x2b8, 1)[0]
    data = (f'DRIVE: w={frame} lap={lap & 0xffffffff} node={node & 0xffffffff} goal={goal} '
            f'x={words[3]} z={words[11]} tx={waypoint[4:8].hex()} tz={waypoint[12:16].hex()}\n'
            f'AXIS: w={frame} m00={words[0]} m02={words[2]} m20={words[8]} m22={words[10]}\n')
    observation = drive_commands(data, frame - 1)
    observation['telemetry'] = data
    return observation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', required=True)
    parser.add_argument('--recording', required=True, type=Path)
    parser.add_argument('--backup', required=True, type=Path)
    parser.add_argument('--seconds', type=int, default=1200)
    parser.add_argument('--record-port', action='store_true',
                        help='record frame-synchronous controls on the retail port instead of replaying on native')
    parser.add_argument('--replay-port', action='store_true',
                        help='diagnose exact replay on the same retail image, without an adaptive driver')
    parser.add_argument('--drive-native', action='store_true',
                        help='diagnose native behavior with the same feedback driver; NOT a literal-replay gate')
    parser.add_argument('--clock', choices=('wait', 'retrace'),
                        help='retrace uses actual SDK display frames; replay inherits its recording clock')
    args = parser.parse_args()
    if sum((args.record_port, args.replay_port, args.drive_native)) > 1:
        parser.error('choose one diagnostic or recording mode')
    port_target = args.record_port or args.replay_port
    adaptive = args.record_port or args.drive_native
    if Path(args.name).name != args.name or args.name in ('.', '..') or args.seconds <= 0:
        parser.error('use a single output name and positive timeout')
    original = ROOT / 'private/GGPE02.iso'
    image = ROOT / 'dist/gp2-gc.iso' if port_target else original
    if digest(original, 'md5') != EXPECTED_MD5:
        parser.error('unsupported original image')
    recording = args.recording.resolve()
    race = json.loads((recording / 'driving.json').read_text())
    inputs = json.loads((recording / 'inputs.json').read_text())
    menus = [e for e in inputs if 'state' in e]
    source_record = recording / 'source.json'
    recording_meta = json.loads(source_record.read_text()) if source_record.exists() else {}
    synchronous_menus = recording_meta.get('mode') == 'record retail port'
    input_clock = args.clock or recording_meta.get('input_clock', 'wait')
    if not race or not menus or len(args.backup.read_bytes()) != 65536:
        parser.error('need recorded menu/race controls and a full operator backup')
    output = ROOT / 'build/evidence' / ('port' if port_target else 'reference') / args.name
    output.mkdir(parents=True, exist_ok=False)
    user = output / 'user'
    config = user / 'Config'
    config.mkdir(parents=True)
    for name in ('GCPadNew.ini', 'Hotkeys.ini', 'Logger.ini'):
        shutil.copyfile(recording / 'user/Config' / name, config / name)
    with (config / 'GCPadNew.ini').open('a') as file:
        file.write('Triforce/Coin = `Button Y`\nTriforce/Test = `Button Z`\nTriforce/Service = `Button X`\n')
    (config / 'Dolphin.ini').write_text('[Analytics]\nEnabled = False\nPermissionAsked = True\n')
    (user / 'Triforce').mkdir()
    shutil.copyfile(args.backup, user / 'Triforce/tribackup_GNLE82.bin')
    pipe = user / 'Pipes/port'
    pipe.parent.mkdir()
    os.mkfifo(pipe)
    first_menu = menus[0]['seconds']
    first_race = race[0]['frame']
    source = {'image_md5': EXPECTED_MD5, 'recording': str(recording),
              'inputs_sha256': digest(recording / 'inputs.json'),
              'driving_sha256': digest(recording / 'driving.json'),
              'operator_backup_sha256': digest(args.backup),
              'runner_sha256': digest(Path(__file__)),
              'mode': ('record retail port' if args.record_port else
                       'drive unchanged native (diagnostic)' if args.drive_native else
                       'replay retail port' if port_target else 'replay unchanged native reference'),
              'menu_clock': ('VI retraces' if input_clock == 'retrace' else 'VI waits') if synchronous_menus else 'measured seconds',
              'input_clock': input_clock,
              'timing': __doc__, 'memory_writes': False}
    (output / 'source.json').write_text(json.dumps(source, indent=2) + '\n')
    error = None
    remote = None
    pipe_fd = None
    states = []
    banner = []
    laps = []
    recorded_drive = []
    sent = []
    frame = 0
    wait_calls = 0
    last_control_frame = None
    attract_at = None
    attract_frame = None
    driving_at = None
    result_frame = None
    screenshot = None
    release_capture = None
    race_index = menu_index = 0
    last_state = None
    began = time.monotonic()
    deadline = began + args.seconds
    with tempfile.TemporaryDirectory(prefix='gp2-ref-') as temp, (output / 'console.log').open('w') as console, (output / 'trace.jsonl').open('w', buffering=1) as trace:
        command = ['/Applications/Dolphin.app/Contents/MacOS/Dolphin', '-u', str(user), '-b', '-e', str(image)]
        settings = {'Core.SIDevice0': '11', 'Core.SerialPort1': '6', 'Core.SlotA': '255',
                    'Core.SlotB': '255', 'Core.MMU': 'True', 'Core.RAMOverrideEnable': 'True',
                    'Core.MEM1Size': '25165824', 'Core.EnableCheats': 'False',
                    'Interface.DebugModeEnabled': 'True', 'Interface.UsePanicHandlers': 'False',
                    'Interface.ConfirmStop': 'False', 'Input.BackgroundInput': 'True',
                    'General.HotkeysRequireFocus': 'False', 'General.GDBSocket': f'{temp}/debug.sock'}
        if port_target:
            settings.update({'Core.SIDevice0': '6', 'Core.SerialPort1': '255'})
        settings['Display.Fullscreen'] = 'False'
        for key, value in settings.items():
            command.extend(['-C', f'Dolphin.{key}={value}'])
        (output / 'command.json').write_text(json.dumps(command, indent=2) + '\n')
        process = subprocess.Popen(command, stdout=console, stderr=subprocess.STDOUT)
        try:
            remote = Remote(f'{temp}/debug.sock', deadline, process)
            remote.query('?')
            for address in (VI, RESULT, *REPORTS):
                if remote.query(f'Z0,{address:x},4') != 'OK':
                    raise RuntimeError('could not install observation breakpoint')
            remote.send('c')
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    stop = remote.receive()
                except socket.timeout:
                    continue
                if not stop.startswith(('T', 'S')):
                    raise RuntimeError('unexpected debugger stop: ' + stop)
                pc_field = next((part[3:] for part in stop[3:].split(';') if part.startswith('40:')), None)
                pc = int(pc_field, 16) if pc_field else int(remote.query('p40'), 16)
                if pc in REPORTS:
                    registers = remote.registers()
                    address = registers[3]
                    if 0x80003100 <= address <= 0x806ecb60:
                        fmt = remote.read(address, 128).split(b'\0')[0].decode('ascii', 'replace')
                        if fmt == 'Memory %d MB\n':
                            banner.append(f'Memory {registers[4]} MB')
                        elif fmt == 'Arena : 0x%x - 0x%x\n':
                            banner.append(f'Arena : 0x{registers[4]:08x} - 0x{registers[5]:08x}')
                            for report in REPORTS:
                                remote.query(f'z0,{report:x},4')
                    remote.send('c')
                    continue
                if pc == RESULT:
                    result_frame = frame
                    remote.query(f'z0,{RESULT:x},4')
                    trace.write(json.dumps({'event': 'results_factory', 'frame': frame}) + '\n')
                    remote.send('c')
                    continue
                if pc != VI:
                    raise RuntimeError(f'unexpected observation PC {pc:08x}')
                wait_calls += 1
                # USA __init_registers sets r13=806D6980. VIWaitForRetrace
                # loads retraceCount at -0x517C(r13), effective806D1804.
                # Count actual display retraces separately from wait calls.
                vi_retrace = struct.unpack('>I', remote.read(0x806d1804, 4))[0]
                frame = vi_retrace if input_clock == 'retrace' else wait_calls
                memory = remote.read(0x806ced68, 16)
                race_memory = remote.read(0x806d0ec0, 0x108)
                globals = decode_globals(memory, race_memory)
                cup, state, started, ended, round_index, paths = (
                    globals[k] for k in ('cup', 'state', 'start', 'end', 'round', 'paths'))
                now = time.monotonic()
                if state != last_state or frame % 300 == 0:
                    item = {'event': 'scene', 'frame': frame, 'state': state, 'cup': cup,
                            'round': round_index, 'start': started, 'end': ended, 'seconds': now - began,
                            'vi_retrace': vi_retrace}
                    item['wait_calls'] = wait_calls
                    trace.write(json.dumps(item) + '\n')
                    if state != last_state:
                        states.append(item)
                    last_state = state
                if pipe_fd is None:
                    try:
                        pipe_fd = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
                    except OSError as exc:
                        if exc.errno != 6:
                            raise
                def send(command_text, origin):
                    if pipe_fd is None:
                        raise RuntimeError('controller pipe is unavailable')
                    os.write(pipe_fd, (command_text + '\n').encode())
                    event = {'frame': frame, 'seconds': now - began, 'origin': origin, 'command': command_text}
                    if origin == 'recorded menu':
                        event['state'] = state
                    sent.append(event)
                if attract_at is None and state == 4:
                    attract_at = now
                    attract_frame = frame
                if attract_at is not None:
                    def menu_due(event):
                        if synchronous_menus:
                            return frame - attract_frame >= event['frame'] - menus[0]['frame']
                        return now - attract_at >= event['seconds'] - first_menu
                    while menu_index < len(menus) and menu_due(menus[menu_index]):
                        send(menus[menu_index]['command'], 'recorded menu')
                        menu_index += 1
                if started == 1 and state in (44, 45) and result_frame is None:
                    if driving_at is None:
                        driving_at = frame
                    goal_recorded = recorded_drive and recorded_drive[-1]['goal'] and recorded_drive[-1]['lap'] >= 3
                    if adaptive and not goal_recorded and (last_control_frame is None or frame - last_control_frame >= 6):
                        observation = observe_drive(remote, paths, frame)
                        observation['vi_retrace'] = vi_retrace
                        if observation['goal'] and observation['lap'] >= 3:
                            observation['commands'] = ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
                        for command_text in observation['commands']:
                            send(command_text, 'synchronous driver')
                        recorded_drive.append(observation)
                        last_control_frame = frame
                    elif not adaptive:
                        while race_index < len(race) and frame - driving_at >= race[race_index]['frame'] - first_race:
                            for command_text in race[race_index]['commands']:
                                send(command_text, 'recorded race')
                            race_index += 1
                    if frame % 6 == 0 and 0x806ecbe0 <= paths <= 0x817b0000:
                        lap = struct.unpack('>i', remote.read(paths + 0x60, 4))[0]
                        if not laps or laps[-1]['lap'] != lap:
                            item = {'event': 'lap', 'frame': frame, 'lap': lap}
                            laps.append(item)
                            trace.write(json.dumps(item) + '\n')
                    if not args.record_port and frame % 60 == 0:
                        # Diagnostic observations only. The native controls
                        # still come exclusively from the saved command trace.
                        observation = observe_drive(remote, paths, frame)
                        raw = struct.unpack('>16H', remote.read(0x805981c8, 32))
                        calibration = struct.unpack('>6I', remote.read(0x806d0c80, 24))
                        trace.write(json.dumps({'event': 'observation', 'frame': frame,
                            'vi_retrace': vi_retrace,
                            'lap': observation['lap'], 'node': observation['node'],
                            'telemetry': observation['telemetry'],
                            'raw_steer_gas_brake': list(raw[4:7]),
                            'coin_free_play': remote.read(0x80690aa7, 1)[0],
                            'calibration': list(calibration)}) + '\n')
                if result_frame is not None and frame - result_frame >= 180 and release_capture is None:
                    send('PRESS D_UP', 'results capture')
                    release_capture = frame + 15
                if release_capture is not None and frame >= release_capture:
                    send('RELEASE D_UP', 'results capture')
                    captures = list((user / 'ScreenShots').rglob('*.png'))
                    if captures:
                        screenshot = str(max(captures, key=lambda p: p.stat().st_mtime).relative_to(output))
                        break
                remote.send('c')
        except (OSError, RuntimeError, EOFError, KeyboardInterrupt) as exc:
            error = str(exc) or type(exc).__name__
            (output / 'runner-error.txt').write_text(error + '\n')
        finally:
            if remote and process.poll() is None:
                try:
                    for address in (VI, RESULT, *REPORTS):
                        remote.query(f'z0,{address:x},4')
                    remote.send('c')
                    time.sleep(0.5)
                except (OSError, EOFError):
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
    data = (user / 'Logs/dolphin.log').read_text(errors='replace') if (user / 'Logs/dolphin.log').exists() else ''
    checkpoints = [9, 11, 13, 15, 19, 21, 27, 37, 42, 44, 45]
    observed = [s['state'] for s in states]
    checks = {'original image still has supported MD5': digest(original, 'md5') == EXPECTED_MD5,
              'native SDK reports 24 MiB': 'Memory 24 MB' in banner,
              'same menu and race checkpoints reached': all(s in observed for s in checkpoints),
              'first cup and round match port': any(s['state'] == 44 and s['cup'] == 7 and s['round'] == 0 for s in states),
              'three player laps completed': any(l['lap'] >= 3 for l in laps),
              'actual results factory reached and screen captured': result_frame is not None and screenshot is not None,
              'all recorded menu commands sent': menu_index == len(menus),
              ('adaptive diagnostic produced pad inputs' if adaptive else 'all recorded race commands sent'):
                  bool(recorded_drive) if adaptive else race_index == len(race),
              'no SDK exception': 'Unhandled Exception' not in data,
              'no shim failure': 'FAIL:' not in data and 'UNHANDLED:' not in data,
              'runner completed without error': error is None,
              'Dolphin exited cleanly': process.returncode == 0}
    result = {'passed': all(checks.values()), 'checks': checks, 'states': states, 'laps': laps,
              'screenshot': screenshot, 'frames': frame, 'seconds': time.monotonic() - began,
              'returncode': process.returncode, 'error': error}
    if port_target:
        result['image_sha256'] = digest(image)
        result['mode'] = 'retail GameCube24MiB, frame-synchronous controller ' + ('recording' if args.record_port else 'replay')
    if adaptive:
        (output / 'driving.json').write_text(json.dumps(recorded_drive, indent=2) + '\n')
    (output / 'inputs.json').write_text(json.dumps(sent, indent=2) + '\n')
    (output / 'osinit-banner.txt').write_text('\n'.join(banner) + '\n')
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    for name, passed in checks.items():
        print(('PASS: ' if passed else 'FAIL: ') + name)
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
