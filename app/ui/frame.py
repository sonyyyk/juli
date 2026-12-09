"""The JULI window (Home v3): a header on every page — the mark and «JULI», the navigation
Головна · Моніторинг · Пам'ять, and a small gear for the settings (not ready yet).

The header is a keyed container fixed by CSS (``st.container(key=...)`` gives the class
``st-key-<key>``). Every selector on Streamlit internals of the frame is in ``CSS`` here,
so an update of Streamlit has one place to fix. Colours come from ``app.palette``; fonts
are local files served by Streamlit (``app/static``).
"""

import base64
from pathlib import Path

import streamlit as st

from app import palette
from app.config import PROJECT_ROOT
from app.palette import rgba
from app.ui import live

HEADER_HEIGHT = 64
CONTENT_TOP = HEADER_HEIGHT + 24   # the main block's top padding under the header

# (key, title, page file, url path)
NAV_ITEMS = (
    ("home", "Головна", "views/home.py", ""),
    ("monitoring", "Моніторинг", "views/monitoring.py", "monitoring"),
    ("memory", "Пам'ять", "views/memory.py", "memory"),
)
SETTINGS = "Налаштування"
NOT_READY = "з'являться згодом"
ICON = PROJECT_ROOT / "assets" / "icons" / "juli.svg"  # the J mark (docs/design/brand)
ALERT_ICON = PROJECT_ROOT / "assets" / "icons" / "juli-alert.svg"  # an active anomaly
SMALL_ICON = PROJECT_ROOT / "assets" / "icons" / "juli-small.svg"  # the mark below 40 px
LOGO_WIDTH = 46   # px of the header logo
SMALL_BELOW = 40  # px: a narrower logo uses the simplified small mark
ALERT_REFRESH = 10  # seconds, as the pages' live fragments

TEXT, LIVE = palette.TEXT, palette.LIVE
MUTED = palette.MUTED_OPACITY
# A gear drawn with the text colour (an inline SVG: nothing is loaded from the network).
GEAR = (
    f'<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="{TEXT}" '
    'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
    '<circle cx="12" cy="12" r="3.2"/><path d="M12 2.8v2.4M12 18.8v2.4M2.8 12h2.4M18.8 12h2.4'
    'M5.5 5.5l1.7 1.7M16.8 16.8l1.7 1.7M5.5 18.5l1.7-1.7M16.8 7.2l1.7-1.7"/>'
    '<circle cx="12" cy="12" r="6.6"/></svg>')
GEAR_URI = "data:image/svg+xml;base64," + base64.b64encode(
    ('<svg xmlns="http://www.w3.org/2000/svg" ' + GEAR[5:]).encode()).decode()

CSS = f"""<style>
html, body, [data-testid="stApp"] {{ font-family: 'IBM Plex Sans', sans-serif; }}
[data-testid="stApp"] {{ background: {palette.CANVAS}; }}
[data-testid="stHeader"] {{ background: transparent; height: 0; }}
[data-testid="stToolbar"], [data-testid="stDecoration"] {{ display: none; }}
[data-testid="stMainBlockContainer"] {{ padding: {CONTENT_TOP}px 40px 28px; max-width: 1440px; }}
[data-testid="stSidebar"] {{ top: {HEADER_HEIGHT}px; height: calc(100vh - {HEADER_HEIGHT}px); }}
hr {{ border-color: {rgba(palette.SAGE, 0.6)} !important; }}
/* blocks that only carry a <style>: no room in the layout (the style still applies) */
[data-testid="stElementContainer"]:has(> [data-testid="stMarkdown"] style),
[data-testid="stElementContainer"]:has(> .stHtml > style:only-child) {{ display: none; }}

/* the header: mark, name, navigation, gear */
.st-key-juli-nav {{
  position: fixed; left: 0; right: 0; top: 0; height: {HEADER_HEIGHT}px; z-index: 999990;
  background: {palette.BG}; border-bottom: 1px solid {rgba(TEXT, 0.08)};
  padding: 0 28px; gap: 30px; align-items: center; flex-wrap: nowrap;
  justify-content: flex-start;
}}
.st-key-juli-nav > div {{ flex: 0 0 auto !important; width: auto !important;
  min-width: 0 !important; }}
.st-key-juli-nav > div:first-child {{ margin-right: 26px; }}
.st-key-juli-nav [data-testid="stElementContainer"] {{ width: auto !important; }}
.juli-brand {{ display: flex; align-items: center; gap: 12px; }}
.juli-brand img.juli-logo {{ width: {LOGO_WIDTH}px; height: auto; display: block; }}
.juli-brand .juli-word {{ font-family: Unbounded, sans-serif; font-weight: 600; font-size: 21.5px;
  letter-spacing: .04em; color: {TEXT}; }}
.st-key-juli-nav [data-testid="stPageLink"] a {{ background: transparent !important;
  padding: 6px 2px; border-radius: 0; border-bottom: 2px solid transparent; }}
.st-key-juli-nav [data-testid="stPageLink"] a * {{ font-size: 17px !important;
  color: {rgba(TEXT, MUTED["nav"])} !important; }}
.st-key-juli-nav [class*="st-key-nav-active"] a {{ border-bottom-color: {LIVE}; }}
.st-key-juli-nav [class*="st-key-nav-active"] a * {{ color: {LIVE} !important;
  font-weight: 500 !important; }}
.st-key-juli-nav > div:has(.st-key-nav-settings),
.st-key-juli-nav > .st-key-nav-settings {{ margin-left: auto !important; }}
.juli-gear {{ display: flex; width: 32px; height: 32px; align-items: center; justify-content: center;
  opacity: .72; cursor: default; }}
.juli-gear img {{ width: 20px; height: 20px; flex: none; }}
.st-key-nav-settings, .st-key-nav-settings [data-testid="stElementContainer"] {{ min-width: 32px !important; }}

/* type on the canvas */
h1, h2, h3, [data-testid="stHeading"] * {{ color: {TEXT} !important; }}
h1, h2, h3 {{ font-family: Unbounded, sans-serif !important; }}
</style>"""


def apply(current: str, live_logo: bool = True) -> None:
    """Draw the header and the styles; ``current`` is the key of the page shown.

    ``live_logo``: the logo refreshes itself every 10 s (its own fragment). The home page
    passes False: its one live fragment (the memory graph) also sets the logo's state, so
    one refresh every 10 s does both."""
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="juli-nav", horizontal=True):
        if live_logo:
            _logo()
        else:
            st.html(brand_html(live.alert_now()))
        for key, title, page, _ in NAV_ITEMS:
            with st.container(key="nav-active" if key == current else f"nav-{key}"):
                st.page_link(page, label=title)
        with st.container(key="nav-settings"):
            st.html(f'<div class="juli-gear" role="img" aria-label="{SETTINGS}: {NOT_READY}" '
                    f'title="{SETTINGS}: {NOT_READY}"><img src="{GEAR_URI}" alt=""></div>')


@st.fragment(run_every=ALERT_REFRESH)
def _logo() -> None:
    """The mark and the name; while monitoring has an active anomaly, the alert mark."""
    st.html(brand_html(live.alert_now()))


def logo_title(alert: bool) -> str:
    return "JULI: є активна аномалія" if alert else "JULI"


def brand_html(alert: bool) -> str:
    title = logo_title(alert)
    return (f'<div class="juli-brand"><img class="juli-logo" src="{logo_uri(alert)}" '
            f'alt="{title}" title="{title}"><span class="juli-word">JULI</span></div>')


def logo_icon(alert: bool = False, width: int = LOGO_WIDTH) -> Path:
    """The mark for the logo: the alert mark during an anomaly (there is no small alert
    mark, so it is used at every width), else the small mark below ``SMALL_BELOW`` px."""
    if alert:
        return ALERT_ICON
    return SMALL_ICON if width < SMALL_BELOW else ICON


def logo_uri(alert: bool = False, width: int = LOGO_WIDTH) -> str:
    icon = logo_icon(alert, width)
    try:
        return "data:image/svg+xml;base64," + base64.b64encode(icon.read_bytes()).decode()
    except OSError:
        return ""
