# Memory card file format

This describes the version 1 source format. MC3 implements its read side.
MC4 implements file creation and player-card commits, tested in Dolphin.
Operator-backup writes and console checks are still pending. The file uses 11 GameCube
blocks of 8,192 bytes. All integers are big endian. No game or save bytes are
included in this repository.

The directory identity comes from the running disc's four-byte game code and
two-byte maker code. The filename is `MKGP2GC`. Its two comment lines are
`Mario Kart Arcade GP 2` and `Card and settings`. Version 1 has no icon or banner.

| Logical block | Contents |
| --- | --- |
| 0 | Comments and `GP2S` file header |
| 1 | `GP2M` metadata A |
| 2 | `GP2M` metadata B |
| 3–6 | Operator backup 0, 32 KiB |
| 7–10 | Operator backup 1, 32 KiB |

These are logical file blocks. The directory and block allocation table supply
their physical addresses. The file does not need contiguous blocks.

## File header

| Byte offset | Size | Value |
| --- | ---: | --- |
| 0 | 32 | First comment, NUL padded |
| 32 | 32 | Second comment, NUL padded |
| 64 | 4 | ASCII `GP2S` |
| 68 | 4 | Format version, 1 |
| 72 | 16 | Stable file identity |
| 88 | 8,100 | Reserved, zero |
| 8,188 | 4 | CRC-32 of bytes 0 through 8,187 |

The identity distinguishes another existing file from the file mounted at boot.
It stays unchanged during saves. It is not the player's name or card checksum.

## Metadata

| Byte offset | Size | Value |
| --- | ---: | --- |
| 0 | 4 | ASCII `GP2M` |
| 4 | 4 | Format version, 1 |
| 8 | 4 | Sequence number |
| 12 | 4 | Flags |
| 16 | 4 | Current backup index, 0 or 1 |
| 20 | 4 | Backup length, `0x8000` |
| 24 | 4 | CRC-32 of backup 0 |
| 28 | 4 | CRC-32 of backup 1 |
| 32 | 207 | Three 69-byte reader tracks, in track order |
| 239 | 7,949 | Reserved, `0xFF` on new writes |
| 8,188 | 4 | CRC-32 of bytes 0 through 8,187 |

Flags use bit 0 for card present, bits 8–10 for the valid track mask, and bits
16–17 for valid backup copies. All other bits are reserved. A present USA
player card must have a valid first track: application markers, checksum,
version 2 and USA country bit. The game's own card format stays unchanged.

The newest valid metadata record wins. Sequence comparison handles unsigned
32-bit wrap. One invalid record falls back to the other. Both invalid records
prevent loading the file. The selected backup must match its CRC. If it does
not, the other valid backup can be loaded.

Readers ignore the reserved byte values but include them in the CRC. Early
host fixtures used zero padding and remain readable. New writes leave this
padding erased, so a metadata commit programs three 128-byte pages instead
of programming all 64 pages in the sector.

Both backup CRCs remain in every metadata record. A single current-backup CRC
would lose the fallback after two later card-only commits made both metadata
records point at the same backup. This field resolves that case while keeping
the plan's two metadata blocks and two backup copies.

CRC-32 uses the reflected IEEE polynomial `0xEDB88320`, initial state
`0xFFFFFFFF`, and final XOR `0xFFFFFFFF`. It matches Python's `zlib.crc32`.

## Raw card validation

The read side validates the card header, both directory copies and both block
map copies. It chooses each current valid copy using its wrapping 16-bit
counter. It validates file chains, lengths, free count, duplicate ownership and
unreferenced allocations before using the GP2 file. It refuses an invalid
filesystem. It does not format or repair it.

The host tests compile `shim/mc_fs.c` itself. `tools/memcard.py` builds local
fixtures, checks raw images and exports the selected first track in Dolphin's
69-byte magnetic-reader format. `--create` refuses an existing output path.
These host operations are separate from the console driver.

Raw-card structure and command references are pinned in
[the memory card plan](memory-card-plan.md). The SDK checksum and EXI source
reviews are recorded in the local development evidence.
