"""The JULI window (spec v2, "living bloom"): navigation 76 px · canvas · JULI column 420 px.

Streamlit has no right-hand panel, so the navigation and the JULI column are
keyed containers fixed by CSS (``st.container(key=...)`` gives the class
``st-key-<key>``). Every selector on Streamlit internals is in ``CSS`` here,
so an update of Streamlit has one place to fix. Colours come from
``app.palette``; fonts are local files served by Streamlit (``app/static``).
"""

import base64
from pathlib import Path

import streamlit as st

from app import palette
from app.config import PROJECT_ROOT
from app.palette import rgba

NAV_WIDTH, JULI_WIDTH = 76, 420

# (key, title, page file or None for a section that is not ready yet, url path)
NAV_ITEMS = (
    ("home", "Головна", "pages/home.py", ""),
    ("cases", "Справи", None, None),
    ("memory", "Пам'ять", "pages/memory.py", "memory"),
    ("monitoring", "Моніторинг", "pages/monitoring.py", "monitoring"),
)
SETTINGS = ("settings", "Налаштування")
NOT_READY = "З'явиться згодом"
ICON = PROJECT_ROOT / "assets" / "icons" / "juli.svg"  # the J mark (docs/design/brand)
ALERT_ICON = PROJECT_ROOT / "assets" / "icons" / "juli-alert.svg"  # an active anomaly
SMALL_ICON = PROJECT_ROOT / "assets" / "icons" / "juli-small.svg"  # the mark below 40 px
LOGO_WIDTH = 46   # px of the navigation logo
SMALL_BELOW = 40  # px: a narrower logo uses the simplified small mark
ALERT_REFRESH = 10  # seconds, as the pages' live fragments

TEXT, LIVE, INK = palette.TEXT, palette.LIVE, palette.INK
MUTED = palette.MUTED_OPACITY

CSS = f"""<style>
html, body, [data-testid="stApp"] {{ font-family: 'IBM Plex Sans', sans-serif; }}
[data-testid="stApp"] {{
  background: radial-gradient(ellipse at 62% 38%, {rgba(*palette.CANVAS_GLOW)} 0%,
              {rgba(palette.TEXT, 0)} 62%), {palette.CANVAS};
}}
[data-testid="stHeader"] {{ background: transparent; }}
[data-testid="stToolbar"], [data-testid="stDecoration"] {{ display: none; }}
[data-testid="stAppViewContainer"] {{ padding-left: {NAV_WIDTH}px; }}
[data-testid="stAppViewContainer"]:has(.st-key-juli-column) [data-testid="stMain"] {{
  margin-right: {JULI_WIDTH}px; max-width: calc(100vw - {NAV_WIDTH + JULI_WIDTH}px);
}}
[data-testid="stMainBlockContainer"] {{ padding: 40px 48px 32px; max-width: 1180px; }}
hr {{ border-color: {rgba(palette.SAGE, 0.6)} !important; }}

/* navigation: a narrow wine strip with circles */
.st-key-juli-nav {{
  position: fixed; left: 0; top: 0; bottom: 0; width: {NAV_WIDTH}px; z-index: 999990;
  background: {palette.NAV}; padding: 18px 0 20px; gap: 14px; align-items: center;
}}
.st-key-juli-nav img.juli-logo {{ width: {LOGO_WIDTH}px; height: auto; margin: 0 auto 10px; display: block; }}
.st-key-juli-nav [data-testid="stPageLink"] a {{
  flex-direction: column; gap: 4px; padding: 2px 0; background: transparent !important;
  width: {NAV_WIDTH}px; justify-content: center;
}}
.st-key-juli-nav [data-testid="stPageLink"] a *, .st-key-juli-nav .juli-soon {{
  font-size: 10.5px !important; font-weight: 400 !important; line-height: 1.2;
  letter-spacing: -0.01em; white-space: nowrap;
  color: {rgba(TEXT, MUTED["nav"])} !important; text-align: center;
}}
.st-key-juli-nav a::before, .st-key-juli-nav .juli-soon::before {{
  content: ""; display: block; width: 34px; height: 34px; border-radius: 50%; margin: 0 auto;
  background: {rgba(TEXT, 0.16)};
}}
.st-key-juli-nav [class*="st-key-nav-active"] a::before {{ background: {LIVE}; }}
.st-key-juli-nav [class*="st-key-nav-active"] a * {{ color: {TEXT} !important; font-weight: 500 !important; }}
.st-key-juli-nav .juli-soon {{ cursor: default; width: {NAV_WIDTH}px; }}
.st-key-juli-nav [data-testid="stElementContainer"], .st-key-juli-nav [class*="st-key-nav-"] {{
  width: {NAV_WIDTH}px !important; align-items: center;
}}
.st-key-juli-nav .juli-soon::before {{ background: none; border: 1.5px dashed {rgba(TEXT, 0.4)}; }}
.st-key-juli-nav > :has(.st-key-nav-settings) {{ margin-top: auto; }}

/* the JULI column: brown, full height, chat inside */
.st-key-juli-column {{
  position: fixed; right: 0; top: 0; bottom: 0; width: {JULI_WIDTH}px; z-index: 999980;
  background: {palette.JULI_COLUMN}; padding: 28px 24px 18px; gap: 10px;
}}
.st-key-juli-column > :has(.st-key-juli-messages) {{ flex: 1 1 auto; min-height: 0; overflow-y: auto; }}
.st-key-juli-messages {{ padding-right: 4px; justify-content: flex-end; min-height: 100%; }}
.juli-name {{ font-family: Unbounded, sans-serif; font-size: 22px; font-weight: 600; color: {TEXT}; }}
.juli-note {{ font-size: 14px; color: {rgba(TEXT, MUTED["juli"])}; }}
[data-testid="stChatMessageAvatarUser"], [data-testid="stChatMessageAvatarAssistant"] {{
  display: none;
}}
[data-testid="stChatMessage"] {{
  background: transparent; padding: 4px 0; font-size: 15.5px; line-height: 1.5;
}}
[data-testid="stChatMessage"]:has([data-testid="stChatMessageAvatarUser"]) {{
  background: {rgba(*palette.USER_BUBBLE)}; border-radius: 16px; padding: 10px 14px;
  margin-left: 56px; flex-direction: row-reverse;
}}

/* type on the canvas */
h1, h2, h3, [data-testid="stHeading"] * {{ color: {TEXT} !important; }}
h1, h2, h3 {{ font-family: Unbounded, sans-serif !important; }}
.juli-status {{ font-size: 15px; color: {TEXT}; display: flex; align-items: center; gap: 10px; }}
.juli-dot {{ width: 9px; height: 9px; border-radius: 50%; background: {LIVE};
  box-shadow: 0 0 10px 2px {rgba(LIVE, 0.55)}; }}
.juli-dot.off {{ background: transparent; border: 1.5px solid {TEXT}; box-shadow: none; }}
.juli-headline {{ font-family: Unbounded, sans-serif; font-size: 44px; font-weight: 600;
  line-height: 1.15; color: {TEXT}; margin: 18px 0 14px; letter-spacing: -0.01em; }}
.juli-subtitle {{ font-size: 18px; color: {TEXT}; max-width: 34ch; }}
.juli-empty {{ margin-top: auto; }}
.juli-bloom {{ width: 100%; max-width: 560px; height: auto; display: block; margin-left: auto; }}

/* a light "paper" field under graphs and charts drawn for light backgrounds */
.juli-paper {{ background: {palette.PAPER_FIELD}; color: {INK}; border-radius: 18px;
  padding: 14px 18px; }}
</style>"""


def apply(current: str) -> None:
    """Draw the navigation and the styles; ``current`` is the key of the page shown."""
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="juli-nav"):
        _logo()
        for key, title, page, _ in NAV_ITEMS:
            _item(key, title, page, current)
        _item(*SETTINGS, None, current)


@st.fragment(run_every=ALERT_REFRESH)
def _logo() -> None:
    """The mark; while monitoring has an active anomaly, the alert mark (golden outer line)."""
    alert = _alert_now()
    title = "JULI: є активна аномалія" if alert else "JULI"
    st.html(f'<img class="juli-logo" src="{logo_uri(alert)}" alt="{title}" title="{title}">')


@st.cache_data(ttl=ALERT_REFRESH, show_spinner=False)
def _alert_now() -> bool:
    from app.monitoring.analysis_service import run_monitoring_cycle
    from app.ui.headline import active_anomaly
    try:
        return active_anomaly(run_monitoring_cycle())
    except Exception:  # no data or a broken database: the ordinary mark
        return False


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


def _item(key: str, title: str, page: str | None, current: str) -> None:
    state = "active" if key == current else key
    with st.container(key=f"nav-{state}" if state == "active" else f"nav-{key}"):
        if page is None:
            st.html(f'<div class="juli-soon" title="{NOT_READY}">{title}</div>')
        else:
            st.page_link(page, label=title)
