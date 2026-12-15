"""The desktop window "JULI" with pywebview (Qt backend).

The only module that imports ``webview``: it shows the start animation (the J
mark, docs/design/brand/juli-start-anim.html), starts the dashboard through
``DashboardServer`` in the background, then hands its URL to the start page.
Closing the window stops the dashboard. A native Qt shell can replace this
module without touching ``server.py`` or the UI.
"""

import base64
from html import escape
import json
from pathlib import Path

from app import palette
from app.config import PROJECT_ROOT
from app.desktop.server import DashboardServer, DashboardStartError

TITLE = "JULI"
APP_ID = "juli"  # = juli.desktop: the dock matches the window to the menu entry
ICONS = PROJECT_ROOT / "assets" / "icons"
ICON_PATH = ICONS / "juli.svg"  # the J mark without a background (docs/design/brand)
WINDOW_ICON_PATH = ICONS / "png" / "juli-256.png"  # transparent, deploy/desktop/render_icons.py
# The start animation, a copy of docs/design/brand/juli-start-anim.html (the reference).
START_ANIMATION_PATH = ICONS / "juli-start-anim.html"
MARK_WIDTH = 320          # px of the mark on the start page
FADE_MS = 350             # the mark fades into the background before the dashboard opens
WINDOW_SIZE = (1400, 900)
MIN_SIZE = (720, 600)   # half of a small screen: the pages stack their columns there

# Plays the reference's renderAt(t) once, from 0 to TOTAL, on requestAnimationFrame, then
# holds the finished mark. juliGo(url) (called by Python once the dashboard is healthy)
# waits for the end, fades the mark out and opens the dashboard. prefers-reduced-motion:
# the finished mark at once and no fade. A timer finishes the animation if the window gets
# no frames (hidden or minimized), so a ready dashboard is never held back.
START_DRIVER = """(function () {
  var done = false, target = null;
  var still = window.matchMedia && matchMedia('(prefers-reduced-motion: reduce)').matches;
  function go() {
    if (still) { location.replace(target); return; }
    document.getElementById('st').classList.add('out');
    setTimeout(function () { location.replace(target); }, %(fade)d);
  }
  function finish() {
    if (done) return;
    done = true; renderAt(TOTAL);
    if (target) go();
  }
  window.juliGo = function (url) { target = url; if (done) go(); return true; };
  if (still) { finish(); return; }
  renderAt(0);
  var start = null;
  function step(now) {
    if (done) return;
    if (start === null) start = now;
    var t = Math.min(now - start, TOTAL);
    renderAt(t);
    if (t < TOTAL) requestAnimationFrame(step); else finish();
  }
  requestAnimationFrame(step);
  setTimeout(finish, TOTAL + 1500);
})();"""


def _between(text: str, start: str, end: str, keep: bool) -> str:
    first = text.index(start)
    last = text.index(end, first) + (len(end) if keep else 0)
    return text[first:last] if keep else text[first + len(start):last]


def start_html(reference: Path = START_ANIMATION_PATH) -> str:
    """The start page: the reference's mark and renderAt script unchanged, full screen on BG,
    the mark in the centre. Without the reference, the static mark."""
    try:
        text = Path(reference).read_text(encoding="utf-8")
        svg = _between(text, "<svg", "</svg>", keep=True)
        script = _between(text, "<script>", "</script>", keep=False)
    except (OSError, ValueError):
        return _page("", _logo_data_uri(ICON_PATH))
    bg = palette.BG
    return (
        '<!DOCTYPE html><html lang="uk"><head><meta charset="utf-8"><title>JULI</title><style>'
        f'html,body{{margin:0;height:100%;background:{bg};overflow:hidden}}'
        f'#st{{position:fixed;inset:0;display:flex;align-items:center;justify-content:center;'
        f'background:{bg};transition:opacity {FADE_MS}ms ease}}#st.out{{opacity:0}}'
        f'#st svg{{width:{MARK_WIDTH}px;height:auto;overflow:visible}}'
        '</style></head><body>'
        f'<div id="st" role="img" aria-label="JULI запускається">{svg}</div>'
        f'<script>{script}</script><script>{START_DRIVER % {"fade": FADE_MS}}</script>'
        '</body></html>')


def _logo_data_uri(icon: Path = ICON_PATH) -> str:
    try:
        encoded = base64.b64encode(Path(icon).read_bytes()).decode()
        return "data:image/svg+xml;base64," + encoded
    except OSError:
        return ""


def _page(body: str, logo: str = "") -> str:
    """A plain page on BG: the mark in the centre, light text below (TEXT 15.9:1,
    GOLD 13.5:1 on BG)."""
    image = (f'<img src="{logo}" width="{MARK_WIDTH}" alt="JULI" '
             'style="display:block;margin:0 auto;height:auto">' if logo else "")
    return (
        f'<html style="height:100%;background:{palette.BG}"><head><meta charset="utf-8">'
        '</head>'
        f'<body style="margin:0;min-height:100%;display:flex;align-items:center;'
        f'justify-content:center;background:{palette.BG};color:{palette.TEXT};'
        f'font-family:\'DejaVu Sans\',sans-serif">'
        f'<div style="max-width:860px;text-align:center;padding:24px">{image}{body}</div>'
        '</body></html>')


LOADING_HTML = start_html()


def error_html(error: DashboardStartError) -> str:
    return _page(
        f'<h2 style="color:{palette.GOLD};margin:24px 0 8px">'
        'JULI не вдалося запустити dashboard</h2>'
        f'<p>{escape(str(error))}</p>'
        f'<pre style="background:{palette.SURFACE2};color:{palette.TEXT};padding:12px;'
        f'text-align:left;white-space:pre-wrap;border-radius:8px">{escape(error.log_tail)}</pre>',
        _logo_data_uri(ICON_PATH))


def open_dashboard(window, url: str) -> None:
    """Hand the URL to the start page (it finishes the animation, then fades over);
    if the page cannot take it, load the dashboard directly."""
    script = (f"typeof window.juliGo === 'function' ? window.juliGo({json.dumps(url)}) "
              ": false")
    try:
        taken = window.evaluate_js(script)
    except Exception:
        taken = False
    if taken is not True:
        window.load_url(url)


def set_desktop_identity(qt_gui=None) -> None:
    """Name the Qt application before pywebview creates it, so GNOME (Wayland
    ``app_id``) shows the JULI icon from ``juli.desktop`` in the dock."""
    if qt_gui is None:
        from qtpy import QtGui as qt_gui
    qt_gui.QGuiApplication.setApplicationName(TITLE)
    qt_gui.QGuiApplication.setApplicationDisplayName(TITLE)
    qt_gui.QGuiApplication.setDesktopFileName(APP_ID)


# A minimized Qt window may keep the page "visible" (document.hidden stays false), so the
# window tells the page itself; the monitoring scene pauses its motion on "minimized".
WINDOW_EVENT_JS = ("window.dispatchEvent(new CustomEvent('juli-window', "
                   "{{detail: '{state}'}}))")


def tell_page_when_minimized(window) -> None:
    events = getattr(window, "events", None)
    for state in ("minimized", "restored"):
        event = getattr(events, state, None)
        if event is None:
            continue
        script = WINDOW_EVENT_JS.format(state=state)

        def notify(script=script) -> None:
            try:
                window.evaluate_js(script)
            except Exception:  # no page yet, or the window is closing: nothing to pause
                pass

        event += notify


def run(server: DashboardServer, webview_module=None, icon: Path = WINDOW_ICON_PATH) -> None:
    """Show the window until it is closed; the dashboard stops with it."""
    if webview_module is None:
        import webview as webview_module
        set_desktop_identity()
    window = webview_module.create_window(TITLE, html=LOADING_HTML, width=WINDOW_SIZE[0],
                                          height=WINDOW_SIZE[1], min_size=MIN_SIZE)
    window.events.closed += server.stop
    tell_page_when_minimized(window)

    def boot() -> None:  # pywebview runs this in a background thread
        try:
            open_dashboard(window, server.start())
        except DashboardStartError as error:
            window.load_html(error_html(error))

    try:
        webview_module.start(boot, gui="qt", icon=str(icon) if Path(icon).exists() else None)
    finally:
        server.stop()
