# Architecture

Design as of 2026-12-05. M1 is built and tested through the first disc-command
trap in retail Dolphin at 24 MiB. Media-board code now passes isolated tests;
EXI and JVS integration now reaches attract scenes and the full GAME TEST MENU.
The combined M2/M3 gate passed at19:32 CST. M4 passed three sequential retail24MiB player races. The unchanged native
image also finished under the same feedback script. The project accepted this
checkpoint criterion after fixed recordings failed on the same build. M5
preparation is in progress. Items
marked **(verify)** come from reading, not from a run.

## The machine difference

| Part | Triforce | Retail GameCube | Port's answer |
|---|---|---|---|
| CPU, GPU, DSP, 16 MiB audio RAM | GameCube board | Same | Nothing to do |
| Main RAM | Image asks for 48 MiB | 24 MiB | Set `bi2.bin` to 24 MiB. Gate G0 measures the fit. |
| Boot | Segaboot loads the game from the media board | IPL or Swiss runs the disc's apploader | The image already has a GameCube disc layout. Swiss boots it. |
| Game files | AM-Mediaboard, read through DI commands | Disc drive or ODE on DI | Plain reads go to the ODE. Media board commands go to the shim. |
| Controls, coins, test switch | AM-Baseboard on the SI bus, JVS I/O behind it | Controllers on the SI bus | Shim answers baseboard requests from controller port 1. |
| Settings and bookkeeping | Baseboard backup memory on EXI | Memory cards on EXI | Shim answers from RAM. Memory card later. |
| Card reader, camera, wheel motor | Serial ports on the baseboard | None | Patched out or answered "absent". |
| Cabinet link | Network through the media board | None | Link wait patched out. |

## Pieces

```
private/GGPE02.iso ──> tools/patch.py ──> dist/gp2-gc.iso ──> Dolphin (GameCube mode, 24 MiB)
                            ▲                                  └─> CubeODE card ─> Swiss ─> console
        shim/ (devkitPPC) ──┤
        patches/*.toml ─────┘
```

### Patcher (`tools/patch.py`, M1)

Offline, deterministic, Python standard library.

1. Verify the input (`tools/inspect_image.py` logic: MD5, build signature).
2. Read `main.dol`. Apply each row of `patches/`, checking the original word first.
3. Append a low entry loader plus the shim bytes as a new DOL text section at `0x806F0000`. The DOL has 5 free text slots and 3 free data slots. Set the entry to the loader, which copies the shim to high RAM and then starts the original entry at `0x80003154`.
4. Write `bi2.bin` byte offset 4 (image offset `0x444`) = `0x01800000`.
5. Write the new image. Unchanged files keep their offsets, so the FST stays valid. If `main.dol` grows past its slot, relocate it and fix the header at `0x420`.
6. Write `build/build-manifest.json`: input hash, source commit, shim hash, output hash.

The patcher relocates the DOL to image offset `0x1E000040`, after 64 zero bytes.
An isolated DI test verifies a read extending 20 bytes past the source image.
A guarded FST word changes
`boot.id` to `boot.gc`. Dolphin uses the former filename to detect Triforce
volumes, independently of the selected SI/EXI devices
(`refs/Dolphin/Source/Core/DiscIO/VolumeGC.cpp:41-53`). The file contents and
all original game-file offsets remain unchanged. Header ID remains `GGPE02`.

### Shim (`shim/`, M1 to M3)

A freestanding Gekko blob at `0x81760000`. Runtime budget: 256 KiB for code,
data and buffers. M1 used 4,169 bytes. M2 uses 12,064 serialized bytes plus
41,568 bytes of BSS historically. Current M5 candidate serialized bytes:31,136;
cold-zeroed BSS including persistent state:161,440; runtime:192,576.
These totals include the diagnostic code and its buffers.
The initial copy loader occupies at most 256 bytes at `0x806F0000`; the shim's
serialized bytes follow at `0x806F0100`. This staging section must end below
`0x80700000`, limiting serialized code/data to less than 64 KiB. BSS is NOLOAD;
the loader clears it explicitly at the final high address. The collision and
256 KiB budget checks cover both serialized bytes and BSS. The debugger test
fills all BSS with `0xA5`, checks the fill, resumes the loader, then verifies
zero bytes after its stores and cache flush.
The original apploader rejected loading the shim directly into high RAM.
The copy loader flushes data and instruction caches before SDK startup.

The guarded `OSSetArenaHi` hook at `0x80256600` caps its argument at
`0x81760000` and preserves the original SDA store. M1's SDK banner confirms
arena `0x806ECBE0` to `0x81760000`. SDK arena clearing erases the low staging
copy after it has been used. The high copy lies below the FST at `0x817B7B80`.
The logger routes `OSReport` through real IPL UART EXI writes, which Dolphin
logs. It has a fixed ring of 20 lines, a bounded poll and no heap or libogc.

Modules, each a port of Nintendont code that today runs on the Wii's ARM CPU:

| Shim module | Stands in for | Port from | Check against |
|---|---|---|---|
| `mediaboard` | AM-Mediaboard DI commands (DIMM size, Segaboot version, serial, network status, execute) | `refs/Nintendont/kernel/DI.c` (Triforce branch), `TRI.c` | Dolphin `Source/Core/Core/HW/DVD/AMMediaboard.cpp`, `refs/OpenGP/docs/triforce.md` |
| `baseboard` | AM-Baseboard SI requests, status switches | `refs/Nintendont/kernel/GCAM.c`, `SI.c` | Dolphin `HW/SI/SI_DeviceAMBaseboard.cpp` |
| `jvs` | Namco JVS I/O board ("namco ltd.;FCA-1"): switches, 3 analog channels, coins | `refs/Nintendont/kernel/JVSIO.c`, `JVSIOMessage.c` | Dolphin `HW/Triforce/JVSIO.cpp` |
| `backup` | Baseboard backup memory over EXI, seeded for free play | `refs/Nintendont/kernel/EXI.c`, commit `1aff60c` | `refs/OpenGP/docs/triforce.md` (settings block `0x805986C0`) |
| `pad` | Reads controller port 1 for the modules above | `refs/Nintendont/kernel/asm/PADReadGP.S` | The game's own SDK `PADRead` |
| `panel` | Text on screen for faults and the last log lines (M5) | New | None |
| `log` | `OSReport` hook to Dolphin's log; ring buffer for the panel | `TRI.c` (commented `OSReportDM` lines) | None |

How the game reaches the shim: Nintendont patches low-level DI, SI and EXI
routines to exchange data with its ARM kernel through fixed memory addresses
(`0x13003xxx`, Wii MEM2). Those addresses don't exist on a GameCube. The port
uses direct calls into the shim. M1's guarded hooks are in `patches/m1.toml`:
`OSReport`, `OSSetArenaHi` and the DI command writer at `0x80285C44`.
SI/EXI hooks are guarded in `patches/m3.toml`. The EXI layer keeps a 64 KiB
backup in RAM. The SI layer schedules deferred baseboard completions, polls
retail controller port 1 directly, and builds escaped/checksummed FCA-1 JVS
replies. Wheel serial acknowledgements and an empty1231LR reader use fixed buffers.

SI bus conflict: the arcade's baseboard sits where controller 1 does. The shim owns port 1. It polls the controller itself and builds the baseboard's reply, so the game's baseboard code never touches the real bus.

DI path: the game's plaintext writer accepts opcode `0xA8`, but its arcade
wire encoding encrypts the command words. Ordinary reads therefore need
translation to retail command encoding before they reach the ODE. M1 stops
at the first plaintext disc-ID read: `0xA8`, offset 0, length 32. M2 forwards
ordinary reads through the original DMA routine and interrupt handler. Board
replies complete through a separate SDK alarm at 100 us, preserving deferred
callbacks. The media module latches IRQ status, applies masks and schedules
deferred callbacks. Hardware-test replies use two phases. Phase 2 starts after
phase 1 has been copied to the DMA buffer, so the software queue cannot lose
an unread first reply. The EXI transport binds these IRQ adapters.
`di_selftest.c` verifies file samples, callbacks, IRQs, both hardware-test paths
and offline socket replies without entering JVS. Full-game EXI and JVS startup now works in retail Dolphin at24 MiB.
The combined gate passed with same-image sound, menu and controller evidence.
The first attract loop intentionally mutes sound; no sound patch is used.
G0's original DI inventory covers only the scenes reached in that capture.

Network command storage preserves 512 bytes for each of 64 slots at the
original 4 KiB stride. G0 observed reads of 512 bytes and writes of at most
96 bytes per slot. The unused address gaps consume no shim RAM. A 4 KiB data
buffer covers the observed transfers (largest: 2,240 bytes) and aliases the
documented TX/RX addresses. Bounds violations stop with a diagnostic. The
offline socket layer allocates handles and reports refused connections or
would-block accepts. It opens no host or console network connection.

The original M2 gate depends on M3: `AcLib_Init` initializes JVS before HSD's
first disc access. The project combined M2/M3 on2026-12-05. The isolated DI
test is supplemental evidence, not a full-game gate pass.

### Retail warm restart

The original test switch ends the main loop, saves256 bytes and runs an arcade
reboot program. That program stops before the test menu on a retail boot.
`reboot.c` replaces `AmBoot_Reboot` and `AmBoot_GetSavedRegion` at USA addresses
`0x802878CC` and `0x802879C4`. It keeps the save region and toggles test mode on
entry/exit, matching Nintendont's test-menu behavior.

The restart disables interrupts, switches to its own high stack, reads the disc
header and patched DOL with native A8 DMA, reloads the original sections and
flushes data/instruction caches. It skips the cold shim staging section. It
clears transient shim BSS, flushes persistent settings, then enters the game's
original `__start` at `0x80003154`. The game resets its own stack/SDA/BSS.
No SDK code runs while its sections are being overwritten. Sections must stay
within the supported USA executable range. Reads have bounded timeouts.

`.persist` holds backup RAM, saved-region/test state and the warm stack.
The cold entry loader clears it as part of its complete NOLOAD zero range.
Warm restart retains it. The diagnostic checks cold poison clearing and a
pattern retained through an actual warm DOL reload. Dolphin proof is not a
console result.

### M4 observation and input replay

Three original-word-guarded hooks observe successful/failed allocations and
native VI waits. The allocation observer sums each free cell's size minus its
32-byte header after every successful allocation. Frees cannot lower this
quantity. It records the exact minimum without per-allocation UART traffic.
The VI observer reports scene/cup/round/race flags and the accumulated minimum.
The runner waits for a new heap report after saving the results frame.

The JVS analog conversion follows pinned Dolphin's MarioKartGP adapter and
Common::ExpandValue: an8-bit value becomes `(v << 8) | ((v & 1) ? 255 : 0)`.
Repeating the full byte was incorrect. For example neutral128 must become
0x8000, not0x8080. Native raw JVS observations exposed the difference. The
host controller driver chooses the nearest physical byte under this same
conversion. Current acceptance uses the corrected image; earlier race passes
remain evidence for their historical image only.

DRIVE/AXIS samples expose the player's kart transform, lap count and
the next checkpoint. The host computes steering from the game's mirrored-X
matrix convention. It sends normal controller pipe commands. The shim and host
never write kart position, physics, lap count or race results. The game's
matrix getter can refresh a dirty cached render transform. It is not a pure
memory read; the host debugger recorder instead reads the existing cache.

`clResult_Create` at USA80247C40 gets a guarded factory wrapper. It calls the
original constructor before logging a result checkpoint. This is necessary
because the results flow keeps sync state45. The runner requires lap3/goal1,
the actual factory checkpoint, a saved PNG and the subsequent heap report.
An inspected candidate PNG shows the first cup's Yoshi Park1 winner podium.

`run_reference.py` runs the unchanged original in an isolated native Triforce
24MiB profile. It uses a copied operator backup for matching camera/card/link
settings. Debugger observation breakpoints read native globals and the results
factory. They do not change game memory or registers. Legacy recorded menu commands
keep measured time offsets from attract entry. The new paused-frame port
recorder captures menu and race command timing in VI waits. Native replay
uses those exact command values and frame offsets. Their command strings are copied
verbatim. The original exact-replay gate was replaced with an explicit acceptance-criterion change
on2026-12-05. Acceptance now recomputes both physical-pad streams from the
same feedback function and verifies matching checkpoints and three-lap goals.
Exact replay remains a diagnostic; its failures are retained.

### Terminal fault display (M5)

The guarded fatal dump call at USA80257AA4 branches to a panel entry. The SDK
still dispatches registered recoverable error handlers first. The panel copies
GPR0..31, CR/LR/CTR/XER and saved PC/MSR before using an8KiB private stack.
Semantic board failures capture their current integer registers in assembly.
Baseboard, media and offline-network failure paths keep their diagnostic reason
in the log, then call this terminal path.

The panel snapshots the last20 complete log lines into fixed storage. It stops
DI, GX FIFO reads and scheduling. Interrupts remain disabled. It writes its own
5×7 text into a640×480 YUYV framebuffer at81600000, within game heap that is
no longer used after a terminal fault. Full-word stores preserve both chroma
samples. No game font, allocation or GX draw command is needed. SDK VI setup
uses NTSC interlaced mode. Retrace callbacks are detached; the native handler
is polled synchronously to install the shadow registers. The panel never
returns to the game.

Diagnostic images set a guarded shim selector at81760A40 to1 (actual DSI) or2
(actual unsupported SI opcode7F), triggered after attract startup. Normal
images leave it zero. The tests capture saved registers/logs and framebuffer
RAM at an execute breakpoint, then resume and clean-stop Dolphin to flush its
static-frame screenshot. Both final fault PNGs were inspected. This is emulator
evidence; it does not establish hardware video behavior.

### Game patches (`patches/`, M3 and M4)

Start from Nintendont's USA list in `refs/Nintendont/kernel/TRI.c` (the block that begins by testing `0x02856EC`). All addresses below are from that file and unverified against the staged `main.dol` until the patcher's original-word check runs.

| Purpose | Address | New word |
|---|---|---|
| Unlimited card uses | `0x800A02F8` | `0x60000000` |
| Test menu on request | `0x8002E338` | `bl` to hook (`CheckTestMenuGP.S`) |
| Don't wait for other cabinets | `0x8002F054` | `0x38600000` |
| Camera off | `0x80073BD8` | `0x98650025` |
| Red item button off | `0x80073C98` | `0x98BF0045` |
| VS wait | `0x80084FC4`, `0x80085000` | `0x4800000C`, `0x60000000` |
| Standard video pattern | `0x803F1FD0` | `0x00` |
| Pad hook | `0x80038A34` | `bl` to hook (`PADReadGP.S`) |
| Rumble hook | `0x8003717C` | `bl` to hook (`PADControlMotorGP.S`) |
| Menu timers (14 sites), timer and coin display (4 sites) | see `TRI.c` | `0x60000000` |

OpenGP found it needed only two of these on accurate hardware emulation (camera default `0x80073BD8`, link wait `0x80084850`). Prefer answering the hardware correctly in the shim over patching the game.

## Memory budget

From `tools/inspect_image.py`:

| Region | Range | Size |
|---|---|---|
| Low memory, program, BSS | `0x80000000` to `0x806DCBD0` | 6.86 MiB |
| Stack and arena start (on Triforce) | arena starts `0x806ECBE0` | 64 KiB above BSS |
| Heap available at 24 MiB, before shim and FST | `0x806ECBE0` to `0x81800000` | 17.07 MiB |
| FST (loaded at the top by the apploader) | 296,043 bytes | 0.28 MiB |
| Shim budget | | 0.25 MiB |
| Heap the game gets | | about 16.5 MiB |
| Heap on the arcade board | `0x806ECBE0` to `0x82FB7B80` | 40.8 MiB |

The game was built for 2.5 times the heap the port can give it. That is why G0 comes first. The largest single file is 11.3 MB. If the game loads it whole, it takes two thirds of the heap. Find out what it is in G0.

## What Dolphin can't tell us

Dolphin's GameCube mode is the development target, but the console differs:

- The console needs `dcbf`/`icbi` after code is written. Dolphin's JIT is forgiving. The patcher writes code offline, so most patches are safe. Any run-time code write in the shim must flush.
- Dolphin zeroes memory. The console after Swiss doesn't.
- Disc timing: the ODE is far faster than an arcade NAND read in some cases and slower in others.
- Video: the arcade's video mode table differs. Nintendont rewrites one byte to make it the standard NTSC interlaced pattern.

Turn on Dolphin's accuracy options for acceptance runs (MMU on, no speed hacks) **(verify which options exist in 2609b)**.

## Fallback design (only if G0 fails)

`refs/mkgp2-decomp` matches 100% of the Japanese build's code and links 77% of its data. A rebuild from source could shrink or move buffers, which a binary patch can't do cleanly. It needs CodeWarrior (the decomp downloads it), targets the Japanese build, and is a much larger project. The project owner decides.
