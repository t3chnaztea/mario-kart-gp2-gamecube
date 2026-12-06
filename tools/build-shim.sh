#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["toolchain"]["image"])' "$ROOT/sources.lock.json")"
mkdir -p "$ROOT/build/shim"
COPYFILE_DISABLE=1 tar --no-xattrs -C "$ROOT/shim" -cf - entry.S panel.S panel.c panel.h main.c log.h mediaboard.c mediaboard.h offline_network.c backup.c baseboard.c card.c baseboard.h jvs.c pad.c pad_input.h reboot.c telemetry.c di_selftest.c sdk.h link.ld loader.S | docker run --rm -i "$IMAGE" sh -c '
 set -e
 P=/opt/devkitpro/devkitPPC/bin
 mkdir /w && cd /w && tar -xf -
 $P/powerpc-eabi-gcc -mcpu=750 -meabi -mhard-float -msdata=none -ffreestanding -nostdlib -Os -Wall -Wextra -fno-builtin -fno-asynchronous-unwind-tables -fno-unwind-tables -Wl,--build-id=none -Wl,-T,link.ld entry.S panel.S panel.c main.c mediaboard.c offline_network.c backup.c baseboard.c card.c jvs.c pad.c reboot.c telemetry.c di_selftest.c -lgcc -o shim.elf
 $P/powerpc-eabi-objcopy -O binary -j .shim shim.elf shim.bin
 $P/powerpc-eabi-nm -n shim.elf > shim.symbols
 $P/powerpc-eabi-gcc -mcpu=750 -meabi -nostdlib -Wl,--just-symbols=shim.elf -Wl,--build-id=none -Wl,-Ttext=0x806f0000 -Wl,-e,shim_load_entry loader.S -o loader.elf
 $P/powerpc-eabi-objcopy -O binary -j .text loader.elf loader.bin
 $P/powerpc-eabi-nm -n loader.elf > loader.symbols
 tar -cf - shim.elf shim.bin shim.symbols loader.elf loader.bin loader.symbols' | tar -C "$ROOT/build/shim" -xf -
python3 - "$ROOT" <<'PY'
import hashlib, json, sys
from pathlib import Path
root = Path(sys.argv[1])
def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
sources = ['tools/build-shim.sh', 'sources.lock.json']
sources += sorted(str(p.relative_to(root)) for p in (root / 'shim').iterdir() if p.is_file())
record = {'source_hashes': {p: digest(root / p) for p in sources},
          'outputs': {p: digest(root / 'build/shim' / p) for p in ('shim.bin', 'loader.bin')}}
symbols = {parts[2]: int(parts[0], 16) for line in (root / 'build/shim/shim.symbols').read_text().splitlines()
           if len(parts := line.split()) == 3}
record['layout'] = {label: symbols[symbol] for label, symbol in
                    [('data_bytes', '__shim_data_size'), ('bss_bytes', '__shim_bss_size'),
                     ('runtime_bytes', '__shim_runtime_size')]}
record['layout']['backup_address'] = symbols['backup']
loader_symbols = {parts[2]: int(parts[0], 16) for line in (root / 'build/shim/loader.symbols').read_text().splitlines()
                  if len(parts := line.split()) == 3}
record['layout'].update({name: loader_symbols[name] for name in ('shim_bss_begin', 'shim_load_ready')})
assert record['layout']['data_bytes'] == (root / 'build/shim/shim.bin').stat().st_size
(root / 'build/shim/build.json').write_text(json.dumps(record, indent=2) + '\n')
PY
echo 'PASS: freestanding media-board shim built'
