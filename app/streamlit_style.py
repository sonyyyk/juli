"""JULI look for the Streamlit pages: what the theme in ``.streamlit/config.toml``
cannot express (logo, headings, the active menu item, status colours in tables
and in the incident list). Colours come from ``app.palette``."""

from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from app import palette
from app.config import PROJECT_ROOT

ICON = PROJECT_ROOT / "assets" / "icons" / "juli.svg"
FAVICON = PROJECT_ROOT / "assets" / "icons" / "juli-small.svg"  # 16 px: the small mark

# Streamlit Markdown badge colours, mapped to palette colours in config.toml
# (badge = {colour}BackgroundColor fill with {colour}TextColor text).
STATUS_MARKDOWN = {"supported": "green", "refuted": "red", "testing": "yellow"}
INCIDENT_STATUS_MARKDOWN = {"resolved": "blue"}  # blue = palette.RESOLVED

# What the window frame (app/ui/frame.py) does not cover: text on primary buttons
# (the primary colour is the light GOLD, so the text is BG).
CSS = f"""<style>
button[kind="primary"], button[kind="primary"] * {{
  color: {palette.BG} !important;
}}
</style>"""


def apply() -> None:
    """Page CSS; call once per page after ``st.set_page_config``."""
    st.markdown(CSS, unsafe_allow_html=True)


def usage_chart(frame: pd.DataFrame, x: str = "timestamp") -> alt.Chart:
    """Line chart of usage series (columns named as in ``palette.CHART_SERIES``):
    each series has its own colour, and RAM is dashed so it stays apart from Disk."""
    series = [name for name in palette.CHART_SERIES if name in frame.columns]
    long = frame.melt(id_vars=[x], value_vars=series, var_name="series", value_name="%")
    moment = pd.to_datetime(long[x], utc=True, errors="coerce")
    long["time"] = moment.dt.strftime("%m-%d %H:%M:%S").fillna(long[x].astype(str))
    colours, dashes, widths = zip(*(palette.CHART_SERIES[name] for name in series))
    legend = alt.Legend(title=None, orient="bottom", symbolStrokeWidth=2.5, symbolSize=300)
    return alt.Chart(long).mark_line().encode(
        # one step per snapshot, in order (as st.line_chart drew it): gaps in time stay compact
        x=alt.X("time:O", sort=None, title=None,
                axis=alt.Axis(labelAngle=-90, labelOverlap=True, labelLimit=160)),
        y=alt.Y("%:Q", scale=alt.Scale(domain=[0, 100])),
        color=alt.Color("series:N", sort=series, legend=legend,
                        scale=alt.Scale(domain=series, range=list(colours))),
        strokeDash=alt.StrokeDash("series:N", sort=series, legend=legend,
                                  scale=alt.Scale(domain=series, range=list(dashes))),
        strokeWidth=alt.StrokeWidth("series:N", legend=None,
                                    scale=alt.Scale(domain=series, range=list(widths))),
        tooltip=[x, "series:N", alt.Tooltip("%:Q", format=".1f")],
    ).properties(height=360).configure(
        # drawn on a light "paper" field: the series colours are dark (>= 3:1 on the paper)
        background=palette.PAPER_FIELD, padding=16,
    ).configure_axis(
        labelColor=palette.INK, titleColor=palette.INK, gridColor=palette.SOFT,
        domainColor=palette.BORDER, tickColor=palette.BORDER,
        labelFont="IBM Plex Sans", titleFont="IBM Plex Sans",
    ).configure_legend(labelColor=palette.INK, labelFont="IBM Plex Sans",
    ).configure_view(stroke=None)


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
