# Memory card saves: plan

Written 2026-12-07. This is a plan. Nothing here is built. No Dolphin run and no console test was made for it.

Confidence labels, as in `docs/research.md`:

- **checked**: I read the pinned source or the USA executable in this workspace.
- **source**: a named outside source says so. I did not re-verify it.
- **inferred**: my reasoning from other facts.

Paths under `refs/mkgp2-decomp` are the Japanese build. USA addresses come from `refs/OpenGP/games/mkgp2/config/symbols.txt` or from words I read out of `private/GGPE02.iso` (read only).

## 1. Recommendation

Build option (a) with a short list of game patches.

1. The shim's card reader stops being empty. It becomes a full software CRP-1231LR reader that holds one virtual player card in RAM. The game runs its own card screens with CARD R/W on.
2. A small memory card driver in the shim keeps that card in one file on a real GameCube memory card. The same file holds the 32 KiB of operator backup that the game uses.
3. About 10 guarded game patches remove the arcade-only steps: card price, play limit, weekly cleaning prompt.
4. It ships as a patcher option, off by default. The default image stays byte-identical.

Reasons:

- The game reads and writes the card only through the reader protocol. One 69-byte read, one 69-byte write (section 2).
- The reader protocol is asynchronous. A command can report "running" for about 18 seconds before the game gives up (section 6). Slow memory card I/O fits inside that window without any game patch.
- The project already has an empty reader in `shim/card.c` and a working reference model from Dolphin in `build/research/dolphin-card-base.cpp`.
- `docs/architecture.md:235` says to prefer answering the hardware in the shim over patching the game.
- The unpatched game with Dolphin's own reader is a reference for every flow ("original first" in `AGENTS.md`).

## 2. What the card stores and which flows use it

### 2.1 Card image

| Fact | Evidence | Confidence |
|---|---|---|
| The card image is 0x45 = 69 bytes, bit-packed, 73 named fields, 552 bits. | `refs/mkgp2-decomp/src/game/card_pack.cpp:56,67-73`; `PlayerData_LoadFromCard.cpp:106,118-119` | checked |
| The last field is a checksum: the low 8 bits of the sum of all 69 bytes, computed with the checksum field at 0. | `card_pack.cpp:152-158`; `PlayerData_LoadFromCard.cpp:32-51` | checked |
| Three fixed marker fields and a version field follow the data. Version 2 is the current format. Versions 0 and 1 go through a legacy converter. | `card_pack.cpp:143-150`; `PlayerData_LoadFromCard.cpp:53-64,104-116` | checked |
| The COUNTRY field must equal `isJapanese()` or the card is rejected. | `card_unpack.cpp:93-97` | checked |
| In the USA executable `isJapanese` at `0x8002F31C` is `li r3,1; blr`. In the Japanese decomp it returns 0. Every `isJapanese()` branch in the decomp runs the other side on USA. | words `38600001 4E800020` read from the USA DOL; `BootDispatcher.cpp:625-628` | checked |
| The in-memory record is `PlayerData`, 0x1DC = 476 bytes. USA `g_playerData` is at `0x805D21E0`. | `include/game/types/PlayerData.h:12-54`; words `3C60805D 388321E0` at USA `0x800A02E4` | checked |

Fields on the card (`card_pack.cpp:74-141`, `card_unpack.cpp:100-193`):

- Name, 5 characters. Country. Camera flag. Voice flag. Volume.
- Plays left (starts at 50). Update flag (set when a card was replaced by a renewal).
- Last character and kart variant. Title and its two parameters.
- Wins, losses, play count, coin mileage, rank-in streak, missed-GP flag.
- 105 item flags (`extraFlags[0x69]`), last item won, 3 selected items.
- Grand Prix results: 3 classes by 8 cups, 4 bits each.
- 32 ghost flags and 32 win-ghost flags.
- One time attack record: time, stage, course, direction, class, character, kart.
- Last cleared cup class and its extra-round flag.

Not on the card. These live in the operator backup (`include/game/types/BackupData.h:17-69`): game options, sound volume, calibration, play statistics, and the machine's time attack ranking (names at `+0x4E0`, times at `+0x31E0`).

### 2.2 Reader commands the game sends

The reader is a serial device on baseboard UART 1. The shim sees its bytes as SI subcommand `0x32` (`shim/baseboard.c:75,94-100`).

| Command | Game function | Use | Evidence |
|---|---|---|---|
| `0x33` + `'2' '0' '0'` | `CardCleaning_Begin` (the name is wrong, it is the insert poll) | Wait for a card and pull it in | `Sci2Card_BuildRetryReceiptLine.c:1607-1650` |
| `0x33` read | `Sci2Card_SendCmdOptions(card, 1, 0)` | Read the 69-byte track. The game copies the reply from `rxBuf + 6`. | `Sci2Card_BuildRetryReceiptLine.c:1338-1352`; `Sci2Card_GetResponsePayload.c:5-8` |
| `0x53` + `'0' '1' '0'` + 69 bytes | `card_send_track_data` | Write track 1 | `card_send_track_data.c:23-59` |
| `0xB0` | `Sci2Card_SendCmdCleaning` (wrong name, it dispenses a new card) | New card | `Sci2Card_ForceFail.c:57-73` |
| `0x80` | `card_eject` | Eject | `card_eject.c:27-43` |
| `0x20`, `0x40`, `0x10` | status, cancel, initialize | Polls and reset | `Sci2Card_Status.c:15-55`; `Sci2Card_SendCmds.c:18-31` |
| `0x7A`, `0x7C`, `0x7D` | font upload, print one line, clear print | Printing on the card face | `Sci2Card_SendCmds.c:33-148` |
| `0xA0` | head cleaning | Only after a cleaning card is inserted | `Sci2Card_SendCmds.c:62-75` |

Checked against the Dolphin model in `build/research/dolphin-card-base.cpp:93-479`.

### 2.3 Flows

The live card flow is `clFlowCard` before the race and `clRsCard` on the result screen. The `clMnCard*` menu classes and `clCSSceneCardBrowse` are debug scenes. A subagent traced this; I spot-checked the lines marked checked.

| Step | What runs | Evidence |
|---|---|---|
| Boot | Card R/W is active only when backup bytes `+0x23` and `+0x24` are both 1. | `BootDispatcher.cpp:472-478` (checked) |
| Boot | `Sci2Card_Tick` runs each frame only when card R/W is active. | `BootDispatcher.cpp:252-261` (checked) |
| Boot | The "CARD" device check uploads the print font, sends `0x20`, ejects a leftover card, then may offer cleaning. | `include/game/nsWakeup/clCardPrinterChecker.h:13-116` (source: subagent; `:78-89` checked) |
| Game start | `CardRead` polls for a card. With none, the player gets "insert card or play without". | `clFlowCard.cpp:1416-1522` (source: subagent) |
| Read | `card_read_state_machine` loads the image with `PlayerData_LoadFromCard(&g_playerData, g_cardTrackBuf, 1)`. | `Sci2Card_BuildRetryReceiptLine.c:1327-1395` (checked) |
| Read results | Status 2 = good. Status 5 = no plays left. Status 6 = update flag set, card was replaced. Error 4 = bad card. | same file `:1366-1388` (checked) |
| Routing | Card in reader goes to the card check pages. No card goes to "buy a card?". | `clFlowCard.cpp:3008-3025` (checked) |
| New card | `card_save_trigger(0)` sends `0xB0`, then name entry. | `card_save_trigger.c:80-94` (checked); `clFlowCard.cpp:1827-1902,1978-2300` (source: subagent) |
| Price | A new card is price slot 2. Renewal is 3 and 4. Each is free when backup `+0x50`, `+0x51`, `+0x52` is 1. Defaults are 0. | `CreditMgr.c:356-374`; `Backup_LoadFromMemoryOrInit.c:68-70` (checked) |
| Race | The name is printed on the card during the race. | `CardRegister_Session_Tick.c:10-41` (source: subagent) |
| Save | On the result screen `card_rw_state_machine_short` packs `g_playerData`, sends `0x53`, then prints. Printing after a write cannot be skipped. | `Sci2Card_BuildRetryReceiptLine.c:945-1059` (checked) |
| Eject | `0x80`, then the game polls `0x20` until the card is taken. | same file `:1713-1772` (source: subagent); `:1109-1137` (checked) |
| Play limit | At the end of a game the USA code does `lbz r3,0x198(r4); extsb. r0,r3; ble; addi r0,r3,-1; stb r0,0x198(r4)`. That is plays left minus 1. Nintendont turns the `addi` at `0x800A02F8` into a nop. | words read at USA `0x800A02EC-0x800A02FC`; `refs/Nintendont/kernel/TRI.c:230-231` (checked) |
| Errors | Reader failures become codes 100 to 106 and the screens E51 to E55. Some end in "call attendant". | `Sci2Card_BuildRetryReceiptLine.c:164-200`; `clMnCardErr.cpp:25-63` (source: subagent) |

The game also keeps a copy of the last card session inside the operator backup (`BackupData.captured` at `+0x64`, `player` at `+0x90`, `card.c:5-14`). It is the operator's "RESTORE CARD DATA" source. It is not a player save path.

### 2.4 What the port does today

- Four rows in `patches/m3.toml` set the default card option off: `0x80073BEC`, `0x80073BF0`, `0x80073C08`, `0x80073C0C` (`patches/m3.toml:155-169,195-209`).
- `shim/card.c:12-31` answers every reader enquiry with "no card".
- The operator backup is 64 KiB of RAM in `.persist` (`shim/backup.c:6`). A cold boot fills it with `0xFF` (`shim/backup.c:21-25`).

## 3. Design options

### 3.1 The SDK CARD library is not in the executable

- The USA DOL carries 10 SDK version strings: OS, VI, AI, AR, ARQ, DSP, GX, EXI, SI, DVD. There is no CARD string. (checked: scanned the DOL in `private/GGPE02.iso` for `<< Dolphin SDK - `.)
- `symbols.txt` has no `CARD*` or `__CARD*` function. The decomp links no `dolphin/card` object. It only has the header `src/dolphin/card/__card.h`. (checked)
- The SDK EXI functions are linked: `EXIImm 0x8027F220`, `EXIImmEx 0x8027F47C`, `EXIDma 0x8027F51C`, `EXISync 0x8027F608`, `EXIAttach 0x8027FA8C`, `EXIDetach 0x8027FB98`, `EXISelect 0x8027FC54`, `EXIDeselect 0x8027FD80`, `EXILock 0x80280414`, `EXIUnlock 0x80280508`, `EXIGetID 0x80280624` (`symbols.txt:14940-14959`, checked).

What that means: there is no `CARDMount`, `CARDOpen` or `CARDWrite` to call. The shim needs its own memory card driver and its own minimal file system code. I estimate 6 to 8 KiB of code. The SDK's DSP-based card unlock is also absent (section 6.4).

### 3.2 Option (a): emulate the reader, back it with a memory card file

Recommended. Details in section 4.

- Game patches: about 10, all default-value or single-instruction changes.
- New shim code: reader model (about 2.5 KiB), memory card driver and file system (6 to 8 KiB).
- Every player flow is the game's own.
- Cost: the game still runs its print steps and its eject wait. The shim completes them at once.

### 3.3 Option (b): hook the load and save above the reader

Hook `PlayerData_LoadFromCard` and `card_pack` (USA `0x801D4C54`) and skip the protocol.

Not recommended:

- The flows are driven by reader state, not by the data calls. `Sci2Card_IsCardInReader` is tested in 20 or more places in `clFlowCard.cpp` alone, and `ServiceLatch_CheckTriggered` gates every state machine.
- With card R/W off the game skips the card screens (`clFlowCard.cpp:3008-3009`). A hook-only design must rebuild insert, create, name entry and save triggers by patching flow code. That is dozens of sites in code the decomp only matches for Japan.
- There is no unpatched reference to compare against.

### 3.4 Option (c): variations I looked at

| Idea | Verdict |
|---|---|
| Replace `Sci2Card_Tick` and the command senders with direct calls, skip the serial framing | No gain. `shim/card.c` already parses the frames in 20 lines. |
| Use only the backup's `player` capture as the save | It is a recovery copy for the operator page. No player flow reads it. |
| Save to the ODE's SD card | Device-specific and closed. Does not work on other loaders or a real disc. |
| Ship a ready-made `.gci` instead of creating the file on the console | Keep as a fallback if file creation proves risky on hardware (milestone MC4). |

## 4. Recommended design

### 4.1 Software reader

Port the state model of Dolphin's `MagneticCardReader` (`build/research/dolphin-card-base.cpp`, GPL-2.0-or-later, based on YACardEmu). Add both credits to `NOTICE`.

- State: card position R, error P, job S, current command, step, 3 tracks of 69 bytes, a payload buffer. Position values for the 1231LR are `0x30` none, `0x31` read/write head, `0x32` thermal head, `0x33` dispenser, `0x34` entry slot (`build/research/dolphin-card-lr.cpp:16-22`).
- Reply frame on enquiry `0x05`: `02, len, command, R, P, S, payload, 03, xor` (`dolphin-card-base.cpp:828-853`; already in `shim/card.c:24-30`).
- What the game tests: done and OK is P = `'0'` and S not `'2'` or `'5'` (`Sci2Card_Status.c:130-139`). Busy is P = `'0'`, S = `'3'` (`Sci2Card.cpp:508`). Card inside is R = `'1'`, `'2'` or `'3'` (`Sci2Card_Status.c:79-85`).
- Buffers: raise `tx` in `shim/card.c:6` from 128 to 256 bytes. A 3-track reply is 215 bytes.
- The virtual card (3 tracks, a present flag) goes in `.persist`, so it survives the warm restart like the backup does.

Differences from Dolphin, on purpose:

| Behavior | Dolphin | Shim | Why |
|---|---|---|---|
| Print, font, clear, LED, status commands | Finish on the 2nd enquiry | Finish on the 1st enquiry | A "running" reply costs the game 120 frames per poll (section 6.1). No printer exists. |
| Write `0x53` | Writes the host file, done | Copies to RAM, queues a memory card commit, reports running until the commit ends | The game's own save screen then covers the real write. |
| Card insert | Timer after "person moved card" | Card is at the entry slot whenever a virtual card exists and the reader holds none | Same effect, counted in enquiries. |
| Card taken after eject | 100 ms timer | After 2 enquiries at the entry slot, and only when no commit is pending | The "take your card" wait ends by itself. |
| Dispense `0xB0` | Always works | Always works. Creates an empty virtual card. | Card creation needs no hardware. |

The 2nd row is the only place where reader timing depends on the memory card.

### 4.2 Save file

One file on the memory card. Blocks are 8,192 bytes.

| Block | Content |
|---|---|
| 0 | Comment (2 lines of 32 bytes) and a fixed header: magic `GP2S`, format 1. Written once. |
| 1, 2 | Meta copy A and B: magic `GP2M`, sequence number, flags, the 3 tracks (207 bytes), which backup copy is current, backup length `0x8000`, backup CRC-32, CRC-32 of this record. |
| 3 to 6 | Operator backup copy 0 (32 KiB) |
| 7 to 10 | Operator backup copy 1 (32 KiB) |

Total 11 blocks. A 59-block card holds it 5 times.

- Card save: write the older meta copy with sequence + 1. One sector.
- Backup save: write the non-current backup copy (4 sectors), then the older meta copy pointing at it (1 sector).
- Load: read both meta copies, take the valid one with the higher sequence, check the backup CRC.
- A power cut at any point leaves the previous meta copy valid.

After the file exists, saves only rewrite the file's own data blocks. The directory and the block map are not touched again. That keeps other games' saves out of reach of a bug in the hot path.

Directory entry: game code and maker from the disc header at `0x80000000` (4 + 2 bytes), no banner, no icon in version 1, permission `0x04`, 11 blocks, comment address 0. File name and comment text are open question 5.

### 4.3 Memory card driver

Raw card commands over the SDK EXI functions already in the executable (addresses in 3.1). Command set, from the SDK decomp `dolsdk2004/src/card/CARDBios.c` and YAGCD chapter 10 (source):

| Operation | Bytes |
|---|---|
| Get ID | `EXIGetID(chan, 0, &id)`. Size in Mbit is `id & 0xFC`. Sector size index is `(id >> 11) & 7`. Latency index is `(id >> 8) & 7`. |
| Status | `83 00`, read 1 byte. `0x80` busy, `0x40` unlocked, `0x10` erase error, `0x08` program error, `0x01` ready. |
| Clear status | `89` |
| Read | `52 AD1 AD2 AD3 BA`, then the latency bytes, then up to 512 data bytes |
| Erase sector | `F1 AD1 AD2` |
| Program page | `F2 AD1 AD2 AD3 BA` + 128 bytes |
| Address | `AD1 = (a >> 17) & 0x7F`, `AD2 = (a >> 9) & 0xFF`, `AD3 = (a >> 7) & 3`, `BA = a & 0x7F` |
| Clock | 16 MHz |

Rules:

- Poll the status byte for completion. Use no card interrupt and no SDK callback.
- Accept only cards with 8 KiB sectors. Refuse anything else and run without a card.
- Slot A is EXI channel 0 device 0. Slot B is channel 1 device 0. Open question 2 covers which to use.
- Each chip-select window is one `EXILock` / `EXISelect` ... `EXIDeselect` / `EXIUnlock` group with interrupts disabled. The longest is a 512-byte read: 0.26 ms on the wire at 16 MHz.
- The shim logger also uses channel 0, device 1, with direct register writes (`shim/main.c:52-68`). It backs off when any device is selected (`shim/main.c:55`). Add the reverse check: the driver starts no transfer while `0xCC006800` shows a selected device or `0xCC00680C` bit 0 is set. It tries again on the next frame.
- All memory card code runs in thread context: from the VI wait hook (`shim/telemetry.c:75-89`), from the first backup connect at boot, and from the warm restart. Never from the SI or DI callbacks.

File system code (offsets from Dolphin `GCMemcard.h` and libogc2 `card.c`, source):

- Blocks: 0 header, 1 and 2 directory, 3 and 4 block map, data from block 5.
- Directory: 127 entries of 64 bytes, update counter at `0x1FFA`, checksums at `0x1FFC` and `0x1FFE` over bytes 0 to `0x1FFB`.
- Block map: checksums at 0 and 2 over bytes 4 to `0x1FFF`, update counter at 4, free blocks at 6, last allocated at 8, map from `0x0A`. Map index is block minus 5. `0x0000` is free. `0xFFFF` ends a chain.
- Checksum: sum of 16-bit words and sum of inverted words. `0xFFFF` is stored as 0.
- The copy with the higher counter is current. An update writes the other copy with counter + 1.

File creation, the only time the shim writes the directory and the map:

1. Read and validate both directory copies and both map copies. Stop if either pair has no valid copy.
2. Stop if the file already exists, if fewer than 11 blocks are free, or if no directory entry is free.
3. Pick 11 free blocks. Write the 11 data blocks first.
4. Write the new map to the non-current map copy, counter + 1.
5. Write the new directory to the non-current directory copy, counter + 1.

A power cut before step 5 leaves the old directory current, so the card still looks unchanged.

Keep the file system logic free of hardware calls (`shim/mc_fs.c` works on a "read sector / write sector" interface). Then the same C compiles on the host for unit tests.

### 4.4 Scheduling

- Boot: on the first `shim_exi_connect` of a cold boot (`shim/backup.c:19-27`), probe the card, find the file, load meta and backup into RAM. This is blocking. It reads at most 8 sectors, 64 KiB, about 33 ms on the wire plus command overhead. It runs before the game's first backup read. A warm restart skips it because `.persist` is intact.
- Runtime: a job queue with one step per frame, called from `shim_vi_wait`. One step is at most one card command: one status poll, one 512-byte read, one erase, or one 128-byte page program.
- A sector write is 1 erase and 64 page programs. At one step per frame that is at least 66 frames, about 1.1 seconds, plus the card's erase time.
- Card commit: 1 sector. Backup flush: 5 sectors, at least 5.5 seconds.
- No job step runs while the scene state at `0x806CED74` is 44 or 45 (race, `shim/telemetry.c:25,78`). The save happens on the result screen, after the race state.

## 5. Operator backup on the memory card

Worth doing. Include it in the same option.

- It holds the game options, sound volume, pedal and wheel calibration, play statistics and the time attack ranking with names (`BackupData.h:26-68`). Today all of it resets at power-off (`README.md:191-192`).
- The card price setting from section 2.3 lives there too.
- Only `0x0000` to `0x7FFF` is used. Three captured dumps (`build/research/reference-freeplay-backup.bin` and two under `build/evidence/port/m4-reference-backup-*`) have data in sectors 0 to 3 and `0xFF` in sectors 4 to 7 (checked). The library's own limit is `0x2000` words = 32 KiB (`refs/mkgp2-decomp/src/triforce/ambackup.c:96,273`).
- The game's record is not mirrored. The read descriptor uses flags `0x11` (`GameBoot_Init.cpp:48-50`), and mirroring is flag 2 (`ambackup.c:126,140-142`). So the shim keeps two copies itself (section 4.2).

How:

1. `shim_exi_write_reg` and `shim_exi_write_block` (`shim/backup.c:29-42`) set a dirty flag and store the current VI wait count.
2. A flush is queued when the backup is dirty, the game is not in a race, no backup write happened for 120 frames, and the reader is idle.
3. Before flushing, compare the CRC-32 of the 32 KiB with the last flushed CRC. Skip the flush when they match.
4. Outside of two events, allow at most 1 flush per 600 seconds. The two events: the result-screen card save, and the warm restart.
5. `shim_reboot` (`shim/reboot.c:48-60`) runs the queue to completion before `SDK_DISABLE_INTERRUPTS()`, with a 10-second limit. Test menu changes are saved on the way in and on the way out.

Wear (inferred): each flush erases 5 sectors. The two backup copies alternate, so each backup sector is erased once per 2 flushes. Milestone MC5 must count the game's backup writes per hour in attract mode before the 600-second limit is accepted. The game writes the backup from at least 14 source files (`grep` for `Backup_PublishShadowCopy`, `card_backup`), so the rate is not known yet.

The backup is opaque to the shim. The game's own tag and checksum decide whether it is valid (`GameBoot_Init.cpp:50`).

## 6. Risks: memory, timing, blocking

### 6.1 Reader timing

Checked in `Sci2Card.cpp:61-74,456-527` and `Sci2Card_Status.c:146-155`:

- `Sci2Card_Tick` runs once per frame.
- After a command the game waits up to 120 frames for ACK `0x06`.
- After an enquiry it waits up to 120 frames for the reply.
- A "running" reply leaves the link waiting. After 120 frames it sends the next enquiry and spends 1 of its retries.
- Each command starts with `retry = 8`. The command fails after 9 misses: 9 x 120 = 1,080 frames, about 18 seconds.
- There is no wall-clock timeout. Two tick stamps are stored and never compared (source: subagent).

Consequences:

- A command that finishes on the first enquiry costs 0 extra frames. One that reports "running" once costs 120 frames. That is why the shim finishes print commands at once.
- The write command may report "running" for at most 8 polls. The plan uses 1 or 2: the meta commit takes about 1.1 seconds plus erase time.
- If the commit has not finished after 4 polls (480 frames, 8 seconds), the shim completes the command as OK, keeps the card dirty in RAM, logs `MC: commit late`, and retries in attract mode. It never returns a write error to the game. A reader error can end in a "call attendant" screen.

### 6.2 Blocking

- The boot load is the only blocking card I/O in normal play. It runs once, before attract mode.
- The warm restart flush blocks for up to 10 seconds with a black screen. It only happens when the backup is dirty.
- Per-frame cost at runtime: one card command, at most 0.26 ms on the wire with interrupts off.
- SDK timeouts for real cards are 100 ms per page and 2 seconds per 8 KiB sector erase (source: `CARDBios.c` `SetupTimeoutAlarm`). Use them as upper limits. Real erase and program times are unknown until the console test. Dolphin uses a placeholder delay.

### 6.3 Memory

- Shim today: 31,712 serialized bytes, 161,440 bytes of BSS, 193,152 of 262,144 runtime bytes (`build/shim/build.json`, checked). Free: 68,992 bytes.
- Serialized limit: the staging section must end below `0x80700000` (`tools/patch.py:48-49`), so 65,280 bytes. Free: 33,568 bytes.
- New code: about 10 KiB. New BSS: one 8,192-byte sector buffer, 256 bytes of reader buffers, about 300 bytes of persistent state. Total runtime about 212 KiB. It fits.
- The shim's size does not change the game heap. The arena cap stays `0x81760000`.
- The real memory risk is the game's own card screens: name entry, 8 card check pages, the result-screen card steps. They load sprites that the non-card build never loads. The race gate today has 1.3 to 2.0 MB free. Every milestone gate below reads the `HEAP: minimum=` line across a full card session, including a finished race with a save.

### 6.4 Card unlock (hardware only)

- Official cards power up locked. Status bit `0x40` is clear until an unlock exchange runs (source: YAGCD chapter 10; `dolsdk2004/src/card/CARDMount.c`).
- The SDK and libogc compute part of the exchange with a DSP program. GCMM 1.4f has the same computation in C (`__dsp_hash`), reported working on official 59, 251 and 1019 cards (source).
- Swiss r2092 mounts both slots in `load_app` before it starts a game: `build/research/swiss-r2092/cube/swiss/source/swiss.c:1034-1035` calls `initialize_card`, which calls `CARD_Mount` (`refs/swiss-gc/cube/swiss/source/devices/memcard/deviceHandler-CARD.c:72-90`). (checked) The normal A boot in `docs/hardware-test.md` goes through `load_app`.
- So a card that is in the slot before the game starts should arrive unlocked. This is a source reading. Only the console confirms it.
- Dolphin's card starts unlocked (status `0xC1`) and its HLE does not compute the unlock (source). Dolphin cannot test this.

Version 1 rule: the shim reads the status byte. Unlocked: use the card. Locked: run without a card and log `MC: locked`. No unlock code in version 1. A card inserted after boot is locked on official hardware and is ignored until the next start. Open question 7 covers adding the C unlock later. GCMM's license must be checked before any of its code is used.

### 6.5 Other risks

| Risk | Response |
|---|---|
| A bug damages other saves when creating the file | Create writes data first, then the non-current map copy, then the non-current directory copy. Host tests run the same C against card images with other files. Hardware check H4 looks at another game's save. If hardware shows any problem, fall back to a shipped empty `.gci` and remove on-console creation. |
| The player removes the memory card during play | Every job re-reads the directory entry before writing. A missing card or file ends the job. The data stays in RAM and the shim retries later. |
| The player swaps to a different memory card | The same re-read finds no file, or a different file. The shim never writes blocks it did not just look up. A different existing file is not loaded mid-session and not overwritten: the job stops and logs `MC: foreign save`. |
| The USA weekly cleaning prompt | USA takes the `Backup_GetMinutesSinceBoot(0xA8)` branch: 168 hours since the backup time stamp (`clCardPrinterChecker.h:78-89`, `Backup_GetMinutesSinceBoot.c:11-18`). With a saved backup, a console unused for a week would ask for a cleaning card at boot. Patch it out (MC2). |
| A reader error screen that needs an attendant | The shim returns no reader errors in version 1. If one appears anyway, hold Z for the test menu and exit. |
| Interrupts off while a chip select is open | 0.26 ms worst case. Audio interrupts are milliseconds apart. Listen for clicks in H7. |
| SDK EXI use on channel 0 by the game (SRAM writes) | `EXILock` serializes SDK users. The shim skips a frame when the lock fails. |
| The 8 option sets double the test load | One hash per set. Race smoke on the 4 new sets. Full card session on 1 set per layout. |

## 7. Game patches for the option

All rows go in a new `patches/memcard.toml`, applied only with the option. Each needs the usual source and reason fields. Addresses marked "candidate" came from reading USA words. Codex must confirm each in a disassembly before use. The patcher's original-word check then guards them.

| Purpose | USA address | Original | New | Status |
|---|---|---|---|---|
| Keep the default card option on | `0x80073BEC`, `0x80073BF0`, `0x80073C08`, `0x80073C0C` | n/a | Leave these 4 `m3.toml` rows out of the option build | checked (`patches/m3.toml:155-169,195-209`) |
| Unlimited plays | `0x800A02F8` | `0x3803FFFF` | `0x60000000` | checked word; `TRI.c:230-231` |
| New card and renewals are free by default | `0x80073CA4`, `0x80073CA8`, `0x80073CAC` | `0x98BF0050`, `0x98BF0051`, `0x98BF0052` | `0x989F0050`, `0x989F0051`, `0x989F0052` (store r4 = 1 instead of r5 = 0, the reverse of the row at `m3.toml:171-177`) | candidate |
| No weekly cleaning prompt at boot | `0x8008ABF8` | `0x4BFE937D` (`bl Backup_GetMinutesSinceBoot`) | `0x38600000` | candidate |
| Same check, second call | `0x8008ADB8` | `0x4BFE91BD` | `0x38600000` | candidate, confirm what this state does first |

To keep the default image identical, move the 4 card-off rows out of `m3.toml` into `patches/no-card.toml`. `tools/patch.py` and `web/engine.mjs` apply `no-card.toml` without the option and `memcard.toml` with it. The default image applies the same words as before.

Unchanged: the camera default stays off (`m3.toml:131-137`). The menu timer rows for the card screens in `patches/m4.toml:26-48` and later stay.

## 8. Card screens and prompts

| Screen or step | Version 1 behavior | How |
|---|---|---|
| Boot "CARD CHECKING" | Passes | Reader answers font upload, status, eject |
| Boot cleaning offer | Never shown | Patch, section 7 |
| "Insert your card / play without card" | Skipped when a save exists: the card is already at the entry slot. Shown when no save exists. | Reader |
| "Buy a card?" with coin count | Shown as a yes/no. No coins needed. | Free-card default patch |
| Name entry | Unchanged | Game |
| Card check pages | Unchanged. "Plays left" always reads the same number. | Unlimited plays patch |
| Photo step (`clFlowNamcam`) | Stays off. The scene shows its background for 210 frames and moves on (`clFlowNamcam.cpp:234-240`). | Camera default stays off |
| Name print during the race | No visible step. Commands complete at once. | Reader |
| Result screen save and print | The game's save screen shows while the memory card commit runs. Print steps complete at once. | Reader |
| "Take your card" | Ends by itself after the commit | Reader |
| Card full, renewal, old-card transfer | Not reachable: plays never reach 0 and only version 2 cards are created | Unlimited plays patch |
| After-race "buy a card?" for a player without one | Unchanged, free | Game |
| Card error screens E51 to E55 | Not reachable in normal use | Reader returns no errors |
| Test menu card pages (dispense, read/write, print, cleaning tests, RESTORE CARD DATA) | Run against the software reader. Not part of any gate. Note them in the README. | None |
| Test menu GAME OPTIONS | Shows CARD R/W ON. Turning it off gives the old non-card behavior, and the setting is saved. | Backup save |

Texts that still name the arcade card, the reader or printing stay as they are in version 1 (`docs/button-prompts.md:44`). Redrawing them to say "Memory Card" belongs with the button prompts option and needs captures of each texture first. Open question 6.

## 9. Patcher option

Yes: an option, off by default, like the two existing ones.

- `python3 tools/patch.py --memcard`, `node tools/build-release.mjs --memcard`, and one more checkbox in `web/index.html`, unchecked.
- New shim code sits behind `#ifdef GP2_MEMCARD` in new files plus small guarded blocks in `card.c`, `backup.c`, `telemetry.c`, `reboot.c`. `tools/build-shim.sh` builds 4 shims: default, `-doubledash`, `-memcard`, `-doubledash-memcard`.
- `variantKey` in `web/engine.mjs:23` gains `+memcard`. There are 8 option sets and 4 new hashes for `OUTPUTS` in `tools/build-web-patcher.py:19-23`. Extend `tools/variant-hashes.mjs` to print all 8.
- Hard gate at every milestone: the 4 existing hashes in `docs/button-prompts.md:69-74` do not change. The default is `9a3b6fdfb0b9a79be15179f18a5f6ac69aeda114ef6b94b035c5257064307134`.
- The option is published as "Dolphin tested, not console tested" until hardware checks H1 to H8 are reported.

## 10. Build plan

Every Dolphin run: 2609b, GameCube mode, 24 MiB, project-local user directory. Every gate also needs: zero allocation failures (`HEAP: ... failures=0`, no `FAIL:` line), no `UNHANDLED` line, clean exit. Record each run in `LEDGER.md` with the image hash. Evidence goes under `build/evidence/memcard/`.

New test tools, built in the milestone that first needs them:

- `tools/run_port.py --memcard FILE`: sets `Core.SlotA` to the memory card device and `Core.MemcardAPath` to `FILE` (today both slots are `255`, `tools/run_port.py:384-385`). Both key names exist in the 2609b binary (checked with `strings`). Confirm the device number for a raw memory card.
- `tools/run_port.py --card create|load`: scripted pad inputs for the card prompts. The existing `--menus` only pulses gas.
- `tools/memcard.py`: host-side reader for a raw card image. Validates header, directory and map checksums, lists files, extracts the save, checks both CRCs, prints the 69-byte card image and its checksum. Also writes a 69-byte file in Dolphin's reader format (one track per 69 bytes, `dolphin-card-base.cpp:486-521`) and imports one.

### MC0. Record the original

No port code. Run the unpatched image in Dolphin Triforce mode at 24 MiB with CARD R/W on and Dolphin's reader, using `tools/run_reference.py` as the base.

Record: the boot check, a new card with name entry, one finished race with a save, the eject, a second game that reads the card, and a run with Dolphin's "dispenser empty" setting. Keep the reader command log (Dolphin log type `SERIALINTERFACE_CARD`), frame counts between commands, and a screenshot of every card screen.

Pass: a command-by-command table of all 6 flows in `docs/memory-card-plan.md` or a new `docs/card-reader.md`, with the 69-byte card file from the run kept under `build/evidence/memcard/mc0/`. No pass or fail claim about the port.

### MC1. Software reader with a RAM card

Build the reader from section 4.1, the option plumbing in `tools/patch.py` and `tools/build-shim.sh`, the `no-card.toml` split, and `--card` scripting. No memory card yet. The virtual card lives in `.persist`.

Dolphin checks:

1. `python3 tools/patch.py` gives the unchanged default hash. `node tools/variant-hashes.mjs` gives the 3 unchanged option hashes.
2. `python3 tools/run_port.py --name mc1-create --image build/gp2-memcard.iso --card create --menu-coin --race-smoke`: PASS line. Log shows `CARD: dispense`, name entry reached, race started. GAME OPTIONS screenshot shows CARD R/W ON.
3. `--card create --menu-coin --finish-race`: three laps, result screen, log shows `CARD: write 69 crc=XXXXXXXX`, then eject and card taken. `HEAP: minimum` is recorded and stays above 524,288 bytes.
4. Second game in the same run: log shows `CARD: read 69 crc=XXXXXXXX` with the value from check 3. Card check page screenshot shows the entered name.
5. Warm restart through the Z test menu and back, then a game: the card is still read with the same CRC.
6. The 69 bytes dumped from RAM pass `tools/memcard.py --check-card` (checksum, markers, version 2).

### MC2. Arcade-only steps off

Add `patches/memcard.toml` (section 7).

Dolphin checks:

1. Boot with the system clock set 8 days after the backup time stamp (a seeded backup image, as `run_reference.py --backup` does): no cleaning prompt. The same seeded image without the patch shows it. Keep both screenshots.
2. `--card create` with zero coins sent: the card is created.
3. Five finished games in one run on one card: the plays-left value on the card check page is the same in game 1 and game 5.
4. Race smoke passes on the option image for both layouts.

### MC3. Memory card driver, read side

Build `shim/mc_exi.c` and the read half of `shim/mc_fs.c`. Boot load from an existing file.

Host checks: `mc_fs.c` compiled natively runs against card images from `tools/memcard.py`: empty card, card with the save, card with 3 other files, both directory copies swapped, one meta copy corrupted, both corrupted.

Dolphin checks:

1. Card image prepared by `tools/memcard.py` with the MC0 card inside. `--memcard FILE --card load --race-smoke`: PASS. Log shows `MC: slot=A id=... sector=8192 status=c1`, `MC: file blocks=11 seq=N`, `CARD: read 69 crc=` equal to the CRC that `tools/memcard.py` prints for the file.
2. Slot A empty (`Core.SlotA=255`): log shows `MC: none`. The game still boots and races.
3. Boot time: the frame count from the first `BB: EXI backup ready` line to attract state 4 is at most 60 frames longer than the same image with no card.
4. The card image file's SHA-256 is unchanged after the run. The read side writes nothing.

### MC4. Memory card write and the round trip

Build erase, page program, the job queue, the meta commit, and file creation.

Round trip test (this is the main gate):

1. Run A: a fresh Dolphin-formatted card image. `--memcard A.raw --card create --menu-coin --finish-race`. Log shows `MC: created blocks=11`, `CARD: write 69 crc=C1`, `MC: commit ok seq=2`.
2. Host: `python3 tools/memcard.py A.raw` validates every checksum, finds the file, and prints card CRC `C1`.
3. Run B: a new Dolphin process, cold boot, same image. `--card load --menu-coin --finish-race`. Log shows `CARD: read 69 crc=C1`, the card check screenshot shows the name from run A, and after the race `CARD: write 69 crc=C2`, `MC: commit ok seq=3`.
4. Host: the file now holds `C2`. The other meta copy still holds `C1`.
5. Cross-check with the original: `tools/memcard.py --export-card` writes the 69 bytes as a Dolphin reader file. The unpatched game in Triforce mode reads it and shows the same name and results. In the other direction, the MC0 card imported into a card image loads in the port.
6. Corruption: flip one byte in the newer meta copy. Run C loads `C1` and logs `MC: meta fallback`.
7. Other saves: repeat run A on a card image that already holds 3 files. After the run their bytes and the card's checksums are intact per `tools/memcard.py`, and Dolphin's memory card manager opens the image without an error.
8. Full card: an image with fewer than 11 free blocks. Log shows `MC: no space`. The game plays with a RAM card. The image is unchanged.
9. Timing: the frame count from `CARD: write` to `MC: commit ok` is logged. In Dolphin it must be under 240 frames.

### MC5. Operator backup

Build section 5.

Dolphin checks:

1. Change sound volume in the test menu, exit (warm restart). Log shows `MC: backup ok seq=N` before the reload. Start a new Dolphin process with the same image: the test menu shows the changed volume.
2. Set a time attack record with a name, stop Dolphin, cold boot: the ranking shows it.
3. Attract mode for 30 minutes with no input: count `MC: backup` lines. Pass is at most 3. Record the number of game backup writes in the same period.
4. Corrupt the current backup copy in the image: the boot logs `MC: backup fallback` and loads the other copy.
5. A full race session passes the MC4 round trip again, now with backup flushes in the log, and no flush line between race start and the result screen.

### MC6. Option plumbing and docs

- Web patcher checkbox, recipe fields, `variantKey`, 4 new hashes reviewed and added.
- `tests/test_web_patcher.mjs` and `tests/test_patcher.py` cover the 8 sets. `bash tests/run.sh --quick` passes.
- Race smoke on all 4 new images. Full MC4 round trip on `memcard` and `doubledash+memcard`.
- README: "Persistent saves" under "What's still missing" changes, a new option entry, and the hardware status. The owner approves the exact text first (`AGENTS.md`).

### MC7. Console check

The owner runs the list in section 11. Record his words in `LEDGER.md`. Only his report closes it.

### Later, not in this plan

- C unlock for official cards inserted after boot or started from another loader (open question 7).
- Redrawn card prompts that say "Memory Card" (open question 6).
- More than one profile per memory card (open question 2).
- A save icon and banner drawn in code.

## 11. Hardware check list

For a DOL-001 with CubeODE V1.2, Swiss r2092, normal A boot, hypervisor disabled, as in `docs/hardware-test.md`. Copying the image to the SD card needs explicit authorization each time.

Before the first test, back up the memory card with a tool the owner trusts (GCMM or the Swiss card browser).

| # | Step | Expected |
|---|---|---|
| H1 | Official Nintendo card with at least 11 free blocks in slot A, inserted before Swiss starts the game. Cold power-on. Boot to attract. | Attract mode. No fault panel. |
| H2 | Hold Z for the test menu, open GAME OPTIONS. | CARD R/W ON. |
| H3 | Start a game, create a card, enter a name, finish one race. | The save screen appears for 1 to 5 seconds, then the game continues by itself. |
| H4 | Power off. Start the GameCube with no disc image and open the memory card screen. | The new file is listed at 11 blocks. Another game's save on the same card still loads in that game. |
| H5 | Cold power-on, start a game. | The card is read without a prompt. The name and results from H3 show on the card check pages. |
| H6 | Change the sound volume in the test menu, exit, power off, cold boot, open the test menu. | The changed volume is still set. |
| H7 | Play one full race while listening. | No audio click or stutter at race start, race end or during the save. |
| H8 | Start with no memory card. | The game boots and plays. Nothing is saved. |
| H9 | Repeat H1, H3 and H5 with the card in slot B and slot A empty (only if open question 2 says slot B is used). | Same results. |
| H10 | Repeat H1, H3 and H5 with a third-party card, if one is on hand. | Same results, or the game plays without saving. |
| H11 | Pull the memory card during attract mode, play a race, finish it. | The game does not hang. Nothing is saved. |

If H1 or H5 fails with an official card but a third-party card works, the cause is likely the unlock (section 6.4). Photograph the screen if the fault panel appears. A build with a visible status line needs a separate request.

## 12. Open questions for the owner

Each has my recommended answer.

1. **Use the save without asking?** When a save exists, the game reads it at every game start and never shows "play without card". Recommended: yes. A guest pulls the memory card, or turns CARD R/W off in the test menu.
2. **How many profiles, and which slot?** Recommended for version 1: one profile per memory card. Use slot A. Use slot B only when slot A has no usable card. More profiles come later.
3. **No memory card at boot?** Choice A: the game still makes a card, kept in RAM until power-off, as the backup is today. Choice B: the shim turns card play off for that boot. Recommended: A. It is one code path and no game error screens. The README must say that a memory card has to be in the slot before the game starts.
4. **Operator backup in the same option?** It makes the file 11 blocks instead of 3 and saves settings, statistics and the time attack ranking. Recommended: yes, one option.
5. **File name and comment text.** These show in the GameCube memory card screen and are public text. Recommended: file name `MKGP2GC`, comment line 1 "Mario Kart Arcade GP 2", line 2 "Card and settings". No icon in version 1.
6. **Card wording on screen.** The game's art still says card, card reader and printing. Recommended: keep it in version 1 and redraw it later as part of the button prompts option.
7. **Unlock code for official cards.** Version 1 relies on Swiss having unlocked the card. Adding a C unlock (the GCMM computation, license to be checked) removes that dependency but can only be tested on the console. Recommended: defer until H1 and H5 are reported. Needed from the owner: which memory cards are on hand (official 59, 251 or 1019, any third-party).
8. **Free cards and unlimited plays by default.** Recommended: yes to both. Coin on Y still works if the operator turns the price back on.
9. **Write failures.** If the memory card write fails, the game continues and the shim retries later without telling the player. Recommended: accept this for version 1. A visible warning needs new on-screen text.

## 12a. Owner decisions (2026-12-07)

- Questions 1 to 6, 8 and 9: the recommended answers are accepted.
- Question 7: the owner has one official Nintendo memory card (capacity not given). The unlock code is put off until hardware checks H1 and H5 are reported.
- Codex builds version 1 from this plan on a branch. It does not push, release, update the Pages patcher or post anything.

## 13. What I did not verify

- No Dolphin run was made. Every Dolphin statement about the port is a plan.
- The exact command order in each flow, and whether the game accepts print commands that finish on the first enquiry, are open until MC0 and MC1.
- The memory card command bytes, status bits and file system offsets come from the SDK decomp, YAGCD, Dolphin and libogc2 sources read by a research subagent. Codex should read them again at the pinned versions before writing the driver, and add the URLs to `docs/research.md`.
- Lines marked "source: subagent" in section 2.3 were not all re-read by me.
- Real erase and program times, the unlock state after Swiss, and third-party card behavior are unknown until the console test.
- The Dolphin device number for a raw memory card in `Core.SlotA`, and the Triforce-mode settings for Dolphin's own card reader file, need a look in the 2609b configuration.
