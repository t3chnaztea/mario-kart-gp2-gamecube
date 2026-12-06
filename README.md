<p align="center">
  <img src="docs/media/banner.svg" alt="Mario Kart Arcade GP 2 for GameCube. Unofficial fan port. Single player. GameCube hardware untested." width="100%">
</p>

# Mario Kart Arcade GP 2 for GameCube

![Dolphin 24 MiB: 3 races passed](https://img.shields.io/badge/Dolphin_24_MiB-3_races_passed-2ea44f)
![GameCube: hardware untested](https://img.shields.io/badge/GameCube-hardware_untested-d29922)
![Players: 1](https://img.shields.io/badge/players-1-8064b8)
[![License: GPLv2](https://img.shields.io/badge/license-GPLv2-5865a8)](LICENSE)

I've had success porting [Snatcher](https://github.com/t3chnaztea/snatcher-saturn)
and [Sonic CD](https://github.com/t3chnaztea/sonic-cd-saturn) to Sega Saturn.
GP2 is my first Nintendo game. I grew up loving Mario Kart but never really got
to experience GP in arcades. This is my chance.

raybarcroft's GP1-on-GameCube post in
[r/GamecubeHacks](https://www.reddit.com/r/GamecubeHacks/) inspired me to try.
I picked GP2 for the references: Nintendont's USA patches, OpenGP's USA symbols
and a matching Japanese decompilation.

> [!NOTE]
> Three consecutive three-lap races passed in Dolphin at 24 MiB.
> GameCube hardware testing is pending.

[**Open the Easy Patcher**](https://t3chnaztea.github.io/mario-kart-gp2-gamecube/) · [Build from source](#build-from-source) · [Controls](#controls) · [Hardware test sheet](docs/hardware-test.md)

## What's working

- GameCube controller support.
- Free play.
- Sound and service menus.
- Fault screen with CPU registers and the last 20 log lines.
- Reproducible builds.

## Patch your disc

Use the [Easy Patcher](https://t3chnaztea.github.io/mario-kart-gp2-gamecube/) with
your own USA dump. Patching stays in your browser. The output is checked against
the tested build before download.

Supported input: `GGPE02`, 503,316,480 bytes,
MD5 `70f261a2f10d00c7d77b4fd13307843a`.

Copy `gp2-gc.iso` to your ODE card. In Swiss, **hold L and press A at the game
banner for Clean Boot**. My first hardware target is a DOL-001 with CubeODE V1.2,
Swiss r2092 and GCVideo HDMI. [Test procedure](docs/hardware-test.md).

## Controls

Controller port 1.

| GameCube | Action |
| --- | --- |
| Stick left/right | Steer |
| R | Gas; confirm menus |
| L | Brake |
| A | Item |
| B | Cancel |
| Start | Arcade Start |
| Y | Coin |
| Hold Z for two seconds from attract | Test menu (warm restart) |
| X in the test menu | Select; Z enters |

## Known limits

Single-player only. No persistent saves, magnetic cards or camera support.
I've tested the first cup's Yoshi Park 1 race. Other cups, characters and modes
need checks. The first attract loop is muted in the original too; sound starts
after about four minutes.

## Build from source

Python 3.11+, Docker and git. My build tools run on macOS with Apple silicon.
Put your dump at `private/GGPE02.iso`:

```sh
python3 tools/inspect_image.py
bash tools/build-shim.sh
python3 tools/patch.py
bash tests/run.sh --quick
```

Output: `dist/gp2-gc.iso`. [Setup](docs/setup.md) · [Browser patcher source](web/README.md).

## Testing

Dolphin 2609b, December 5, 2026: three retail-mode races at 24 MiB, a fourth port
run and an unchanged Triforce comparison all finished three laps. Lowest free
heap across the three retail runs: 1,363,328 bytes. Zero failed allocations.
Sound, service menus, fault panels and warm restart passed. Two complete builds
were byte-identical. 23 local unit tests passed.

Run `bash tests/run.sh` for the full emulator checks. Allow about an hour.
[Architecture and comparison method](docs/architecture.md) · [Diagnostics](docs/setup.md).

<details>
<summary>Tested image checksum</summary>

508,622,464 bytes. SHA-256:

```text
abce4165b54e8e9c7ee7f8d509f2ea348fcbe1dc41d1c5d90a381b9036d4311d
```

</details>

## Credits

crediar, FIX94 and the [Nintendont contributors](https://github.com/FIX94/Nintendont)
worked out the board emulation and game patches this port builds on.
[Dolphin](https://github.com/dolphin-emu/dolphin),
[OpenGP](https://github.com/OpenGP-dev/OpenGP),
[the matching decompilation](https://github.com/naari3/mkgp2-decomp) and
[Swiss](https://github.com/emukidid/swiss-gc) provide protocol, symbol and boot-path
references. [Pinned versions](sources.lock.json) · [Research](docs/research.md).

GPL-2.0-only. [License](LICENSE) · [Notices](NOTICE).
No game data included. Unofficial fan project. No Nintendo or Namco affiliation.
