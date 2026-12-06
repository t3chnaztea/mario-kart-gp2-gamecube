# Setup

Tested on macOS (Apple silicon) on 2026-12-05.

## Needs

| Tool | Version | Check |
|---|---|---|
| Python | 3.11+ (standard library only) | `python3 --version` |
| Docker | running daemon | `docker info` |
| Dolphin | 2512-395 or later (2609b installed) | `/Applications/Dolphin.app` |
| git | any | |

## Steps

1. Stage your own image at `private/GGPE02.iso`. Supported: USA build, MD5 `70f261a2f10d00c7d77b4fd13307843a`.
2. `python3 tools/inspect_image.py` must print `PASS: supported image`. Add `--extract-dol build/orig/main.dol` to get the executable for analysis.
3. `bash tools/fetch-refs.sh` clones the reference repositories into `refs/` at the pinned commits.
4. `bash tools/toolchain-check.sh` pulls the pinned devkitPPC image if needed and must print `PASS`.
5. `bash tools/build-shim.sh` builds the freestanding shim and low entry loader.
6. `python3 tools/patch.py` builds `dist/gp2-gc.iso` plus its manifest. Compiled shim sources and binary hashes must match the build record.
7. `python3 tools/patch.py --di-selftest` builds a separate `build/gp2-di-selftest.iso`. This replaces HSD startup only in that diagnostic image.
8. `python3 tools/run_port.py --name di-check --image build/gp2-di-selftest.iso --expect 'PASS: isolated retail DI integration test at 24 MiB'` runs the bounded test. Use a fresh name on each run. It stops Dolphin itself.
9. Add `--poison-bss` to verify that the entry loader clears nonzero BSS. This uses two debugger stops before normal execution, without gameplay tracing or frame recording.

10. `python3 tools/patch.py --fault-test cpu` or `--fault-test board` builds a separate forced-fault ISO under `build/`. Use `run_port.py --expect-fault cpu` (or board), the matching `--image`, a fresh `--name` and `--seconds 120` to capture its screen and verify RAM snapshots. These flags never belong in a hardware candidate.
11. `bash tests/run.sh` runs the full three-race and approved same-script native comparison at24MiB. This takes longer than `--quick`, which runs unit checks only.
12. `python3 tools/verify_hardware.py --package` requires final-image evidence and visual reviews. It writes `dist/SHA256SUMS`, `dist/hardware-readiness.json` and `dist/HARDWARE-TEST.md`. It does not write the console card. See `docs/hardware-test.md` for the first console test.

## Notes

- The devkitPPC image is arm64 native. Compilers: `/opt/devkitpro/devkitPPC/bin/powerpc-eabi-*`. Tools: `/opt/devkitpro/tools/bin` (`elf2dol`, `bin2s`).
- Docker Desktop may not expose network-mounted checkouts through bind mounts. Pipe files in and out with tar.
- macOS tar adds extended-attribute headers. Use `COPYFILE_DISABLE=1 tar --no-xattrs`.
- Analysis tools not installed: Ghidra, decomp-toolkit (`dtk`). OpenGP's `tools/setup.py` shows how it fetches `dtk`. Install into `build/tools/`, not system-wide.
- Dolphin: use a project-local `-u` directory so settings stay separate from the operator's. The bounded runners keep profiles inside their evidence folders. Each profile sets `[Analytics] Enabled=False, PermissionAsked=True` before launch.
