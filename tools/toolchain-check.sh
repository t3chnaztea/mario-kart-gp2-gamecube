#!/bin/bash
# Prove the pinned devkitPPC container can build a freestanding Gekko blob.
# Source goes in and output comes out through tar pipes, so Docker file sharing
# for /Volumes is not needed.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
IMAGE="$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["toolchain"]["image"])' "$ROOT/sources.lock.json")"
OUT="$ROOT/build/toolchain"
mkdir -p "$OUT"
COPYFILE_DISABLE=1 tar --no-xattrs -C "$ROOT/tests/toolchain" -cf - smoke.c | docker run --rm -i "$IMAGE" sh -c '
  set -e
  P=/opt/devkitpro/devkitPPC/bin
  mkdir /w && cd /w && tar -xf -
  $P/powerpc-eabi-gcc --version | head -1 >&2
  $P/powerpc-eabi-gcc -mcpu=750 -meabi -mhard-float -ffreestanding -nostdlib -O2 -fno-asynchronous-unwind-tables \
    -Wl,-Ttext=0x817C0000 -Wl,-e,smoke_entry smoke.c -o smoke.elf
  $P/powerpc-eabi-objcopy -O binary -j .text smoke.elf smoke.bin
  tar -cf - smoke.elf smoke.bin' | tar -C "$OUT" -xf -
# addi r3,r3,1 ; blr
if [ "$(xxd -p "$OUT/smoke.bin" | tr -d '\n')" = "386300014e800020" ]; then
  echo "PASS: toolchain builds Gekko code ($IMAGE)"
else
  echo "FAIL: unexpected output: $(xxd -p "$OUT/smoke.bin" | head -c 64)"; exit 1
fi
