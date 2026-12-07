#!/usr/bin/env python3
"""Original GameCube-style button glyphs and prompt lettering, drawn from code.

Everything here is this project's own geometry: signed-distance shapes and a
round-stroke capital font. No game or console artwork is read or traced.
Standard library only. Output is RGBA bytes, row-major.
"""
import math

SS = 4  # supersampling per axis

# Face colors for GameCube controller buttons (plain colors, own shading).
COLORS = {
    'A': ((64, 214, 150), (12, 132, 86)),
    'B': ((255, 92, 86), (178, 24, 30)),
    'X': ((236, 238, 244), (150, 154, 170)),
    'Y': ((236, 238, 244), (150, 154, 170)),
    'L': ((206, 208, 218), (110, 114, 130)),
    'R': ((206, 208, 218), (110, 114, 130)),
    'Z': ((150, 112, 255), (78, 44, 190)),
    'START': ((206, 208, 218), (110, 114, 130)),
    'STICK': ((206, 208, 218), (110, 114, 130)),
    'DPAD': ((206, 208, 218), (110, 114, 130)),
}
OUTLINE = (20, 24, 56)
INK = (20, 24, 56)


def _arc(cx, cy, rx, ry, a0, a1, n=10):
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]


# Round-stroke capitals in a unit cell: x 0..1 (scaled by width), y 0..1 top-down.
FONT = {
    'A': (0.9, [[(0.05, 1), (0.45, 0), (0.85, 1)], [(0.2, 0.64), (0.7, 0.64)]]),
    'B': (0.78, [[(0.12, 1), (0.12, 0), (0.45, 0)] + _arc(0.45, 0.25, 0.25, 0.25, -90, 90)[1:] + [(0.12, 0.5)],
                 [(0.12, 0.5), (0.5, 0.5)] + _arc(0.5, 0.75, 0.25, 0.25, -90, 90)[1:] + [(0.12, 1)]]),
    'C': (0.78, [_arc(0.5, 0.5, 0.4, 0.5, -50, -310, 14)]),
    'D': (0.82, [[(0.12, 0), (0.12, 1), (0.4, 1)] + _arc(0.4, 0.5, 0.36, 0.5, 90, -90, 12)[1:] + [(0.12, 0)]]),
    'E': (0.72, [[(0.7, 0), (0.12, 0), (0.12, 1), (0.7, 1)], [(0.12, 0.5), (0.58, 0.5)]]),
    'F': (0.7, [[(0.7, 0), (0.12, 0), (0.12, 1)], [(0.12, 0.5), (0.58, 0.5)]]),
    'G': (0.84, [_arc(0.5, 0.5, 0.4, 0.5, -45, -360, 14) + [(0.9, 0.55), (0.55, 0.55)]]),
    'H': (0.82, [[(0.12, 0), (0.12, 1)], [(0.7, 0), (0.7, 1)], [(0.12, 0.5), (0.7, 0.5)]]),
    'I': (0.3, [[(0.15, 0), (0.15, 1)]]),
    'J': (0.6, [[(0.48, 0), (0.48, 0.72)] + _arc(0.28, 0.72, 0.2, 0.28, 0, 180, 8)]),
    'K': (0.78, [[(0.12, 0), (0.12, 1)], [(0.7, 0), (0.12, 0.6)], [(0.32, 0.42), (0.72, 1)]]),
    'L': (0.66, [[(0.12, 0), (0.12, 1), (0.62, 1)]]),
    'M': (0.98, [[(0.1, 1), (0.1, 0), (0.48, 0.62), (0.86, 0), (0.86, 1)]]),
    'N': (0.84, [[(0.12, 1), (0.12, 0), (0.72, 1), (0.72, 0)]]),
    'O': (0.86, [_arc(0.43, 0.5, 0.36, 0.5, 0, 360, 20)]),
    'P': (0.76, [[(0.12, 1), (0.12, 0), (0.45, 0)] + _arc(0.45, 0.27, 0.27, 0.27, -90, 90)[1:] + [(0.12, 0.54)]]),
    'Q': (0.86, [_arc(0.43, 0.5, 0.36, 0.5, 0, 360, 20), [(0.5, 0.72), (0.82, 1.04)]]),
    'R': (0.78, [[(0.12, 1), (0.12, 0), (0.45, 0)] + _arc(0.45, 0.26, 0.26, 0.26, -90, 90)[1:] + [(0.12, 0.52)],
                 [(0.4, 0.52), (0.72, 1)]]),
    'S': (0.74, [_arc(0.37, 0.26, 0.27, 0.26, -20, -270, 10)[:-1] + _arc(0.37, 0.74, 0.27, 0.26, -90, 160, 10)]),
    'T': (0.76, [[(0.04, 0), (0.72, 0)], [(0.38, 0), (0.38, 1)]]),
    'U': (0.82, [[(0.12, 0), (0.12, 0.66)] + _arc(0.41, 0.66, 0.29, 0.34, 180, 0, 10)[1:] + [(0.7, 0)]]),
    'V': (0.84, [[(0.04, 0), (0.42, 1), (0.8, 0)]]),
    'W': (1.1, [[(0.04, 0), (0.28, 1), (0.53, 0.3), (0.78, 1), (1.02, 0)]]),
    'X': (0.8, [[(0.06, 0), (0.74, 1)], [(0.74, 0), (0.06, 1)]]),
    'Y': (0.8, [[(0.04, 0), (0.4, 0.52), (0.76, 0)], [(0.4, 0.52), (0.4, 1)]]),
    'Z': (0.76, [[(0.06, 0), (0.7, 0), (0.06, 1), (0.7, 1)]]),
    '0': (0.74, [_arc(0.37, 0.5, 0.3, 0.5, 0, 360, 20)]),
    '1': (0.5, [[(0.1, 0.2), (0.3, 0), (0.3, 1)]]),
    '2': (0.72, [_arc(0.36, 0.28, 0.28, 0.28, -170, 20, 8) + [(0.06, 1), (0.66, 1)]]),
    '!': (0.3, [[(0.15, 0), (0.15, 0.62)], [(0.15, 0.98), (0.15, 0.99)]]),
    '.': (0.3, [[(0.15, 0.98), (0.15, 0.99)]]),
    "'": (0.26, [[(0.13, 0), (0.13, 0.22)]]),
    '-': (0.5, [[(0.08, 0.55), (0.42, 0.55)]]),
    '/': (0.56, [[(0.5, 0), (0.06, 1)]]),
    ' ': (0.42, []),
}


def _seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = 0 if dx == dy == 0 else max(0, min(1, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


class Canvas:
    def __init__(self, w, h):
        self.w, self.h = w, h
        self.px = [[0.0, 0.0, 0.0, 0.0] for _ in range(w * h)]  # premultiplied float RGBA

    def fill(self, sdf, color, alpha=1.0, box=None):
        """Paint where sdf(x, y) <= 0. color is RGB or callable(x, y) -> RGB."""
        x0, y0, x1, y1 = box or (0, 0, self.w, self.h)
        x0, y0 = max(0, int(x0) - 1), max(0, int(y0) - 1)
        x1, y1 = min(self.w, int(math.ceil(x1)) + 1), min(self.h, int(math.ceil(y1)) + 1)
        for y in range(y0, y1):
            for x in range(x0, x1):
                d = sdf(x + 0.5, y + 0.5)
                if d > 0.75:
                    continue
                if d < -0.75:
                    cover = SS * SS
                else:
                    cover = 0
                    for sy in range(SS):
                        for sx in range(SS):
                            if sdf(x + (sx + 0.5) / SS, y + (sy + 0.5) / SS) <= 0:
                                cover += 1
                if not cover:
                    continue
                a = alpha * cover / (SS * SS)
                rgb = color(x + 0.5, y + 0.5) if callable(color) else color
                p = self.px[y * self.w + x]
                for i in range(3):
                    p[i] = rgb[i] / 255 * a + p[i] * (1 - a)
                p[3] = a + p[3] * (1 - a)

    def rgba(self):
        out = bytearray(self.w * self.h * 4)
        for i, (r, g, b, a) in enumerate(self.px):
            if a > 0:
                out[i * 4:i * 4 + 4] = bytes((min(255, round(r / a * 255)), min(255, round(g / a * 255)),
                                              min(255, round(b / a * 255)), min(255, round(a * 255))))
        return out


def gradient(top, bottom, y0, y1):
    def color(x, y):
        t = max(0.0, min(1.0, (y - y0) / max(1e-6, y1 - y0)))
        return tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    return color


def circle(cx, cy, r):
    return lambda x, y: math.hypot(x - cx, y - cy) - r


def rrect(x0, y0, x1, y1, r):
    cx, cy, hx, hy = (x0 + x1) / 2, (y0 + y1) / 2, (x1 - x0) / 2 - r, (y1 - y0) / 2 - r

    def sdf(x, y):
        qx, qy = abs(x - cx) - hx, abs(y - cy) - hy
        return math.hypot(max(qx, 0), max(qy, 0)) + min(max(qx, qy), 0) - r
    return sdf


def strokes(paths, width):
    segs = [(a, b) for path in paths for a, b in zip(path, path[1:])]
    segs += [(p[0], p[0]) for p in paths if len(p) == 1]
    return lambda x, y: min(_seg_dist(x, y, *a, *b) for a, b in segs) - width / 2


def text_paths(text, x, y, height, spacing=0.12):
    """Return stroke paths and the advance width for capitals at (x, y) top-left."""
    paths = []
    for ch in text.upper():
        advance, glyph = FONT[ch]
        for path in glyph:
            paths.append([(x + px * height, y + py * height) for px, py in path])
        x += (advance + spacing) * height
    return paths, x


def text_width(text, height, spacing=0.12):
    return text_paths(text, 0, 0, height, spacing)[1] - spacing * height


def draw_text(canvas, text, x, y, height, fill=((255, 255, 255), (255, 214, 64)), outline=OUTLINE,
              weight=0.24, outline_px=None):
    """Chunky arcade lettering: gradient fill, dark outline, soft drop shadow."""
    paths, end = text_paths(text, x, y, height)
    if not paths:
        return end
    w = weight * height
    o = outline_px if outline_px is not None else max(1.5, height * 0.1)
    box = (x - w - o - 2, y - w - o - 2, end + w + o + 3, y + height + w + o + 4)
    shift = max(1.0, height * 0.07)
    shadow = strokes([[(px + shift, py + shift) for px, py in p] for p in paths], w + 2 * o)
    canvas.fill(shadow, (0, 0, 0), 0.45, box)
    canvas.fill(strokes(paths, w + 2 * o), outline, 1, box)
    color = gradient(fill[0], fill[1], y, y + height) if isinstance(fill[0], tuple) else fill
    canvas.fill(strokes(paths, w), color, 1, box)
    return end


def button(canvas, name, cx, cy, size):
    """One button glyph centered at (cx, cy); size is the glyph height in pixels."""
    hi, lo = COLORS[name]
    o = max(1.5, size * 0.07)
    if name in ('A', 'B', 'X', 'Y'):
        r = size / 2 - o
        if name in ('X', 'Y'):
            # Own rounded-capsule body for the two shaped face buttons.
            body = rrect(cx - r * 1.05, cy - r * 0.72, cx + r * 1.05, cy + r * 0.72, r * 0.72) if name == 'Y' else \
                rrect(cx - r * 0.72, cy - r * 1.05, cx + r * 0.72, cy + r * 1.05, r * 0.72)
            ring = (lambda x, y: body(x, y) - o)
        else:
            body = circle(cx, cy, r)
            ring = circle(cx, cy, r + o)
        box = (cx - size, cy - size, cx + size, cy + size)
        canvas.fill(lambda x, y: ring(x - size * 0.05, y - size * 0.06), (0, 0, 0), 0.4, box)
        canvas.fill(ring, OUTLINE, 1, box)
        canvas.fill(body, gradient(hi, lo, cy - r, cy + r), 1, box)
        canvas.fill(lambda x, y: max(body(x, y), -(math.hypot(x - cx, y - cy - r * 0.25) - r * 0.95)),
                    (255, 255, 255), 0.35, box)
        h = size * 0.48
        ink = (255, 255, 255) if name in ('A', 'B') else INK
        tw = text_width(name, h)
        paths, _ = text_paths(name, cx - tw / 2, cy - h / 2, h)
        if name in ('A', 'B'):
            canvas.fill(strokes(paths, h * 0.22 + 2 * max(1, size * 0.04)), OUTLINE, 1, box)
        canvas.fill(strokes(paths, h * 0.22), ink, 1, box)
        return cx + size / 2
    if name in ('L', 'R', 'Z', 'START'):
        label = 'START' if name == 'START' else name
        h = size * (0.36 if name == 'START' else 0.5)
        tw = text_width(label, h)
        half_w = max(size * (0.62 if name != 'Z' else 0.55), tw / 2 + size * 0.24)
        half_h = size / 2 - o
        x0, x1, y0, y1 = cx - half_w, cx + half_w, cy - half_h, cy + half_h
        if name in ('L', 'R'):
            # Trigger: flat bottom, rounded shoulder on the outer side.
            radius = half_h * 0.9
            base = rrect(x0, y0, x1, y1, half_h * 0.35)
            shoulder = rrect(x0, y0, x1, y1, radius)
            body = (lambda x, y, b=base, s=shoulder, left=name == 'L':
                    s(x, y) if (x < cx) == left and y < cy else b(x, y))
        elif name == 'Z':
            body = rrect(x0, y0 + half_h * 0.25, x1, y1 - half_h * 0.25, half_h * 0.4)
        else:
            body = rrect(x0, y0 + half_h * 0.2, x1, y1 - half_h * 0.2, half_h * 0.8)
        ring = (lambda x, y: body(x, y) - o)
        box = (x0 - size, y0 - size, x1 + size, y1 + size)
        canvas.fill(lambda x, y: ring(x - size * 0.05, y - size * 0.06), (0, 0, 0), 0.4, box)
        canvas.fill(ring, OUTLINE, 1, box)
        canvas.fill(body, gradient(hi, lo, y0, y1), 1, box)
        canvas.fill(lambda x, y: max(body(x, y), y - cy + half_h * 0.15), (255, 255, 255), 0.3, box)
        ink = (255, 255, 255) if name == 'Z' else INK
        paths, _ = text_paths(label, cx - tw / 2, cy - h / 2, h)
        canvas.fill(strokes(paths, h * 0.22), ink, 1, box)
        return x1
    if name == 'STICK':
        r = size / 2 - o
        box = (cx - size, cy - size, cx + size, cy + size)
        gate = lambda x, y: max(abs(x - cx), abs(y - cy), (abs(x - cx) + abs(y - cy)) * 0.7071) - r
        canvas.fill(lambda x, y: gate(x - size * 0.05, y - size * 0.06) - o, (0, 0, 0), 0.4, box)
        canvas.fill(lambda x, y: gate(x, y) - o, OUTLINE, 1, box)
        canvas.fill(gate, gradient((96, 100, 120), (52, 56, 74), cy - r, cy + r), 1, box)
        cap = circle(cx, cy, r * 0.62)
        canvas.fill(circle(cx, cy, r * 0.62 + o), OUTLINE, 1, box)
        canvas.fill(cap, gradient(hi, lo, cy - r * 0.62, cy + r * 0.62), 1, box)
        canvas.fill(circle(cx, cy, r * 0.36), lo, 0.6, box)
        # Left/right arrows: steering only.
        for side in (-1, 1):
            tip = cx + side * (r + o + size * 0.32)
            base = cx + side * (r + o + size * 0.08)
            tri = [(base, cy - size * 0.16), (tip, cy), (base, cy + size * 0.16)]
            canvas.fill(strokes([tri + [tri[0]]], size * 0.06 + 2 * o), OUTLINE, 1, box)
            canvas.fill(_triangle(tri), (255, 214, 64), 1, box)
        return cx + r + o + size * 0.32
    if name == 'DPAD':
        a, t = size / 2 - o, size * 0.18
        cross = lambda x, y: min(max(abs(x - cx) - t, abs(y - cy) - a), max(abs(x - cx) - a, abs(y - cy) - t))
        box = (cx - size, cy - size, cx + size, cy + size)
        canvas.fill(lambda x, y: cross(x, y) - o, OUTLINE, 1, box)
        canvas.fill(cross, gradient(hi, lo, cy - a, cy + a), 1, box)
        canvas.fill(lambda x, y: max(abs(x - cx) - t * 0.6, abs(y - cy + a * 0.6) - t * 0.6), (255, 214, 64), 1, box)
        return cx + a
    raise KeyError(name)


def _triangle(points):
    (ax, ay), (bx, by), (cx, cy) = points

    def sdf(x, y):
        s = [(bx - ax) * (y - ay) - (by - ay) * (x - ax), (cx - bx) * (y - by) - (cy - by) * (x - bx),
             (ax - cx) * (y - cy) - (ay - cy) * (x - cx)]
        return -1 if all(v >= 0 for v in s) or all(v <= 0 for v in s) else 1
    return sdf


def glyph_width(name, size):
    if name in ('A', 'B', 'X', 'Y'):
        return size * (1.15 if name == 'Y' else 1.0)
    if name == 'STICK':
        return size * 1.75
    if name == 'DPAD':
        return size
    h = size * (0.36 if name == 'START' else 0.5)
    return 2 * max(size * (0.62 if name != 'Z' else 0.55), text_width(name if name != 'START' else 'START', h) / 2 + size * 0.24) + size * 0.14


def prompt(parts, height, pad=None, fill=((255, 255, 255), (255, 214, 64)), outline=None, align=None):
    """Render a one-line prompt. parts: list of str (text) or ('btn', NAME). Returns (w, h, rgba)."""
    outline = tuple(outline) if outline else OUTLINE
    pad = pad if pad is not None else int(height * 0.25)
    th = height * 0.62
    widths = []
    for part in parts:
        widths.append(glyph_width(part[1], height) if isinstance(part, tuple) else text_width(part, th) + th * 0.3)
    w = int(math.ceil(sum(widths) + 2 * pad + height * 0.1 * len(parts)))
    h = int(math.ceil(height + 2 * pad))
    canvas = Canvas(w, h)
    x = pad
    for part, width in zip(parts, widths):
        if isinstance(part, tuple):
            button(canvas, part[1], x + width / 2, h / 2, height)
        else:
            draw_text(canvas, part, x + th * 0.15, h / 2 - th / 2, th, fill, outline)
        x += width + height * 0.1
    return w, h, canvas.rgba()


def sheet():
    """Reference sheet of every glyph, for review."""
    names = ['A', 'B', 'X', 'Y', 'L', 'R', 'Z', 'START', 'STICK', 'DPAD']
    size = 64
    canvas = Canvas(1100, 260)
    for i in range(canvas.w * canvas.h):
        canvas.px[i] = [0.10, 0.12, 0.30, 1.0]
    x = 50
    for name in names:
        w = glyph_width(name, size)
        button(canvas, name, x + w / 2, 70, size)
        x += w + 26
    draw_text(canvas, 'Press R to start', 40, 140, 34)
    draw_text(canvas, 'Press A to use items', 40, 196, 34, fill=((255, 255, 255), (120, 230, 255)))
    return canvas.w, canvas.h, canvas.rgba()


if __name__ == '__main__':
    import sys
    sys.path.insert(0, __import__('os').path.dirname(__file__))
    from tpl import png
    w, h, data = sheet()
    out = sys.argv[1] if len(sys.argv) > 1 else 'build/button-ui/glyph-sheet.png'
    open(out, 'wb').write(png(data, w, h))
    print('PASS: glyph sheet', out)
