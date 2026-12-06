#!/usr/bin/env python3
"""Verify the hardware-test candidate and its local evidence; optionally package it."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import wave

from inspect_image import EXPECTED_MD5, addr_to_offset, parse_dol
from patch import ROOT, digest

EVIDENCE = ROOT / 'build/evidence'

def require(value, message):
    if not value:
        raise ValueError(message)

def read(path):
    return json.loads(path.read_text())

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--package', action='store_true', help='write checksums, sheet and readiness record under dist/')
    args = parser.parse_args()
    try:
        image = ROOT / 'dist/gp2-gc.iso'
        manifest = read(image.with_suffix('.manifest.json'))
        sha = digest(image)
        require(sha == manifest['output_sha256'], 'ISO differs from its manifest')
        require(digest(ROOT / 'private/GGPE02.iso', 'md5') == EXPECTED_MD5, 'original image changed')
        for path, expected in manifest['source_hashes'].items():
            require(digest(ROOT / path) == expected, f'stale image source: {path}')
        compiler = read(ROOT / 'build/shim/build.json')
        require(compiler == manifest['compiler_build'], 'compiler record differs')
        for name, expected in compiler['outputs'].items():
            require(digest(ROOT / 'build/shim' / name) == expected, f'compiled {name} differs')
        require(manifest['shim_runtime_bytes'] <= 0x40000, 'shim exceeds reserved RAM')
        require(not any(p['space'] == 'shim' for p in manifest['patches']), 'normal image includes forced-fault patch')
        # Verify the actual selector in the output DOL, not just the build flag.
        with image.open('rb') as stream:
            stream.seek(0x420)
            dol = struct.unpack('>I', stream.read(4))[0]
            stream.seek(dol)
            info = parse_dol(stream.read(0x100))
            stream.seek(dol + addr_to_offset(info, 0x806f0100 + 0xa40))
            require(stream.read(4) == bytes(4), 'forced fault is enabled in the ISO')
        comp_repro = read(EVIDENCE / 'm5/compiler-reproducibility.json')
        require(comp_repro['passed'] and comp_repro['first'] == compiler == comp_repro['second'], 'compiler reproduction is stale')
        repro = read(EVIDENCE / 'm5/image-reproducibility.json')
        require(repro['passed'] and repro['sha256'] == sha and digest(ROOT / 'build/gp2-repro.iso') == sha,
                'full-image reproduction is missing or stale')
        gate = read(EVIDENCE / 'm4/acceptance.json')
        require(gate['passed'] and gate['image_sha256'] == sha, 'M4 final-image gate is missing or stale')
        require(gate['policy_sha256'] == digest(ROOT / 'tools/run_port.py'), 'controller verifier changed after acceptance')
        prefix = Path(gate['race_runs'][0]).name.removesuffix('-race-1')
        subprocess.run([sys.executable, str(ROOT / 'tools/check_m4.py'), '--same-script', '--prefix', prefix,
                        '--sync-port', Path(gate['synchronous_port']).name,
                        '--reference', Path(gate['reference']).name], check=True)
        runs = ['m5-final-attract-neutral', 'm5-final-menu', 'm5-final-io', 'm5-final-di-verified',
                'm5-fault-cpu-final', 'm5-fault-board-verified']
        for name in runs:
            folder = EVIDENCE / 'port' / name
            result = read(folder / 'result.json')
            require(result['passed'] and all(result['checks'].values()), f'failed capture: {name}')
            build = read(folder / 'build-manifest.json')
            require(build['compiler_build'] == compiler, f'stale compiled shim in {name}')
            if name in runs[:3]:
                require(result['image_sha256'] == sha, f'wrong normal image in {name}')
            else:
                require(build['patches'][:-1] == manifest['patches'], f'diagnostic base patches differ: {name}')
        io_log = (EVIDENCE / 'port/m5-final-io/dolphin.log').read_text(errors='replace')
        require('buttons=11a0 x=204 gas=255 brake=0' in io_log and
                'buttons=00c0 x=52 gas=0 brake=255' in io_log, 'final-image controller combinations missing')
        poison = read(EVIDENCE / 'port/m5-final-di-verified/bss-initialization.json')
        require(poison['passed'] and poison['bytes'] == manifest['shim_bss_bytes'], 'BSS poison test is stale')
        fault_review = read(EVIDENCE / 'm5/fault-review.json')
        for kind, name in [('cpu', 'm5-fault-cpu-final'), ('board', 'm5-fault-board-verified')]:
            folder = EVIDENCE / 'port' / name
            memory = read(folder / 'panel-memory.json')
            raw = (folder / 'framebuffer.yuyv').read_bytes()
            require(len(raw) == 640 * 480 * 2 and set(raw[1::2]) == {128} and set(raw[::2]) == {16, 235},
                    f'corrupt {kind} framebuffer')
            expected = ([f'FAULT TEST LOG {i:02d}' for i in range(7, 25)] + ['Unhandled Exception 2', '']
                        if kind == 'cpu' else [f'FAULT TEST LOG {i:02d}' for i in range(6, 25)] +
                        ['UNHANDLED: BB SI opcode value=0000007f'])
            require(memory['logs'] == expected, f'last20 logs differ: {kind}')
            registers = memory['registers']
            if kind == 'cpu':
                require([registers[i] for i in (14, 15, 31)] == ['14141414', '15151515', '31313131'],
                        'CPU register markers differ')
            else:
                require(registers[4] == '0000007f', 'board failure argument differs')
            review = fault_review['captures'][name]
            require(review['inspected'] and digest(folder / review['screenshot']) == review['screenshot_sha256'],
                    f'fault visual review missing or changed: {kind}')
        audio_dir = EVIDENCE / 'port/m5-final-attract-neutral'
        require(read(audio_dir / 'inputs.json') == [], 'attract capture contains scripted inputs')
        pad = re.findall(r'PAD: connected=(\d+) buttons=([0-9a-f]+) x=(\d+) gas=(\d+) brake=(\d+)',
                         (audio_dir / 'dolphin.log').read_text(errors='replace'))
        require(bool(pad) and all(p == ('1', '0080', '128', '0', '0') for p in pad),
                'attract controller was not neutral')
        sound = False
        for record in read(audio_dir / 'audio-snapshot.json'):
            if 'dspdump' not in record['copy']:
                continue
            path = audio_dir / record['copy']
            require(digest(path) == record['copy_sha256'], 'audio copy changed')
            with wave.open(str(path)) as audio:
                pcm = audio.readframes(audio.getnframes())
                require(audio.getsampwidth() == 2, 'unexpected PCM width')
            sound = any(pcm[i:i+2] != b'\0\0' for i in range(0, len(pcm), 2))
            require(record['peak'] > 0 and record['nonzero_samples'] > 0, 'silent attract capture')
        require(sound, 'nonzero DSP attract sound missing')
        review = read(EVIDENCE / 'm5/final-visual-review.json')
        require(review['image_sha256'] == sha, 'visual review is stale')
        for record in review['screenshots']:
            path = ROOT / record['path']
            require(record['inspected'] and digest(path) == record['sha256'], 'reviewed screenshot changed')
        required_runs = set(gate['race_runs'] + [gate['synchronous_port'], gate['reference']] +
                            [f'build/evidence/port/{name}' for name in ('m5-final-menu', 'm5-final-io')])
        require(required_runs <= {str(Path(r['path']).parents[3]) for r in review['screenshots']}, 'visual review does not cover every run')
        readiness = {'verified_at': datetime.now(timezone.utc).isoformat(),
                     'ready_for_hardware_test': True, 'console_result': None, 'image_sha256': sha,
                     'image_bytes': image.stat().st_size, 'shim_runtime_bytes': manifest['shim_runtime_bytes'],
                     'evidence_runs': runs, 'm4': gate, 'card_written': False}
        if args.package:
            sheet = ROOT / 'docs/hardware-test.md'
            text = re.sub(r'^Build:.*$', f'Build: `{sha}`', sheet.read_text(), flags=re.MULTILINE)
            sheet.write_text(text)
            shutil.copyfile(sheet, ROOT / 'dist/HARDWARE-TEST.md')
            (ROOT / 'dist/SHA256SUMS').write_text(f'{sha}  dist/gp2-gc.iso\n')
            (ROOT / 'dist/hardware-readiness.json').write_text(json.dumps(readiness, indent=2) + '\n')
        print('PASS: reproducible final image and required emulator evidence are ready for hardware testing')
        print('SHA256:', sha)
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print('FAIL: hardware readiness: ' + str(error), file=sys.stderr)
        return 1
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
