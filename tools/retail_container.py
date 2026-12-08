"""Finalize the retail FST/banner in Python, matching web/container.mjs.

The four existing variants retain their historical bytes. The optional card
build appends its banner after the larger executable, with 32 KiB disc padding.
"""
import struct
from prepare_ode_retry import banner

FST = 0x51fc00
ORIGINAL_FST_BYTES = 0x4846b


def retail_fst(table, banner_offset):
    count = struct.unpack_from('>I', table, 8)[0]
    end, names = count * 12, (count + 1) * 12
    if len(table) != ORIGINAL_FST_BYTES or end >= len(table):
        raise ValueError('invalid original retail file table')
    expanded = bytearray(0x48600)
    expanded[:end] = table[:end]
    struct.pack_into('>I', expanded, 8, count + 1)
    struct.pack_into('>III', expanded, end, len(table) - end, banner_offset, 0x1960)
    expanded[names:names + len(table) - end] = table[end:]
    expanded[len(table) + 12:len(table) + 24] = b'opening.bnr\0'
    filenames = [b'']
    for i in range(1, count + 1):
        start = names + (struct.unpack_from('>I', expanded, i * 12)[0] & 0xffffff)
        stop = expanded.find(0, start)
        if not names <= start <= stop < len(expanded):
            raise ValueError('invalid retail filename')
        filenames.append(bytes(expanded[start:stop]))
    strings, offsets = bytearray(b'\0'), {b'': 0}
    for name in sorted(set(filenames), key=lambda s: (-len(s), s)):
        offset = strings.find(name + b'\0')
        if offset < 0:
            offset = len(strings)
            strings.extend(name + b'\0')
        offsets[name] = offset
    entries = bytearray(expanded[:names])
    for i, name in enumerate(filenames):
        struct.pack_into('>I', entries, i * 12, (entries[i * 12] << 24) | offsets[name])
    return entries + strings, expanded


def finalize(path, *, memcard=False):
    size = path.stat().st_size
    art = bytearray(banner())
    art[-128:] = b'Experimental GameCube port\nSingle player. Clean Boot required.'.ljust(128, b'\0')
    location = (size + 511) & ~511 if memcard else 0x1e50fa00
    final_size = (location + len(art) + 0x7fff) & ~0x7fff if memcard else 0x1e518000
    if size > location or final_size < location + len(art):
        raise ValueError('retail banner overlaps the executable')
    with path.open('r+b') as image:
        image.seek(FST)
        compact, expanded = retail_fst(image.read(ORIGINAL_FST_BYTES), location)
        tail = bytearray(final_size - size)
        if not memcard:
            fragment = art[size - 0x1e50f800:]
            tail[:len(fragment)] = fragment
            # Historical container retained this prefix; existing hashes include it.
            struct.pack_into('>I', expanded, (struct.unpack_from('>I', expanded, 8)[0] - 1) * 12 + 4, 0x1e50f800)
            offset = 0x1e511200 - size
            tail[offset:] = expanded[:final_size - 0x1e511200]
        tail[location - size:location - size + len(art)] = art
        image.seek(size)
        image.write(tail)
        image.seek(FST)
        image.write(compact)
        image.seek(0x428)
        image.write(struct.pack('>II', 0x48600, 0x48600))
        image.truncate(final_size)
