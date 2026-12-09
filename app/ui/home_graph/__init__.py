"""The home page memory graph (Home v3): the J mark, up to six cards and a strip of values,
as one ``st.components.v2`` component that is mounted once and only gets new data."""

from pathlib import Path

import streamlit as st

from app.ui.home_graph import scene

JS_PATH = Path(__file__).resolve().parent / "assets" / "graph.js"
NAME = "juli_home_graph"
KEY = "juli-home-graph"


def sources() -> dict[str, str]:
    """The component's HTML, CSS and JS (also scanned by the tests)."""
    return {"html": scene.skeleton(), "css": scene.css(), "js": JS_PATH.read_text()}


def graph(data: dict):
    """Mount the graph (first call) or send it the new state. The result carries the
    triggers ``open_case`` (an incident id), ``go`` ("monitoring") and ``tick`` (the JS asks
    for new data; it only reruns the fragment, which is the point)."""
    renderer = st.components.v2.component(NAME, isolate_styles=True, **sources())
    return renderer(key=KEY, data=data, width="stretch", height="content",
                    on_open_case_change=lambda: None, on_go_change=lambda: None,
                    on_tick_change=lambda: None)
