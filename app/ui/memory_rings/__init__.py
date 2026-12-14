"""The ring graph of the Memory page (v2): one ``st.components.v2`` component that is
mounted once and gets the SVG tree of ``app.memory.map.rings_scene`` as data.

The JS only draws the tree (``createElementNS`` and ``textContent``) and reports a chosen
node (trigger ``select``); hovering a card lights its lines. The page only reads, so there
is no timer: new data come when the incident, the Replay step or a filter changes.
"""

import hashlib
import json
from pathlib import Path

import streamlit as st

from app import palette
from app.palette import rgba

JS_PATH = Path(__file__).resolve().parent / "assets" / "rings.js"
NAME = "juli_memory_rings"
KEY = "juli-memory-rings"
SKELETON = '<div class="mr-root" aria-live="polite"></div>'


def css() -> str:
    gold, text = palette.GOLD, palette.TEXT
    return f"""
.mr-root {{ width: 100%; color: {text}; font-family: 'IBM Plex Sans', sans-serif; }}
.mr-root svg {{ display: block; width: 100%; max-width: 760px; height: auto; margin: 0 auto; }}
.mr-root .rn[role="button"] {{ cursor: pointer; outline: none; }}
.mr-root .rn[role="button"]:hover > rect:not(.rg-selected):not(.rg-current),
.mr-root .rn[role="button"]:focus-visible > rect:not(.rg-selected):not(.rg-current),
.mr-root .rn[role="button"]:hover > circle,
.mr-root .rn[role="button"]:focus-visible > circle {{ stroke: {gold}; }}
.mr-root .rn[role="button"]:focus-visible {{ filter: drop-shadow(0 0 6px {rgba(gold, 0.55)}); }}
.mr-root.hovering .re {{ opacity: .25; }}
.mr-root.hovering .re.hot {{ opacity: 1; stroke-width: 2.6; }}
.mr-root.hovering .rl {{ opacity: .35; }}
.mr-root.hovering .rl.hot {{ opacity: 1; }}
"""


def sources() -> dict[str, str]:
    """The component's HTML, CSS and JS (also scanned by the tests)."""
    return {"html": SKELETON, "css": css(), "js": JS_PATH.read_text()}


def state(tree: dict) -> dict:
    """What the JS gets: the tree and a key of its content (the same tree is not redrawn)."""
    text = json.dumps(tree, sort_keys=True, ensure_ascii=False)
    return {"tree": tree, "key": hashlib.sha256(text.encode()).hexdigest()[:16]}


def rings(tree: dict):
    """Mount the graph or send it a new tree. The result carries the trigger ``select``
    (the id of the node the user clicked or chose with the keyboard)."""
    renderer = st.components.v2.component(NAME, isolate_styles=True, **sources())
    return renderer(key=KEY, data=state(tree), width="stretch", height="content",
                    on_select_change=lambda: None)
