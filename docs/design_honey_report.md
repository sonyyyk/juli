# Design: honey gold, larger text and icon (2026-12-09)

## 1. Honey gold

GOLD `#F2D27A` → `#F0C844`, GOLD_DEEP `#E0B450` → `#D9AC2A` in `app/palette.py`,
`.streamlit/config.toml`, the four marks in `docs/design/brand/` and their copies in
`assets/icons/`, and the start animation (both copies). The CSS takes the colours from the
palette. A test keeps the copies byte-identical to the reference and checks that no old gold
is left. Contrast: BG on GOLD (the send button) 12.29:1 (was 13.45), GOLD on BG 12.29:1,
GOLD on SURFACE2 (the case counter) 10.70:1, GOLD_DEEP on BG 9.31:1.

## 2. Larger text

Streamlit `baseFontSize = 17` (was the default 16); every size in our CSS ×17/15, rounded
to 0.5 px, at least 13 px (tested): links 15 → 17, chat 15 → 17, captions 12 → 13.5,
the monitoring title 46 → 52. Card text of the memory graph follows the stage width,
`clamp(13.5px, 1.95cqw, 17px)`.

To keep the larger card text whole the graph stage grew from 960×600 to 960×760 units and
cards from 240 to 270; the three-line limit became six lines (the full text is also the
card's tooltip). Checked in the desktop window with six cards, including statements of
115–118 characters:

| window | card text | cut | cards overlap | branch over text | panel overflow |
|---|---|---|---|---|---|
| 1920×1080 | 17 px | no | no | no | no |
| 1400×900 (default) | 16.2 px | no | no | no | no |
| 1280×800 | 14.5 px | no | no | no | no |
| 1100×700 | 13.5 px | 1 card at 4 lines* | bounding boxes 1–4 px | no | no |

\* Below a stage width of 680 px a card shows at most 4 lines (the rest in the tooltip):
overlapping cards would be worse than a cut. Only very long statements reach it.

Not changed: the node labels of the Memory Map graph (Graphviz SVG scaled to the page
width) stay small; CSS does not reach them.

## 3. The strip on Home

Iso objects about 26 → 40 px high (icon box 44 → 68 px), values 15 → 20 px in Unbounded,
labels 13.5 px; values, labels and «Моніторинг →» never wrap.

## 4. The application icon

`deploy/desktop/render_icons.py` finds the mark's drawn bounds (lines and the dot) from a
2048 px rendering and fits them into the square with a 1.5 % margin (at least 0.5 px, so
antialiasing never touches the edge). The mark now fills 97 % of the square at 256/512 px
(was 84 %) and the whole square at 16–48 px. Sources unchanged: ≥ 48 px from `juli.svg`,
16–32 px from `juli-small.svg`. The hicolor `scalable` icon is a generated
`assets/icons/juli-icon.svg` (the same SVG with a tight square viewBox). Installed with
`deploy/desktop/install.sh` (icon cache refreshed). Sheet: `docs/figures/brand/icon_sizes.png`.

## 5. Direct URLs

The pages moved from `app/pages/` to `app/views/`: a `pages/` folder next to the entry
script made Streamlit serve `/monitoring` and `/memory` directly on a cold server, without
the router and the header. Checked by a cold start for `/`, `/monitoring` and `/memory`:
the JULI header with Головна · Моніторинг · Пам'ять, no Streamlit page list.

Screenshots: `docs/figures/design_honey/` (home, monitoring, memory).
