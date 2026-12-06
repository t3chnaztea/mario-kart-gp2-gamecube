<p align="center">
  <img src="docs/media/banner.svg" alt="Mario Kart Arcade GP 2 for GameCube. Unofficial fan port. Single player. GameCube hardware untested." width="100%">
</p>

# Mario Kart Arcade GP 2 for GameCube

![Dolphin 24 MiB: 3 races passed](https://img.shields.io/badge/Dolphin_24_MiB-3_races_passed-2ea44f)
![GameCube: hardware untested](https://img.shields.io/badge/GameCube-hardware_untested-d29922)
![Players: 1](https://img.shields.io/badge/players-1-8064b8)
[![License: GPLv2](https://img.shields.io/badge/license-GPLv2-5865a8)](LICENSE)

I've ported [Snatcher](https://github.com/t3chnaztea/snatcher-saturn) and
[Sonic CD](https://github.com/t3chnaztea/sonic-cd-saturn) to Sega Saturn.
GP2 is my first Nintendo game. I grew up loving Mario Kart, but I never really
got to experience GP in arcades. This is my chance.

The main board in the arcade cabinet is GameCube hardware. The game also
expects two extra boards for its arcade functions. I'm replacing those boards
in software on the GameCube's own CPU and patching the original executable to
call that code. The original game still does the racing.

I picked GP2 for the references. Nintendont has USA patches for this game,
OpenGP documents its USA symbols, and there's a matching Japanese decompilation.
Those projects give me board-protocol details and function names I can check
against the USA executable.

> [!NOTE]
> **Status:** three consecutive three-lap races passed in Dolphin at 24 MiB.
> I haven't run this build on a GameCube yet. It's single-player only.

[**Open the Easy Patcher**](https://t3chnaztea.github.io/mario-kart-gp2-gamecube/) · [Build from source](#build-from-source) · [Controls](#controls) · [Hardware test](#try-it-on-a-gamecube) · [What I've tested](#what-ive-tested)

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
python3 tools/patch.py
bash tests/run.sh --quick
```

Your new image is `dist/gp2-gc.iso`, with a `.manifest.json` build record.
The patcher checks the input hash and the original instruction at each patch
site. It refuses an unsupported image or a changed instruction. Your source
image stays untouched. [Setup details](docs/setup.md).

## Try it on a GameCube

My first target is a DOL-001 with CubeODE V1.2, Swiss r2092, GCVideo HDMI and a
standard controller in port 1. I haven't tested that setup yet.

1. Build your image and verify its checksum.
2. Copy the uncompressed ISO to your ODE card. Keep the card's existing folders and settings.
3. In Swiss, select the image. At its banner, **hold L and press A for Clean Boot**.
4. Let the game reach attract mode. Use **R** to confirm the mode, character, kart, cup and round.
5. Finish a race. Check the controls, sound and results screen.

I've checked Clean Boot's ODE path in the r2092 source. It still needs a console
test. [Full hardware test sheet](docs/hardware-test.md).

If you test it, include the console model, ODE, Swiss version, video connection
and image SHA-256. If the fault panel appears, photograph the whole screen.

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
| Local unit tests | 23 passed |
| Retail GameCube | Not tested yet |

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

Allow about an hour. The runners use separate Dolphin profiles and stop their
own processes. [Capture details](docs/g0.md) · [Diagnostic tests](docs/setup.md).

<details>
<summary>Tested build and evidence</summary>

The tested image is 508,622,464 bytes. Its SHA-256 is:

```text
abce4165b54e8e9c7ee7f8d509f2ea348fcbe1dc41d1c5d90a381b9036d4311d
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

**Persistent saves.** Backup RAM survives a warm restart, but it doesn't survive
power-off. There's no magnetic card, memory-card save or camera support yet.

**Broader coverage.** I've tested the first cup's Yoshi Park 1 race. Other cups,
characters and modes still need checks. Only the USA build is supported.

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
