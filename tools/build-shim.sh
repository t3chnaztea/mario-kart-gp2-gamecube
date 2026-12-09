#!/bin/bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["toolchain"]["image"])' "$ROOT/sources.lock.json")"
mkdir -p "$ROOT/build/shim"
COPYFILE_DISABLE=1 tar --no-xattrs -C "$ROOT/shim" -cf - entry.S panel.S panel.c panel.h main.c log.h mediaboard.c mediaboard.h offline_network.c backup.c baseboard.c card.c card_mem.c card_mem.h mc_fs.c mc_fs.h mc_exi.c mc_exi.h mc_store.c mc_store.h baseboard.h jvs.c pad.c pad_input.h reboot.c telemetry.c di_selftest.c sdk.h link.ld loader.S | docker run --rm -i "$IMAGE" sh -c '
 set -e
 P=/opt/devkitpro/devkitPPC/bin
 mkdir /w && cd /w && tar -xf -
 build() {
 $P/powerpc-eabi-gcc -mcpu=750 -meabi -mhard-float -msdata=none -ffreestanding -nostdlib -Os -Wall -Wextra -fno-builtin -fno-asynchronous-unwind-tables -fno-unwind-tables -Wl,--build-id=none -Wl,-T,link.ld $2 entry.S panel.S panel.c main.c mediaboard.c offline_network.c backup.c baseboard.c card.c card_mem.c mc_fs.c mc_exi.c mc_store.c jvs.c pad.c reboot.c telemetry.c di_selftest.c -lgcc -o shim$1.elf
 $P/powerpc-eabi-objcopy -O binary -j .shim shim$1.elf shim$1.bin
 $P/powerpc-eabi-nm -n shim$1.elf > shim$1.symbols
 $P/powerpc-eabi-gcc -mcpu=750 -meabi -nostdlib -Wl,--just-symbols=shim$1.elf -Wl,--build-id=none -Wl,-Ttext=0x806f0000 -Wl,-e,shim_load_entry loader.S -o loader$1.elf
 $P/powerpc-eabi-objcopy -O binary -j .text loader$1.elf loader$1.bin
 $P/powerpc-eabi-nm -n loader$1.elf > loader$1.symbols
 }
 build "" ""
 build -doubledash -DGP2_LAYOUT_DOUBLEDASH
 build -memcard -DGP2_MEMCARD
 build -doubledash-memcard "-DGP2_LAYOUT_DOUBLEDASH -DGP2_MEMCARD"
 tar -cf - shim.elf shim.bin shim.symbols loader.elf loader.bin loader.symbols \
   shim-doubledash.elf shim-doubledash.bin shim-doubledash.symbols loader-doubledash.elf loader-doubledash.bin loader-doubledash.symbols \
   shim-memcard.elf shim-memcard.bin shim-memcard.symbols loader-memcard.elf loader-memcard.bin loader-memcard.symbols \
   shim-doubledash-memcard.elf shim-doubledash-memcard.bin shim-doubledash-memcard.symbols loader-doubledash-memcard.elf loader-doubledash-memcard.bin loader-doubledash-memcard.symbols' | tar -C "$ROOT/build/shim" -xf -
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
def layout(suffix):
    symbols = {parts[2]: int(parts[0], 16) for line in (root / f'build/shim/shim{suffix}.symbols').read_text().splitlines()
               if len(parts := line.split()) == 3}
    result = {label: symbols[symbol] for label, symbol in
              [('data_bytes', '__shim_data_size'), ('bss_bytes', '__shim_bss_size'),
               ('runtime_bytes', '__shim_runtime_size')]}
    result['backup_address'] = symbols['backup']
    loader_symbols = {parts[2]: int(parts[0], 16) for line in (root / f'build/shim/loader{suffix}.symbols').read_text().splitlines()
                      if len(parts := line.split()) == 3}
    result.update({name: loader_symbols[name] for name in ('shim_bss_begin', 'shim_load_ready')})
    assert result['data_bytes'] == (root / f'build/shim/shim{suffix}.bin').stat().st_size
    return result
record['layout'] = layout('')
# Optional Double Dash controller layout. Same sources, -DGP2_LAYOUT_DOUBLEDASH.
record['doubledash'] = {'outputs': {p: digest(root / 'build/shim' / p)
                                    for p in ('shim-doubledash.bin', 'loader-doubledash.bin')},
                        'layout': layout('-doubledash')}
for variant in ('memcard', 'doubledash-memcard'):
    record[variant] = {'outputs': {f'{name}-{variant}.bin': digest(root / f'build/shim/{name}-{variant}.bin') for name in ('shim', 'loader')},
                       'layout': layout('-' + variant)}
(root / 'build/shim/build.json').write_text(json.dumps(record, indent=2) + '\n')
PY
echo 'PASS: freestanding media-board shim built'
