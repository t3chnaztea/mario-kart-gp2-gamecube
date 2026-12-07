import struct
import sys
import unittest
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools'))
import prompts  # noqa: E402
import tpl  # noqa: E402


def texture(fmt, width, height, palette=None):
    """Minimal one-image TPL with zeroed pixels."""
    bw, bh, _ = tpl.BLOCK[fmt]
    size = ((width + bw - 1) // bw) * ((height + bh - 1) // bh) * tpl.block_bytes(fmt)
    header, data = 0x20, 0x40
    pal_header = 0x14 if palette else 0
    raw = bytearray(data + size + (len(palette) * 2 if palette else 0))
    raw[:4] = tpl.MAGIC
    struct.pack_into('>III', raw, 4, 1, 0x0c, header)
    struct.pack_into('>I', raw, 0x10, pal_header)
    struct.pack_into('>HHII', raw, header, height, width, fmt, data)
    if palette:
        struct.pack_into('>HBBII', raw, pal_header, len(palette), 0, 0, 1, data + size)
        for i, v in enumerate(palette):
            struct.pack_into('>H', raw, data + size + 2 * i, v)
    return raw


class PromptTests(unittest.TestCase):
    def test_wrapper_matches_game_format(self):
        raw = bytes(range(256)) * 40
        data = tpl.wrap(raw)
        self.assertEqual(data[8:10], b'\x78\xda')
        self.assertEqual(tpl.unwrap(data), raw)
        self.assertEqual(data[8:], zlib.compress(raw, 9))

    def test_encoders_round_trip_decoded_colors(self):
        for fmt in (4, 5, 6):
            raw = texture(fmt, 8, 8)
            item = tpl.images(raw)[0]
            for color in ((255, 0, 0, 255), (0, 255, 0, 255), (17, 34, 51, 255), (255, 255, 255, 0)):
                prompts.put(raw, item, 3, 5, color)
                again = prompts.get(raw, item, 3, 5)
                prompts.put(raw, item, 3, 5, again)
                self.assertEqual(prompts.get(raw, item, 3, 5), again)

    def test_c8_uses_nearest_palette_entry_and_lowest_index_on_ties(self):
        raw = texture(9, 8, 4, [0x0000, 0xf800, 0xf800, 0x07e0])
        item = tpl.images(raw)[0]
        palette = prompts._palette(raw, item)
        prompts.put(raw, item, 1, 1, (250, 10, 0, 255), palette)
        at, i = prompts._locate(item, 1, 1)
        self.assertEqual(raw[at + i], 1)

    def test_edit_touches_only_listed_pixels(self):
        raw = texture(5, 16, 8)
        before = bytes(raw)
        prompts.edit(raw, None, 0, [{'op': 'clear', 'at': [4, 4], 'size': [1, 1], 'fill': [255, 255, 255, 255]}], {})
        changed = [k for k, (a, b) in enumerate(zip(before, raw)) if a != b]
        self.assertEqual(len(changed), 2)

    def test_strings_fit_and_layouts_differ_only_in_button_names(self):
        for layout in prompts.LAYOUTS:
            rows = prompts.dol_rows(layout)
            self.assertTrue(rows)
            self.assertTrue(all(r['address'] % 4 == 0 for r in rows))
        self.assertNotEqual(prompts.dol_rows('arcade'), prompts.dol_rows('doubledash'))

    def test_placement_keeps_slots_then_uses_first_gap(self):
        files = {'a': (1, 0, 10), 'b': (2, 64, 10), 'c': (3, 200, 5)}
        self.assertEqual(prompts.place(files, {'a': 60, 'b': 100}), {'a': 0, 'b': 64})
        self.assertEqual(prompts.place(files, {'a': 70}), {'a': 96})
        with self.assertRaises(ValueError):
            prompts.place({'a': (1, 0, 10), 'b': (2, 32, 10)}, {'a': prompts.BOARD_SPACE})

    def test_layout_buttons(self):
        self.assertEqual(prompts.LAYOUTS['arcade'], {'gas': 'R', 'brake': 'L', 'item': 'A', 'cancel': 'B'})
        self.assertEqual(prompts.LAYOUTS['doubledash'], {'gas': 'A', 'brake': 'B', 'item': 'X', 'cancel': 'B'})


if __name__ == '__main__':
    unittest.main()
