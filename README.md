# Mario Kart Arcade GP 2 for GameCube

An experimental port of the USA build of Mario Kart Arcade GP 2 to a retail
GameCube. A patcher adds a small PowerPC shim to the original executable. The
shim replaces the Triforce media board, baseboard, JVS controls and backup RAM.

**Hardware testing is pending.** The current build passes automated races in
Dolphin's retail GameCube mode at 24 MiB. This is source code for an experimental
hardware-test candidate, not a confirmed GameCube release.

No game image, executable, art, audio, BIOS, save data or captured game footage
is included. You must supply your own supported dump. Generated images and test
evidence stay in ignored folders. No playable image is provided.

## Current status

Verified on 2026-12-05 with Dolphin 2609b:

| Check | Result |
|---|---|
| Retail GameCube mode, 24 MiB, no Triforce devices | Pass |
| Three consecutive three-lap player races | Pass |
| Lowest free heap payload across those races | 1,363,328 bytes; zero failed allocations |
| Fourth port run and unchanged native Triforce comparison | Both finish three laps with the same feedback-controller logic |
| Attract sound with an idle controller | Pass; first attract loop is intentionally muted |
| Full service menu, options and controller input | Pass |
| CPU-exception and unsupported-board-command panels | Forced faults pass; register/log snapshots and screenshots inspected |
| Cold BSS initialization and warm restart | Pass; backup RAM survives the warm restart |
| Two compiler builds and two complete images | Byte-identical |
| A race on a retail GameCube | **Not yet tested** |

The accepted comparison uses the same feedback-controller program on each
build. It follows each run's observed kart position through normal controller
inputs. Command values can differ. Menu checkpoints, cup, round and three-lap
completion must match. Exact fixed-input replay is a diagnostic, not an
acceptance criterion. Neither race runner writes kart position, physics, laps
or game code. The shim's matrix lookup can refresh a cached render transform.

The validated candidate's SHA-256 is:

```text
abce4165b54e8e9c7ee7f8d509f2ea348fcbe1dc41d1c5d90a381b9036d4311d
```

The generated image is 508,622,464 bytes. Source hashes and build provenance are
recorded in its manifest. Test captures remain local and are not bundled here.

## Supported input

Only the USA build with these properties is supported:

| Property | Value |
|---|---|
| Local input path | `private/GGPE02.iso` |
| Input bytes | 503,316,480 |
| Input MD5 | `70f261a2f10d00c7d77b4fd13307843a` |
| Build timestamp | USA, February 7, 2007, 02:47:24 |
| Header ID | `GGPE02` |

The Japanese build uses different addresses. The patcher verifies the input
hash and the original word at every patch site. The source image is read-only.

## Build

The current tooling targets macOS on Apple silicon with Python 3.11+, Docker,
git and Dolphin 2609b. Python scripts use the standard library. The devkitPPC
container is pinned by digest in [sources.lock.json](sources.lock.json).

From the repository root:

```sh
python3 tools/inspect_image.py
bash tools/build-shim.sh
python3 tools/patch.py
bash tests/run.sh --quick
```

Place your own supported image at `private/GGPE02.iso` before inspecting or
patching it. The patcher writes `dist/gp2-gc.iso` and a `.manifest.json` sidecar.
It rejects stale compiler inputs or changed compiled bytes.

The Docker build uses tar pipes. It does not need a bind mount of the checkout.
See [setup](docs/setup.md) for details. Pinned reference checkouts can be restored
with `bash tools/fetch-refs.sh`; these are for research and stay outside Git.

## Tests

```sh
# Local unit tests. These do not establish a complete emulator gate.
bash tests/run.sh --quick

# Three retail races, a synchronous port recording, the unchanged native
# comparison and the shared-controller-policy auditor. Runs can take an hour.
bash tests/run.sh

# Separate diagnostic image. Never use this as the hardware candidate.
python3 tools/patch.py --di-selftest
python3 tools/run_port.py --name di-check --image build/gp2-di-selftest.iso \
  --poison-bss --seconds 120 \
  --expect 'PASS: isolated retail DI integration test at 24 MiB'

# Forced fault images, separate from the normal image.
python3 tools/patch.py --fault-test cpu
python3 tools/run_port.py --name fault-cpu --image build/gp2-fault-cpu.iso \
  --expect-fault cpu --seconds 120
python3 tools/patch.py --fault-test board
python3 tools/run_port.py --name fault-board --image build/gp2-fault-board.iso \
  --expect-fault board --seconds 120
```

Use a new capture name each time. The bounded runners stop their own Dolphin
processes. Each run has an isolated user profile with analytics disabled.
Patched-image tests always use retail GameCube mode and 24 MiB.

`tools/verify_hardware.py` audits the development hardware-test package against
its local evidence. It expects the named service-menu, audio, diagnostic and
visual-review records used during preparation. A fresh clone does not contain
those private captures. It will fail until the required evidence exists.
See [capture details](docs/g0.md) and [architecture](docs/architecture.md).

## Hardware test

The initial target is a DOL-001 with CubeODE V1.2, Swiss r2092, GCVideo HDMI and
a standard controller in port 1. Use **L+A Clean Boot** from Swiss's game banner,
or set **Prefer Clean Boot = Yes** for this title. The audited path maps the ISO
on the ODE and resets before installing Swiss's resident patches.

Follow the [hardware test sheet](docs/hardware-test.md). Hardware boot, sound,
controls and a complete race remain unverified until reported from the console.
Do not infer a hardware result from Dolphin.

| Controller | Function |
|---|---|
| Stick left/right | Steering |
| R trigger | Gas; confirm player-menu selections |
| L trigger | Brake |
| A | Item |
| B | Cancel |
| Start | Arcade Start |
| Y | Coin input; free play makes coins optional |
| Z held for two seconds from attract | Request test menu through a warm restart |
| X in the test menu | Service/select; Z enters |

Backup RAM is held in memory. Persistent card saves, camera, cabinet link,
other regions and broad course/character coverage are outside this first test.

## Layout

| Path | Purpose |
|---|---|
| `shim/` | Freestanding PowerPC source, entry loader and linker script |
| `patches/` | Original-word-guarded addresses and replacement words |
| `tools/` | Image verification, builder, emulator runners and acceptance checks |
| `tests/` | Synthetic-data unit tests and local emulator acceptance entry point |
| `docs/` | Architecture, research, setup and hardware procedure |
| `sources.lock.json` | Pinned toolchain and reference versions |
| `private/`, `build/`, `dist/`, `refs/` | Local inputs, outputs and references; never committed |

## Credits and license

The project is distributed under **GPL-2.0-only**. See [LICENSE](LICENSE) and
[NOTICE](NOTICE). The board-emulation approach and game patches follow
[Nintendont](https://github.com/FIX94/Nintendont), including work by crediar,
FIX94 and its other contributors. Dolphin, the matching decompilation, OpenGP
and Swiss provide the protocol, ABI and boot-path references listed in
[sources.lock.json](sources.lock.json) and [research](docs/research.md).

This project is independent of those projects and the game's rights holders.
The software license does not grant rights to the game or its assets.
