# Brand JULI, stage 1: J mark, transparent icon, palette, start animation (2026-12-09)

Stage 1 of 2 (Home and the other pages get their own task later).

## Files
- `docs/design/brand/`: `juli-mark-dark.svg`, `juli-mark-light.svg`, `juli-mark-alert.svg`,
  `juli-start-anim.html` (the reference, ≈2.6 s), byte-identical to the brand bundle.
- `docs/design/archive/`: the S4 flower (`juli-s4.svg`, `juli-s4-anim.svg`), kept, not used.
- `assets/icons/juli.svg` = `juli-mark-dark.svg`, `assets/icons/juli-alert.svg` =
  `juli-mark-alert.svg`, `assets/icons/juli-start-anim.html` = the reference (tests keep the
  copies equal).
- `assets/icons/png/juli-{16…512}.png`: transparent, the mark fitted into the square with a 6 %
  margin and centred; made by `deploy/desktop/render_icons.py` (QtSvg from PySide6).
  16, 24 and 32 px come from the simplified small mark (see below), 48 px and larger from
  the full mark.

## Small mark (2026-12-09, follow-up)
`docs/design/brand/juli-mark-small.svg` (copy `assets/icons/juli-small.svg`): three lines of
stroke 15 instead of four of 9, dot r = 28. Its viewBox is `-6 16 256 240` (4 units taller than
the other marks), an approved change so the outer arc (bottom y = 246 + 7.5) stays inside.
Used for the 16–32 px PNGs, the favicon, and the navigation logo if it is ever narrower than
40 px (it is 46 px now; there is no small alert mark, so the alert mark is used at any width).

The logo fragment (refreshed every 10 s) was measured in the real app (Qt WebEngine, 50 ms
samples over ~36 s, at least 3 refreshes, Home then Monitoring): the logo node was never
replaced, its `src` never changed and its opacity never dropped below 1; the monitoring scene's
root was never remounted, so its motion does not restart.

## Icon in the system
`deploy/desktop/install.sh` copies the PNGs and the SVG into the user's hicolor theme
(`~/.local/share/icons/hicolor/<N>x<N>/apps/juli.png`, `scalable/apps/juli.svg`), refreshes
the icon cache, and the menu entry uses `Icon=juli`. The window icon is `png/juli-256.png`.

## Palette: old role -> new colour

| Old role (old colour) | New colour | Contrast |
|---|---|---|
| CANVAS, page background (FOREST) | BG `#0E0909` | — |
| NAV (WINE) | SURFACE `#181110` | TEXT 14.99 |
| JULI_COLUMN (BROWN) | SURFACE2 `#221917` | TEXT 13.84 |
| FIELD (UMBER) | SURFACE `#181110` | TEXT 14.99 |
| FIELD_BORDER (STRAW) | SAGE `#83A27D` | 7.00 / 6.09 |
| decorative dividers | BORDER `#2E2622` | decorative only |
| TEXT (CREAM) | TEXT `#D0F0BD` | 15.90 on BG |
| muted text (.62–.86) | TEXT .62–.72 | ≥ 6.02 |
| LIVE, primary, links, active item (LIME) | GOLD `#F0C844` | 12.29 |
| text on primary (BROWN) | BG on GOLD | 12.29 |
| SUPPORTED ✓ (FOREST) | GREEN_DEEP fill, TEXT | 6.66 |
| TESTING ? (LIME) | GOLD fill, BG | 12.29 |
| REFUTED ✗ (WINE) | BORDER fill, TEXT | 11.92 |
| RESOLVED (STRAW) | SAGE fill, BG | 7.00 |
| DEEP, monitoring (#070303) | BG `#0E0909` | — |
| ISO_ACCENT (LIME) | GOLD | 12.29 |
| ISO_LINE / ISO_TEXT (CREAM) | TEXT | 15.90 |
| HORIZON_STOPS | TEXT → GREEN_LIGHT → SAGE → GREEN_DEEP → SURFACE | — |
| HORIZON_CORE (derived) | removed: no colours outside the brand | — |
| PAPER_FIELD / PAGE (CREAM) | TEXT `#D0F0BD` | — |
| INK / ACCENT on the paper (BROWN / WINE) | BG / GREEN_DEEP | 15.90 / 6.66 |
| INK_SECONDARY, LLM (UMBER) | BORDER (+ italics for the LLM) | 11.92 |
| USER / RULE (WINE / FOREST) | BG / GREEN_DEEP | 15.90 / 6.66 |
| CONTRADICTS_LINE (WINE) | BG | 15.90 |
| node fills (STRAW / CREAM) | GREEN_LIGHT / TEXT | — |
| chart CPU / RAM / Disk | GREEN_DEEP / BORDER dashed / BG | 6.66 / 11.92 / 15.90 |
| PAPER, exported figures | `#FFFFFF` (unchanged) | — |

Pairs that do not pass, and the decision:
1. BORDER on BG / SURFACE / SURFACE2 = 1.33 / 1.26 / 1.16: decorative dividers only;
   edges of fields and tables are SAGE.
2. GREEN_DEEP on the dark backgrounds = 2.39: a fill under TEXT, or ink on the light paper.
3. SAGE, GOLD_DEEP (and GOLD) on the light paper = 2.27 / 1.56 / 1.2: never text or lines there.
4. No red in the brand: "refuted" is a dark plate with ✗ (the marks ✓ ? ✗ are always shown).

## Logo and the alert state
The navigation shows the J mark (46 px wide). `app/ui/headline.active_anomaly(result)` is true
while the data are fresh and a metric is above its threshold or a persistent anomaly lasts up
to the newest snapshot (PSI alone is not an anomaly); then the logo is `juli-alert.svg`. The logo
is a fragment refreshed every 10 s; the check is cached for 10 s for all sessions.

## Start animation (pywebview, Qt WebEngine)
The window opens with `shell_webview.LOADING_HTML`: the reference's `<svg>` and `<script>`
unchanged, full screen on BG, the mark (320 px) in the centre. A driver plays `renderAt(t)`
once from 0 to `TOTAL` on `requestAnimationFrame`, then holds the finished mark (a timer
finishes it if the window gets no frames). When the dashboard is healthy, Python calls
`juliGo(url)`: the page waits for the end, fades the mark out (350 ms) and opens the
dashboard, whose background is the same BG. `prefers-reduced-motion`: the finished mark at
once, no fade. If the page cannot take the URL, `load_url` opens it directly.

Figures: `docs/figures/brand/` (start animation frames, Home, Monitoring, icon sizes).

## Honey gold (2026-12-09, later)

The gold became honey: GOLD `#F2D27A` → `#F0C844`, GOLD_DEEP `#E0B450` → `#D9AC2A`, in the
palette, the Streamlit theme, every mark SVG (`docs/design/brand/` and the copies in
`assets/icons/`) and the start animation. Contrast stays far above 4.5:1: BG on GOLD
12.29:1 (was 13.45), GOLD on SURFACE2 10.70:1 (was 11.71), GOLD_DEEP on BG 9.31:1.
