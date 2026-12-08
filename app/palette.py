"""The JULI palette (UI brief, 08.12.2026) — the one place for colours.

Used by the Streamlit theme (``.streamlit/config.toml`` mirrors these values,
a test keeps them equal), the memory graph (board and export) and the desktop
window. No UI imports.

Text must stay readable (WCAG 2.1: 4.5:1 for text, 3:1 for lines and shapes).
Where a brief colour is too light for text or thin lines, a darker shade of
the same hue is used for that role only (``*_TEXT``, ``*_LINE``); the
icon yellow ``TESTING`` is never used for text on a light background.
"""

# --- brief colours -----------------------------------------------------------------------------
SIDEBAR = "#0B0A07"      # side menu background (dark)
PAGE = "#F0F8EA"         # page background (light honey)
SOFT = "#BBCEA8"         # borders, search field, soft blocks
PRIMARY = "#748067"      # main colour: buttons, headings; incident status "resolved"
ACCENT = "#E3D87E"       # active menu item, selection
SAGE_LIGHT = "#8A9879"   # icon gradient, start ("JULI is starting" page, logo)
SAGE_DARK = "#5C6852"    # icon gradient, end

SUPPORTED = "#A8C686"    # ✓
TESTING = "#F0EC57"      # ? (also proposed / inconclusive in counters)
REFUTED = "#E4572E"      # ✗

USER = "#7B3F9E"         # "who made the step": the user (kept from the reference figure)
LLM = "#A35300"          # "who made the step": the LLM (>= 4.5:1 on every light fill)

# --- derived shades (same hue, darker only where contrast requires it) -------------------------
INK = "#0B0A07"          # body text on light backgrounds
ON_STATUS = "#111111"    # text on a status-coloured fill (>= 5.1:1 on all three)
PRIMARY_TEXT = "#6A745E"  # PRIMARY for text, links and buttons with white text (>= 4.5:1)
RULE = PRIMARY           # "who made the step": rule — lines and borders
RULE_TEXT = PRIMARY_TEXT  # ... and its text
SUPPORTED_LINE = "#7E9464"  # the "supports" arrow (>= 3:1 on white and PAGE)
SUPPORTED_TEXT = "#63754F"  # supported as text (>= 4.5:1)
REFUTED_TEXT = "#C04927"    # refuted as text (>= 4.5:1); REFUTED itself is fine for lines
TESTING_TEXT = "#73712A"    # a readable olive for "testing" words on light backgrounds
MUTED_TEXT = "#5F5F5F"      # withdrawn links, secondary words
MUTED_LINE = "#8A8A8A"      # structural lines ("has")

# Fills of the other graph nodes: light, so dark text and actor colours stay readable.
NODE_FILL = "#FFFFFF"
OBSERVATION_FILL = "#F4F8F0"
EVIDENCE_FILL = "#FBF7DC"
NEUTRAL_FILL = "#ECEFE6"    # proposed / inconclusive hypotheses

# Hypothesis status -> (fill, border, text, mark). Same colours on the board, in the
# export, in tables and in the incident list.
HYPOTHESIS_STYLE = {
    "supported": (SUPPORTED, SUPPORTED_TEXT, ON_STATUS, "✓"),
    "testing": (TESTING, TESTING_TEXT, ON_STATUS, "?"),
    "refuted": (REFUTED, REFUTED_TEXT, ON_STATUS, "✗"),
    "proposed": (NEUTRAL_FILL, SAGE_LIGHT, INK, ""),
    "inconclusive": (NEUTRAL_FILL, SAGE_DARK, INK, "?"),
}
STATUS_TEXT = {"supported": SUPPORTED_TEXT, "refuted": REFUTED_TEXT, "testing": TESTING_TEXT}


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
