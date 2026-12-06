#!/usr/bin/env python3
"""Bounded, isolated G0 runs. Debugger breakpoints do not patch the image.

This captures evidence, never declares a race or G0 passed. All output, including
the optional bi2-only image, stays in build/. Python standard library only.
"""
import argparse
from contextlib import contextmanager, nullcontext
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

from inspect_image import EXPECTED_MD5, addr_to_offset, parse_dol, u32
from g0_native import summarize as summarize_native

ROOT = Path(__file__).resolve().parent.parent
DOLPHIN = Path('/Applications/Dolphin.app/Contents/MacOS/Dolphin')
# USA symbols: refs/OpenGP/games/mkgp2/config/symbols.txt.
# Return sites and original words checked against the supported DOL.
SITES = {
    0x8002CE3C: ('OSReport', 0x9421FF90),
    0x8002CE8C: ('DebugPrintf', 0x9421FB80),
    0x8008E9A4: ('allocation_failed', 0x4E800020),
    0x8008EA58: ('allocation_return', 0x4E800020),
    0x8008E848: ('free', 0x3904FFE0),
    0x8008E7B0: ('heap_created', 0x4E800020),
    0x8008E75C: ('heap_entry', 0x80CDA4E4),
    0x80256600: ('arena_hi', 0x906DAE00),
    0x80256608: ('arena_lo', 0x906D9D80),
    0x80285C44: ('di_command', 0x7C0802A6),
    0x80285CFC: ('di_key_setup', 0x38C00000),
}


@contextmanager
def camera_server(output):
    """Serve a diagnostic JPEG to the original game's NamCam HTTP requests.

    Protocol reference: refs/OpenGP/docs/triforce.md, NamCam2 camera.
    No game code, service-menu settings, or camera patches are changed.
    """
    width, height = 320, 240
    pixels = bytes((96, 96, 96)) * width * height
    bmp = (b'BM' + struct.pack('<IHHI', 54 + len(pixels), 0, 0, 54)
           + struct.pack('<IiiHHIIiiII', 40, width, height, 1, 24, 0,
                         len(pixels), 2835, 2835, 0, 0) + pixels)
    source, jpeg = output / 'camera.bmp', output / 'camera.jpg'
    source.write_bytes(bmp)
    subprocess.run(['/usr/bin/sips', '-s', 'format', 'jpeg', str(source), '--out', str(jpeg)],
                   check=True, capture_output=True)
    photo = jpeg.read_bytes()
    if b'\xff\xc0' not in photo or not photo.endswith(b'\xff\xd9'):
        raise RuntimeError('diagnostic image is not a baseline JPEG')
    requests = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.0'
        timeout = 2

        def do_GET(self):
            requests.append({'path': self.path, 'time': time.time()})
            if self.path != '/img.jpg':
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header('Content-Type', 'image/jpeg')
            self.send_header('Content-Length', str(len(photo)))
            self.end_headers()
            self.wfile.write(photo)

        def log_message(self, *_):
            pass

    server = HTTPServer(('127.0.0.1', 0), Handler)
    server.timeout = 1
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        (output / 'camera-requests.json').write_text(json.dumps(requests, indent=2) + '\n')


class Remote:
    """Small GDB remote client: reads, emulator breakpoints, and continue only."""
    def __init__(self, path, deadline, process):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(1)
        self.buffer = b''
        self.cursor = 0
        self.pending_ack = b''
        while True:
            try:
                self.sock.connect(str(path))
                break
            except (FileNotFoundError, ConnectionRefusedError):
                if process.poll() is not None or time.monotonic() >= deadline:
                    self.sock.close()
                    raise RuntimeError('Dolphin GDB socket did not become ready')
                time.sleep(0.05)

    def send(self, command):
        data = command.encode()
        # Bundle the previous reply ACK with the next request. Dolphin's stub
        # ignores ACKs in a separate command-loop iteration; separate writes
        # otherwise incur its select timeout between every request.
        self.sock.sendall(self.pending_ack + b'$' + data + b'#' + f'{sum(data) & 255:02x}'.encode())
        self.pending_ack = b''

    def byte(self):
        if self.cursor == len(self.buffer):
            self.buffer = self.sock.recv(4096)
            self.cursor = 0
            if not self.buffer:
                raise EOFError('Dolphin closed its debugger socket')
        b = self.buffer[self.cursor:self.cursor + 1]
        self.cursor += 1
        return b

    def receive(self):
        while self.byte() != b'$':
            pass
        data = bytearray()
        while True:
            b = self.byte()
            if b == b'#':
                break
            data.extend(b)
        checksum = self.byte() + self.byte()
        if int(checksum, 16) != sum(data) & 255:
            self.sock.sendall(b'-')
            raise RuntimeError('Debugger packet checksum mismatch')
        self.pending_ack += b'+'
        return data.decode()

    def query(self, command):
        self.send(command)
        return self.receive()

    def read(self, address, length):
        data = self.query(f'm{address:x},{length:x}')
        # RSP errors are three characters (Ehh), never a memory hex payload.
        # Valid memory can start with E, for example an EB80 white XFB pixel.
        if len(data) != length * 2:
            raise RuntimeError(f'Debugger read failed at {address:08x}: {data[:40]}')
        return bytes.fromhex(data)

    def registers(self):
        data = bytes.fromhex(self.query('g'))
        return struct.unpack('>32I', data[:128])


def prepare_image(mode, output):
    original = ROOT / 'private/GGPE02.iso'
    digest = hashlib.md5()
    with original.open('rb') as f:
        for chunk in iter(lambda: f.read(4 << 20), b''):
            digest.update(chunk)
    if digest.hexdigest() != EXPECTED_MD5:
        raise RuntimeError('unsupported source image')
    with original.open('rb') as f:
        f.seek(0x420)
        offset = struct.unpack('>I', f.read(4))[0]
        f.seek(offset)
        head = f.read(0x100)
        info = parse_dol(head)
        for address, (name, expected) in SITES.items():
            f.seek(offset + addr_to_offset(info, address))
            actual = struct.unpack('>I', f.read(4))[0]
            if actual != expected:
                raise RuntimeError(f'{name}: original word {actual:08x} != {expected:08x}')
    if mode != 'bi2-24':
        return original
    dest = output / 'gp2-bi2-24.iso'
    shutil.copyfile(original, dest)
    with dest.open('r+b') as f:
        f.seek(0x444)  # bi2 byte offset 4, not the fourth 32-bit word
        if f.read(4) != bytes.fromhex('03000000'):
            raise RuntimeError('unexpected bi2 memory field')
        f.seek(0x444)
        f.write(bytes.fromhex('01800000'))
    return dest


def run(args):
    output = ROOT / 'build/evidence/g0' / args.name
    output.mkdir(parents=True, exist_ok=False)
    image = prepare_image(args.mode, output)
    user = output / 'user'
    config = user / 'Config'
    config.mkdir(parents=True)
    (config / 'Dolphin.ini').write_text(
        '[Analytics]\nEnabled = False\nPermissionAsked = True\n')
    channels = ['BOOT', 'CORE', 'MI', 'AMMB', 'DVD', 'OSREPORT', 'OSREPORT_HLE', 'HLE']
    (config / 'Logger.ini').write_text(
        '[Options]\nWriteToFile = True\nWriteToConsole = False\nVerbosity = 5\n'
        '[Logs]\n' + ''.join(f'{key} = True\n' for key in channels))
    if args.segaboot:
        firmware = user / 'Triforce/segaboot.gcm'
        firmware.parent.mkdir(parents=True)
        shutil.copyfile(args.segaboot, firmware)
    if args.pipe:
        pipe = user / 'Pipes/g0'
        pipe.parent.mkdir()
        os.mkfifo(pipe)
        mappings = {'Buttons/A': 'Button A', 'Buttons/B': 'Button B',
                    'Buttons/Start': 'Button START', 'Triforce/Coin': 'Button X',
                    'Triggers/L': 'Button L', 'Triggers/R': 'Button R',
                    'Triggers/L-Analog': 'Axis L +', 'Triggers/R-Analog': 'Axis R +',
                    'Main Stick/Left': 'Axis MAIN X -', 'Main Stick/Right': 'Axis MAIN X +',
                    'Main Stick/Up': 'Axis MAIN Y +', 'Main Stick/Down': 'Axis MAIN Y -'}
        keys = {'Buttons/A': 'X', 'Buttons/B': 'Z', 'Buttons/Start': 'Return',
                'Triforce/Coin': '3', 'Triggers/L': 'Q', 'Triggers/R': 'W',
                'Main Stick/Left': 'Left Arrow', 'Main Stick/Right': 'Right Arrow',
                'Main Stick/Up': 'Up Arrow', 'Main Stick/Down': 'Down Arrow'}
        (config / 'GCPadNew.ini').write_text(
            '[GCPad1]\nDevice = Pipe/0/g0\n'
            + ''.join(f'{key} = `{value}`' +
                      (f' | `Quartz/0/Keyboard & Mouse:{keys[key]}`' if args.keyboard and key in keys else '')
                      + '\n' for key, value in mappings.items()))
    command = [str(DOLPHIN), '-u', str(user), '-d' if args.native_trace else '-b', '-e', str(image)]
    settings = {'Core.SIDevice0': '11', 'Core.SerialPort1': '6', 'Core.MMU': 'True',
                'Core.EnableCheats': 'False', 'Interface.ConfirmStop': 'False',
                'Interface.UsePanicHandlers': 'False', 'Input.BackgroundInput': 'True'}
    if args.mode == 'override-24':
        settings.update({'Core.RAMOverrideEnable': 'True', 'Core.MEM1Size': '25165824'})
    if args.trace or args.native_trace:
        # The ARM64 JIT emits breakpoint checks only when this setting is on.
        settings['Interface.DebugModeEnabled'] = 'True'
    if args.native_trace:
        settings['Display.RenderToMain'] = 'True'
        games = user / 'GameSettings'
        games.mkdir()
        (games / 'GNLE82.ini').write_text('[BreakPoints]\n' + ''.join(
            f'${address:08x} nl\n' for address in SITES))
    if args.video:
        settings.update({'Movie.DumpFrames': 'True', 'Movie.DumpFramesSilent': 'True'})
        command.extend(['-C', 'GFX.Settings.DumpFramesAsImages=False',
                        '-C', 'GFX.Settings.BitrateKbps=2500'])
    started = time.monotonic()
    deadline = started + args.seconds
    live = {}
    charged = peak = failures = events = 0
    heap_bounds = {}
    pointer_heaps = {}
    minimum_free = {}
    remote = None
    error = None
    with tempfile.TemporaryDirectory(prefix='gp2-g0-') as temporary, \
            (camera_server(output) if args.camera else nullcontext(None)) as camera_port:
        if camera_port:
            # Preserve Dolphin's distinct local ports for each cabinet.
            redirections = ','.join(
                [f'192.168.29.104-107:80=127.0.0.1:{camera_port}']
                + [f'192.168.29.{150+i}:5000-5008=127.0.0.1:{5000+10*i}-{5008+10*i}'
                   for i in range(4)]
                + [f'192.168.29.{150+i}=127.0.0.1:{50000+1000*i}-{50999+1000*i}'
                   for i in range(4)])
            # Dolphin 2609b's -C parser truncates at a second '='.
            with (config / 'Dolphin.ini').open('a') as ini:
                ini.write(f'[Core]\nTriforceIPRedirections = {redirections}\n')
        if args.trace or args.native_trace:
            settings['General.GDBSocket'] = str(Path(temporary) / 'debug.sock')
        for key, value in settings.items():
            command.extend(['-C', f'Dolphin.{key}={value}'])
        manifest = {'mode': args.mode, 'command': command, 'input_md5': EXPECTED_MD5,
                    'seconds_limit': args.seconds, 'race_complete': False, 'g0_pass': False,
                    'capture_script_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                    'camera_stand_in': args.camera, 'pipe_controller': args.pipe}
        (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
        with (output / 'console.log').open('w') as console, (output / 'trace.jsonl').open('w') as trace:
            process = subprocess.Popen(command, stdout=console, stderr=subprocess.STDOUT)
            print(f'RUN: {args.name}, Dolphin PID {process.pid}', flush=True)
            try:
                if args.trace:
                    remote = Remote(settings['General.GDBSocket'], deadline, process)
                    remote.query('?')
                    for address, (name, _) in SITES.items():
                        if name in ('di_command', 'di_key_setup') and not args.trace_di:
                            continue
                        reply = remote.query(f'Z0,{address:x},4')
                        if reply != 'OK':
                            raise RuntimeError(f'breakpoint {address:08x}: {reply}')
                    remote.send('c')
                    print('TRACE: debugger connected; breakpoints installed', flush=True)
                elif args.native_trace:
                    remote = Remote(settings['General.GDBSocket'], deadline, process)
                    remote.query('?')
                    print('NATIVE: paused; load saved breakpoints in Dolphin, then create '
                          + str(output / 'native-ready'), flush=True)
                    while not (output / 'native-ready').exists():
                        if time.monotonic() >= deadline or process.poll() is not None:
                            raise RuntimeError('native breakpoint setup did not finish')
                        time.sleep(0.1)
                    remote.send('c')
                    print('NATIVE: running log-only breakpoints', flush=True)
                while time.monotonic() < deadline and process.poll() is None:
                    if (output / 'stop').exists():
                        break
                    if remote is None:
                        time.sleep(0.1)
                        continue
                    try:
                        stop = remote.receive()
                    except socket.timeout:
                        continue
                    if not stop.startswith(('T', 'S')):
                        raise RuntimeError(f'unexpected debugger stop: {stop}')
                    pc_field = next((part[3:] for part in stop[3:].split(';')
                                     if part.startswith('40:')), None)
                    pc = int(pc_field, 16) if pc_field else int(remote.query('p40'), 16)
                    if pc not in SITES:
                        raise RuntimeError(f'unexpected debugger PC {pc:08x}')
                    regs = remote.registers()
                    name = SITES[pc][0]
                    record = {'seconds': round(time.monotonic() - started, 4), 'event': name,
                              'pc': f'{pc:08x}', 'r3_r10': list(regs[3:11])}
                    if name in ('OSReport', 'DebugPrintf'):
                        address = regs[3]
                        if 0x80000000 <= address < 0x84000000:
                            record['format'] = remote.read(address, 256).split(b'\0')[0].decode('ascii', 'replace')
                            if record['format'] == '%s\n':
                                record['string'] = remote.read(regs[4], 256).split(b'\0')[0].decode('ascii', 'replace')
                    elif name == 'allocation_return':
                        pointer = regs[3]
                        size = u32(remote.read(pointer - 24, 4), 0)
                        if pointer in live:
                            raise RuntimeError('allocation tracking lost synchronization')
                        live[pointer] = size
                        charged += size
                        peak = max(peak, charged)
                        record.update(pointer=pointer, charged_bytes=size, live_bytes=charged)
                        record['heap_descriptor'] = regs[5]
                        record['heap_capacity'] = u32(remote.read(regs[5], 4), 0)
                        pointer_heaps[pointer] = regs[5]
                        if regs[5] in heap_bounds:
                            start, capacity = heap_bounds[regs[5]]
                            cursor = start
                            free_payload = 0
                            blocks = sorted((p - 32, n) for p, n in live.items()
                                            if pointer_heaps[p] == regs[5])
                            for block, length in blocks + [(start + capacity, 0)]:
                                if block < cursor or block + length > start + capacity:
                                    raise RuntimeError('heap accounting overlap or out-of-range cell')
                                if block > cursor:
                                    free_payload += block - cursor - 32
                                cursor = block + length
                            minimum_free[regs[5]] = min(minimum_free.get(regs[5], free_payload), free_payload)
                            record['heap_free_payload_bytes'] = free_payload
                    elif name == 'free':
                        pointer = regs[4]
                        if pointer:
                            if pointer not in live:
                                raise RuntimeError(f'untracked free {pointer:08x}')
                            charged -= live.pop(pointer)
                            del pointer_heaps[pointer]
                    elif name == 'heap_created' and regs[3] != 0xFFFFFFFF:
                        # USA OSInitAlloc stores HeapArray at r13-23328.
                        array = u32(remote.read(regs[13] - 23328, 4), 0)
                        descriptor = array + 12 * regs[3]
                        capacity, free_head, allocated = struct.unpack('>III', remote.read(descriptor, 12))
                        if descriptor in heap_bounds or allocated:
                            raise RuntimeError('heap recreation requires a new accounting epoch')
                        heap_bounds[descriptor] = (free_head, capacity)
                        record.update(heap_descriptor=descriptor, heap_start=free_head, heap_capacity=capacity)
                    elif name == 'allocation_failed':
                        failures += 1
                    elif name in ('arena_hi', 'arena_lo'):
                        record['physical_mem1'] = u32(remote.read(0x80000028, 4), 0)
                        record['simulated_mem1'] = u32(remote.read(0x800000F0, 4), 0)
                    trace.write(json.dumps(record) + '\n')
                    events += 1
                    if events % 128 == 0:
                        trace.flush()
                    remote.send('c')
            except (RuntimeError, EOFError, OSError, ValueError) as exc:
                error = str(exc)
            finally:
                if remote:
                    remote.sock.close()
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
                manifest.update(returncode=process.returncode, trace_error=error,
                                traced_events=events, observed_peak_charged_bytes=peak,
                                allocation_failures=failures,
                                observed_minimum_heap_free_payload_bytes={hex(k): v for k, v in minimum_free.items()})
                (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(f'CAPTURE: {output.relative_to(ROOT)}, {events} debugger events')
    if args.native_trace:
        try:
            native = summarize_native(user / 'Logs/dolphin.log', ROOT / 'private/GGPE02.iso',
                                      SITES, output / 'native-trace.jsonl')
            manifest.update(native)
            (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
            print(f'NATIVE: {native["traced_events"]} log-only breakpoint events')
            if not native['traced_events']:
                error = error or 'no log-only breakpoint events captured'
        except (ValueError, KeyError, OSError) as exc:
            error = error or f'native trace invalid: {exc}'
        manifest['trace_error'] = error
        (output / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    if error:
        print(f'FAIL: capture incomplete: {error}')
        return 1
    if args.trace and not events:
        print('FAIL: no debugger events captured')
        return 1
    print('PASS: bounded capture finished; Dolphin stopped')
    print('FAIL: G0 remains open; completed race and measured free margin require review')
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['native-48', 'override-24', 'bi2-24'], required=True)
    parser.add_argument('--name', required=True, help='new evidence directory name')
    parser.add_argument('--seconds', type=int, default=120)
    parser.add_argument('--trace', action='store_true', help='observe allocator and reports through GDB')
    parser.add_argument('--trace-di', action='store_true', help='also stop at every DI command (very slow)')
    parser.add_argument('--native-trace', action='store_true', help='use log-only breakpoints; requires loading them in the debugger UI')
    parser.add_argument('--segaboot', type=Path, help='copy an existing local dump into this run')
    parser.add_argument('--camera', action='store_true', help='serve a grey diagnostic camera JPEG locally')
    parser.add_argument('--pipe', action='store_true', help='create a Dolphin pipe controller at user/Pipes/g0')
    parser.add_argument('--video', action='store_true', help='record emulator frames under the isolated user directory')
    parser.add_argument('--keyboard', action='store_true', help='also accept Mac keyboard input with the pipe controller')
    args = parser.parse_args()
    if args.seconds <= 0 or Path(args.name).name != args.name or args.name in ('.', '..'):
        parser.error('use a positive duration and a single directory name')
    if args.trace_di and not args.trace:
        parser.error('--trace-di requires --trace')
    if args.trace and args.native_trace:
        parser.error('choose --trace or --native-trace')
    if args.keyboard and not args.pipe:
        parser.error('--keyboard requires --pipe')
    try:
        return run(args)
    except (RuntimeError, OSError) as exc:
        print(f'FAIL: {exc}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
