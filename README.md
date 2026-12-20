<p align="center">
  <img src="docs/media/banner.svg" alt="Mario Kart Arcade GP 2 for GameCube. Unofficial fan port. Single player. Tested on GameCube." width="100%">
</p>

# Mario Kart Arcade GP 2 for GameCube

![Dolphin 24 MiB: controls passed](https://img.shields.io/badge/Dolphin_24_MiB-controls_passed-2ea44f)
![GameCube: hardware tested](https://img.shields.io/badge/GameCube-hardware_tested-2ea44f)
![Players: 1](https://img.shields.io/badge/players-1-8064b8)
[![License: GPLv2](https://img.shields.io/badge/license-GPLv2-5865a8)](LICENSE)

I've ported [Snatcher](https://github.com/t3chnaztea/snatcher-saturn) and
[Sonic CD](https://github.com/t3chnaztea/sonic-cd-saturn) to Sega Saturn.
GP2 is my first Nintendo game. I grew up loving Mario Kart, but I never really
got to experience GP in arcades. This is my chance.

[![Mario Kart Arcade GP 2 racing on a GameCube DOL-001: countdown, start and first items](https://github.com/t3chnaztea/mario-kart-gp2-gamecube/releases/download/v1.0.0/mkgp2-gamecube-readme.gif)](https://github.com/t3chnaztea/mario-kart-gp2-gamecube/releases/download/v1.0.0/mkgp2-gamecube-readme.mp4)

The main board in the arcade cabinet is GameCube hardware. The game also
expects two extra boards for its arcade functions. I'm replacing those boards
in software on the GameCube's own CPU and patching the original executable to
call that code. The original game still does the racing.

I picked GP2 for the references. Nintendont has USA patches for this game,
OpenGP documents its USA symbols, and there's a matching Japanese decompilation.
Those projects give me board-protocol details and function names I can check
against the USA executable.

> [!NOTE]
> I've tested a single-player race on my GameCube with an original wired controller. R works as the throttle.

[**Open the Easy Patcher**](https://t3chnaztea.github.io/mario-kart-gp2-gamecube/) · [Build from source](#build-from-source) · [Controls](#controls) · [Hardware test](#try-it-on-a-gamecube) · [Options](#patcher-options) · [What I've tested](#what-ive-tested)

## What's working

- **A normal GameCube pad.** Stick to steer, R for gas, L for brake and A for items.
- **Free play.**
- **Sound and service menus.** The first attract loop is muted in the original game too. Give it about four minutes.
- **A fault screen you can photograph.** If the game hits a CPU exception or an unsupported board command, you get the registers and the last 20 log lines on screen.
- **The 24 MiB memory limit.** The three race runs kept at least 1,363,328 bytes free. No allocation failed.
- **Repeatable builds.** Two compiler runs and two complete disc builds produced identical bytes.

## Patch your disc

The [Easy Patcher](https://t3chnaztea.github.io/mario-kart-gp2-gamecube/)
is live. Give it your supported USA dump and it produces `gp2-gc.iso`, then
checks the result against the tested build. You can also build from source
with the tools below.

## Build from source

You'll need your own USA dump, Python 3.11+, Docker, git and Dolphin 2609b for the
emulator tests. My build tools run on macOS with Apple silicon.

The supported input is 503,316,480 bytes with MD5
`70f261a2f10d00c7d77b4fd13307843a`. It's the USA build dated February 7, 2007,
02:47:24, with `GGPE02` in the disc header. The Japanese build has different
addresses and won't work with these patches.

Put your dump at `private/GGPE02.iso`. From the repository folder:

```sh
python3 tools/inspect_image.py
bash tools/build-shim.sh
python3 tools/build-web-patcher.py
node tools/build-release.mjs
```

Your new image is `dist/gp2-gc.iso`, with the same SHA-256 as the hardware-tested disc.
The patcher checks the input hash and the original instruction at each patch
site. It refuses an unsupported image or a changed instruction. Your source
image stays untouched. [Setup details](docs/setup.md).

## Try it on a GameCube

I tested the release on a DOL-001 connected to a CRT through component video.
I used CubeODE V1.2, Swiss r2092 and an original wired controller in port 1.

1. Build your image and verify its checksum.
2. Copy the uncompressed ISO to your ODE card. Keep the card's existing folders and settings.
3. Use the per-game settings in the [hardware test sheet](docs/hardware-test.md). Select the image in Swiss, then press **A alone** for normal boot.
4. Let the game reach attract mode. Use **R** to confirm the mode, character, kart, cup and round.
5. Start a race. Check steering and throttle. That's enough for this test.

Clean Boot returned to Swiss on the console. Normal boot with Swiss's hypervisor
disabled reaches a race. [Full hardware test sheet](docs/hardware-test.md).

If you test it, include the console model, ODE, Swiss version, video connection
and image SHA-256. If the fault panel appears, photograph the whole screen.

Playtesting on real hardware is the most valuable thing you can do for this port.
A phone photo of the screen helps a lot. [How to send a playtest](CONTRIBUTING.md).

## Controls

| GameCube | Action |
| --- | --- |
| Stick left/right | Steer |
| R | Gas; confirm player-menu selections |
| L | Brake |
| A | Item |
| B | Cancel |
| Start | Arcade Start |
| Y | Coin input; optional in free play |
| Hold Z for two seconds from attract | Open the test menu through a warm restart |
| X in the test menu | Select; Z enters |

## Patcher options

The patcher has three options. All are off by default. With all options off,
you get the hardware-tested disc.

- **Double Dash controls.** A for gas, B to brake and cancel, X or Y for items,
  D-pad Up for coin. The stick, Start and the Z test-menu hold don't change.
- **GameCube button prompts.** The attract loop, the how-to-play screen, the
  menu footers and the item screen show GameCube buttons instead of the pedal,
  wheel and item button. The camera step says there's no camera on GameCube.
  The prompts match whichever controls you picked.
- **Memory card support (beta).** Saves one player profile, settings and named
  time attack records in one 11-block file. Insert the card before the game
  starts. Slot A takes priority; slot B is used if A has no usable card.
  Without a usable card, progress stays in RAM until power-off.

I drew the buttons and lettering myself, in code. The patcher edits only the
prompt areas of your own dump's textures. Everything else stays byte for byte.

Each option set has its own checksum, and the patcher checks it. I've checked
all eight option sets in Dolphin at 24 MiB. I haven't tested any option build on a
GameCube yet. Official Nintendo cards need to be inserted before Swiss starts
the game. The card option still uses the game's arcade card and printing
screens. Its test-menu card checks use the software card.
[Button prompts](docs/button-prompts.md) · [Memory cards and console checks](docs/memory-cards.md).

From source, add the options to the last step:

```sh
node tools/build-release.mjs --prompts               # button prompts
node tools/build-release.mjs --doubledash            # Double Dash controls
node tools/build-release.mjs --doubledash --prompts  # controls and prompts
node tools/build-release.mjs --memcard               # memory card support (beta)
```

The Python patcher supports the same options with `--memcard`, `--prompts` and
`--layout doubledash`. Options can be combined.

## What I've tested

These are local results from Dolphin 2609b on December 5, 2026.

| Check | Result |
| --- | --- |
| Three consecutive player races in retail GameCube mode at 24 MiB | Three laps and a captured results screen in every run |
| Lowest free heap payload across those races | 1,363,328 bytes; zero failed allocations |
| Fourth port run and unchanged native Triforce game | Both finished three laps with the same controller program |
| Attract sound with an idle controller | Passed |
| Full service menu, options and controller input | Passed |
| Forced CPU exception and unsupported board command | Readable fault panels; saved registers and 20 log lines checked |
| Cold memory initialization and warm restart | Passed; backup RAM survives the warm restart |
| Two compiler builds and two complete images | Byte-identical |
| Browser patcher | Downloaded ISO matches the tested build |
| Local unit tests | 136 passed |
| Retail GameCube | Single-player race and throttle confirmed on DOL-001 with CubeODE |

On December 9, I checked the memory card beta in Dolphin 2609b at 24 MiB.
Cold saves and loads, sound volume, named time attack records and corruption
recovery passed. A 30-minute attract check made two backup commits from eight
game backup writes. The 136 Python tests pass. Python and the browser produce
identical bytes for all eight option sets. Memory card hardware checks are
still open. [Beta test details](docs/memory-cards.md).

I compare the original and the port with the same controller program. It steers
from each run's observed kart position through normal pad inputs. Menu
checkpoints, cup, round and three-lap completion have to match. Fixed-input
replay diverged even when both runs used the same image, so the program watches
the kart instead. Neither runner writes kart position, physics, laps or game
code. [Comparison details](docs/architecture.md).

To run the race checks yourself:

```sh
bash tests/run.sh
```

The default check starts a player race, checks steering and movement, then reads
the game's throttle/brake values during press and release. Full laps are optional: `bash tests/run.sh --full`
keeps the longer race/reference checks. The runners use separate Dolphin
profiles and stop their own processes. [Capture details](docs/g0.md) ·
[Diagnostic tests](docs/setup.md).

<details>
<summary>Tested build and evidence</summary>

The patched ISO is 508,657,664 bytes. SHA-256:

```text
9a3b6fdfb0b9a79be15179f18a5f6ac69aeda114ef6b94b035c5257064307134
```

`tools/verify_hardware.py` checks the development package against its local test
records. Those captures aren't published, so a fresh clone needs its own evidence.
[Architecture](docs/architecture.md) · [Research](docs/research.md).

</details>

## What's still missing

**Multiplayer.** The arcade game links separate cabinets. This build disables
that link and reads one controller. A second pad won't add another player.
Multiplayer would need the cabinet networking ported, with a separate GameCube
for each player.

**Memory card hardware checks.** The optional beta saves in Dolphin. I haven't
tested its memory card reads or writes on a GameCube yet.

**Camera.** There's no camera support.

**Broader coverage.** The CRT footage shows Pac Mountain, the first round of the Pac-Mile Cup. Other cups,
characters and modes still need checks. Only the USA build is supported.

## Troubleshooting

The patcher checks your file before it patches anything. Each error links to its row here.

| Error | Fix |
|---|---|
| <a id="empty-file"></a>That file is empty | The copy didn't finish. Copy it again. |
| <a id="archive"></a>That's a ZIP/7z/RAR archive | Extract it, then pick the `.iso` inside. |
| <a id="compressed-image"></a>That's an RVZ/GCZ/WIA/CISO/WBFS | Convert it back to a plain ISO. In Dolphin: right-click, Convert File, ISO, no scrubbing. |
| <a id="trimmed-image"></a>That's an NKit image | Restore it with NKit ConvertToISO. |
| <a id="wrong-file"></a>Not a GameCube disc image | Pick the one `.iso` or `.gcm` file, not a web page or a CUE sheet. |
| <a id="too-small"></a>Smaller than the clean dump | It's trimmed, compressed or incomplete. The supported dump is 503,316,480 bytes. |
| <a id="too-large"></a>Bigger than the clean dump | A full-size 1.4 GB GameCube image or another format won't work. The supported dump is 503,316,480 bytes. |
| <a id="already-patched"></a>Already patched | Use it directly. To change options, patch your clean original again. |
| <a id="wrong-game"></a>Header says another game | Wrong disc. The supported dump has `GGPE02` in its header. |
| <a id="checksum-mismatch"></a>Right size, wrong checksum | Bad dump, a modified file or the Japanese build. The Japanese build won't work. You need MD5 `70f261a2f10d00c7d77b4fd13307843a`. |
| <a id="beta-options"></a>Beta options are on | Every option is tested in Dolphin only. For a GameCube, leave them all off. |
| <a id="out-of-memory"></a>Ran out of memory | Close other tabs. Use desktop Chrome or Firefox. |
| <a id="mobile-browser"></a>Phone or tablet | Use a computer. |
| <a id="browser-unsupported"></a>Browser can't run the patcher | Use desktop Chrome or Firefox. |
| <a id="file-unreadable"></a>Lost access to the file | Copy it to a local folder, reload, pick it again. |
| <a id="unexpected"></a>Something went wrong | Copy the diagnostic line and open an issue with it. |
| Won't boot in Swiss | Patch again with every option off. That's the console-tested build. See [Try it on a GameCube](#try-it-on-a-gamecube). |

Run the patcher's checks with synthetic files, no game data:

```sh
node web/patcher-errors.test.js && node tests/test_web_errors.mjs && node tests/test_web_patcher.mjs
```

## Credits and source

crediar, FIX94 and the Nintendont contributors worked out the board emulation
and game patches that make this possible. I'm moving that approach onto the
GameCube's own CPU. [Nintendont](https://github.com/FIX94/Nintendont).

I use [Dolphin](https://github.com/dolphin-emu/dolphin) for emulator tests and
board-protocol references, [OpenGP](https://github.com/OpenGP-dev/OpenGP) for USA
symbols and protocol notes, and the [matching decompilation](https://github.com/naari3/mkgp2-decomp)
for function names and layouts. [Swiss](https://github.com/emukidid/swiss-gc)
provides the ODE boot-path reference. Pinned toolchain and reference versions are in
[sources.lock.json](sources.lock.json).

The source is GPL-2.0-only. [License](LICENSE) · [Upstream notices](NOTICE).
There's no game, BIOS, art, audio, save data or disc image in this repository.
You'll need your own dump. This is an unofficial fan project with no Nintendo
or Namco affiliation.
