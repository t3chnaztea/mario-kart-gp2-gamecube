#!/usr/bin/env python3
"""GameCube button prompts: an optional, off-by-default disc patch.

The player's own dump supplies every original texture. This module edits only
the pixels inside listed rectangles: it clears arcade wording and draws this
project's own glyphs and lettering (tools/glyphs.py) over it. Edited files are
recompressed with tpl.deflate, appended past the end of the disc and the file
table is repointed. web/prompts.mjs mirrors this byte for byte.
Standard library only.
"""
import base64
import hashlib
import json
from pathlib import Path
import struct

import tpl

ROOT = Path(__file__).resolve().parents[1]


# ---- pixel access in encoded GameCube textures -------------------------------------------

def _locate(item, x, y):
    fmt, w = item['format'], item['width']
    bw, bh, _ = tpl.BLOCK[fmt]
    block = (y // bh) * ((w + bw - 1) // bw) + x // bw
    return item['offset'] + block * tpl.block_bytes(fmt), (y % bh) * bw + x % bw


def _palette(raw, item):
    p = item['palette']
    return [tpl._565(v) if p['format'] == 1 else tpl._5a3(v)
            for v in struct.unpack(f'>{p["count"]}H', raw[p['offset']:p['offset'] + 2 * p['count']])]


def get(raw, item, x, y, palette=None):
    at, i = _locate(item, x, y)
    fmt = item['format']
    if fmt == 5:
        return tpl._5a3(struct.unpack_from('>H', raw, at + 2 * i)[0])
    if fmt == 4:
        return tpl._565(struct.unpack_from('>H', raw, at + 2 * i)[0])
    if fmt == 6:
        return raw[at + 2 * i + 1], raw[at + 32 + 2 * i], raw[at + 33 + 2 * i], raw[at + 2 * i]
    if fmt == 9:
        return palette[raw[at + i]]
    if fmt == 2:
        v = raw[at + i]
        return ((v & 15) * 17,) * 3 + ((v >> 4) * 17,)
    raise ValueError(f'unsupported texture format {fmt}')


def _q(v, levels):
    return (v * levels + 127) // 255


def put(raw, item, x, y, rgba, palette=None):
    at, i = _locate(item, x, y)
    r, g, b, a = rgba
    fmt = item['format']
    if fmt == 5:
        a3 = _q(a, 7)
        v = (0x8000 | _q(r, 31) << 10 | _q(g, 31) << 5 | _q(b, 31)) if a3 == 7 else \
            (a3 << 12 | _q(r, 15) << 8 | _q(g, 15) << 4 | _q(b, 15))
        struct.pack_into('>H', raw, at + 2 * i, v)
    elif fmt == 4:
        struct.pack_into('>H', raw, at + 2 * i, _q(r, 31) << 11 | _q(g, 63) << 5 | _q(b, 31))
    elif fmt == 6:
        raw[at + 2 * i], raw[at + 2 * i + 1], raw[at + 32 + 2 * i], raw[at + 33 + 2 * i] = a, r, g, b
    elif fmt == 9:
        raw[at + i] = nearest(palette, r, g, b)
    elif fmt == 2:
        v = _q(a, 15)
        raw[at + i] = v << 4 | v
    else:
        raise ValueError(f'unsupported texture format {fmt}')


def nearest(palette, r, g, b):
    best, index = None, 0
    for k, (pr, pg, pb, _) in enumerate(palette):
        d = (pr - r) ** 2 + (pg - g) ** 2 + (pb - b) ** 2
        if best is None or d < best:
            best, index = d, k
    return index


def over(top, bottom):
    """Integer source-over; both straight alpha, 0..255."""
    ta, ba = top[3], bottom[3]
    a = ta + ba * (255 - ta) // 255
    if a == 0:
        return (0, 0, 0, 0)
    return tuple((top[c] * ta * 255 + bottom[c] * ba * (255 - ta)) // (a * 255) for c in range(3)) + (a,)


# ---- edits -------------------------------------------------------------------------------

def edit(color_raw, alpha_raw, image, ops, overlays):
    """Apply ops to one texture image. alpha_raw is the paired IA4 file for C8 textures."""
    citem = tpl.images(color_raw)[image]
    aitem = tpl.images(alpha_raw)[image] if alpha_raw is not None else None
    palette = _palette(color_raw, citem) if citem['format'] == 9 else None

    def read(x, y):
        c = get(color_raw, citem, x, y, palette)
        return c[:3] + (get(alpha_raw, aitem, x, y)[3],) if aitem else c

    def write(x, y, rgba):
        put(color_raw, citem, x, y, rgba, palette)
        if aitem:
            put(alpha_raw, aitem, x, y, rgba)

    w, h = citem['width'], citem['height']
    for op in ops:
        x0, y0 = op['at']
        if op['op'] == 'clear':
            cw, ch = op['size']
            fill = tuple(op.get('fill', (0, 0, 0, 0)))
            for y in range(max(0, y0), min(h, y0 + ch)):
                for x in range(max(0, x0), min(w, x0 + cw)):
                    write(x, y, fill)
        elif op['op'] == 'blit':
            ow, oh, data = overlays[op['overlay']]
            for y in range(oh):
                for x in range(ow):
                    px = tuple(data[(y * ow + x) * 4:(y * ow + x) * 4 + 4])
                    tx, ty = x0 + x, y0 + y
                    if px[3] and 0 <= tx < w and 0 <= ty < h:
                        write(tx, ty, over(px, read(tx, ty)))
        else:
            raise ValueError('unknown prompt op')


LAYOUTS = {
    'arcade': {'gas': 'R', 'brake': 'L', 'item': 'A', 'cancel': 'B'},
    'doubledash': {'gas': 'A', 'brake': 'B', 'item': 'X', 'cancel': 'B'},
}
RED = ((255, 72, 72), (226, 0, 40))
WHITE = ((255, 255, 255), (232, 236, 255))
YELLOW = ((255, 250, 170), (255, 196, 20))
NAVY = ((40, 70, 200), (0, 33, 154))
CLEAR_WHITE = (255, 255, 255, 0)


def _frames(name, glyph, first, pitch, count, size, height, styles):
    """Clear each animation cell and draw one glyph per cell."""
    ops, overlays = [], {}
    for i in range(count):
        key = f'{name}{i}'
        overlays[key] = {'kind': 'button', 'glyph': glyph, 'size': size, 'height': height, **styles[i % len(styles)]}
        x, y = first[0] + pitch[0] * i, first[1] + pitch[1] * i
        ops += [{'op': 'clear', 'at': [x, y], 'size': size, 'fill': [255, 255, 255, 0]},
                {'op': 'blit', 'at': [x, y], 'overlay': key}]
    return ops, overlays


def spec(layout):
    """Every edit for one control layout: textures by file name, rectangles in texels."""
    k = LAYOUTS[layout]
    targets, overlays = [], {}

    def target(file, ops, alpha=None, image=0):
        targets.append({'file': file, 'alpha': alpha, 'image': image, 'ops': ops})

    def text(key, parts, height, fill, outline=(20, 24, 56), pad=3):
        overlays[key] = {'kind': 'prompt', 'parts': parts, 'height': height, 'fill': fill, 'outline': outline, 'pad': pad}
        return key

    # Attract and title: "Step on gas pedal to start" (red, white outline).
    text('start', ['Press', ['btn', k['gas']], 'to start'], 31, RED, (255, 255, 255), 0)
    target('E_title_coin.tpl', [{'op': 'clear', 'at': [0, 31], 'size': [320, 31], 'fill': list(CLEAR_WHITE)},
                                {'op': 'blit', 'at': [2, 31], 'overlay': 'start'}])
    # Attract "Game Instructions": glowing item-button frames and the two-line hint.
    glow = [{'glow': g} for g in (0, 0.08, 0.16, 0.26, 0.38)]
    ops, more = _frames('howto_item', k['item'], (2, 0), (69, 0), 5, [68, 54], 42, glow)
    overlays.update(more)
    text('howto1', ['Press', ['btn', k['item']]], 28, WHITE, (0, 0, 0), 0)
    text('howto2', ['to use them.'], 30, WHITE, (0, 0, 0), 0)
    ops.insert(0, {'op': 'clear', 'at': [0, 0], 'size': [354, 56], 'fill': list(CLEAR_WHITE)})
    target('e_at_sp_tech01.tpl', ops + [
        {'op': 'clear', 'at': [248, 64], 'size': [206, 52], 'fill': list(CLEAR_WHITE)},
        {'op': 'blit', 'at': [250, 60], 'overlay': 'howto1'},
        {'op': 'blit', 'at': [250, 86], 'overlay': 'howto2'}])
    # Menu footer icons: Decide (gas), Cancel, item button, Select (steering).
    pressed = [{}, {'pressed': True}]
    ops = []
    o, more = _frames('menu_gas', k['gas'], (2, 74), (52, 0), 9, [52, 52], 30,
                      [{}, {}, {'pressed': True}, {'pressed': True}, {}, {}, {}, {'glow': 0.3}, {'glow': 0.3}])
    ops += o; overlays.update(more)
    o, more = _frames('menu_cancel', k['cancel'], (12, 126), (56, 0), 4, [44, 40], 32,
                      [{}, {}, {}, {'glow': 0.35}])
    ops += o; overlays.update(more)
    o, more = _frames('menu_item', k['item'], (228, 126), (48, 0), 5, [46, 40], 32, glow)
    ops += o; overlays.update(more)
    o, more = _frames('menu_stick', 'STICK', (474, 78), (48, 0), 5, [46, 46], 20, [{}])
    ops += o; overlays.update(more)
    o, more = _frames('menu_stick2', 'STICK', (474, 124), (48, 0), 2, [46, 46], 20, [{}])
    ops += o; overlays.update(more)
    # No capture has shown this sheet's icons yet; it carries the same set as the resident sheet.
    target('E_sprite_sel_kihon.tpl', ops)
    # Menu footers ("Select", "Decide", "Cancel") draw from the resident sheet, a C8 texture
    # with an IA4 alpha file: 9 pedal-pair cells, 4 red buttons, 5 item buttons, 7 dials.
    ops = []
    o, more = _frames('res_gas', k['gas'], (0, 17), (52, 0), 9, [52, 50], 34,
                      [{}, {}, {}, {}, {'glow': 0.3}, {}, {}, {}, {'glow': 0.3}])
    ops += o; overlays.update(more)
    o, more = _frames('res_cancel', k['cancel'], (9, 66), (52, 0), 4, [42, 40], 32, [{}, {}, {}, {'glow': 0.35}])
    ops += o; overlays.update(more)
    o, more = _frames('res_item', k['item'], (208, 66), (48, 0), 5, [46, 40], 32, glow)
    ops += o; overlays.update(more)
    o, more = _frames('res_stick', 'STICK', (2, 98), (48, 0), 5, [44, 50], 22, [{}])
    ops += o; overlays.update(more)
    o, more = _frames('res_stick2', 'STICK', (2, 150), (48, 0), 2, [44, 44], 22, [{}])
    ops += o; overlays.update(more)
    target('tpl2_E_sp_joutyuu.tpl', ops, alpha='tpl2_E_sp_joutyuu_a.tpl')
    # Class select keeps its text ("Hold the Cancel button"): the icon beside it is the
    # cancel sprite above, which now shows the cancel button glyph.
    # Round info: "Press Item button".
    text('item', ['Press', ['btn', k['item']]], 30, NAVY, (255, 255, 255), 0)
    target('tpl2_E_sp_ITEMinfo.tpl', [{'op': 'clear', 'at': [70, 389], 'size': [266, 30], 'fill': list(CLEAR_WHITE)},
                                      {'op': 'blit', 'at': [-1, 388], 'overlay': 'item', 'center': 201}],
           alpha='tpl2_E_sp_ITEMinfo_a.tpl')
    # Camera step: no camera on this hardware. The big red line is the one the attract loop
    # and the camera step show; the game draws line 1 up to x=614 and line 2 up to about x=540.
    text('cam1', ['A default photo is used.'], 49, YELLOW, (20, 24, 56), 0)
    text('cam2', ['No camera on GameCube.'], 43, RED, (255, 255, 255), 0)
    target('E_namCAM_Face.tpl', [{'op': 'clear', 'at': [0, 0], 'size': [614, 52], 'fill': list(CLEAR_WHITE)},
                                 {'op': 'clear', 'at': [0, 52], 'size': [614, 50], 'fill': list(CLEAR_WHITE)},
                                 {'op': 'blit', 'at': [8, 1], 'overlay': 'cam1'},
                                 {'op': 'blit', 'at': [4, 54], 'overlay': 'cam2'}])
    # Camera step hint under the photo strip: "Please align your face within the frame."
    text('camhint', ['A default photo is used.'], 36, YELLOW, (16, 56, 200), 0)
    target('tpl2_E_sp_namCAMshot.tpl', [{'op': 'clear', 'at': [0, 368], 'size': [512, 43], 'fill': list(CLEAR_WHITE)},
                                        {'op': 'blit', 'at': [-1, 371], 'overlay': 'camhint', 'center': 256}],
           alpha='tpl2_E_sp_namCAMshot_a.tpl')
    return {'targets': targets, 'overlays': overlays}


# Code-drawn English messages in the USA executable (rodata). New text must fit the
# original slot; the patcher verifies every original word before writing.
STRINGS = [
    (0x80312298, 'Do not touch wheel', {'arcade': 'Do not touch stick', 'doubledash': 'Do not touch stick'}),
    (0x803122fc, 'Wheel error', {'arcade': 'Stick error', 'doubledash': 'Stick error'}),
    (0x80312338, 'Item button Error', {'arcade': 'A button Error', 'doubledash': 'X button Error'}),
    (0x803c0d48, 'Press Item button.', {'arcade': 'Press A button.', 'doubledash': 'Press X button.'}),
]


def dol_rows(layout):
    rows = []
    for address, old, new in STRINGS:
        new = new[layout]
        size = (len(old) + 1 + 3) // 4 * 4
        if len(new) >= size:
            raise ValueError('replacement string does not fit')
        a, b = old.encode().ljust(size, b'\0'), new.encode().ljust(size, b'\0')
        for i in range(0, size, 4):
            if a[i:i + 4] != b[i:i + 4]:
                rows.append({'space': 'dol', 'address': address + i,
                             'original_word': int.from_bytes(a[i:i + 4], 'big'),
                             'new_word': int.from_bytes(b[i:i + 4], 'big'),
                             'source': 'button prompts option', 'why': f'{old!r} -> {new!r}'})
    return rows


def render_overlays(art_spec):
    import glyphs
    out = {}
    for name, art in art_spec['overlays'].items():
        if art['kind'] == 'button':
            w, h = art['size']
            canvas = glyphs.Canvas(w, h)
            cx, cy = w / 2, h / 2 + (2 if art.get('pressed') else 0)
            if art.get('glow'):
                g = art['glow']
                canvas.fill(glyphs.circle(cx, cy, min(w, h) / 2 - 1), (255, 255, 255), g * 0.8)
            glyphs.button(canvas, art['glyph'], cx, cy, art['height'] * (0.92 if art.get('pressed') else 1))
            if art.get('glow'):
                canvas.fill(glyphs.circle(cx, cy - art['height'] * 0.12, art['height'] * 0.3), (255, 255, 255), art['glow'])
            out[name] = (w, h, canvas.rgba())
        else:
            parts = [tuple(p) if isinstance(p, list) else p for p in art['parts']]
            fill = tuple(tuple(c) for c in art['fill'])
            out[name] = glyphs.prompt(parts, art['height'], art['pad'], fill, art['outline'])
    return out


def _place(op, overlays):
    """Resolve right/center alignment to a concrete position."""
    if op['op'] != 'blit' or op['at'][0] >= 0:
        return op
    w = overlays[op['overlay']][0]
    x = op['right'] - w if 'right' in op else op['center'] - w // 2
    return {'op': 'blit', 'at': [x, op['at'][1]], 'overlay': op['overlay']}


def build_spec(layout):
    """Resolved targets plus rendered overlays; the browser receives exactly this."""
    art = spec(layout)
    overlays = render_overlays(art)
    targets = [dict(t, ops=[_place(op, overlays) for op in t['ops']]) for t in art['targets']]
    return targets, overlays


def replacements(read_file, layout, built=None):
    """read_file(name) -> original wrapped bytes. Returns {name: new wrapped bytes}."""
    targets, overlays = built or build_spec(layout)
    raws = {}
    for t in targets:
        for name in filter(None, (t['file'], t.get('alpha'))):
            if name not in raws:
                raws[name] = bytearray(tpl.unwrap(read_file(name)))
        edit(raws[t['file']], raws.get(t.get('alpha')), t.get('image', 0), t['ops'], overlays)
    return {name: tpl.wrap(bytes(raw)) for name, raw in sorted(raws.items())}


# ---- disc file table ---------------------------------------------------------------------

def fst_entries(table):
    count = struct.unpack_from('>I', table, 8)[0]
    names = count * 12
    out = {}
    for i in range(1, count):
        word, offset, size = struct.unpack_from('>III', table, i * 12)
        if word >> 24:
            continue
        at = names + (word & 0xffffff)
        out[table[at:table.index(b'\0', at)].decode('latin1')] = (i, offset, size)
    return out


BOARD_SPACE = 0x1e000000  # reads at or above this go to the media-board stand-in


def place(files, sizes):
    """Choose where each edited file goes. files: {name: (index, offset, size)}.

    A file stays in its own slot (up to the next file) when it fits; otherwise it takes the
    first 32-byte aligned padding gap between files that fits. Nothing else moves.
    web/prompts.mjs implements the same rule.
    """
    ordered = sorted((offset, index, size, name) for name, (index, offset, size) in files.items())
    gaps = []
    for k, (offset, index, size, name) in enumerate(ordered):
        stop = ordered[k + 1][0] if k + 1 < len(ordered) else BOARD_SPACE
        start = (offset + size + 31) & ~31
        if stop > start:
            gaps.append([start, stop])
    slot = {name: (ordered[k + 1][0] if k + 1 < len(ordered) else BOARD_SPACE) - offset
            for k, (offset, index, size, name) in enumerate(ordered)}
    out = {}
    for name in sorted(sizes):
        need = sizes[name]
        if need <= slot[name]:
            out[name] = files[name][1]
            continue
        gap = next((g for g in gaps if g[1] - g[0] >= need), None)
        if gap is None:
            raise ValueError(f'no free space for {name}')
        out[name] = gap[0]
        gap[0] = (gap[0] + need + 31) & ~31
    return out


def apply_to_image(path, layout):
    """Write edited files into a finished image and repoint its file table in place."""
    with open(path, 'r+b') as f:
        header = f.read(0x440)
        fst_offset, fst_size = struct.unpack_from('>II', header, 0x424)
        f.seek(fst_offset)
        files = fst_entries(f.read(fst_size))

        def read_file(name):
            _, offset, size = files[name]
            f.seek(offset)
            return f.read(size)
        new = replacements(read_file, layout)
        where = place(files, {n: len(d) for n, d in new.items()})
        receipt = {}
        for name, data in new.items():
            index, old, _ = files[name]
            f.seek(where[name])
            f.write(data)
            f.seek(fst_offset + index * 12 + 4)
            f.write(struct.pack('>II', where[name], len(data)))
            receipt[name] = {'offset': where[name], 'moved': where[name] != old, 'bytes': len(data),
                             'sha256': hashlib.sha256(data).hexdigest()}
    return receipt


def recipe(layout):
    """Patch package data for the browser: only this project's overlays, rectangles and messages."""
    import zlib
    targets, overlays = build_spec(layout)
    return {'targets': targets, 'strings': dol_rows(layout),
            'overlays': {k: {'width': w, 'height': h, 'zlib': base64.b64encode(zlib.compress(bytes(d), 9)).decode('ascii')}
                         for k, (w, h, d) in sorted(overlays.items())}}
