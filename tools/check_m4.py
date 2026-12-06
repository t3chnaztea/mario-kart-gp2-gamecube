#!/usr/bin/env python3
"""Verify saved M4 runs against the current image and the selected criterion."""
import argparse
import json
from pathlib import Path

from inspect_image import EXPECTED_MD5
from patch import ROOT, digest
from run_port import drive_commands


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--prefix', required=True)
    parser.add_argument('--sync-port', required=True)
    parser.add_argument('--reference', required=True)
    parser.add_argument('--same-script', action='store_true',
                        help='use the feedback-script checkpoint gate documented in README.md on2026-12-05')
    args = parser.parse_args()
    for name in (args.prefix, args.sync_port, args.reference):
        if Path(name).name != name or name in ('.', '..'):
            parser.error('use single evidence directory names')
    root = ROOT / 'build/evidence'
    races = [root / 'port' / f'{args.prefix}-race-{i}' for i in (1, 2, 3)]
    sync = root / 'port' / args.sync_port
    reference = root / 'reference' / args.reference
    def read(folder, name):
        return json.loads((folder / name).read_text())
    def require(condition, message):
        if not condition:
            raise ValueError(message)
    def mode(folder, native=False):
        command = read(folder, 'command.json')
        settings = [s for s in command if s.startswith('Dolphin.')]
        require('Dolphin.Core.MEM1Size=25165824' in settings, '24MiB override missing')
        require('Dolphin.Core.RAMOverrideEnable=True' in settings, 'RAM override disabled')
        require(f'Dolphin.Core.SIDevice0={11 if native else 6}' in settings, 'wrong SI mode')
        require(f'Dolphin.Core.SerialPort1={6 if native else 255}' in settings, 'wrong EXI mode')
    try:
        image_sha = digest(ROOT / 'dist/gp2-gc.iso')
        manifest = read(ROOT / 'dist', 'gp2-gc.manifest.json')
        require(image_sha == manifest['output_sha256'], 'current image does not match manifest')
        for path, sha in manifest['source_hashes'].items():
            require(digest(ROOT / path) == sha, f'image source changed: {path}')
        require(digest(ROOT / 'private/GGPE02.iso', 'md5') == EXPECTED_MD5, 'original changed')
        minima = []
        for folder in races:
            result = read(folder, 'result.json')
            race = read(folder, 'race-result.json')
            require(result['passed'] and race['passed'], f'race failed: {folder.name}')
            require(result['image_sha256'] == image_sha, 'acceptance images differ')
            require(race['checks'].get('heap checkpoint follows saved results frame'), 'late heap report missing')
            require(race['minimum_free_payload'] > 256 * 1024 and race['allocation_failures'] == 0, 'heap check failed')
            require((folder / race['screenshot']).is_file(), 'results PNG missing')
            mode(folder)
            minima.append(race['minimum_free_payload'])
        recorded = read(sync, 'result.json')
        replay = read(reference, 'result.json')
        source = read(reference, 'source.json')
        expected_mode = 'drive unchanged native (diagnostic)' if args.same_script else 'replay unchanged native reference'
        require(source['mode'] == expected_mode, 'native reference used the wrong controller mode')
        require(recorded['passed'] and recorded['image_sha256'] == image_sha, 'synchronous source race failed or stale')
        require(replay['passed'], 'unchanged native reference replay failed')
        expected_clock = 'VI retraces' if source.get('input_clock') == 'retrace' else 'VI waits'
        require(source['menu_clock'] == expected_clock, 'native menu replay was not frame synchronized')
        require(source.get('input_clock', 'wait') == read(sync, 'source.json').get('input_clock', 'wait'), 'recording and replay clocks differ')
        require(source['inputs_sha256'] == digest(sync / 'inputs.json'), 'native menu source differs')
        require(source['driving_sha256'] == digest(sync / 'driving.json'), 'native race source differs')
        require(source['memory_writes'] is False, 'reference wrote game memory')
        mode(sync)
        mode(reference, native=True)
        sent = read(sync, 'inputs.json')
        received = read(reference, 'inputs.json')
        counts = {}
        groups = [('recorded menu', 'recorded menu')]
        if not args.same_script:
            groups.append(('synchronous driver', 'recorded race'))
        for origin, destination in groups:
            before = [e for e in sent if e['origin'] == origin]
            after = [e for e in received if e['origin'] == destination]
            require(bool(before) and len(before) == len(after), f'{origin} event counts differ')
            require([e['command'] for e in before] == [e['command'] for e in after], f'{origin} values differ')
            require([e['frame'] - before[0]['frame'] for e in before] ==
                    [e['frame'] - after[0]['frame'] for e in after], f'{origin} frame offsets differ')
            counts[origin] = len(before)
        policy_records = {}
        if args.same_script:
            for folder, events in ((sync, sent), (reference, received)):
                observations = read(folder, 'driving.json')
                require(bool(observations), 'feedback observations missing')
                commands = []
                for observation in observations:
                    expected = drive_commands(observation['telemetry'], observation['frame'] - 1)
                    require(expected is not None, 'feedback observation is incomplete')
                    if expected['goal'] and expected['lap'] >= 3:
                        expected['commands'] = ['RELEASE R', 'SET R 0', 'SET MAIN 0.5 0.5']
                    require(expected['commands'] == observation['commands'], 'controller differs from the shared policy')
                    require(expected['lap'] == observation['lap'] and expected['goal'] == observation['goal'], 'lap/goal observation differs')
                    commands.extend(expected['commands'])
                actual = [e['command'] for e in events if e['origin'] == 'synchronous driver']
                require(actual == commands, 'physical pad commands differ from the shared policy')
                require(any(e['lap'] >= 3 and e['goal'] for e in observations), 'feedback run did not reach the player goal')
                policy_records[folder.name] = len(observations)
        require((sync / recorded['screenshot']).is_file(), 'source results PNG missing')
        require((reference / replay['screenshot']).is_file(), 'native results PNG missing')
        acceptance = {'passed': True, 'image_sha256': image_sha,
                      'race_runs': [str(p.relative_to(ROOT)) for p in races],
                      'minimum_free_payloads': minima, 'allocation_failures': [0, 0, 0],
                      'synchronous_port': str(sync.relative_to(ROOT)),
                      'reference': str(reference.relative_to(ROOT)), 'controller_event_counts': counts,
                      'criterion': 'same feedback-script checkpoints; accepted2026-12-05' if args.same_script else 'exact recorded input replay',
                      'policy_sha256': digest(ROOT / 'tools/run_port.py'),
                      'policy_observations_verified': policy_records,
                      'timing': 'same controller policy; menu strings/VI offsets match' if args.same_script else 'identical command strings and VI offsets per menu/race phase',
                      'console_result': None}
        (root / 'm4').mkdir(exist_ok=True)
        (root / 'm4/acceptance.json').write_text(json.dumps(acceptance, indent=2) + '\n')
    except (OSError, KeyError, ValueError) as exc:
        print('FAIL: M4 acceptance: ' + str(exc))
        return 1
    print('PASS: M4 three consecutive races, heap margin and same feedback-script checkpoints on unchanged native image' if args.same_script else
          'PASS: M4 three consecutive races, heap margin and unchanged native replay with identical input values/frame offsets')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
