# Research

Collected 2026-12-05. Confidence: **checked** = verified in this workspace by a command or by reading pinned source; **source** = stated by a named source, not re-verified; **inferred** = my reasoning from other facts.

## Has anyone done this?

No published port of any Triforce game to a retail GameCube was found. Best-effort search, not exhaustive.

| Finding | Source | Date | Confidence |
|---|---|---|---|
| Swiss maintainers: running Triforce games on a GameCube is "possible"; it is "basically just porting the patches from Nintendont and making it take up less memory or hoping the games work with less arena memory" (emu_kidid). Extrems, Nov 2020: "Swiss' emulation capabilities are slowly getting there." | https://www.gc-forever.com/forums/viewtopic.php?t=4512 | 2020-01 to 2020-11 | source |
| emu_kidid, 2012: Nintendont-style patches use the Wii's second CPU; on a GameCube "the patches would need to be ported ... to do everything on the PowerPC. This introduces many issues, primarily memory constraints." | https://www.gc-forever.com/forums/viewtopic.php?t=947 | 2012-05 | source |
| Nintendont runs both Mario Kart Arcade GP games on Wii. | https://github.com/FIX94/Nintendont (pinned `7a18345`) | 2012 to 2026 | checked (source read) |

Old sources (2012, 2020) are stale for "has anyone done this since". The search covered 2025 and 2026 projects and found only PC-side work (Dolphin, OpenGP, the decomp).

## The hardware

| Finding | Source | Date | Confidence |
|---|---|---|---|
| The Triforce is a stock GameCube board plus AM-Baseboard and AM-Mediaboard. Namco's games use a 512 MB NAND cartridge. | https://dolphin-emu.org/blog/2026/02/16/rise-of-the-triforce/ | 2026-02-16 | source |
| Dolphin's blog says Triforce games "can only access the same 24+16 MiB of RAM that a retail GameCube uses". | Same | 2026-02-16 | source |
| OpenGP says this image's `bi2.bin` asks for 48 MiB, `OSInit` prints "Development HW3", 48 MB, arena `0x806ECBE0` to `0x82FB7B80`, and the SDK has a `Config48MB` routine that reprograms the BATs. | `refs/OpenGP/docs/triforce.md` | undated (repo pinned `41de3d1`, 2026-12-02) | source |
| The staged image's `bi2.bin` word 4 is `0x03000000`. | `tools/inspect_image.py` | 2026-12-05 | checked |
| Nintendont's loader sets `0x80000028`, `0x800000F0`, `0x80003100` and `0x80003104` to `0x01800000` (24 MiB) for every game, and the Wii's MEM1 is 24 MiB. | `refs/Nintendont/loader/source/global.c:99-108` | pinned | checked (source read) |

The two statements above conflict on whether the arcade board has 48 MiB. It doesn't matter for the port. What matters: Nintendont boots this build with 24 MiB. Whether Nintendont overrides the `bi2.bin` size for Triforce games elsewhere was not traced. **Inferred:** the game completes races in 24 MiB, because Nintendont users have played it on Wii for years. Gate G0 replaces this inference with a measurement.

## The game image

| Finding | Source | Confidence |
|---|---|---|
| MD5 `70f261a2f10d00c7d77b4fd13307843a` is the known "ISO with GGPE02 GameID in Header" variant that Nintendont users list as working. | https://github.com/FIX94/Nintendont/issues/141 (2015-06-21) | source |
| Build is USA, Feb 7 2007 02:47:24: word at `0x802856EC` is `0x386000A8`. | `tools/inspect_image.py`, `refs/Nintendont/kernel/TRI.c` | checked |
| Standard GameCube disc layout: magic `0xC2339F3D`, `main.dol` at `0x18000`, FST at `0x51FC00`. | `tools/inspect_image.py` | checked |
| Dolphin gives the USA build the ID `GNLE82` and the Japanese build `GNLJ82` (from `boot.id`, media code `SBNL`). The `GGPE02` in the header is a community convention. | https://github.com/dolphin-emu/dolphin/pull/14470 (2026-03-15) | source |
| Libraries: Dolphin SDK (17 Apr 2003 build), MusyX audio with the stock AX microcode, HSD ("hsd lib init for triforce"), MetroTRK stub, C++ exceptions in game code. | `refs/OpenGP/docs/triforce.md` | source |
| 7,612 functions. `main` at `0x800AC27C` (USA). | Same | source |

## Reference projects

| Project | What it gives this port | State | Build it targets |
|---|---|---|---|
| Nintendont, `kernel/TRI.c` (930 lines), `JVSIO.c` (512), `GCAM.c` (941), `DI.c` (965), `SI.c`, `EXI.c`, `asm/*GP.S` | The patches and the board emulation to port. GPLv2. | Maintained | USA and Japan lists |
| Dolphin 2609b, PR #13844 (merged 2026-02-16) | Accurate board behavior. The test machine. | Maintained | Both |
| OpenGP (pinned `41de3d1`), GPLv3 | `docs/triforce.md`: boot sequence, board commands, key addresses. USA symbol names: 4,296 of 7,612 functions as of its 1.0.5 (2026-11-17). `tools/decompnames.py` maps decomp names to the USA build. | Active | USA |
| mkgp2-decomp (pinned `df012e7`), CC0 | Matching C/C++ for all 7,612 functions (100% code, 69% data matched per decmp.dev). Notes on the card, JVS and network code in `docs/notes/`. | Active | Japan |
| mkgp2-patch (pinned `2054492`) | Kamek hook examples, Ghidra notes in `mkgp2docs/`. No license stated: read, don't copy. | 2026-05 | Japan |
| Swiss (pinned `62d7a99`), GPLv2 | How a GC Loader class ODE is driven: `cube/patches/gcloader/`. | Active | n/a |

## The console

The initial hardware-test target is a DOL-001 with CubeODE V1.2 and Swiss r2092.
The console test used component video on a CRT. Normal Swiss boot now reaches a
race. Steering and A items work. L/R pedals did not respond in that test.
The SD card must hold an uncompressed ISO. Clean Boot behavior is audited below.

## Open questions

1. Peak heap use per scene. (G0)
2. The complete list of DI commands the game sends, and which the ODE can't answer. (G0)
3. What the 11.3 MB file is and whether it is loaded whole. (G0)
4. Where Nintendont's hooks for this game enter the SDK, one by one. (M1)
5. Whether Swiss needs any per-game setting for a patched Triforce image, and whether the image must be unfragmented on the card. (M5; read `cube/patches/gcloader/gcloader.c`)
6. Whether the game's video mode works over the GCVideo adapter without the Nintendont video byte. (M5)

## Hardware-test boot path, M5 source audit (2026-12-05)

The initial source-based choice was Swiss **Clean Boot**, selected with L+A on
the image banner or Prefer Clean Boot=Yes. The metadata retry later reached the
GameCube animation and returned to Swiss. The current retry settings below
supersede this choice.

- `cube/swiss/source/swiss.c:2156-2181` calls device setup with numToPatch=-2,
  shuts down Swiss video and hot-resets. It returns before executable patching,
  cheat loading and resident emulation setup. The banner advertises L+A Clean
  Boot at2614-2615; per-title Prefer Clean Boot is available in settings.c:619.
- `cube/swiss/source/devices/gcloader/deviceHandler-gcloader.c:58-121` builds
  the image fragment list, programs disc0 and selects it. Setup returns before
  patch files or emulated-card setup when numToPatch<0 (lines123-133).
- `cube/patches/gcloader/gcloader.c` is the resident emulation driver. It queues
  A8 native reads with offsets in words and optionally emulates streaming,
  read speed, cards or network. Clean Boot does not install that resident path.
- Normal resident patch space is low RAM80000C00..80003000 (patcher.h:248-249).
  Clean Boot avoids those hooks entirely. Keep the port's native plaintext A8
  path, NTSC480i mode and own failure handler.
- Swiss per-game configuration filenames use four ID bytes, `GGPE.ini`, not
  six (`config/config.c:321,1033`). Prefer Clean Boot is a per-title setting.
  The recorded r2092/CubeODE V1.2 combination still requires a console test.

## M5 fault display and r2092 boot audit, 2026-12-05

The USA terminal `OSDumpContext` call is at `80257AA4` (original `4BFFF78D`).
The SDK still handles registered recoverable errors before that call. The panel
copies integer context, uses its own 8 KiB stack and writes a 640×480 YUYV XFB at
`81600000` only after a terminal fault. It stops DI/GX and scheduling, detaches
VI callbacks and polls the SDK retrace handler with interrupts disabled.
No game heap allocation or font data is used. Primary ABI/layout sources:
`refs/mkgp2-decomp/src/dolphin/os/OSError.c:177`,
`include/dolphin/os/OSContext.h`, `src/dolphin/vi/vi.c:694-865`.

The first rendered fault frames were corrupt. Actual uncached glyph byte writes
left adjacent chroma bytes as `FF` (`FFFFEBFF` in the diagnostic readback).
Word read/modify/write preserves chroma: `1080EB80` / `EB80EB80`.
The verified CPU fault frame has only chroma128 and luma16/235.
`m5-fault-cpu-final` records actual DSI PC817610B8, DAR90001234,
R14=14141414, R15=15151515, R31=31313131 and all20 retained log lines.
Its saved PNG was inspected. Earlier purple or missing-frame attempts are
failed diagnostics, not display passes. A static CPU XFB emits no GX frame-end
callback. Pinned Dolphin `VideoCommon/FrameDumper.cpp:118-154` explains why the
pending screenshot is flushed on clean stop. CLI graphics system name is
`Graphics`, not `GFX` (`Common/Config/Config.cpp:162`).

The GDB reader rejected valid memory packets beginning with uppercase E.
RSP errors are three-character `Ehh` packets; the current length check accepts
valid `EB80EB80` framebuffer data. A regression test covers both cases.

The initially pinned Swiss source is newer than the r2092 hardware-test target. The exact
[r2092 release](https://github.com/emukidid/swiss-gc/releases/tag/v0.6r2092)
is dated2026-07-21 and points to fb5656b. A separate read-only source snapshot
is under `build/research/swiss-r2092`, leaving `refs/` unchanged.
[swiss.c at r2092](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/swiss.c#L2092)
confirms Clean Boot maps the file through `setupFile(...,-2)` and hot-resets
before resident patches or cheats. Lines2550-2562 show L+A and Prefer Clean
Boot. Lines2598-2602 check L when A is pressed.
[r2092 device setup](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/devices/gcloader/deviceHandler-gcloader.c#L122)
returns before runtime patch setup for negative numToPatch.
[r2092 config](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/config/config.c#L316)
uses the first four ID bytes for the per-title filename. Clean Boot and GGPE.ini
therefore apply to the recorded loader version. No console outcome is implied.

The r2092 fragment path was also checked for the appended DOL's final partial
sector. Its GCLoader setup requests `getFragments(..., UINT32_MAX)`. The FAT
implementation maps complete allocated clusters (`clmt[i] * csize * ssize`),
so it does not truncate the mapping at a partial512-byte file tail. The current
ISO ends128 bytes into its last sector; every appended DOL section ends on a
32-byte boundary and remains inside the file. No sector-padding change is needed
for this mapping path. Source:
[r2092 getFragments](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/devices/deviceHandler.c#L226).
This is a source-level mapping check, not an ODE result.

## Normal Swiss boot retry, 2026-12-06

The metadata retry showed its banner on the console, then Clean Boot played the
GameCube animation and returned to Swiss without an error. Swiss also wrote a
`boot.bin` containing the GP2 disc header. The hot-reset path was entered. This
does not identify whether the reset mapping or the original apploader failed.

The next test keeps image SHA-256 `2a163b9978f470fab7149cf4850a5450b537f498e98e6217cd6788e0dc22d964`
and changes only `GGPE.ini`: `Prefer Clean Boot=No`, `Disable Hypervisor=Yes`.
Press A alone. In exact r2092 source:

- [swiss.c:2092-2118](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/swiss.c#L2092)
  takes the reset branch only for forced or preferred Clean Boot.
- [deviceHandler-gcloader.c:313-346](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/devices/gcloader/deviceHandler-gcloader.c#L313)
  returns `EMU_NONE` when the hypervisor is disabled and no patch device is selected.
- [swiss.c:2461-2463](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/swiss.c#L2461)
  therefore skips `patch_gcm`, which would select a patch device. Global memory
  card emulation does not select a patch device on this path.
- [patcher.c:394-410](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/patcher.c#L394)
  installs no GCLoader resident binary for `EMU_NONE`.
- [patcher.c:17745-17749](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/patcher.c#L17745)
  skips hypervisor hooks for `EMU_NONE`. Ordinary executable/video patches still
  run. This is not equivalent to Clean Boot.
- [config.c:1258-1263](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/config/config.c#L1258)
  parses both choices from the title configuration.

This test distinguishes the reset/apploader route from Swiss's DOL loader.
The later console test confirmed boot, race start, steering and A items on an original
wired controller with this configuration. L/R pedals were reported unresponsive.
That closes the boot investigation, but not the hardware control gate. It does
not isolate whether reset mapping or the original apploader caused Clean Boot
to return to Swiss.

## Pedal mapping and stronger short QA, 2026-12-06

The old shim expanded native trigger bytes over all16 JVS bits with no deadzone.
[Nintendont's native pad reader](https://github.com/FIX94/Nintendont/blob/7a18345/loader/source/ppc/PADReadGC/source/PADReadGC.c#L297)
discards the low26 trigger counts. The game's pedal calibration uses rest+0x800
and range0x4000, as shown by the matched `clInputJAMMA.cpp` setters and
[OpenGP's range notes](https://github.com/OpenGP-dev/OpenGP/blob/41de3d1/docs/triforce.md).
A native idle value26 previously became0x1A00, which means28.125% pedal after
that calibration. This can apply the brake while it is released. It is a concrete
mapping defect, not a measurement of this controller's idle value or proof of the
sole cause of its console failure.

`shim/pad_input.h` now subtracts the controller's stored origin before clamping
trigger travel. It follows the explicit30..180 policy in
[libogc2](https://github.com/extremscorner/libogc2/blob/master/libogc/pad.c),
then maps pressure into GP2's0x800..0x4800 JVS range. SI command0x41 reads the
stored L/R origins at reply bytes6/7. Command0x42 is never used. Failed origin
reads leave analog pedals neutral; digital clicks still give full pressure.
Disconnect or PAD_GET_ORIGIN invalidates the cache. Steering and items are unchanged.
The fixed logger records raw triggers, origin, converted game pedals, display-speed
float and the normal GP idle-assist flag. No input, calibration or physics value
in game memory is written by this observation.

Normal GP has idle throttle assistance in `RaceScene_RenderPass.cpp:831-858`.
After four seconds with both pedals below0.1, it can hold full throttle. The
minigame `clCGameMR.cpp` path is separate. Movement alone cannot prove pedal
response. The short probe checks neutral jitter, half/full analog R, digital R,
release R, half/full analog L, digital L, and release L. It waits12 VI calls after each command and requires the
other pedal to remain zero. The existing race-start, steering and movement
checks remain. No laps or finish are required.

## FST regression and card allocation, 2026-12-06

The pedal build failed to read FST on the console. It has byte-identical boot
header and FST contents to the earlier image that booted and raced. The card
hash matches the tested pedal image. Swiss's error is at the mapped-DVD FST
read, before it loads the DOL. This does not implicate pedal code.

`diskutil verifyVolume` ran read-only `fsck_msdos -n` and returned0 with no
reported errors. The mounted FAT driver uses FSKit. It rejected `F_LOG2PHYS_EXT`
with unsupported45, so the previous file's fragmentation was not measured.
[Swiss issue954](https://github.com/emukidid/swiss-gc/issues/954) records similar
CubeODE FST errors after macOS copies. That report supports investigating file
allocation; it does not prove the cause here.

The retry copies the same pedal ISO with Darwin `F_PREALLOCATE`, flags
`F_ALLOCATECONTIG|F_ALLOCATEALL`, before writing. The driver granted508952576
contiguous allocation bytes for the508925952-byte image. The descriptor stays
open through writing and flushing. Staged and final uncached SHA-256 match.
`tools/copy_to_ode.py` makes this a required step for subsequent card copies.
It does not fall back to fragmented allocation. Swiss/boot files are preserved.
The card-copy retry still requires a console result.

## Origin-aware pedal investigation, 2026-12-06

The FAT-verified8c9140... image boots and races on the console. Steering and
items work. Speed remained at or below46km/h with R pressed or released. That
card image still uses the old executable. R gas and L brake match current
[Dolphin](https://github.com/dolphin-emu/dolphin/blob/3a5b3743b18da3e8f04cbc44f20dc50fbd3a9ef3/Source/Core/Core/HW/Triforce/MarioKartGP.cpp#L49).
Dolphin's mapped pad values are normalized. Native sensor bytes need origin and
deadzone handling before conversion. No verified source identifies an exact46km/h limiter.

A private legacy-mapping build with the same read-only telemetry reproduced
28.125% gas and28.125% brake at raw26/26. With R full and L raw26, actual game
brake stayed28.125%. L raw0 cleared it. The origin-aware candidate reads0%/0%
at raw26/26 with origin0. The same R-full input reads100% gas and0% brake.
Both controlled three-stage checks passed in retail24MiB Dolphin. Evidence:
`build/evidence/port/m5-pedals-legacy-raw/` and `m5-pedals-fixed-neutral/`.

Actual controller origins remain unmeasured. Actual-C tests cover origins0/26/40/100.
Dolphin returned origin40 after the normal X+Y+Start combo, but that run was stopped
before a player race. Its origin query passed; its complete diagnostic failed.
Pinned Dolphin background GetData calls can consume the one-shot origin request
before the shim's direct poll. This explains a supported race between readers,
not a measured hardware failure. No simulator-only workaround is in the shim.

## Memory card read side, 2026-12-08

I checked the read command, status command, card ID fields and checksum ranges
against pinned sources. The shim calls the USA executable's existing EXI
functions. It does not link a CARD runtime or an unlock program.

| Source | Checked details |
| --- | --- |
| [dolsdk2004 CARDBios.c](https://github.com/doldecomp/dolsdk2004/blob/2328b4164b1a98422a2255d83ce9a5a7548990cc/src/card/CARDBios.c#L163) | Status `83 00`; segment read `52` with four address bytes, latency and 512 data bytes |
| [dolsdk2004 CARDMount.c](https://github.com/doldecomp/dolsdk2004/blob/2328b4164b1a98422a2255d83ce9a5a7548990cc/src/card/CARDMount.c#L7) | Sector and latency tables; size and ID validation |
| [dolsdk2004 CARDCheck.c](https://github.com/doldecomp/dolsdk2004/blob/2328b4164b1a98422a2255d83ce9a5a7548990cc/src/card/CARDCheck.c#L16) | Sum and inverse sum of big-endian 16-bit words, with `0xFFFF` normalized to zero |
| [Dolphin GCMemcard.h](https://github.com/dolphin-emu/dolphin/blob/3a5b3743b18da3e8f04cbc44f20dc50fbd3a9ef3/Source/Core/Core/HW/GCMemcard/GCMemcard.h#L160) | Header, directory and block map fields |
| [libogc2 card.c](https://github.com/extremscorner/libogc2/blob/20e6d81c55df10af0431effcee763097bfc2862a/libogc/card.c) | Independent filesystem and checksum reference |

The linked SDK EXI probe has a three-unit insertion debounce, with units of
100 ms. The first backup connect runs before that deadline. A single `EXIGetID`
call missed a card in Dolphin. The read driver now gives a present card at most
400 ms to pass that SDK probe. An absent slot returns immediately.

Dolphin 2609b also rewrites the configured raw-card path. Its
[GetMemcardPath](https://github.com/dolphin-emu/dolphin/blob/3a5b3743b18da3e8f04cbc44f20dc50fbd3a9ef3/Source/Core/Core/Config/MainSettings.cpp#L776)
inserts the game's region and optional card-size suffix. This image selects
`JAP` through its disc metadata, even though the executable and player-card
format are the supported USA build. A plain `native.raw` configuration opened
`native.JAP.raw` instead. The runner uses regional aliases in its own profile,
all pointing at the requested raw image. It records the mapping and input SHA.
Dolphin's raw-card flush opens that path with `r+b`, so writes will follow the
same alias rather than replace it. The read side contains no program or erase
command.

The first backup connect also precedes VI initialization. Its retrace counter
is zero. The boot gate records elapsed timebase ticks as well as retraces so
that early blocking reads are included in the comparison. The file format and
its two retained backup CRCs are in [memory-card-format.md](memory-card-format.md).
Console timing, official-card unlock state and physical writes remain untested.
