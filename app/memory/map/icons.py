"""The status marks of the Memory page as SVG shapes (no font glyphs: the local fonts have
no check mark or half circle, so every system would draw them differently).

Each icon lives on a 16 x 16 grid. ``tree`` gives elements for the ring graph and its SVG
export; ``uri`` a self-contained ``data:`` image for the places where Streamlit accepts no
``<svg>`` element (``st.html`` strips it) or only Markdown (labels of buttons and pills).
"""

import base64
from html import escape

BOX = 16
_LINE = {"fill": "none", "stroke": "{c}", "stroke-width": "2.2", "stroke-linecap": "round",
         "stroke-linejoin": "round"}
SHAPES = {
    "check": [("path", {"d": "M2.8 8.6 L6.4 12.2 L13.2 4.2", **_LINE})],
    "cross": [("path", {"d": "M3.8 3.8 L12.2 12.2 M12.2 3.8 L3.8 12.2", **_LINE})],
    "half": [("circle", {"cx": "8", "cy": "8", "r": "5.6", **_LINE, "stroke-width": "1.6"}),
             ("path", {"d": "M8 2.4 A5.6 5.6 0 0 0 8 13.6 Z", "fill": "{c}"})],
    "dot": [("circle", {"cx": "8", "cy": "8", "r": "4.6", "fill": "{c}"})],
}
OF_STATUS = {"supported": "check", "refuted": "cross",                    # hypotheses
             "open": "dot", "investigating": "half", "resolved": "check",  # incidents
             "unresolved": "cross"}


def tree(name: str, colour: str, x: float, y: float, size: float) -> dict:
    """The icon as an element tree (see ``rings_scene``), its top left corner at (x, y)."""
    return {"tag": "g", "attrs": {
        "class": f"ri ri-{name}", "aria-hidden": "true",
        "transform": f"translate({x:.1f} {y:.1f}) scale({size / BOX:.4f})"},
        "children": [{"tag": tag, "attrs": _coloured(attrs, colour)}
                     for tag, attrs in SHAPES[name]]}


def svg(name: str, colour: str) -> str:
    shapes = "".join(
        f"<{tag} " + " ".join(f'{key}="{escape(value)}"'
                              for key, value in _coloured(attrs, colour).items()) + "/>"
        for tag, attrs in SHAPES[name])
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {BOX} {BOX}" '
            f'width="{BOX}" height="{BOX}">{shapes}</svg>')


def uri(name: str, colour: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg(name, colour).encode()).decode()


def markdown(name: str, colour: str, alt: str = "") -> str:
    """For Streamlit labels: an image there is drawn at the height of the text."""
    return f"![{alt}]({uri(name, colour)})"


def html(name: str, colour: str, alt: str = "") -> str:
    return f'<img class="mr-icon" alt="{escape(alt)}" src="{uri(name, colour)}">'


def _coloured(attrs: dict, colour: str) -> dict:
    return {key: value.replace("{c}", colour) for key, value in attrs.items()}
