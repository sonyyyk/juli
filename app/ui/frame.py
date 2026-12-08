"""The JULI window (spec v2, "living bloom"): navigation 76 px · canvas · JULI column 420 px.

Streamlit has no right-hand panel, so the navigation and the JULI column are
keyed containers fixed by CSS (``st.container(key=...)`` gives the class
``st-key-<key>``). Every selector on Streamlit internals is in ``CSS`` here,
so an update of Streamlit has one place to fix. Colours come from
``app.palette``; fonts are local files served by Streamlit (``app/static``).
"""

import base64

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
ICON = PROJECT_ROOT / "assets" / "icons" / "juli.svg"  # the one icon file

CREAM, LIME, BROWN = palette.CREAM, palette.LIME, palette.BROWN
MUTED = palette.MUTED_OPACITY

CSS = f"""<style>
html, body, [data-testid="stApp"] {{ font-family: 'IBM Plex Sans', sans-serif; }}
[data-testid="stApp"] {{
  background: radial-gradient(ellipse at 62% 38%, {rgba(*palette.CANVAS_GLOW)} 0%,
              {rgba(palette.CREAM, 0)} 62%), {palette.CANVAS};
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
.st-key-juli-nav img.juli-logo {{ width: 40px; height: 40px; margin: 0 auto 10px; display: block; }}
.st-key-juli-nav [data-testid="stPageLink"] a {{
  flex-direction: column; gap: 4px; padding: 2px 0; background: transparent !important;
  width: {NAV_WIDTH}px; justify-content: center;
}}
.st-key-juli-nav [data-testid="stPageLink"] a *, .st-key-juli-nav .juli-soon {{
  font-size: 10.5px !important; font-weight: 400 !important; line-height: 1.2;
  letter-spacing: -0.01em; white-space: nowrap;
  color: {rgba(CREAM, MUTED["nav"])} !important; text-align: center;
}}
.st-key-juli-nav a::before, .st-key-juli-nav .juli-soon::before {{
  content: ""; display: block; width: 34px; height: 34px; border-radius: 50%; margin: 0 auto;
  background: {rgba(CREAM, 0.16)};
}}
.st-key-juli-nav [class*="st-key-nav-active"] a::before {{ background: {LIME}; }}
.st-key-juli-nav [class*="st-key-nav-active"] a * {{ color: {CREAM} !important; font-weight: 500 !important; }}
.st-key-juli-nav .juli-soon {{ cursor: default; width: {NAV_WIDTH}px; }}
.st-key-juli-nav [data-testid="stElementContainer"], .st-key-juli-nav [class*="st-key-nav-"] {{
  width: {NAV_WIDTH}px !important; align-items: center;
}}
.st-key-juli-nav .juli-soon::before {{ background: none; border: 1.5px dashed {rgba(CREAM, 0.4)}; }}
.st-key-juli-nav > :has(.st-key-nav-settings) {{ margin-top: auto; }}

/* the JULI column: brown, full height, chat inside */
.st-key-juli-column {{
  position: fixed; right: 0; top: 0; bottom: 0; width: {JULI_WIDTH}px; z-index: 999980;
  background: {palette.JULI_COLUMN}; padding: 28px 24px 18px; gap: 10px;
}}
.st-key-juli-column > :has(.st-key-juli-messages) {{ flex: 1 1 auto; min-height: 0; overflow-y: auto; }}
.st-key-juli-messages {{ padding-right: 4px; justify-content: flex-end; min-height: 100%; }}
.juli-name {{ font-family: Unbounded, sans-serif; font-size: 22px; font-weight: 600; color: {CREAM}; }}
.juli-note {{ font-size: 14px; color: {rgba(CREAM, MUTED["juli"])}; }}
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
h1, h2, h3, [data-testid="stHeading"] * {{ color: {CREAM} !important; }}
h1, h2, h3 {{ font-family: Unbounded, sans-serif !important; }}
.juli-status {{ font-size: 15px; color: {CREAM}; display: flex; align-items: center; gap: 10px; }}
.juli-dot {{ width: 9px; height: 9px; border-radius: 50%; background: {LIME};
  box-shadow: 0 0 10px 2px {rgba(LIME, 0.55)}; }}
.juli-dot.off {{ background: transparent; border: 1.5px solid {CREAM}; box-shadow: none; }}
.juli-headline {{ font-family: Unbounded, sans-serif; font-size: 44px; font-weight: 600;
  line-height: 1.15; color: {CREAM}; margin: 18px 0 14px; letter-spacing: -0.01em; }}
.juli-subtitle {{ font-size: 18px; color: {CREAM}; max-width: 34ch; }}
.juli-empty {{ margin-top: auto; }}
.juli-bloom {{ width: 100%; max-width: 560px; height: auto; display: block; margin-left: auto; }}

/* a light "paper" field under graphs and charts drawn for light backgrounds */
.juli-paper {{ background: {palette.PAPER_FIELD}; color: {BROWN}; border-radius: 18px;
  padding: 14px 18px; }}
</style>"""


def apply(current: str) -> None:
    """Draw the navigation and the styles; ``current`` is the key of the page shown."""
    st.markdown(CSS, unsafe_allow_html=True)
    with st.container(key="juli-nav"):
        st.html(f'<img class="juli-logo" src="{logo_uri()}" alt="JULI">')
        for key, title, page, _ in NAV_ITEMS:
            _item(key, title, page, current)
        _item(*SETTINGS, None, current)


def logo_uri() -> str:
    try:
        return "data:image/svg+xml;base64," + base64.b64encode(ICON.read_bytes()).decode()
    except OSError:
        return ""


def _item(key: str, title: str, page: str | None, current: str) -> None:
    state = "active" if key == current else key
    with st.container(key=f"nav-{state}" if state == "active" else f"nav-{key}"):
        if page is None:
            st.html(f'<div class="juli-soon" title="{NOT_READY}">{title}</div>')
        else:
            st.page_link(page, label=title)
