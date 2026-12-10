#!/usr/bin/env python3
"""Capture the unchanged USA game's magnetic-card protocol at 24 MiB.

Debugger operations only read RAM/registers and set observation breakpoints.
Inputs use a normal pad pipe. All game data and captures stay under build/.
This tool records MC0 evidence; it does not declare the milestone passed.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import tempfile
import time
import zlib

from dolphin_g0 import Remote
from inspect_image import EXPECTED_MD5
from patch import digest
from run_reference import VI, REPORTS, decode_globals, observe_drive

ROOT = Path(__file__).resolve().parents[1]
PACKET = 0x800762F8
FLOW = 0x801BAD1C
RESULT = 0x80247C40
ALLOCATION_FAILED = 0x8008E9A4


def card_backup(source):
    """Set operator CARD R/W ON in a checked copy of the arcade backup."""
    data = bytearray(source)
    if len(data) != 65536 or data[0x400:0x408] != b'MARIO KA':
        raise ValueError('need a captured 64 KiB USA operator backup')
    # ambbackup.c:107-140, GameBoot_Init.cpp:48: one 0x6a20-byte record.
    start, length = 0x40C, 0x6A20
    if struct.unpack_from('>HH', data, 0x408) != (length // 4, sum(data[start:start + length]) & 65535):
        raise ValueError('operator backup checksum mismatch')
    data[start + 0x23:start + 0x25] = b'\1\1'
    struct.pack_into('>H', data, 0x40A, sum(data[start:start + length]) & 65535)
    return bytes(data)


def reply_payload(raw):
    """Return a complete, checksum-valid reader payload, or None while partial."""
    if len(raw) < 8 or raw[0] != 2 or raw[1] + 2 != len(raw) or raw[-2] != 3:
        return None
    checksum = 0
    for byte in raw[1:]:
        checksum ^= byte
    return None if checksum else raw[6:-2]



def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', required=True)
    parser.add_argument('--seconds', type=int, default=1200)
    parser.add_argument('--backup', type=Path, default=ROOT / 'build/research/reference-freeplay-backup.bin')
    parser.add_argument('--card', type=Path, help='existing Dolphin magnetic-card file for a load capture')
    parser.add_argument('--stop-after-load', action='store_true', help='capture all card check pages, then stop before racing')
    parser.add_argument('--dolphin', type=Path, default=Path('/Applications/Dolphin.app/Contents/MacOS/Dolphin'), help='reference executable; diagnostic builds stay under build/')
    parser.add_argument('--dispenser-empty', action='store_true', help='use the approved diagnostic reader flag and stop after its error flow')
    args = parser.parse_args()
    if args.dispenser_empty and not args.dolphin.resolve().is_relative_to(ROOT / 'build'):
        parser.error('--dispenser-empty requires a project-local diagnostic executable')
    if args.stop_after_load and not args.card:
        parser.error('--stop-after-load requires --card')
    if Path(args.name).name != args.name or args.name in ('.', '..') or args.seconds <= 0:
        parser.error('need a single directory name and positive duration')
    original = ROOT / 'private/GGPE02.iso'
    if digest(original, 'md5') != EXPECTED_MD5:
        parser.error('unsupported original image')
    output = ROOT / 'build/evidence/memcard/mc0' / args.name
    config = output / 'user/Config'
    config.mkdir(parents=True, exist_ok=False)
    user = config.parent
    tri = user / 'Triforce'
    tri.mkdir()
    backup = card_backup(args.backup.read_bytes())
    (tri / 'tribackup_GNLE82.bin').write_bytes(backup)
    if args.card:
        card = args.card.read_bytes()
        if len(card) not in (69, 138, 207):
            parser.error('reader file must contain 1 to 3 complete 69-byte tracks')
        (tri / 'tricard_GNLE82.bin').write_bytes(card)
    (config / 'Dolphin.ini').write_text('[Analytics]\nEnabled = False\nPermissionAsked = True\n')
    (config / 'Logger.ini').write_text('[Options]\nWriteToFile = True\nVerbosity = 5\n[Logs]\nBOOT = True\nCORE = True\nMI = True\nSI_CARD = True\n')
    mappings = {f'Buttons/{b}': f'Button {b.upper()}' for b in ('A', 'B', 'X', 'Y', 'Z', 'Start')}
    mappings.update({'Triforce/Coin': 'Button Y', 'Triforce/Test': 'Button Z', 'Triforce/Service': 'Button X',
                     'Triggers/L': 'Button L', 'Triggers/R': 'Button R',
                     'Triggers/L-Analog': 'Axis L +', 'Triggers/R-Analog': 'Axis R +',
                     'Main Stick/Left': 'Axis MAIN X -', 'Main Stick/Right': 'Axis MAIN X +',
                     'Main Stick/Up': 'Axis MAIN Y +', 'Main Stick/Down': 'Axis MAIN Y -'})
    (config / 'GCPadNew.ini').write_text('[GCPad1]\nDevice = Pipe/0/port\n' + ''.join(f'{k} = `{v}`\n' for k,v in mappings.items()))
    (config / 'Hotkeys.ini').write_text(
        '[Hotkeys]\nDevice = Pipe/0/port\nGeneral/Take Screenshot = `Button D_UP`\n')
    pipe = user / 'Pipes/port'
    pipe.parent.mkdir()
    os.mkfifo(pipe)
    sites = (VI, PACKET, FLOW, RESULT, ALLOCATION_FAILED, *REPORTS)
    began = time.monotonic()
    deadline = began + args.seconds
    remote = None
    fd = None
    frame = 0
    flow = 0
    reader = 0
    last_tx = last_rx = None
    progress_at = began
    (output / "screens").mkdir()
    last_stage = None
    stage_since = 0
    last_key = -120
    last_capture = -120
    last_drive = -6
    goal = False
    loaded_track = None
    empty_at = None
    saw_card_check = False
    browser_started = None
    browser_action = 0
    browser_confirmed = False
    captured_pages = set()
    pending_capture = None
    seen_captures = set()
    runner_sha256 = digest(Path(__file__))
    states, packets, inputs, driving, banners = [], [], [], [], []
    error = None
    with tempfile.TemporaryDirectory(prefix='gp2-mc0-') as tmp, (output / 'console.log').open('w') as console, (output / 'trace.jsonl').open('w', buffering=1) as trace:
        settings = {'Core.SIDevice0':11, 'Core.SerialPort1':6, 'Core.SlotA':255, 'Core.SlotB':255,
                    'Core.MMU':True, 'Core.RAMOverrideEnable':True, 'Core.MEM1Size':25165824,
                    'Core.EnableCheats':False, 'Interface.DebugModeEnabled':True,
                    'Interface.UsePanicHandlers':False, 'Interface.ConfirmStop':False,
                    'Input.BackgroundInput':True, 'General.HotkeysRequireFocus':False,
                    'General.GDBSocket':f'{tmp}/debug.sock'}
        settings['Display.Fullscreen'] = False
        settings['Display.RenderWindowAutoSize'] = True
        command = [str(args.dolphin.resolve()), '-u', str(user), '-b', '-e', str(original)]
        for k,v in settings.items():
            command.extend(['-C', f'Dolphin.{k}={v}'])
        (output / 'command.json').write_text(json.dumps(command, indent=2) + '\n')
        environment = os.environ.copy()
        environment.pop('GP2_MC0_DISPENSER_EMPTY', None)
        if args.dispenser_empty: environment['GP2_MC0_DISPENSER_EMPTY'] = '1'
        (output / 'emulator.json').write_text(json.dumps({'executable':str(args.dolphin.resolve()),
            'sha256':digest(args.dolphin), 'dispenser_empty':args.dispenser_empty},indent=2)+'\n')
        process = subprocess.Popen(command, stdout=console, stderr=subprocess.STDOUT, env=environment)
        print(f'RUN: MC0 capture {args.name}, Dolphin PID {process.pid}', flush=True)
        def event(item):
            trace.write(json.dumps({'frame':frame, **item}) + '\n')
        def send(text):
            os.write(fd, (text + '\n').encode())
            inputs.append({'frame':frame, 'command':text})
        try:
            remote = Remote(settings['General.GDBSocket'], deadline, process)
            remote.query('?')
            for address in sites:
                if remote.query(f'Z0,{address:x},4') != 'OK':
                    raise RuntimeError('could not install observation breakpoint')
            remote.send('c')
            while process.poll() is None and time.monotonic() < deadline:
                try:
                    stop = remote.receive()
                except socket.timeout:
                    if time.monotonic()-progress_at > 45:
                        event({'event':'no_breakpoint_progress', 'pc':remote.query('p40')})
                        raise RuntimeError('no observation breakpoint for 45 seconds')
                    continue
                if not stop.startswith(('S','T')):
                    raise RuntimeError('unexpected debugger response ' + stop)
                pc_field = next((p[3:] for p in stop[3:].split(';') if p.startswith('40:')), None)
                pc = int(pc_field if pc_field else remote.query('p40'), 16)
                progress_at = time.monotonic()
                if pc == ALLOCATION_FAILED:
                    event({'event':'allocation_failed','registers':remote.registers()})
                    raise RuntimeError('original game allocation failed at 24 MiB')
                if pc in REPORTS:
                    regs = remote.registers()
                    if 0x80003100 <= regs[3] <= 0x806ecb60:
                        fmt = remote.read(regs[3],128).split(b'\0')[0].decode('ascii','replace')
                        if fmt == 'Memory %d MB\n': banners.append(f'Memory {regs[4]} MB')
                        if fmt == 'Arena : 0x%x - 0x%x\n':
                            banners.append(f'Arena : 0x{regs[4]:08x} - 0x{regs[5]:08x}')
                            for report in REPORTS: remote.query(f'z0,{report:x},4')
                elif pc == PACKET:
                    regs = remote.registers()
                    reader = regs[3]
                    item = {'event':'command','type':regs[6],'command':regs[7],
                            'payload':remote.read(regs[8],regs[9]).hex() if regs[8] and 0 < regs[9] <= 255 else ''}
                    packets.append({'frame':frame, **item})
                    event(item)
                elif pc == FLOW:
                    flow = remote.registers()[3]
                    event({'event':'flow_created','address':flow})
                elif pc == RESULT:
                    event({'event':'results_factory'})
                elif pc == VI:
                    frame += 1
                    if reader:
                        head = remote.read(reader, 0x18)
                        link_state, tx_ptr, tx_len, rx_ptr, rx_len = struct.unpack('>I4xIIII',head)
                        if 8 <= tx_len <= 260:
                            raw = remote.read(tx_ptr,tx_len)
                            if raw != last_tx:
                                item = {'event':'tx_frame','command':raw[2], 'raw':raw.hex()}
                                event(item); packets.append({'frame':frame,**item})
                                last_tx = raw
                                last_rx = None
                        if 8 <= rx_len <= 260:
                            raw = remote.read(rx_ptr,rx_len)
                            if raw != last_rx:
                                event({'event':'rx_frame','raw':raw.hex()})
                                last_rx = raw
                                payload = reply_payload(raw)
                                if payload is not None and raw[2] == 0xb0 and raw[5] == 0x35 and empty_at is None:
                                    empty_at = frame
                                    event({'event':'dispenser_empty'})
                                if payload is not None and raw[2] == 0x33 and raw[4:6] == b'00' and len(payload) == 69:
                                    loaded_track = payload
                    if frame % 300 == 0: event({'event':'heartbeat'})
                    g = decode_globals(remote.read(0x806ced68,16), remote.read(0x806d0ec0,0x108))
                    state = g['state']
                    stage = -1
                    if state == 9 and 0x806ecbe0 <= flow < 0x817b0000:
                        stage = struct.unpack('>I',remote.read(flow+0x1c,4))[0]
                    if state == 9 and stage == 3: saw_card_check = True
                    page = -1
                    if state == 9 and stage == 3:
                        check = struct.unpack('>I',remote.read(flow+0x18,4))[0]
                        if 0x806ecbe0 <= check < 0x817b0000:
                            page = struct.unpack('>I',remote.read(check+8,4))[0]
                    current = (state, stage, page)
                    if current != last_stage:
                        item = {'event':'scene',**g,'card_stage':stage,'card_page':page}
                        states.append({'frame':frame,**item}); event(item)
                        print(f'MC0: frame={frame} state={state} card_stage={stage}',flush=True)
                        last_stage, stage_since = current, frame
                    if fd is None:
                        try: fd = os.open(pipe, os.O_WRONLY | os.O_NONBLOCK)
                        except OSError as exc:
                            if exc.errno != 6: raise
                    if fd is not None:
                        # Hold inputs over several polls, then release.
                        if frame-last_key >= 12: send('RELEASE R\nRELEASE Y')

                        if args.stop_after_load and state == 9 and stage == 3:
                            # FlowCardCheck.cpp:1290 uses held==3 for the eight
                            # pages. clCGameKP.cpp maps that to game bit 0x400:
                            # native VS-cancel B. A/gas leaves the card pages.
                            if browser_started is None:
                                browser_started = browser_action = frame
                            if frame-browser_action >= 12: send('RELEASE B')
                            if len(captured_pages) == 8:
                                if not browser_confirmed:
                                    send('PRESS R'); last_key=frame; browser_confirmed=True
                            else:
                                send('RELEASE R\nSET R 0\nSET MAIN 0.5 0.5')
                                if frame-browser_action >= 90 and pending_capture is None:
                                    send('PRESS B'); browser_action=frame
                        elif state not in (44,45) or goal:
                            # CardRead starts on "play without" (right); CoinWait
                            # starts on "no". Select left only for buying a card.
                            steer = 0 if state == 9 and stage == 1 and frame-stage_since < 45 else .5
                            send(f'SET MAIN {steer} 0.5')
                            if frame-last_key >= 90:
                                send('PRESS R')
                                if state == 4 or (state == 9 and stage == 1): send('PRESS Y')
                                last_key = frame
                        elif g['start'] and not goal and frame-last_drive >= 6:
                            observation = observe_drive(remote,g['paths'],frame)
                            goal = observation['goal'] and observation['lap'] >= 3
                            if goal: observation['commands'] = ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
                            for text in observation['commands']: send(text)
                            driving.append(observation)
                            last_drive = frame
                        # Dolphin writes the rendered frame itself. This avoids
                        # macOS Stage Manager thumbnails and window activation.
                        # D_UP is a hotkey only, never a game-pad input.
                        if pending_capture is not None:
                            request = pending_capture
                            if frame-request['frame'] >= 4:
                                send('RELEASE D_UP')
                            for source in sorted((user / 'ScreenShots').rglob('*.png')):
                                if source in seen_captures:
                                    continue
                                data = source.read_bytes()
                                if (len(data) < 100 or data[:8] != b'\x89PNG\r\n\x1a\n' or
                                        b'IEND' not in data[-12:]):
                                    continue
                                if struct.unpack('>I', data[16:20])[0] < 320:
                                    raise RuntimeError('Dolphin screenshot is smaller than a render frame')
                                seen_captures.add(source)
                                request['target'].write_bytes(data)
                                event({'event':'screenshot_saved',
                                       'path':str(request['target'].relative_to(output)),
                                       'source':str(source.relative_to(output)),
                                       'request_frame':request['frame'],
                                       'state':request['state'], 'card_stage':request['stage'],
                                       'card_page':request['page']})
                                if (current == (request['state'],request['stage'],request['page']) and
                                        0 <= page < 8 and request['frame']-stage_since >= 30):
                                    captured_pages.add(page)
                                send('RELEASE D_UP')
                                pending_capture = None
                                break
                            if pending_capture is not None and time.monotonic()-request['time'] > 10:
                                raise RuntimeError('Dolphin did not finish its screenshot within 10 seconds')
                        capture_interval = 30 if state == 9 and stage == 3 else 120 if state in (9,45) else 600
                        if pending_capture is None and frame-last_capture >= capture_interval:
                            target = output / 'screens' / f'{frame:06d}-s{state}-card{stage}-page{page}.png'
                            pending_capture = {'frame':frame, 'time':time.monotonic(),
                                               'target':target, 'state':state, 'stage':stage, 'page':page}
                            send('PRESS D_UP')
                            # Let the GUI hotkey scheduler observe the press while
                            # the debugger is stopped, then render on continuation.
                            time.sleep(.1)
                            last_capture = frame
                        if args.dispenser_empty and empty_at is not None and frame-empty_at >= 240:
                            break
                        if args.stop_after_load and saw_card_check and state != 9:
                            if captured_pages != set(range(8)):
                                raise RuntimeError('not all eight card pages were captured')
                            if loaded_track != args.card.read_bytes()[:69]:
                                raise RuntimeError('card check reached without a matching 69-byte read')
                            break
                        if goal and any(p['command']==0x80 and frame-p['frame']>300 and p['frame']>driving[-1]['frame'] for p in packets):
                            break
                else:
                    raise RuntimeError(f'unexpected breakpoint {pc:08x}')
                remote.send('c')
            if args.dispenser_empty and empty_at is None:
                raise RuntimeError('diagnostic reader did not report dispenser empty')
            if args.stop_after_load:
                if captured_pages != set(range(8)) or not browser_confirmed or state == 9:
                    raise RuntimeError('load capture ended before all eight card pages and confirmation')
                if loaded_track != args.card.read_bytes()[:69]:
                    raise RuntimeError('load capture ended without the matching card track')
        except (OSError, RuntimeError, EOFError, KeyboardInterrupt, subprocess.SubprocessError) as exc:
            error = str(exc) or type(exc).__name__
        finally:
            if remote and process.poll() is None:
                try:
                    for address in sites: remote.query(f'z0,{address:x},4')
                    remote.send('c'); time.sleep(.5)
                except (OSError, RuntimeError, EOFError): pass
            if process.poll() is None:
                process.terminate()
                try: process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill(); process.wait()
            if remote: remote.sock.close()
            if fd is not None: os.close(fd)
    for filename,value in [('packets.json',packets),('inputs.json',inputs),('driving.json',driving)]:
        (output / filename).write_text(json.dumps(value,indent=2)+'\n')
    result = {'scope':'MC0 evidence capture only','original_md5':digest(original,'md5'),
              'backup_sha256':hashlib.sha256(backup).hexdigest(),'banner':banners,
              'returncode':process.returncode,'error':error,'frames':frame,'states':states,
              'commands':len(packets),'goal':goal,'runner_sha256':runner_sha256,
              'dispenser_empty_observed':empty_at is not None,'card_check_reached':saw_card_check,'card_pages_captured':sorted(captured_pages),
              'loaded_crc32':f'{zlib.crc32(loaded_track):08x}' if loaded_track is not None else None,
              'loaded_track_matches_input': loaded_track == args.card.read_bytes()[:69] if args.card else None}
    (output / 'result.json').write_text(json.dumps(result,indent=2)+'\n')
    print(('FAIL: ' if error or process.returncode else 'PASS: ')+'bounded MC0 capture completed; milestone requires evidence review',flush=True)
    return 1 if error or process.returncode else 0


if __name__ == '__main__':
    raise SystemExit(main())
