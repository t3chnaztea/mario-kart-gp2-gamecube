# AGENTS.md

Rules for any coding agent in this folder. `CLAUDE.md` is a link to this file.

## What this is

A port of Mario Kart Arcade GP 2 (Triforce arcade, USA build) to a retail GameCube, by patching the original executable and adding a small PowerPC shim that stands in for the arcade boards. Experimental source project. Hardware validation is pending.

Read `README.md`, `docs/architecture.md`, then `docs/research.md`. Local operator notes in `NEXT-SESSION.md`, `PLAN.md` and `LEDGER.md` may exist in a development checkout; they are intentionally not published.

## Hard rules

- **No game data in git.** Nothing from the image is committed: no `main.dol`, no disassembly dumps, no extracted files, no screenshots of game art, no save data. `private/`, `build/`, `dist/` and `refs/` are ignored. Patch tables hold addresses and values only.
- **Publication.** The owner authorized public source publication on 2026-12-05. The browser patcher may bundle code compiled from this repository's shim and loader. Never publish game images, game binaries, captures, save data or private operator notes. Do not create releases, issues or other posts without a separate request.
- **Public text review.** The owner approves exact README text, website copy, repository metadata and commit subjects before publication. Use first person, contractions and plain words. No em dashes, slogans, emoji, personal identity or tool attribution.
- **No GitHub Actions.** Tests run locally.
- **Git identity** is the TECH NASTY pseudonym, set in this repository's local config. No `Co-Authored-By` and no session trailers on commits. Commit only when requested or explicitly authorized in local session instructions.
- **`private/GGPE02.iso` is read-only.** Never write to it. Modified copies go in `build/` or `dist/`.
- **`refs/` is read-only.** Reference clones are for reading. Fix things in this project, not there.
- **Never claim a console result.** Only a report from the physical console closes a hardware gate. Dolphin results are emulator results and are recorded as such.
- **Other systems are out of scope.** Do not change external game libraries or launch tests on unrelated machines.
- **Do not write removable media** without explicit session authorization. Preserve the existing card layout.
- **No purchases.** A debug adapter (USB Gecko clone, Broadband Adapter) would help in M5. Raise it with the owner. Don't order anything.
- **Gates are real.** Record evidence before claiming a milestone. If the 24 MiB feasibility check fails, stop and report. Do not choose a fallback without authorization.

## Working rules

- Verify before you report. Quote the `PASS:` or `FAIL:` line from the tool. If a check was skipped, say so.
- Original first. Before patching a behavior, record what the unpatched game does in Dolphin's Triforce mode.
- Addresses: this project targets the **USA** build. `refs/mkgp2-decomp` and `refs/mkgp2-patch` are the **Japanese** build, so their addresses differ. `refs/Nintendont/kernel/TRI.c` has both lists side by side. `refs/OpenGP` carries USA symbols and a tool that maps decomp names across builds (`tools/decompnames.py`).
- Nintendont writes addresses without the `0x80000000` base (`0x002856EC` means `0x802856EC`).
- Every patch has a row in `patches/` with: address, original word, new word, source (file and line in `refs/`), and why. The patcher refuses to apply a patch when the original word doesn't match.
- Every Dolphin run of a patched image uses GameCube mode and 24 MiB. A pass at 48 MiB proves nothing.
- Keep the shim small and freestanding: no libogc runtime, no heap, fixed buffers. It may run inside the game's interrupt handlers.
- Record each run in `LEDGER.md`: date, build hash, what ran, result. Mark old results stale when the code changes.
- End each session by rewriting `NEXT-SESSION.md` (under 60 lines): state, what passed, what's open, the next action.
- Update `README.md` when a status row, a layout path or a command changes.

## Commands

```
python3 tools/inspect_image.py     # verify private/GGPE02.iso; extracts nothing unless --extract-dol
bash tools/toolchain-check.sh      # build a test Gekko blob in the pinned devkitPPC container
bash tools/fetch-refs.sh           # restore refs/ at pinned commits
```

Toolchain facts:

- devkitPPC runs in Docker (`sources.lock.json` pins the image digest). The compilers are in `/opt/devkitpro/devkitPPC/bin`, which is not on `PATH` in the image.
- Docker bind mounts may not expose a network-mounted checkout. Pass files through tar pipes, as `tools/toolchain-check.sh` does.
- Dolphin 2609b is at `/Applications/Dolphin.app`. It is a GUI app. Use its headless and batch options for tests (`-b`, `-e`, `--config`), and a project-local user directory (`-u build/dolphin-user`) so the operator's own Dolphin settings stay untouched.
- Python: standard library only so far. If packages are needed, use `.venv/`.

## Environment

- If the checkout drive disappears, stop and report it. Do not recreate the tree on another volume.
- Do not leave test servers or background services running after a session.
- Lead reports with verified results. Keep emulator and console outcomes separate.
