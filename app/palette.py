"""The JULI palette (UI brief 2, 08.12.2026) — the one place for colours.

Used by the Streamlit theme (``.streamlit/config.toml`` mirrors these values,
a test keeps them equal), the memory graph (board and export) and the desktop
window. No UI imports.

Only the eight brief colours below are used (plus white as the paper of the
exported figures). Text must stay readable (WCAG 2.1: 4.5:1 for text, 3:1 for
lines and shapes); where a role's brief colour does not pass, another colour of
the same eight takes that role (see ``docs/ui_palette_report.md``).
"""

# --- the brief colours ---------------------------------------------------------------------------
WINE = "#280003"    # accent; refuted ✗; active menu item; the start page
BROWN = "#2D1513"   # body text
UMBER = "#322A23"   # secondary text
FOREST = "#3B5443"  # side menu; supported ✓
SAGE = "#89977A"    # secondary elements (decorative borders only: 2.1:1 on the page)
CREAM = "#D7D9B1"   # page background; side menu text
STRAW = "#D1D49B"   # fields, borders, table headers, graph nodes
LIME = "#CACF85"    # active menu item text; testing ?
BRIEF = (WINE, BROWN, UMBER, FOREST, SAGE, CREAM, STRAW, LIME)
PAPER = "#FFFFFF"   # background of exported figures (print), not a UI colour

# --- roles ---------------------------------------------------------------------------------------
SIDEBAR, SIDEBAR_TEXT = FOREST, CREAM          # 5.70:1
ACTIVE, ACTIVE_TEXT = WINE, LIME               # active menu item, 11.70:1
SIDEBAR_FIELD = UMBER   # fields in the side menu: CREAM text on STRAW would be 1.06:1
SIDEBAR_CONTROL = LIME  # selected radio / checkbox in the side menu (WINE: 2.32:1)
PAGE = CREAM
SOFT = STRAW            # fields, table headers
# Borders of fields, tables and dividers: STRAW is invisible on the page (1.06:1) and
# SAGE gives 2.13:1, below 3:1 for UI components, so the next darker brief colour.
BORDER = FOREST         # 5.70:1 on the page, 5.37:1 on STRAW fields
SECONDARY = SAGE
INK = BROWN             # body text
INK_SECONDARY = UMBER   # secondary text
ACCENT = WINE           # buttons, headings, links, selection
ON_ACCENT = CREAM       # text on ACCENT (13.24:1)

SUPPORTED = FOREST      # ✓
TESTING = LIME          # ? (also proposed / inconclusive in counters)
REFUTED = WINE          # ✗
# Text on a status fill (badges, table cells, hypothesis nodes).
ON_STATUS = {"supported": CREAM, "testing": BROWN, "refuted": LIME}
# A status word on a light background. LIME is 1.13:1 on the page, so "testing"
# as text is UMBER (the "?" mark goes with it).
STATUS_TEXT = {"supported": FOREST, "refuted": WINE, "testing": UMBER}
# "Resolved" incident: a neutral badge (not a hypothesis status colour).
RESOLVED, ON_RESOLVED = STRAW, BROWN

# "Who made the step". Only two hues of the eight are readable as text on light
# fills (green FOREST and the dark WINE / BROWN / UMBER), so the LLM is also set
# in italics (graph and legend) to keep the three actors apart.
USER = WINE
RULE = FOREST
LLM = UMBER
ACTOR_ITALIC = {"llm"}

# Graph lines (>= 3:1 on the page and on paper).
SUPPORTS_LINE = FOREST
CONTRADICTS_LINE = WINE
STRUCTURE_LINE = UMBER  # action -> result -> evidence, node borders
MUTED_LINE = UMBER      # "has", withdrawn links (thin or dashed)
MUTED_TEXT = UMBER
NEUTRAL_LINE = BROWN    # "tests" edges and the "why" words

# Graph node fills: light, so dark text and actor colours stay readable.
NODE_FILL = STRAW
OBSERVATION_FILL = CREAM
EVIDENCE_FILL = STRAW
NEUTRAL_FILL = CREAM    # proposed / inconclusive hypotheses

# Hypothesis status -> (fill, border, text, mark). Same colours on the board, in the
# export, in tables and in the incident list.
HYPOTHESIS_STYLE = {
    "supported": (SUPPORTED, SUPPORTED, ON_STATUS["supported"], "✓"),
    "testing": (TESTING, UMBER, ON_STATUS["testing"], "?"),  # LIME edge: 1.13:1 on the page
    "refuted": (REFUTED, REFUTED, ON_STATUS["refuted"], "✗"),
    "proposed": (NEUTRAL_FILL, SAGE, INK, ""),
    "inconclusive": (NEUTRAL_FILL, UMBER, INK, "?"),
}

# Dashboard chart lines (each >= 3:1 on the page). LIME would be 1.13:1, so the third
# series differs by a dashed, thicker line instead of a third hue.
CHART_SERIES = {  # series -> (colour, dash pattern, width)
    "CPU": (FOREST, [], 1.6),
    "RAM": (UMBER, [6, 3], 2.4),
    "Disk": (WINE, [], 1.6),
}
CHART = [colour for colour, _, _ in CHART_SERIES.values()]


# --- UI-1 "living bloom" (spec v2): dark canvas, wine navigation, brown JULI column ---------------
# The brief-2 roles above stay for the Memory Map board and exported figures (light "paper").
CANVAS = FOREST                 # the central area
CANVAS_GLOW = (CREAM, 0.06)     # a soft radial lightening: a palette colour with transparency
NAV = WINE                      # the narrow navigation (76 px)
JULI_COLUMN = BROWN             # the JULI chat column (420 px)
TEXT = CREAM                    # text on all three: 5.70 / 13.24 / 11.76
LIVE = LIME                     # accent, links, "live" indicators: 5.04 on the canvas
# Muted text keeps >= 4.5:1: on the canvas CREAM needs opacity >= .84, so secondary text there is
# set apart by size and weight instead; in the JULI column and the navigation .62 is enough.
MUTED_OPACITY = {"canvas": 0.86, "juli": 0.62, "nav": 0.62}
FIELD = UMBER                   # input fields (CREAM text 9.69)
FIELD_BORDER = STRAW            # field edges: 5.37 on the canvas, 11.07 on the JULI column
USER_BUBBLE = (CREAM, 0.08)     # the user's message: a quiet plate in the JULI column
BLOOM = {  # the five live circles: colour and the opacity range (low load -> high load)
    "cpu": LIME, "memory": SAGE, "disk": CREAM, "pressure": STRAW, "network": BROWN,
}
BLOOM_OPACITY = (0.5, 0.8)
BLOOM_CORE, BLOOM_CORE_DOT = BROWN, LIME
PAPER_FIELD = CREAM             # the light field under the Memory Map graph and the charts


# --- Monitoring "dark horizon" (docs/design/monitoring, 08.12.2026) -------------------------------
# Two derived colours, the only ones outside the eight (besides PAPER), both asked for by the
# monitoring spec. DEEP is WINE (#280003) taken almost to black with a slight neutral lift
# (pure WINE x 0.18 would be #070001, which turns the 3 % noise reddish); it is the page
# background, and every text colour on it is checked in tests (CREAM 14.1:1). HORIZON_CORE is
# CREAM lightened towards white (about 60 %): only the brightest centre of the glow, never
# text, lines or a fill of a component.
DEEP = "#070303"
HORIZON_CORE = "#F1F0DC"
DERIVED = (DEEP, HORIZON_CORE)
# The glow from its centre outwards (spec): position along the vertical radius -> colour;
# beyond the last stop it is transparent (DEEP shows through).
HORIZON_STOPS = ((0.0, HORIZON_CORE), (0.22, CREAM), (0.40, LIME), (0.66, FOREST),
                 (0.82, WINE))
ISO_LINE = CREAM                # object outlines (opacity .45-.6), the dashed floor (.12)
ISO_ACCENT = LIME               # the one accent: lit cells, filled plates, liquid, lit cubes
ISO_TEXT = CREAM                # 14.1:1 on DEEP
ISO_MUTED_OPACITY = 0.72        # secondary text: CREAM at .72 on DEEP is >= 4.5:1 (tested)


def rgba(colour: str, alpha: float) -> str:
    """A palette colour with transparency, for CSS (``rgba(215,217,177,0.06)``)."""
    value = colour.lstrip("#")
    red, green, blue = (int(value[index:index + 2], 16) for index in (0, 2, 4))
    return f"rgba({red},{green},{blue},{alpha:g})"


def blend(colour: str, alpha: float, background: str) -> str:
    """The solid colour a translucent ``colour`` shows on ``background`` (for contrast)."""
    top, under = colour.lstrip("#"), background.lstrip("#")
    mixed = (round(alpha * int(top[i:i + 2], 16) + (1 - alpha) * int(under[i:i + 2], 16))
             for i in (0, 2, 4))
    return "#" + "".join(f"{channel:02X}" for channel in mixed)


def contrast(foreground: str, background: str) -> float:
    """WCAG 2.1 contrast ratio of two ``#RRGGBB`` colours (1.0 to 21.0)."""
    def luminance(colour: str) -> float:
        value = colour.lstrip("#")
        channels = [int(value[index:index + 2], 16) / 255 for index in (0, 2, 4)]
        linear = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
                  for c in channels]
        return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]

    light, dark = sorted((luminance(foreground), luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)
