# GP2 GameCube hardware test

Initial target: DOL-001, CubeODE V1.2, Swiss r2092,
GCVideo HDMI adapter and a standard controller in port 1. No console result yet.
Build: `abce4165b54e8e9c7ee7f8d509f2ea348fcbe1dc41d1c5d90a381b9036d4311d`
Use only the ISO whose full SHA-256 matches
`dist/SHA256SUMS` and `dist/gp2-gc.manifest.json`.

## Copy and boot

Build your own image first. Verify its checksum before copying it to an SD card.
The macOS example below uses a placeholder mount path. Set it to your card:

```sh
shasum -a 256 -c dist/SHA256SUMS
CARD="/Volumes/YOUR_SD_CARD"
COPYFILE_DISABLE=1 cp dist/gp2-gc.iso "$CARD/Mario Kart Arcade GP 2 (GC port).iso"
shasum -a 256 "$CARD/Mario Kart Arcade GP 2 (GC port).iso"
diskutil eject "$CARD"
```

Compare the copied file's hash with `dist/SHA256SUMS` before ejecting.
This adds one uncompressed ISO. Keep the existing card folders and Swiss settings.

In Swiss, select the ISO. At its game banner, **hold L and press A for Clean Boot**.
Alternatively, set this title's **Prefer Clean Boot = Yes**, then press A.
Clean Boot maps the image on the ODE and resets into it before Swiss installs
resident patches. Use this path for the first test. The game's ID stays
`GGPE02`; Swiss's per-title configuration filename uses its first four bytes,
`GGPE.ini`. No card configuration file is supplied by this project.

## Run once

1. Confirm that Swiss starts the image and a game picture appears. Record any delay or black screen.
2. Let attract mode run. The original game mutes its first attract loop. Allow about four minutes for attract audio.
3. Press **R** to confirm the mode, character, kart, cup and round. Use the stick to change selections. Free play is enabled. Start is the arcade Start input; R is used by the menus to advance.
4. Finish one single-player race. Stick steers. **R accelerates, L brakes, A uses an item.** Confirm that the results screen appears. Record sound and control response.
5. From attract mode, hold **Z for two seconds** to request the test menu. It performs a warm restart. In the menu, X selects and Z enters. Return to the game if practical.

The console gate passes only after the tester reports boot, menus, a complete race,
responsive controls and sound on this build. Dolphin results do not close it.

## Report

Build SHA-256: ____________________  Swiss revision: __________
Console: DOL-001 / other: __________  Cable: GCVideo HDMI / other: __________
Clean Boot used: yes / no. Boot / menus / race / results / controls / sound:
pass or fail for each. Test menu: pass / fail / skipped.

If a fault panel appears, photograph the whole screen before power-off. It
contains PC, DAR, integer registers and the last 20 log lines. If no panel
appears, report the last visible screen and whether the same point fails on a
second boot. Do not change several Swiss options between attempts.
