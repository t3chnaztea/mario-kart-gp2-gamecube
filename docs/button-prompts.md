# GameCube button prompts and controller layouts

Two patcher options, both off by default. With both off, the patchers build the
hardware-tested image, SHA-256
`9a3b6fdfb0b9a79be15179f18a5f6ac69aeda114ef6b94b035c5257064307134`.

| Option | What it changes |
| --- | --- |
| Double Dash controls | A gas, B brake and cancel, X or Y item, D-pad Up coin. R and L do nothing. Stick, Start and hold Z are unchanged. |
| GameCube button prompts | Replaces the arcade pedal, wheel, item-button and camera prompts with GameCube buttons that match the chosen layout. |

## Where the arcade prompts live

Texture files are TPL images inside the game's zlib wrapper (`u32` little-endian
size, `u32` zero, zlib stream). Messages drawn by code are English strings in the
USA executable. Rectangles are in texels of image 0.

| Screen | Arcade prompt | Source | GameCube version |
| --- | --- | --- | --- |
| Attract, title, every demo scene | "Step on gas pedal to start" (red) | `E_title_coin.tpl` line 2, rows 33-59 | "Press [gas] to start": R, or A with Double Dash |
| Attract, Game Instructions | Five glowing wheel-mounted item buttons | `e_at_sp_tech01.tpl`, rows 1-52 | Five glowing item-button frames: A, or X with Double Dash |
| Attract, Game Instructions | "Press the item button to use them." | `e_at_sp_tech01.tpl`, rows 67-112 | "Press [item] / to use them." |
| Menu footers (class, character, kart, cup, round) | Pedal-pair frames for Decide | `tpl2_E_sp_joutyuu.tpl` + `_a` alpha (resident sheet), 9 cells from (0,17), pitch 52 | R, or A with Double Dash; pressed and glow frames kept |
| Menu footers, class select hint | Red cancel button frames | resident sheet, 4 cells from (9,66), pitch 52 | B in both layouts |
| Menu footers | Wheel item-button frames | resident sheet, 5 cells from (208,66), pitch 48 | A, or X with Double Dash |
| Menu footers | Steering dial frames for Select | resident sheet, 7 cells from (2,98) and (2,150), pitch 48 | Stick with left/right arrows |
| Not seen in any capture | Same icon set | `E_sprite_sel_kihon.tpl`, pedal cells from (2,74), cancel (12,126), item (228,126), dials (474,78) | Same GameCube buttons |
| Class select | "Hold the Cancel button [icon] and select your class to play Time Attack Mode!" | `tpl2_E_sp_CCsel.tpl` | Text kept. The icon after it is the cancel sprite, now B. |
| Item information | "Press Item button" | `tpl2_E_sp_ITEMinfo.tpl` + `_a` alpha, rows 392-416 | "Press [item]" |
| Attract and camera step | "You may not use the camera now." (large red line) | `E_namCAM_Face.tpl` line 2, rows 52-101 | "No camera on GameCube." |
| Camera step | "Please align your face within the frame." (yellow line) | `E_namCAM_Face.tpl` line 1, rows 0-51 | "A default photo is used." |
| Camera step, under the photo strip | "Please align your face within the frame." | `tpl2_E_sp_namCAMshot.tpl` + `_a` alpha, rows 368-410 | "A default photo is used." |
| Boot device check | "Do not touch wheel" | executable string at `0x80312298` | "Do not touch stick" |
| Error panel | "Wheel error" | `0x803122fc` | "Stick error" |
| Error panel | "Item button Error" | `0x80312338` | "A button Error" or "X button Error" |
| In-game message | "Press Item button." | `0x803c0d48` | "Press A button." or "Press X button." |

Left alone, with the reason:

| Prompt | Source | Reason |
| --- | --- | --- |
| "Please insert more coin(s)" | `E_title_coin.tpl` line 1 | Free play never shows it. Coin still works on Y (D-pad Up with Double Dash). |
| "P Versus Game Available", Versus wait, "Hold the Versus Cancel button" | `E_title_coin.tpl` line 3, `tpl2_E_sp_VSwait*.tpl`, `tpl2_E_sp_cansel_plate.tpl` | Cabinet link is disabled, so these never appear. |
| Card reader messages and card errors | `*sprite_card_error*.tpl`, card info sheets, card strings | Card play is not present. The card screens are skipped. |
| Service menu text ("ITEM BUTTON", "RIGHT PEDAL", "KEEP HANDLEBAR CENTER") | executable strings | Operator screen. The README documents its GameCube controls. |
| Japanese text textures (`JP_*`, `tpl2_JP_*`) | | None appeared in any USA capture. |

## How the patch is built

- The player's dump supplies every original texture. The repository and the
  browser package hold only this project's overlays, rectangles and messages.
- Glyphs and lettering are drawn from code in `tools/glyphs.py`: signed-distance
  shapes and a round-stroke capital font. Nothing is traced from console or game art.
- Only texels inside listed rectangles change. Every other texel keeps its
  original bytes. C8 textures take the nearest existing palette color, and the
  paired IA4 alpha texture gets the matching alpha.
- Edited files are recompressed with zlib level 9. The browser uses pako 2.1.0
  (MIT and Zlib licenses, `web/vendor/`), which gives the same bytes as zlib 1.2.12.
  `tests/test_web_prompts.mjs --integration` compares the two outputs on a real dump.
- A file that still fits its original slot stays in place. Otherwise it takes the
  first 32-byte aligned padding gap between files. Two files move with the arcade
  layout and three with Double Dash. The rest stay in their own slots.
  Every file must stay below `0x1e000000`, because the shim sends reads at or
  above that offset to the media-board stand-in.
- The image size doesn't change: 508,657,664 bytes in every option set.

## Accepted option builds

| Options | SHA-256 | Tested |
| --- | --- | --- |
| none | `9a3b6fdfb0b9a79be15179f18a5f6ac69aeda114ef6b94b035c5257064307134` | GameCube DOL-001 |
| GameCube button prompts | `b471f6470b77187cd7a71413ea8fc6abe28e521456c8bf45afa95fac2983f613` | Dolphin 2609b, 24 MiB |
| Double Dash controls | `2311f1492e7c9d6d79a92c36f61b54a95dd842f092ab0a96969f8197254ffa8b` | Dolphin 2609b, 24 MiB |
| Both | `3162180de4ffa7d8cf20aa83d8a78df80a8653b4720ea2ebd5bb7ec205f7df1b` | Dolphin 2609b, 24 MiB |

## Commands

```sh
python3 tools/patch.py --prompts                     # arcade layout with prompts
python3 tools/patch.py --layout doubledash --prompts # both options
python3 tools/build-web-patcher.py
node tools/build-release.mjs --doubledash --prompts  # release path, checked against the table above
python3 tests/prompts_crosscheck.py && node tests/test_web_prompts.mjs --integration
python3 tools/run_port.py --name NAME --image IMAGE --layout doubledash --menu-coin --race-smoke
```
