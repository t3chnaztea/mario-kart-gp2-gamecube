#!/usr/bin/env python3
"""Verify first shim trap in retail GameCube mode, at 24 MiB, without heavy tracing."""
import argparse
import json
from pathlib import Path
import subprocess
import struct
import time

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--name', required=True)
    parser.add_argument('--seconds', type=int, default=20)
    args = parser.parse_args()
    if Path(args.name).name != args.name or args.name in ('.', '..') or args.seconds <= 0:
        parser.error('use a single directory name and positive timeout')
    output = ROOT / 'build/evidence/m1' / args.name
    output.mkdir(parents=True, exist_ok=False)
    user = output / 'user'
    config = user / 'Config'
    config.mkdir(parents=True)
    (config / 'Dolphin.ini').write_text('[Analytics]\nEnabled = False\nPermissionAsked = True\n')
    (config / 'Logger.ini').write_text(
        '[Options]\nWriteToFile = True\nWriteToConsole = False\nVerbosity = 4\n'
        '[Logs]\nBOOT = True\nCORE = True\nMI = True\nOSREPORT = True\nOSREPORT_HLE = True\n')
    command = ['/Applications/Dolphin.app/Contents/MacOS/Dolphin', '-u', str(user),
               '-b', '-e', str(ROOT / 'dist/gp2-gc.iso')]
    settings = {'Core.SIDevice0': '6', 'Core.SerialPort1': '255', 'Core.SlotA': '255',
                'Core.SlotB': '255', 'Core.MMU': 'True', 'Core.RAMOverrideEnable': 'True',
                'Core.MEM1Size': '25165824', 'Core.EnableCheats': 'False',
                'Interface.UsePanicHandlers': 'False', 'Interface.ConfirmStop': 'False'}
    for key, value in settings.items():
        command.extend(['-C', f'Dolphin.{key}={value}'])
    required = ['(GGPE02)', 'gp2-gc M1 shim v0.1', 'Memory 24 MB',
                'Arena : 0x806ecbe0 - 0x81760000',
                'TRAP: DI command=000000a8 arg1=00000000 arg2=00000020']
    (output / 'command.json').write_text(json.dumps(command, indent=2) + '\n')
    logfile = user / 'Logs/dolphin.log'
    data = ''
    with (output / 'console.log').open('w') as console:
        process = subprocess.Popen(command, stdout=console, stderr=subprocess.STDOUT)
        deadline = time.monotonic() + args.seconds
        try:
            while process.poll() is None and time.monotonic() < deadline:
                if logfile.exists():
                    data = logfile.read_text(errors='replace')
                    if all(token in data for token in required):
                        break
                time.sleep(0.1)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    if logfile.exists():
        data = logfile.read_text(errors='replace')
    (output / 'dolphin.log').write_text(data)
    checks = {token: token in data for token in required}
    with (ROOT / 'dist/gp2-gc.iso').open('rb') as image:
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
    build = json.loads((ROOT / 'build/build-manifest.json').read_text())
    result = {'checks': checks, 'passed': all(checks.values()), 'returncode': process.returncode,
              'image_sha256': build['output_sha256'], 'mode': 'retail GameCube, 24 MiB'}
    (output / 'result.json').write_text(json.dumps(result, indent=2) + '\n')
    for token, passed in checks.items():
        print(('PASS: ' if passed else 'FAIL: ') + token)
    print('PASS: M1 first trap in retail GameCube mode at 24 MiB' if result['passed'] else
          'FAIL: M1 first-trap gate; inspect ' + str(output / 'dolphin.log'))
    return 0 if result['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
