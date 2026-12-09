"""The JULI palette (brand, 09.12.2026: "barely warm black" + gold) — the one place for colours.

Used by the Streamlit theme (``.streamlit/config.toml`` mirrors these values,
a test keeps them equal), the memory graph (board and export), the monitoring page
and the desktop window. No UI imports.

Only the ten brand colours below are used (plus white as the paper of the exported
figures). Text must stay readable (WCAG 2.1: 4.5:1 for text, 3:1 for lines and
shapes). Pairs that do not pass, and what takes the role instead:

* ``BORDER`` on the dark backgrounds is 1.16-1.33:1, so it only draws decorative
  dividers; edges of fields and tables are ``SAGE`` (6.1-7.0:1).
* ``GREEN_DEEP`` on the dark backgrounds is 2.39:1: only a fill under light text
  (``TEXT`` 6.66:1) or a line / text on the light paper.
* ``SAGE`` and ``GOLD_DEEP`` on the light paper are 2.27 / 1.56:1: never text or
  lines there. There is no red: "refuted" is a dark plate, always with its mark ✗.
"""

# --- the brand colours ---------------------------------------------------------------------------
BG = "#0E0909"           # the background of every page, the start page, monitoring
SURFACE = "#181110"      # navigation, fields
SURFACE2 = "#221917"     # the JULI column, table headers
BORDER = "#2E2622"       # decorative dividers; "refuted" plate; dark ink on the paper
GREEN_DEEP = "#3B5443"   # "supported" plate; green ink on the paper
SAGE = "#83A27D"         # edges of fields and tables; "resolved"
GREEN_LIGHT = "#CBEFB6"  # light fills on the paper (graph nodes)
TEXT = "#D0F0BD"         # text on the dark backgrounds; the light paper
GOLD = "#F2D27A"         # the one accent: links, active item, primary, "testing", the dot
GOLD_DEEP = "#E0B450"    # the dot of the light mark (docs/design/brand/juli-mark-light.svg)
BRAND = (BG, SURFACE, SURFACE2, BORDER, GREEN_DEEP, SAGE, GREEN_LIGHT, TEXT, GOLD, GOLD_DEEP)
PAPER = "#FFFFFF"        # background of exported figures (print), not a UI colour

# --- the light paper: the Memory Map board, charts, exported figures ------------------------------
SIDEBAR, SIDEBAR_TEXT = SURFACE, TEXT          # 14.99:1
ACTIVE, ACTIVE_TEXT = SURFACE2, GOLD           # active menu item, 11.71:1
SIDEBAR_FIELD = SURFACE2                       # TEXT 13.84:1
SIDEBAR_CONTROL = GOLD                         # selected radio / checkbox, 12.67:1
PAGE = TEXT              # the light paper under the graph
SOFT = GREEN_LIGHT       # light fills, grid lines
SECONDARY = SAGE         # decorative only on the paper (2.27:1)
INK = BG                 # body text on the paper, 15.90:1
INK_SECONDARY = BORDER   # 11.92:1
ACCENT = GREEN_DEEP      # headings and links on the paper, 6.66:1
ON_ACCENT = TEXT         # text on ACCENT, 6.66:1

SUPPORTED = GREEN_DEEP   # ✓
TESTING = GOLD           # ? (also proposed / inconclusive in counters)
REFUTED = BORDER         # ✗ (no red in the brand: a dark plate plus the mark)
# Text on a status fill (badges, table cells, hypothesis nodes).
ON_STATUS = {"supported": TEXT, "testing": BG, "refuted": TEXT}
# A status word on the light paper. GOLD is 1.2:1 there, so "testing" as text is BG.
STATUS_TEXT = {"supported": GREEN_DEEP, "refuted": BORDER, "testing": BG}
# "Resolved" incident: a neutral badge (not a hypothesis status colour), 7.00:1.
RESOLVED, ON_RESOLVED = SAGE, BG

# "Who made the step" on the light paper. Only green and the near-blacks are readable
# there, so the LLM is also set in italics (graph and legend) to keep the actors apart.
USER = BG
RULE = GREEN_DEEP
LLM = BORDER
ACTOR_ITALIC = {"llm"}

# Graph lines (>= 3:1 on the paper and on white).
SUPPORTS_LINE = GREEN_DEEP
CONTRADICTS_LINE = BG
STRUCTURE_LINE = BORDER  # action -> result -> evidence, node borders
MUTED_LINE = BORDER      # "has", withdrawn links (thin or dashed)
MUTED_TEXT = BORDER
NEUTRAL_LINE = BG        # "tests" edges and the "why" words

# Graph node fills: light, so dark text and actor colours stay readable.
NODE_FILL = GREEN_LIGHT
OBSERVATION_FILL = TEXT
EVIDENCE_FILL = GREEN_LIGHT
NEUTRAL_FILL = TEXT      # proposed / inconclusive hypotheses

# Hypothesis status -> (fill, border, text, mark). Same colours on the board, in the
# export, in tables and in the incident list.
HYPOTHESIS_STYLE = {
    "supported": (SUPPORTED, SUPPORTED, ON_STATUS["supported"], "✓"),
    "testing": (TESTING, BORDER, ON_STATUS["testing"], "?"),  # GOLD edge: 1.2:1 on the paper
    "refuted": (REFUTED, REFUTED, ON_STATUS["refuted"], "✗"),
    "proposed": (NEUTRAL_FILL, SAGE, INK, ""),
    "inconclusive": (NEUTRAL_FILL, BORDER, INK, "?"),
}

# Dashboard chart lines on the light paper (each >= 3:1). Two near-black hues, so RAM
# differs by a dashed, thicker line.
CHART_SERIES = {  # series -> (colour, dash pattern, width)
    "CPU": (GREEN_DEEP, [], 1.6),
    "RAM": (BORDER, [6, 3], 2.4),
    "Disk": (BG, [], 1.6),
}
CHART = [colour for colour, _, _ in CHART_SERIES.values()]


# --- the dark window: canvas, navigation, JULI column ---------------------------------------------
CANVAS = BG                     # the central area
CANVAS_GLOW = (TEXT, 0.04)      # a soft radial lightening: a brand colour with transparency
NAV = SURFACE                   # the narrow navigation (76 px)
JULI_COLUMN = SURFACE2          # the JULI chat column (420 px)
LIVE = GOLD                     # accent, links, "live" indicators: 13.45 on the canvas
MUTED_OPACITY = {"canvas": 0.72, "juli": 0.62, "nav": 0.62}  # all >= 6.0:1
FIELD = SURFACE                 # input fields (TEXT 14.99)
FIELD_BORDER = SAGE             # field edges: 7.00 on the canvas, 6.09 on the JULI column
USER_BUBBLE = (TEXT, 0.08)      # the user's message: a quiet plate in the JULI column
BLOOM = {  # the five live circles: colour and the opacity range (low load -> high load)
    "cpu": GOLD, "memory": SAGE, "disk": TEXT, "pressure": GREEN_LIGHT, "network": GREEN_DEEP,
}
BLOOM_OPACITY = (0.5, 0.8)
BLOOM_CORE, BLOOM_CORE_DOT = SURFACE2, GOLD
PAPER_FIELD = PAGE              # the light field under the Memory Map graph and the charts


# --- Monitoring "dark horizon" (docs/design/monitoring) -------------------------------------------
DEEP = BG                       # the page background (brand: monitoring is #0E0909 too)
DERIVED = ()                    # no colours outside the brand any more
# The glow from its centre outwards: position along the vertical radius -> colour; beyond
# the last stop it is transparent (DEEP shows through).
HORIZON_STOPS = ((0.0, TEXT), (0.22, GREEN_LIGHT), (0.40, SAGE), (0.66, GREEN_DEEP),
                 (0.82, SURFACE))
ISO_LINE = TEXT                 # object outlines (opacity .45-.6), the dashed floor (.12)
ISO_ACCENT = GOLD               # the one accent: lit cells, filled plates, liquid, lit cubes
ISO_TEXT = TEXT                 # 15.90:1 on DEEP
ISO_MUTED_OPACITY = 0.72        # secondary text: TEXT at .72 on DEEP is >= 4.5:1 (tested)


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
