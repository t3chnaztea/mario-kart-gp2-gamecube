# FST boot failure: measured facts and next diagnostic

Research checked2026-12-06. A raw FAT read now confirms that the exact earlier
racing image occupied two extents. The FST crossed their boundary. A guarded
container repair is written. A second raw FAT read confirms one contiguous extent.

## Actual FAT map and repair

The authenticated read-only report found15,531 clusters in the first extent,
followed by one nonadjacent cluster. The last6,144 file bytes occupied the second
extent. The FST at0x1E511200, length0x48600, spans both. Its SHA-256 matches the
expected table, so this is a measured allocation defect rather than corrupted
FST contents. The report is local evidence, not a web-source inference.

The repair moves the table back to0x51FC00. Suffix-sharing its filename storage
makes the used prefix fit inside the original declared FST slot. The entry IDs,
nonroot names, directory bounds and every referenced file position/length are
identical. The unused root name is normalized to empty. Header size/max remain
0x48600, preserving Swiss's RAM placement and filename-read headroom. Only the
header pointer changes. All405 nonzero bytes beyond the original declared slot
are preserved.

Every referenced file and the entire executable hash unchanged. The retained
image ends at0x1E518000 (508,657,664 bytes), inside the measured first extent.
The card file was updated in place, table first, pointer second, truncate last.
No raw FAT write, replacement, rename or append was used. The expected result is
one15,523-cluster extent at the same starting cluster5541889. The post-write
raw FAT report confirms exactly that layout. The full image and FST are inside
extent0. This is measured from FAT entries, not inferred from file statistics.

The repaired container reached a player race and path node4 in the first lap in
retail24MiB Dolphin. It retains the original executable. This is a container boot
check, not acceptance of the separate pedal fix or a console pass. The card is
unmounted and ready for the next console boot check.

## Proven failure boundary

Swiss r2092 reads the FST through FAT while inspecting the image. It then maps
the image onto the CubeODE and reads the same FST through `DVD_ReadAbs`. The
message "Failed to read FST!" means that second read returned the wrong byte
count. GP2's executable has not loaded yet.

Sources: [FAT inspection](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/gcm.c#L250),
[mapped reader](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/devices/gcloader/deviceHandler-gcloader.c#L32),
[exact failure](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/swiss.c#L1087).
Tag r2092 was released2026-07-21.

The earlier2a163b... image and pedalbf41f3... image have identical boot headers
and FST bytes. Their FST is at0x1E511200, length0x48600, CRC32 0x1A79CEA2.
Card SHA-256 readbacks matched. A read-only filesystem check reported no errors.

## Correction to earlier copy claims

Accepting `F_PREALLOCATE` did not prove a contiguous FAT chain. Apple's
[`fcntl(2)` documentation](https://github.com/apple-oss-distributions/xnu/blob/main/bsd/man/man2/fcntl.2)
(manual dated2021-08-12, current source checked) explicitly permits ignoring
`F_ALLOCATECONTIG` for a very large length. The return gave allocated capacity.
It did not give cluster locations. Unchanged inode, size and allocated-block
count also do not measure those locations.

The earlier "allocated contiguously" PASS lines are therefore withdrawn as
proof of contiguity. Their image-byte checks remain valid. Restoring old bytes
in place did not establish restoration of the allocation that originally worked.
Removing AppleDouble files does not reconnect a fragmented FAT chain.

## Mechanisms still requiring measurement

The [real GC Loader protocol](https://github.com/danielkraak/GC-Loader/blob/master/API.md)
(undated) requires acknowledgement2 while more fragments remain, then0 after the
last one. [Swiss stops at the first0](https://github.com/emukidid/swiss-gc/blob/v0.6r2092/cube/swiss/source/devices/gcloader/gcloader.c#L65)
without checking how many fragments it sent. Early completion by a clone could
leave later file data unmapped. CubeODE's actual responses have not been observed.

[Swiss issue954](https://github.com/emukidid/swiss-gc/issues/954)
(2025-02-09 through2025-12-14) reports this FST error after macOS card writes.
The maintainer suspected limited fragment support. The thread does not prove
CubeODE's actual limit. It does not justify formatting this card or installing
an unknown vendor firmware/build. No primary source established a capacity limit
for this particular card/device combination.

There is also a source-confirmed stale mapping-status path after an earlier
setup failure. The normal cold-launch audit did not find a trigger for it here.
Do not label it the cause without runtime evidence.

## Next measurement

Read the actual FAT32 chain without writing the card. Report each extent's file
offset, length and physical sector, then identify which extent contains the FST.
The macOS FSKit mount rejects `F_LOG2PHYS_EXT`. Raw-device access requires
administrator authentication. A read-only inspector can supply the missing map.

If the host map does not settle the allocation question, a separate diagnostic
Swiss DOL must display actual fragment count, every programming acknowledgement,
FAT-versus-mapped header/FST checksums and immediate DVD error. It must compare
512-,2048-,32768-byte and full FST reads. Capture fragments inside the existing
setup call; calling `getFragments` twice can itself corrupt the mapping state.
The existing boot.iso and game image must remain untouched.
