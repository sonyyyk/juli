"""JULI look for the Streamlit pages: what the theme in ``.streamlit/config.toml``
cannot express (logo, headings, the active menu item, status colours in tables
and in the incident list). Colours come from ``app.palette``."""

from pathlib import Path

import pandas as pd
import streamlit as st

from app import palette
from app.config import PROJECT_ROOT

ICON = PROJECT_ROOT / "assets" / "icons" / "juli.svg"

# Streamlit Markdown badge colours, mapped to palette colours in config.toml
# (badge = {colour}BackgroundColor fill with {colour}TextColor text).
STATUS_MARKDOWN = {"supported": "green", "refuted": "red", "testing": "yellow"}
INCIDENT_STATUS_MARKDOWN = {"resolved": "blue"}  # blue = palette.RESOLVED

CSS = f"""<style>
h1, h2, h3,
[data-testid="stHeading"] h1, [data-testid="stHeading"] h2, [data-testid="stHeading"] h3,
[data-testid="stHeading"] h1 *, [data-testid="stHeading"] h2 *, [data-testid="stHeading"] h3 * {{
  color: {palette.ACCENT} !important;
}}
[data-testid="stSidebarNav"] a[aria-current="page"],
[data-testid="stSidebarNav"] a[aria-current="page"]:hover {{
  background-color: {palette.ACTIVE} !important;
}}
[data-testid="stSidebarNav"] a[aria-current="page"] span {{
  color: {palette.ACTIVE_TEXT} !important; font-weight: 600;
}}
button[kind="primary"], button[kind="primary"] * {{
  color: {palette.ON_ACCENT} !important;
}}
</style>"""


def apply() -> None:
    """Logo and CSS; call once per page after ``st.set_page_config``."""
    if Path(ICON).exists():
        st.logo(str(ICON), size="large")
    st.markdown(CSS, unsafe_allow_html=True)


def incident_label_markdown(title: str, date: str, status: str, supported: int,
                            refuted: int, open_count: int) -> str:
    """The incident list row with status badges (Streamlit Markdown): colour and mark."""
    status_text = (f":{INCIDENT_STATUS_MARKDOWN[status]}-badge[{status}]"
                   if status in INCIDENT_STATUS_MARKDOWN else status)
    return (f"{_escape(title)} · {date} · {status_text} · :green-badge[✓{supported}] "
            f":red-badge[✗{refuted}] :yellow-badge[?{open_count}]")


def status_cell_style(value: object) -> str:
    """CSS for a table cell holding a hypothesis status (``supported`` or ``✓ supported``)."""
    text = str(value)
    for status, (fill, _border, ink, _mark) in palette.HYPOTHESIS_STYLE.items():
        if text == status or text.endswith(f" {status}"):
            return f"background-color: {fill}; color: {ink}; font-weight: 600"
    return ""


def styled(rows: list[dict], status_columns: tuple[str, ...] = ("статус",)):
    """A DataFrame (Styler) with hypothesis status cells in the status colours."""
    frame = pd.DataFrame(rows)
    columns = [column for column in status_columns if column in frame.columns]
    if not columns or frame.empty:
        return frame
    return frame.style.map(status_cell_style, subset=columns)


def _escape(text: str) -> str:
    """Keep record text literal inside Streamlit Markdown."""
    for char in "\\*_[]`:~#":
        text = text.replace(char, "\\" + char)
    return text
