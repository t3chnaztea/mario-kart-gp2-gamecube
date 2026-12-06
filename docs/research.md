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
The selected video connection is GCVideo HDMI. No console result is recorded.
The SD card must hold an uncompressed ISO. Clean Boot behavior is audited below.

## Open questions

1. Peak heap use per scene. (G0)
2. The complete list of DI commands the game sends, and which the ODE can't answer. (G0)
3. What the 11.3 MB file is and whether it is loaded whole. (G0)
4. Where Nintendont's hooks for this game enter the SDK, one by one. (M1)
5. Whether Swiss needs any per-game setting for a patched Triforce image, and whether the image must be unfragmented on the card. (M5; read `cube/patches/gcloader/gcloader.c`)
6. Whether the game's video mode works over the GCVideo adapter without the Nintendont video byte. (M5)

## Hardware-test boot path, M5 source audit (2026-12-05)

The first hardware test will use Swiss **Clean Boot**, selected with L+A on the
image banner or Prefer Clean Boot=Yes for this title. This is a source-based
choice; no console result is claimed.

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
