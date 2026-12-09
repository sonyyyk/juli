"""The dark page with the horizon glow (monitoring only): CSS and the colour under the text.

The glow is a radial gradient on the main area, to the right of the navigation strip.
It is not blurred with ``filter``: a radial gradient is already soft, and a large blur
costs CPU in the desktop window (Qt WebEngine may render without a GPU). ``colour_at``
gives the solid colour of the page at a height, so the tests can check the contrast of
the headline, which starts below the brightest part.
"""

from app import palette
from app.palette import rgba
from app.ui.iso.scene import HERO_TOP

CENTRE_Y = -110         # px: the centre of the glow sits above the top edge
RADIUS_Y = 410          # px: vertical radius (the prototype's 820 px high ellipse)
RADIUS_X = "62%"        # of the main area's width
CONTAINER_TOP = 88      # px: the main block's top padding (frame.CONTENT_TOP, under the header)
HEADLINE_Y = CONTAINER_TOP + HERO_TOP   # the top of the headline on the page
NOISE = rgba(palette.TEXT, 0.03)       # 1 px dots, ~3 % opacity


def _mix(a: str, b: str, k: float) -> str:
    x, y = a.lstrip("#"), b.lstrip("#")
    return "#" + "".join(f"{round(int(x[i:i + 2], 16) * (1 - k) + int(y[i:i + 2], 16) * k):02X}"
                         for i in (0, 2, 4))


def colour_at(y: float) -> str:
    """The solid page colour straight below the glow's centre, ``y`` px from the top."""
    t = abs(y - CENTRE_Y) / RADIUS_Y
    stops = palette.HORIZON_STOPS
    if t <= stops[0][0]:
        return stops[0][1]
    for (t0, c0), (t1, c1) in zip(stops, stops[1:]):
        if t <= t1:
            return _mix(c0, c1, (t - t0) / (t1 - t0))
    last_t, last = stops[-1]
    if t >= 1:
        return palette.DEEP
    # from the last stop the glow fades to transparent: the colour over DEEP
    return palette.blend(last, 1 - (t - last_t) / (1 - last_t), palette.DEEP)


def css() -> str:
    stops = ", ".join(f"{colour} {position * 100:g}%" for position, colour in palette.HORIZON_STOPS)
    return f"""<style>
[data-testid="stApp"] {{ background: {palette.DEEP}; }}
[data-testid="stMain"] {{
  background:
    radial-gradient({NOISE} 1px, transparent 1px) 0 0 / 3px 3px,
    radial-gradient(ellipse {RADIUS_X} {RADIUS_Y}px at 50% {CENTRE_Y}px, {stops}, transparent 100%)
      no-repeat,
    {palette.DEEP};
  background-attachment: local;
}}
</style>"""
