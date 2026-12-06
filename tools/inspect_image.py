#!/usr/bin/env python3
"""Check a Mario Kart Arcade GP 2 image and print the facts the port depends on.

Usage: python3 tools/inspect_image.py [private/GGPE02.iso] [--extract-dol build/orig/main.dol]

Reads only. Exits 1 if the image is not the supported one.
"""
import argparse
import hashlib
import json
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_MD5 = "70f261a2f10d00c7d77b4fd13307843a"
GC_MAGIC = 0xC2339F3D
# Nintendont (kernel/TRI.c) identifies each build by one instruction word.
BUILD_SIGNATURES = {
    0x802856EC: "USA, Feb 7 2007 02:47:24",
    0x80285D04: "JPN, Feb 6 2007 20:29:25",
}
SIGNATURE_WORD = 0x386000A8  # li r3, 0xA8
GC_MEM1 = 0x01800000


def u32(buf, off):
    return struct.unpack_from(">I", buf, off)[0]


def parse_dol(dol):
    sections = []
    for i in range(18):
        off, addr, size = u32(dol, i * 4), u32(dol, 0x48 + i * 4), u32(dol, 0x90 + i * 4)
        if size:
            sections.append({"kind": "text" if i < 7 else "data", "offset": off, "addr": addr, "size": size})
    return {
        "sections": sections,
        "bss_addr": u32(dol, 0xD8),
        "bss_size": u32(dol, 0xDC),
        "entry": u32(dol, 0xE0),
    }


def dol_size(dol_head):
    return max(u32(dol_head, i * 4) + u32(dol_head, 0x90 + i * 4) for i in range(18))


def addr_to_offset(info, addr):
    for s in info["sections"]:
        if s["addr"] <= addr < s["addr"] + s["size"]:
            return s["offset"] + addr - s["addr"]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image", nargs="?", default=str(ROOT / "private" / "GGPE02.iso"))
    ap.add_argument("--extract-dol")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--skip-md5", action="store_true")
    args = ap.parse_args()

    path = Path(args.image)
    out = {"image": path.name, "size": path.stat().st_size}
    ok = True
    with path.open("rb") as f:
        if not args.skip_md5:
            h = hashlib.md5()
            for chunk in iter(lambda: f.read(1 << 22), b""):
                h.update(chunk)
            out["md5"] = h.hexdigest()
            out["md5_matches"] = out["md5"] == EXPECTED_MD5
            ok &= out["md5_matches"]
        f.seek(0)
        hdr = f.read(0x2440)
        out["game_id"] = hdr[:6].decode("ascii", "replace")
        out["title"] = hdr[0x20:0x60].split(b"\0")[0].decode("ascii", "replace")
        out["gc_magic_ok"] = u32(hdr, 0x1C) == GC_MAGIC
        ok &= out["gc_magic_ok"]
        dol_off, fst_off, fst_size = u32(hdr, 0x420), u32(hdr, 0x424), u32(hdr, 0x428)
        out["dol_offset"], out["fst_offset"], out["fst_size"] = hex(dol_off), hex(fst_off), fst_size
        # bi2.bin sits at 0x440. Byte offset 4 is the simulated memory size.
        bi2 = hdr[0x440:0x2440]
        out["bi2_debug_monitor_size"] = hex(u32(bi2, 0x0))
        out["bi2_simulated_mem_size"] = hex(u32(bi2, 0x4))
        out["bi2_simulated_mem_mib"] = u32(bi2, 0x4) / (1 << 20)
        f.seek(dol_off)
        head = f.read(0x100)
        size = dol_size(head)
        f.seek(dol_off)
        dol = f.read(size)
        f.seek(fst_off)
        fst = f.read(fst_size)

    info = parse_dol(dol)
    out["dol_size"] = size
    out["dol_sha1"] = hashlib.sha1(dol).hexdigest()
    out["entry"] = hex(info["entry"])
    out["bss"] = [hex(info["bss_addr"]), hex(info["bss_size"])]
    image_end = max([s["addr"] + s["size"] for s in info["sections"]] + [info["bss_addr"] + info["bss_size"]])
    out["image_end"] = hex(image_end)
    out["free_to_24mib"] = 0x80000000 + GC_MEM1 - image_end
    out["free_to_24mib_mib"] = round(out["free_to_24mib"] / (1 << 20), 2)
    out["text_sections_used"] = sum(1 for s in info["sections"] if s["kind"] == "text")
    out["data_sections_used"] = sum(1 for s in info["sections"] if s["kind"] == "data")

    out["build"] = None
    for addr, name in BUILD_SIGNATURES.items():
        off = addr_to_offset(info, addr)
        if off is not None and u32(dol, off) == SIGNATURE_WORD:
            out["build"] = name
    ok &= out["build"] is not None

    # FST: count files and total bytes (entry 0 is the root; its length is the entry count).
    n = u32(fst, 8)
    files = total = 0
    largest = (0, 0)
    for i in range(1, n):
        e = fst[i * 12:(i + 1) * 12]
        if e[0] == 0:
            files += 1
            ln = u32(e, 8)
            total += ln
            largest = max(largest, (ln, i))
    out["fst_files"], out["fst_bytes"], out["fst_largest_file_bytes"] = files, total, largest[0]

    if args.extract_dol:
        dest = Path(args.extract_dol)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(dol)
        out["extracted_dol"] = str(dest)

    if args.json:
        print(json.dumps(out, indent=2))
    else:
        for k, v in out.items():
            print(f"{k:28} {v}")
    print("PASS: supported image" if ok else "FAIL: not the supported image", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
