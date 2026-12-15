"""The home memory graph: the skeleton HTML, its CSS and the state sent on every refresh.

The skeleton does not depend on the values (a test keeps it so): Streamlit inserts it
once, and the JS only moves and fills the six card slots, the branches, the hints and
the strip of values. Texts reach the page only as data and are written with textContent.
Colours come from ``app.palette``; fonts are the local ones of the app.
"""

from app import palette
from app.config import PROJECT_ROOT
from app.i18n import UK, Translator
from app.memory.home_view import EMPTY_HINTS, Card
from app.palette import rgba
from app.ui.home_graph import layout
from app.ui.iso import scene as iso_scene

SLOTS = 6
HINT_SLOTS = 3
NARROW_STAGE = 680             # px: below this stage width a card shows at most 4 lines
FPS = 4                       # the dot's breathing (one timer, as on the monitoring page)
BREATH_PERIOD = 4.0           # seconds
REFRESH_SECONDS = 10          # the JS asks for new data this often, only while the page is seen
DIM_TEXT_OPACITY = 0.72       # cards of other cases while one case is open: quiet, still readable
CAPTION_OPACITY = 0.78        # the "who and when" line
REFUTED_TEXT_OPACITY = 0.78
STRIP = (("cpu", "Процесор", "cpu_usage"), ("memory", "Пам'ять", "memory_usage"),
         ("disk", "Диск", "disk_usage"), ("network", "Мережа", None))
ICONS = {"cpu": iso_scene._cpu, "memory": iso_scene._ram, "disk": iso_scene._disk,
         "network": iso_scene._network}
MARK_SVG = PROJECT_ROOT / "assets" / "icons" / "juli.svg"
HINT_POSITIONS = ((180, 200), (780, 380), (180, 560))   # stage units, no branches

# Fills of the card styles: the two ends of a gradient (the text colour is TEXT on all of
# them; tested for contrast). Knowledge is dark glass: TEXT at a low alpha over the page.
GLASS = (0.07, 0.02)
CARD_FILL = {
    "supported": (palette.GREEN_DEEP, palette.SURFACE2),
    "testing": (palette.SURFACE, palette.SURFACE),
    "refuted": (palette.BORDER, palette.BORDER),
    "neutral": (palette.SURFACE2, palette.SURFACE2),
}
CARD_CSS = {style: (a, b) for style, (a, b) in CARD_FILL.items()}
CARD_CSS["knowledge"] = (rgba(palette.TEXT, GLASS[0]), rgba(palette.TEXT, GLASS[1]))
CARD_FILL["knowledge"] = tuple(palette.blend(palette.TEXT, alpha, palette.BG) for alpha in GLASS)
DIMMED_FILL = palette.SURFACE   # a dimmed card: flat, no frame or glow
BRANCH = {"testing": "gold", "refuted": "faint"}   # others: "plain"


def _mark() -> str:
    """The J mark inline (from assets/icons/juli.svg), the outer line marked for the
    alert state, the dot with a halo for the breathing."""
    text = MARK_SVG.read_text(encoding="utf-8")
    body = text[text.index("<g "):text.index("<circle")]
    outer = 'stroke="#D0F0BD"'
    body = body.replace(outer, f'class="outer" {outer}')
    return ('<svg class="hg-mark" viewBox="-6 16 256 236" aria-hidden="true" focusable="false">'
            f'{body}<circle class="hg-halo" cx="218" cy="48" r="26"/>'
            '<circle class="hg-dot" cx="218" cy="48" r="26"/></svg>')


def _pct(value: float, total: float) -> str:
    return f"{value / total * 100:.3f}%"


def skeleton() -> str:
    width, height = layout.STAGE
    left, top, right, bottom = layout.mark_box()
    mark_style = (f"left:{_pct(left, width)};top:{_pct(top, height)};"
                  f"width:{_pct(right - left, width)}")
    lines = "".join(f'<path class="hg-branch" id="hg-b{i}" d=""/>'
                    f'<circle class="hg-end" id="hg-e{i}" r="4" cx="0" cy="0"/>'
                    for i in range(SLOTS))
    cards = "".join(
        f'<div class="hg-card" id="hg-c{i}" role="button" tabindex="0" hidden>'
        '<div class="hg-head"><span class="hg-mk"></span><span class="hg-count"></span></div>'
        '<div class="hg-text"></div><div class="hg-cap"></div></div>' for i in range(SLOTS))
    hints = "".join(
        f'<div class="hg-hint" id="hg-h{i}" style="left:{_pct(x, width)};top:{_pct(y, height)}"'
        ' hidden></div>' for i, (x, y) in enumerate(HINT_POSITIONS))
    strip = "".join(
        f'<div class="hg-vital" id="hg-v-{name}"><div class="hg-icon">'
        f'{iso_scene._svg(name, ICONS[name]())}</div>'
        f'<div><div class="hg-vlabel">{label}</div><div class="hg-value">—</div></div></div>'
        for name, label, _ in STRIP)
    return (
        '<div class="hg-root">'
        f'<div class="hg-stage"><svg class="hg-lines" viewBox="0 0 {width} {height}" '
        f'aria-hidden="true">{lines}</svg>'
        f'<div class="hg-markbox" style="{mark_style}">{_mark()}</div>{cards}{hints}</div>'
        f'<div class="hg-strip">{strip}<button class="hg-more" type="button">'
        'Моніторинг →</button></div></div>')


def css() -> str:
    text, gold = palette.TEXT, palette.GOLD
    fills = "".join(
        f".hg-card.{style} {{ background: linear-gradient(160deg, {a}, {b}); }}"
        for style, (a, b) in CARD_CSS.items())
    return f"""
.hg-root {{ color: {text}; font-family: 'IBM Plex Sans', sans-serif; }}
.hg-stage {{ position: relative; width: 100%; aspect-ratio: {layout.STAGE[0]} / {layout.STAGE[1]};
  container-type: inline-size; }}
.hg-lines {{ position: absolute; inset: 0; width: 100%; height: 100%; overflow: visible; }}
.hg-branch {{ fill: none; stroke: {palette.SAGE}; stroke-opacity: .55; stroke-width: 2;
  stroke-linecap: round; }}
.hg-branch.gold {{ stroke: {gold}; stroke-opacity: .9; }}
.hg-branch.faint {{ stroke: {text}; stroke-opacity: .18; stroke-dasharray: 4 6; }}
.hg-branch.dim {{ stroke-opacity: .2; }}
.hg-end {{ fill: {palette.SAGE}; }}
.hg-end.gold {{ fill: {gold}; }}
.hg-end.faint {{ fill: {text}; fill-opacity: .25; }}
.hg-markbox {{ position: absolute; }}
.hg-mark {{ width: 100%; height: auto; display: block; overflow: visible; }}
.hg-root.alert .hg-mark .outer {{ stroke: {gold}; }}
.hg-dot {{ fill: {gold}; }}
.hg-halo {{ fill: {gold}; opacity: 0; }}
.hg-card {{ position: absolute; width: {_pct(layout.CARD_WIDTH, layout.STAGE[0])};
  box-sizing: border-box; padding: 12px 14px 10px; border-radius: 14px; cursor: pointer;
  border: 1px solid {rgba(text, 0.12)}; overflow: hidden; transition: opacity .25s ease; outline: none; }}
.hg-card[hidden], .hg-hint[hidden] {{ display: none; }}
{fills}
.hg-card.testing {{ border: 1.5px solid {gold}; box-shadow: 0 0 18px {rgba(gold, 0.28)}; }}
.hg-card.neutral {{ border-color: {palette.SAGE}; }}
.hg-card.knowledge {{ border-color: {rgba(text, 0.16)}; }}
.hg-card.refuted .hg-text {{ text-decoration: line-through; opacity: {REFUTED_TEXT_OPACITY}; }}
.hg-card.selected {{ border: 2px solid {gold}; box-shadow: 0 0 22px {rgba(gold, 0.35)}; }}
.hg-card.dimmed {{ background: {DIMMED_FILL}; border: 1px solid {rgba(text, 0.08)};
  box-shadow: none; }}
.hg-card.dimmed .hg-text, .hg-card.dimmed .hg-cap, .hg-card.dimmed .hg-head {{
  opacity: {DIM_TEXT_OPACITY}; }}
.hg-card.static {{ cursor: default; }}
.hg-card:focus-visible {{ border-color: {gold}; }}
.hg-head {{ display: flex; justify-content: space-between; font-size: 13.5px; min-height: 14px; }}
.hg-mk {{ font-weight: 600; }}
.hg-count {{ opacity: {CAPTION_OPACITY}; }}
.hg-text {{ font-size: clamp(13.5px, 1.95cqw, 17px); line-height: 1.35; margin: 4px 0 6px;
  display: -webkit-box; -webkit-line-clamp: 6; -webkit-box-orient: vertical; overflow: hidden; }}
.hg-cap {{ font-size: 13.5px; opacity: {CAPTION_OPACITY}; }}
@container (max-width: {NARROW_STAGE}px) {{  /* a small window: 4 lines, the rest in the title */
  .hg-text {{ -webkit-line-clamp: 4; }} }}
.hg-hint {{ position: absolute; width: 24%; transform: translate(-50%, -50%); font-size: 16px;
  line-height: 1.45; opacity: .8; text-align: center; }}
.hg-strip {{ display: flex; flex-wrap: wrap; gap: 22px; align-items: center; justify-content: flex-end;
  padding: 10px 4px 2px; border-top: 1px solid {rgba(text, 0.1)}; margin-top: 2px; }}
.hg-vital {{ display: flex; gap: 10px; align-items: center; }}
.hg-icon {{ width: 68px; }}           /* the iso objects stand about 40 px high */
.hg-vlabel {{ font-size: 13.5px; opacity: .78; white-space: nowrap; }}
.hg-value {{ font-family: Unbounded, sans-serif; font-size: 20px; font-weight: 600; white-space: nowrap; }}
.hg-vital.hot .hg-value {{ color: {gold}; }}
.hg-vital.hot .outline {{ stroke: {gold}; stroke-opacity: .9; }}
.hg-more {{ background: none; border: 1px solid {palette.SAGE}; color: {text}; border-radius: 999px;
  padding: 6px 14px; font: 500 14.5px 'IBM Plex Sans', sans-serif; cursor: pointer;
  white-space: nowrap; }}
.hg-more:hover {{ border-color: {gold}; color: {gold}; }}
.obj {{ width: 100%; height: auto; display: block; overflow: visible; }}
.floor {{ stroke: {text}; stroke-opacity: .12; stroke-dasharray: 3 5; fill: none; }}
.outline {{ stroke: {text}; stroke-opacity: .55; stroke-width: 3; fill: none; stroke-linejoin: round; }}
.outline.back {{ stroke-opacity: .2; }}
.pin {{ stroke: {text}; stroke-opacity: .4; stroke-width: 2; }}
.cell {{ fill: none; stroke: {text}; stroke-opacity: .3; stroke-width: 2; }}
.halo, .fill, .liquid, .surface, .dot, .tag {{ display: none; }}
.route {{ fill: none; stroke: {text}; stroke-opacity: .6; stroke-width: 2.5; stroke-dasharray: 6 7; }}
"""


def strip_items(vitals, thresholds: dict | None) -> list[dict]:
    """The four values of the latest reading (the same ``vitals`` as the monitoring page);
    a value at or above its threshold is ``hot`` (gold). Unknown values are "—"."""
    thresholds = thresholds or {}
    items = []
    for name, label, metric in STRIP:
        value = vitals.values.get(name)
        text = vitals.texts.get(name) if value is not None else None
        unit = vitals.units.get(name)
        if text and unit:
            text = f"{text} {unit}"
        limit = thresholds.get(metric) if metric else None
        hot = (isinstance(value, (int, float)) and isinstance(limit, (int, float))
               and value >= limit)
        items.append({"name": name, "label": label, "text": text or "—", "hot": bool(hot)})
    return items


def state(cards: list[Card], alert: bool, strip: list[dict], reduce: bool = False,
          logo: dict | None = None, watch: dict | None = None,
          tr: Translator = UK) -> dict:
    """``logo`` ({"src", "title"}) and ``watch`` ({"text", "fresh"}) are set by the JS on the
    header logo and the panel's status line: the page's one refresh updates them too."""
    places = layout.place([card.key for card in cards])
    width, height = layout.STAGE
    out = []
    for card, where in zip(cards, places):
        branch = "gold" if card.selected else BRANCH.get(card.status, "plain")
        out.append({
            "key": card.key, "style": card.style, "mark": card.mark,
            "statement": card.statement, "caption": card.caption, "count": card.count_text,
            "incident": card.incident_id or "", "selected": card.selected,
            "dimmed": card.dimmed,
            "left": (where.x - layout.CARD_WIDTH / 2) / width * 100,
            "top": where.y / height * 100, "angle": where.angle,
            "path": where.path, "end": [round(where.end[0], 1), round(where.end[1], 1)],
            "branch": branch,
        })
    return {"cards": out, "hints": [] if cards else [tr(key) for key in EMPTY_HINTS[:HINT_SLOTS]],
            "alert": bool(alert), "strip": strip, "reduce": bool(reduce), "fps": FPS,
            "period": BREATH_PERIOD, "refresh": REFRESH_SECONDS, "logo": logo or {},
            "watch": watch or {}}
