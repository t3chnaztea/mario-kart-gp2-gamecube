# Memory card support (beta)

This option is off by default. I've tested it in Dolphin 2609b in retail
GameCube mode at 24 MiB. I haven't tested memory card reads or writes on a
GameCube yet.

The game uses its own card screens with a software player card. A GameCube
memory card stores one player profile, operator settings, statistics and the
machine's named time attack records. New player cards are free. Their plays
don't run out. The game still shows the arcade card and printing screens.
The test menu's card checks use the software card.

Insert the memory card before the game starts. The save uses one 11-block file
named `MKGP2GC`. Slot A takes priority. Slot B is used if slot A has no usable
card. Without a usable memory card, the game keeps its card in RAM until
power-off.

For an official Nintendo card, start through Swiss with the card already
inserted. This version relies on Swiss unlocking it before the game starts.
An independent unlock routine is deferred until the console checks below.

## Build the option

Build the shim first. Choose either patcher:

```sh
bash tools/build-shim.sh
python3 tools/patch.py --memcard
```

```sh
python3 tools/build-web-patcher.py
node tools/build-release.mjs --memcard
```

Add `--doubledash` and `--prompts` to the Node command for the other options.
Python uses `--layout doubledash` and `--prompts`. All options are off unless
you select them. The browser checkbox is **Memory card support (beta)**.

## Checksums

All four images below are 508,657,664 bytes. Python and the browser produce
identical bytes for each option set. The four builds without memory card
support retain their [existing checksums](button-prompts.md).

| Options | SHA-256 |
| --- | --- |
| Memory card | `387124c5a3ac6325085f91a575ecd2f74bc7ddfa1843349f3bc918a8d1eb38bf` |
| Memory card + button prompts | `56ae8c2abe1dc625c3b997f742ac7ccf31aacbe472dfbd44fbc97175887a3d0c` |
| Memory card + Double Dash controls | `636d73407a86c04aed024f6a231a6e953e66da6c8ec84a02618d0f145516bcea` |
| All three options | `90145a574474c941fcdb8068363ef2006ee133b321319fd74f786e167ce1749c` |

## Emulator checks

I've checked a fresh save followed by a cold load, sound volume across a cold
restart, a named time attack record on the cold ranking screen, and recovery
from a damaged metadata record or operator backup copy. The exported player
card also loads in the unchanged arcade game.

A 30-minute attract check measured 1,808 seconds in both host and emulated
time. It made two memory card backup commits from eight game backup writes.
The regular backup limit is one commit per 600 seconds. Result-screen saves
and warm restarts can commit sooner. No card command runs during a race.

Local checks:

```sh
bash tests/run.sh --quick
node tests/test_web_patcher.mjs --integration
node tools/variant-hashes.mjs
```

The integration check needs the supported dump and a staged patch package.
Captures and save data stay local. They aren't bundled with the source.

## Console checks still needed

Back up the memory card before testing. Use the normal Swiss boot settings
from the [hardware test sheet](hardware-test.md). One official card is enough
to test both slots in separate runs. None of these steps is a reported console
result for this option.

1. Leave at least 11 blocks free. Insert the card in slot A before a cold boot
   through Swiss. Reach attract mode without a fault screen.
2. Hold Z for the test menu. Check that GAME OPTIONS shows CARD R/W ON.
3. Create a player card, enter a name and finish a race. Wait for saving and
   the native card flow to finish.
4. Power off. Open the GameCube memory card screen without a game running.
   Check the new 11-block file. Check that another game's save still loads.
5. Cold boot the game. Check the saved name and race results on the card pages.
6. Change sound volume in the test menu. Exit, power off, cold boot and check
   that volume is still set.
7. Listen through a full race and save. Check for audio clicks or stalls.
8. Cold boot without a memory card. Check that the game still plays.
9. Move the same card to slot B. Leave slot A empty. Repeat the cold boot,
   race/save and cold-load checks. Insert it before Swiss starts the game.
10. Repeat those checks with a third-party card only if one is already on hand.
11. After backing up the card, remove it during attract mode. Play a race.
    Check that the game continues without hanging. Nothing should be saved.

Keep the image SHA-256 with the console report. Photograph the full fault
screen if one appears. Official-card unlock, real erase/program timing, card
removal and other games' saves need these physical checks.
