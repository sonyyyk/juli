"""The monitoring scene as an ``st.components.v2`` component.

Streamlit 1.65 inserts the component's HTML once (while the HTML string stays the same)
and calls its JS again with the new ``data`` on every rerun of the fragment, so the scene
is mounted once and its animations never restart (``docs/monitoring_iso_plan.md``, 4.2).
The HTML, CSS and JS are our own fixed code; values reach the page only as ``data`` and
are written with ``textContent``.
"""

from pathlib import Path

import streamlit as st

from app.ui.iso import scene
from app.ui.iso.data import MonitorValues

JS_PATH = Path(__file__).resolve().parent / "assets" / "iso.js"
NAME = "juli_iso_monitor"
KEY = "juli-iso"


def sources() -> dict[str, str]:
    """The component's HTML, CSS and JS (also scanned by the tests)."""
    return {"html": scene.skeleton(), "css": scene.css(), "js": JS_PATH.read_text()}


def _renderer():
    # Registered on every run (cheap): a cached callable would outlive a Streamlit runtime.
    return st.components.v2.component(NAME, isolate_styles=True, **sources())


def monitor(values: MonitorValues):
    """Mount the scene (first call) or send it the new state (every later call)."""
    return _renderer()(key=KEY, data=scene.state(values), width="stretch", height="content")
