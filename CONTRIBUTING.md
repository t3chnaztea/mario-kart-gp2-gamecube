# Contributing

Playtest it on a real GameCube. That's the most valuable thing you can do for this port. Dolphin gets me most of the way, but only a console shows what really happens.

Thank you to everyone who's playtested my ports on real hardware. Those reports found problems I couldn't find in an emulator.

## Playtest on real hardware

### What to test

- The [hardware test](README.md#try-it-on-a-gamecube): normal boot from Swiss, attract mode, menus with R, one race with steering and throttle.
- Other cups, characters and karts. I've only shown Pac Mountain on hardware so far.
- The memory card beta, if you built with `--memcard`. Saves and loads on a real card are still unchecked.
- Anything I haven't covered: other consoles, ODEs, SD adapters, Swiss versions, PAL or Japanese consoles.

A run where everything works is a useful report too.

### What to report

- Console model and region, like DOL-001 USA or DOL-101 PAL.
- How you loaded it: the ODE or SD adapter and its firmware, plus your Swiss version. Or a burned disc.
- Burned disc or image file.
- Emulator and version, if you tried one too.
- Build version and the image SHA-256.
- Patcher options you picked, if any.
- Controller and video connection, like a wired pad in port 1 and component into a CRT.
- What happened.
- The steps to get there.

### Screenshots, photos and video

A screenshot or a phone photo of the screen helps a lot. It doesn't need to be pretty. If the fault panel shows up, photograph the whole screen. A short video is even better for sound or input problems.

### Where to post it

Open a [playtest report](https://github.com/t3chnaztea/mario-kart-gp2-gamecube/issues/new?template=playtest_report.yml). One console per report. Found more than one problem? List them all in the same report.

## Never post game data

Don't attach or link disc images, the original executable, IPL or BIOS files, or memory card saves. I'll delete them. Photos and videos of the screen are fine.

## Code

Pull requests are welcome. Open an issue first for anything big. Your code goes in under the [GPL-2.0 license](LICENSE).
