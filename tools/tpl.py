#!/usr/bin/env python3
"""GameCube TPL textures inside GP2's zlib file wrapper. Standard library only.

Wrapper: u32 little-endian unpacked size, u32 zero, zlib stream of a TPL.
"""
import struct
import zlib

MAGIC = b'\x00\x20\xaf\x30'
BLOCK = {0: (8, 8, 4), 1: (8, 4, 8), 2: (8, 4, 8), 3: (4, 4, 16), 4: (4, 4, 16), 5: (4, 4, 16),
         6: (4, 4, 32), 8: (8, 8, 4), 9: (8, 4, 8), 10: (4, 4, 16), 14: (8, 8, 4)}


def unwrap(data):
    size, zero = struct.unpack('<II', data[:8])
    raw = zlib.decompress(data[8:])
    if zero or len(raw) != size:
        raise ValueError('bad texture wrapper')
    return raw


def wrap(raw):
    """zlib level 9, the format the game's own files use (78 DA). web/vendor/pako.esm.mjs gives identical bytes."""
    return struct.pack('<II', len(raw), 0) + zlib.compress(bytes(raw), 9)


def images(raw):
    if raw[:4] != MAGIC:
        raise ValueError('not a TPL')
    count, table = struct.unpack('>II', raw[4:12])
    result = []
    for i in range(count):
        header, palette = struct.unpack('>II', raw[table + 8 * i:table + 8 * i + 8])
        height, width, fmt, offset = struct.unpack('>HHII', raw[header:header + 12])
        item = {'index': i, 'width': width, 'height': height, 'format': fmt, 'offset': offset,
                'header': header, 'palette': None}
        if palette:
            pcount, _, _, pfmt, poffset = struct.unpack('>HBBII', raw[palette:palette + 12])
            item['palette'] = {'count': pcount, 'format': pfmt, 'offset': poffset}
        bw, bh, bb = BLOCK[fmt]
        item['bytes'] = ((width + bw - 1) // bw) * ((height + bh - 1) // bh) * block_bytes(fmt)
        result.append(item)
    return result


def block_bytes(fmt):
    return 64 if fmt == 6 else 32


def _5a3(v):
    if v & 0x8000:
        return ((v >> 10) & 31) * 255 // 31, ((v >> 5) & 31) * 255 // 31, (v & 31) * 255 // 31, 255
    return ((v >> 8) & 15) * 17, ((v >> 4) & 15) * 17, (v & 15) * 17, ((v >> 12) & 7) * 255 // 7


def _565(v):
    return ((v >> 11) & 31) * 255 // 31, ((v >> 5) & 63) * 255 // 63, (v & 31) * 255 // 31, 255


def _palette(raw, item):
    p = item['palette']
    words = struct.unpack(f'>{p["count"]}H', raw[p['offset']:p['offset'] + 2 * p['count']])
    if p['format'] == 0:
        return [(v & 255, v & 255, v & 255, v >> 8) for v in words]
    return [_565(v) if p['format'] == 1 else _5a3(v) for v in words]


def decode(raw, item):
    """Return RGBA bytes, row-major, width*height*4."""
    w, h, fmt, at = item['width'], item['height'], item['format'], item['offset']
    bw, bh, _ = BLOCK[fmt]
    out = bytearray(w * h * 4)
    pal = _palette(raw, item) if fmt in (8, 9, 10) else None

    def put(x, y, px):
        if x < w and y < h:
            out[(y * w + x) * 4:(y * w + x) * 4 + 4] = bytes(px)

    for by in range(0, h, bh):
        for bx in range(0, w, bw):
            if fmt == 14:
                for sub in range(4):
                    c0, c1, bits = struct.unpack('>HHI', raw[at:at + 8]); at += 8
                    a, b = _565(c0), _565(c1)
                    if c0 > c1:
                        cols = [a, b, tuple((2 * a[i] + b[i]) // 3 for i in range(3)) + (255,),
                                tuple((a[i] + 2 * b[i]) // 3 for i in range(3)) + (255,)]
                    else:
                        cols = [a, b, tuple((a[i] + b[i]) // 2 for i in range(3)) + (255,), (0, 0, 0, 0)]
                    sx, sy = bx + (sub & 1) * 4, by + (sub >> 1) * 4
                    for i in range(16):
                        put(sx + (i & 3), sy + (i >> 2), cols[(bits >> (30 - 2 * i)) & 3])
                continue
            if fmt == 6:
                block = raw[at:at + 64]; at += 64
                for i in range(16):
                    put(bx + (i & 3), by + (i >> 2),
                        (block[2 * i + 1], block[32 + 2 * i], block[33 + 2 * i], block[2 * i]))
                continue
            for i in range(bw * bh):
                x, y = bx + i % bw, by + i // bw
                if fmt in (0, 8):
                    v = raw[at + i // 2]
                    v = v >> 4 if i % 2 == 0 else v & 15
                    put(x, y, (v * 17,) * 4 if fmt == 0 else pal[v])
                elif fmt in (1, 9):
                    v = raw[at + i]
                    put(x, y, (v,) * 4 if fmt == 1 else pal[v])
                elif fmt == 2:
                    v = raw[at + i]
                    put(x, y, ((v & 15) * 17,) * 3 + ((v >> 4) * 17,))
                else:
                    v = struct.unpack('>H', raw[at + 2 * i:at + 2 * i + 2])[0]
                    if fmt == 3:
                        put(x, y, (v & 255,) * 3 + (v >> 8,))
                    elif fmt == 4:
                        put(x, y, _565(v))
                    elif fmt == 5:
                        put(x, y, _5a3(v))
                    else:
                        put(x, y, pal[v & 0x3fff])
            at += block_bytes(fmt)
    return out


def png(rgba, w, h):
    rows = b''.join(b'\0' + bytes(rgba[y * w * 4:(y + 1) * w * 4]) for y in range(h))

    def chunk(kind, body):
        return struct.pack('>I', len(body)) + kind + body + struct.pack('>I', zlib.crc32(kind + body))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows, 6)) + chunk(b'IEND', b''))
