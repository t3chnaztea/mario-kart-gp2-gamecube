# Original card reader observations

I've recorded the boot, create, save, eject, cold-load and empty-dispenser
flows. These are original-game Dolphin results. They do not establish a port
or console result. MC0 passed. Local acceptance is recorded in
`build/evidence/memcard/mc0/acceptance.json`.

## Reference and capture

I used the unchanged USA image, Dolphin 2609b at pinned commit
`3a5b3743b18da3e8f04cbc44f20dc50fbd3a9ef3`, Triforce devices and a 24 MiB
MEM1 override. Both SDK banners report 24 MB. The operator backup is a checked
copy with CARD R/W available and enabled. Camera and other settings stay as
captured in that backup. The source image keeps its supported MD5.

The capture tool is `tools/run_card_reference.py`. It reads game memory and
registers through observation breakpoints. It sends normal controller inputs.
It doesn't write game memory, instructions or registers. Screenshots and all
card files stay in ignored `build/evidence/memcard/mc0/`.

The `frame` field counts VI waits, as in the existing reference runner. It
isn't a wall-clock or a claim that no display retrace was skipped. Builder
entry observations identify queued commands. TX-buffer observations cover
inlined builders and can occur one VI wait later. Repeated identical commands
are retained when the builder breakpoint sees them.

The Dolphin log enum is `SERIALINTERFACE_CARD`. Its INI key is `SI_CARD`
(`Common/Logging/LogManager.cpp:148`). The release build's log omits some debug
messages, so the capture also records complete TX and RX frames.

## Flows

| MC0 flow | Observed result | Local evidence |
| --- | --- | --- |
| Boot check | Two initializations, 62 font uploads, then status; boot reaches attract | `original-create-3/trace.jsonl`, `screens/000480-s2-card-1.png` |
| New card and name | Capture cancelled with no card, purchase accepted, dispense, name entry and card check | `original-create-3/trace.jsonl`, `screens/005801-s9-card2.png` |
| Finished race and save | Three player laps and goal; 69 bytes written; first save CRC-32 `6c85e09e` | `original-create-3/driving.json`, `first-race-card.json` |
| Eject and removal | Eject, entry-slot status, three status polls, removal, clean exit | `original-create-3/user/Logs/dolphin.log`, `screens/032167-s45-card-1.png` |
| Second game reads the card | New process reads the exact retained first-race file; name check reached; file unchanged | `original-load-pages/result.json`, all eight page captures under its `screens/` |
| Empty dispenser | Dispense returns checksum-valid job status `35`; no card is created | `original-empty-windowed-full-window-20261208/trace.jsonl`, `screens/005441-s9-card1-page-1.png` |

The first Grand Prix win continues to round 2. It saves without ejecting. I
retained that first 69-byte file before the next write. The capture then lets
round 2 time out and selects no continuation. That reaches the normal eject
flow. The final file after that second result has CRC-32 `236bb0ea`. The cold
load uses the retained first-race file, not the later file.

The create run exits 0 with a three-lap goal. The load run exits 0 with a
checksum-valid 69-byte response that matches its input. No allocation-failure
breakpoint was hit. Neither log has an `UNHANDLED` line. This doesn't replace
the port's required heap reports and memory-card round trip.

## Command timing

These are the create run's queued-command observations. Gaps are VI waits
since the preceding row, except for the repeated font row.

| Flow | VI wait | Command | Payload bytes | Gap | Meaning |
| --- | ---: | --- | ---: | ---: | --- |
| Boot | 69 | `10` | 1 | | Initialize, option `30` |
| Boot | 76 | `10` | 1 | 7 | Initialize again |
| Boot | 83 through 510 | `7A`, 62 times | 73 each | 7 each | Font upload |
| Boot | 517 | `20` | 0 | 7 | Status |
| New card | 4960 | `33` | 3 | 4443 | Capture, options `32 30 30` |
| New card | 5088 | `40` | 0 | 128 | Cancel insert poll |
| New card | 5223 | `B0` | 0 | 135 | Dispense |
| New card | 5474 | `B0` | 0 | 251 | Repeated dispense |
| Race name | 7457 | `7C` | 19 | 1983 | Print line |
| Race name | 7586 | `7C` | 31 | 129 | Print line |
| First result | 18594 | `7C` | 45 | 11008 | Print line |
| First result | 18723 | `7C` | 46 | 129 | Print line |
| First result | 18852 | `7C` | 33 | 129 | Print line |
| First result | 18981 | `7C` | 33 | 129 | Print line |
| First result | 19110 | `53` | 72 | 129 | Three option bytes and the 69-byte card |
| First result | 19239 | `7C` | 29 | 129 | Print after write |
| Round 2 | 20588 | `7C` | 19 | 1349 | Print line |
| Round 2 | 20717 | `7C` | 31 | 129 | Print line |
| Second result | 31128 | `7C` | 45 | 10411 | Print line |
| Second result | 31257 | `7C` | 46 | 129 | Print line |
| Second result | 31386 | `7C` | 33 | 129 | Print line |
| Second result | 31515 | `7C` | 33 | 129 | Print line |
| Second result | 31644 | `53` | 72 | 129 | Second card write |
| Second result | 31773 | `7C` | 29 | 129 | Print after write |
| Eject | 32006 | `80` | 0 | 233 | Eject |
| Eject | 32258 | `20` | 0 | 252 | Status |
| Eject | 32264 | `20` | 0 | 6 | Status |
| Eject | 32270 | `20` | 0 | 6 | Status; removal reply follows at 32277 |

The second dispense receives job status `32` after the card is already at the
read/write head. The game still reaches name entry. The normal print commands
are 129 waits apart. Font upload and initialization finish much sooner. The
plan's description of all those commands taking a second enquiry is too broad.
The shim's planned first-enquiry completion still needs its MC1 game check.

## Card check pages

Gas leaves the card check. The native B button changes pages. The source chain
is `FlowCardCheck.cpp:1290`, `clCGameKP.cpp:2360`, the `0x0200 -> 0x8400`
raw-button mapping in `clInputJAMMA.cpp`, and Dolphin's native B/VS-cancel
mapping in `HW/Triforce/MarioKartGP.cpp`.

I captured and reviewed all eight pages in `original-load-pages/`. The name,
items, two character-item pages, three Grand Prix classes and Versus results
render. The first completed race is marked clear on the 100cc page. The
69-byte response matches the retained first-race file. The host card file
stays byte-identical.

The cold-load command sequence is:

| VI wait | Command | Payload bytes | Meaning |
| ---: | --- | ---: | --- |
| 69 | `10` | 1 | Initialize |
| 76 | `10` | 1 | Initialize again |
| 83 through 510 | `7A`, 62 times | 73 each | Font upload, seven waits apart |
| 517 | `20` | 0 | Status |
| 4959 | `33` | 3 | Capture an existing card |
| 5087 | `33` | 3 | Read track 1 |

The read reply carries 69 bytes. The card check opens at wait 5278. B cycles
through all eight pages. Gas exits at wait 5973. These timings belong to
`original-load-pages`, not the earlier short load capture.

## Empty dispenser

The owner approved a project-local diagnostic Dolphin build on 2026-12-08.
It uses the same pinned 2609b source. Five added lines expose the existing
`report_dispenser_empty` setting through an explicit environment flag. They
change no reader protocol behavior. The installed Dolphin and `refs/` stay
unchanged. The source pin, exact diff and executable SHA-256 are retained in
`build/diagnostic-dolphin/build-record.json`.

The runner requires a project-local executable for this flag. It records the
executable SHA-256 and checks for a complete, checksum-valid empty reply. The
first diagnostic capture exits 0 at wait 5591. It has the 24 MB SDK banner,
no allocation failure and no `UNHANDLED` line. No magnetic-card file exists.

| VI wait | Command or reply | Gap | Meaning |
| ---: | --- | ---: | --- |
| 4960 | `33` capture | | Wait for a card |
| 5088 | `40` | 128 | Cancel capture |
| 5223 | `B0` | 135 | Attempt dispense |
| 5228 | `02 06 B0 30 30 33 03 86` | 5 | Still running |
| 5351 | `02 06 B0 30 30 35 03 80` | 123 | Dispenser empty, `S=5` |

The first error-screen capture was too small to review. Fullscreen is forbidden
by the owner. A windowed repeat also captured a macOS window thumbnail. The
runner now selects the largest game window from all windows, including hidden
windows, without changing focus. Its capture records the window ID and width.
The final run, `original-empty-windowed-full-window-20261208`, exits 0 at wait
5592. It receives the same empty reply at wait 5352. Its readable screen says
"Please call an attendant / Card Empty". I reviewed that screen. It has no
card file, allocation failure or `UNHANDLED` line. It reports 24 MB.
The GameCube hardware checks remain open. The accepted steps are in
[memory-card-plan.md](memory-card-plan.md#11-hardware-check-list).

## Software reader, MC1

I tested the optional RAM reader in stock Dolphin 2609b, retail GameCube mode
at 24 MiB. MC1 passed. The option stays off by default. It doesn't write a
GameCube memory card yet, and its card disappears when Dolphin stops.

The smoke run reached name entry and a player race. Steering, movement and
pedal press/release checks passed. The full run finished three laps, saved,
ejected, started another game, then entered and left the Z test menu through
the retail warm restart. The last saved track and both later reads have
CRC-32 `827124f2`. The name page shows AAAAA and 47 plays before and after the
restart. GAME OPTIONS shows CARD R/W ON. The 69-byte RAM dump passes the host
checksum, application-marker, country and version-2 checks.

The scripted GP session made three result saves before eject: one three-lap
win and two later timeout results. It compares the final saved CRC, not the
earlier winning-race CRC. Card life still decreases in MC1; unlimited plays
belongs to MC2.

Minimum free heap was 1,050,976 bytes. No allocation failed. No unhandled
command or SDK exception occurred. Dolphin exited 0. Acceptance is in local
`build/evidence/memcard/mc1/acceptance.json`; the successful full capture is
`build/evidence/port/mc1-ram-session-5/`. All game captures and card bytes stay
in ignored evidence directories.

The port runner uses Dolphin's screenshot hotkey without pausing emulation.
It waits for a complete PNG and holds menu confirmation while capturing.
It forces windowed mode. The native reference keeps its separate host-window
capture because its debugger pauses would interfere with the hotkey path.

```sh
python3 tools/patch.py --memcard --output build/gp2-memcard.iso
python3 tools/run_port.py --name mc1-card-session --image build/gp2-memcard.iso \
  --card create --menu-coin --finish-race --card-session --seconds 1800
```

The default Python output and all four existing browser variant hashes remain
unchanged. The new option's browser support and cold memory-card persistence
remain open. These results do not establish a console result.
