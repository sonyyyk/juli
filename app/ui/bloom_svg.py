"""SVG of the living bloom: five translucent circles around a dark core.

Radius and opacity follow the load; labels sit outside the circles on the ray
from the core, so they never overlap a circle or each other. The page replaces
the SVG on every refresh, so a CSS transition cannot run; a circle whose value
changed gets a one-shot ``@keyframes`` from its previous radius / opacity to the
new one instead (nothing moves while values stay the same).
"""

from html import escape
import math

from app import palette
from app.ui.vitals import CIRCLES, LABELS, Vitals, normalize

SIZE = 560
CENTER = SIZE / 2
ORBIT = 78            # distance of the circle centres from the core
R_MIN, R_MAX = 44, 104
LABEL_GAP = 16        # labels sit just outside their circle, on the ray from the core
CORE_R, DOT_R = 22, 5
DURATION = 0.8        # seconds of a change
VALUE_SIZE, LABEL_SIZE = 22, 14
# Baselines of the value and the label relative to the anchor, so the text grows away from
# its circle: above the core both lines are above the anchor, below it both are below.
LINE_OFFSETS = {"up": (-22, -4), "side": (-2, 16), "down": (20, 38)}
NO_DATA_OPACITY = 0.55

Geometry = dict[str, tuple[float, float] | None]  # circle -> (radius, opacity) or None


def geometry(vitals: Vitals) -> Geometry:
    return {name: normalize(vitals.values.get(name), R_MIN, R_MAX, palette.BLOOM_OPACITY)
            for name in CIRCLES}


def centre(index: int) -> tuple[float, float]:
    angle = math.radians(-90 + 72 * index)
    return CENTER + ORBIT * math.cos(angle), CENTER + ORBIT * math.sin(angle)


def label_anchor(index: int, radius: float = R_MAX) -> tuple[float, float, str]:
    """Where the label of a circle with ``radius`` starts (outside that circle)."""
    angle = math.radians(-90 + 72 * index)
    distance = ORBIT + radius + LABEL_GAP
    x = CENTER + distance * math.cos(angle)
    y = CENTER + distance * math.sin(angle)
    cos = math.cos(angle)
    anchor = "middle" if abs(cos) < 0.3 else ("start" if cos > 0 else "end")
    return x, y, anchor


def bloom_svg(vitals: Vitals, previous: Geometry | None = None, uid: str = "b") -> str:
    """The bloom as an SVG string; ``previous`` is the geometry shown before."""
    shapes, labels, frames = [], [], []
    current = geometry(vitals)
    for index, name in enumerate(CIRCLES):
        x, y = centre(index)
        colour = palette.BLOOM[name]
        now = current[name]
        if now is None:
            shapes.append(
                f'<circle class="petal nodata" cx="{x:.1f}" cy="{y:.1f}" r="{R_MIN}" fill="none" '
                f'stroke="{palette.CREAM}" stroke-opacity="{NO_DATA_OPACITY}" stroke-width="1.5" '
                f'stroke-dasharray="5 6"/>')
        else:
            radius, opacity = now
            style = ""
            before = (previous or {}).get(name)
            if before is not None and _changed(before, now):
                frame = f"{uid}-{name}"
                frames.append(f"@keyframes {frame}{{from{{r:{before[0]:.1f}px;"
                              f"opacity:{before[1]:.3f}}}to{{r:{radius:.1f}px;"
                              f"opacity:{opacity:.3f}}}}}")
                style = f' style="animation:{frame} {DURATION}s ease-out both"'
            shapes.append(f'<circle class="petal" cx="{x:.1f}" cy="{y:.1f}" r="{radius:.1f}" '
                          f'fill="{colour}" opacity="{opacity:.3f}"{style}/>')
        lx, ly, anchor = label_anchor(index, R_MIN if now is None else now[0])
        value_y, label_y = ly + LINE_OFFSETS[_side(index)][0], ly + LINE_OFFSETS[_side(index)][1]
        labels.append(
            f'<text x="{lx:.1f}" y="{value_y:.1f}" text-anchor="{anchor}" '
            f'class="{'value' if vitals.values.get(name) is not None else 'value unknown'}">'
            f'{escape(vitals.texts.get(name, ""))}</text>'
            f'<text x="{lx:.1f}" y="{label_y:.1f}" text-anchor="{anchor}" class="label">'
            f'{escape(_label(vitals, name))}</text>')

    summary = ", ".join(f"{_label(vitals, n)} {vitals.texts.get(n, '')}" for n in CIRCLES)
    style = (
        f".value{{font-family:Unbounded,sans-serif;font-size:{VALUE_SIZE}px;font-weight:500;"
        f"fill:{palette.TEXT}}}"
        f".value.unknown{{font-family:'IBM Plex Sans',sans-serif;font-size:{LABEL_SIZE + 1}px}}"
        f".label{{font-family:'IBM Plex Sans',sans-serif;font-size:{LABEL_SIZE}px;fill:{palette.TEXT}}}"
        + "".join(frames)
        + "@media (prefers-reduced-motion:reduce){.petal{animation:none!important}}")
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {SIZE} {SIZE}" '
        f'width="{SIZE}" height="{SIZE}" role="img" aria-label="{escape(summary)}" '
        f'class="juli-bloom"><title>{escape(summary)}</title><style>{style}</style>'
        + "".join(shapes)
        + f'<circle cx="{CENTER}" cy="{CENTER}" r="{CORE_R}" fill="{palette.BLOOM_CORE}"/>'
        + f'<circle cx="{CENTER}" cy="{CENTER}" r="{DOT_R}" fill="{palette.BLOOM_CORE_DOT}"/>'
        + "".join(labels) + "</svg>")


def _side(index: int) -> str:
    sine = math.sin(math.radians(-90 + 72 * index))
    return "up" if sine < -0.3 else ("down" if sine > 0.3 else "side")


def _label(vitals: Vitals, name: str) -> str:
    unit = vitals.units.get(name)
    return f"{LABELS[name]}, {unit}" if unit else LABELS[name]


def _changed(before: tuple[float, float], now: tuple[float, float]) -> bool:
    return abs(before[0] - now[0]) >= 0.5 or abs(before[1] - now[1]) >= 0.005
