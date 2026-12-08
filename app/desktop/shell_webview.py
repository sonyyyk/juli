"""The desktop window "JULI" with pywebview (Qt backend).

The only module that imports ``webview``: it shows a start page, starts the
dashboard through ``DashboardServer`` in the background, then loads its URL.
Closing the window stops the dashboard. A native Qt shell can replace this
module without touching ``server.py`` or the UI.
"""

import base64
from html import escape
from pathlib import Path

from app import palette
from app.config import PROJECT_ROOT
from app.desktop.server import DashboardServer, DashboardStartError

TITLE = "JULI"
APP_ID = "juli"  # = juli.desktop: the dock matches the window to the menu entry
ICON_PATH = PROJECT_ROOT / "assets" / "icons" / "juli.svg"  # the one file to replace
WINDOW_SIZE = (1400, 900)
MIN_SIZE = (900, 600)


def _logo_data_uri(icon: Path = ICON_PATH) -> str:
    try:
        encoded = base64.b64encode(Path(icon).read_bytes()).decode()
        return "data:image/svg+xml;base64," + encoded
    except OSError:
        return ""


def _page(body: str) -> str:
    """Sage gradient of the icon behind a light card (text on the gradient itself
    would be < 4.5:1 at its light end)."""
    logo = _logo_data_uri()
    image = f'<img src="{logo}" width="96" height="96" alt="JULI">' if logo else ""
    return (
        f'<html style="height:100%;background:linear-gradient(135deg,'
        f'{palette.SAGE_LIGHT},{palette.SAGE_DARK}) fixed"><head><meta charset="utf-8"></head>'
        f'<body style="margin:0;min-height:100%;display:flex;align-items:center;'
        f'justify-content:center;font-family:\'DejaVu Sans\',sans-serif">'
        f'<div style="background:{palette.PAGE};color:{palette.INK};border-radius:24px;'
        f'padding:36px 48px;max-width:860px;text-align:center;'
        f'box-shadow:0 12px 40px rgba(11,10,7,.25)">{image}{body}</div></body></html>')


LOADING_HTML = _page(
    f'<h2 style="color:{palette.PRIMARY_TEXT};margin:16px 0 8px">JULI запускається…</h2>'
    '<p style="margin:0">Готую dashboard, це займе кілька секунд.</p>')


def error_html(error: DashboardStartError) -> str:
    return _page(
        f'<h2 style="color:{palette.REFUTED_TEXT};margin:16px 0 8px">'
        'JULI не вдалося запустити dashboard</h2>'
        f'<p>{escape(str(error))}</p>'
        f'<pre style="background:{palette.SOFT};color:{palette.INK};padding:12px;'
        f'text-align:left;white-space:pre-wrap;border-radius:8px">{escape(error.log_tail)}</pre>')


def set_desktop_identity(qt_gui=None) -> None:
    """Name the Qt application before pywebview creates it, so GNOME (Wayland
    ``app_id``) shows the JULI icon from ``juli.desktop`` in the dock."""
    if qt_gui is None:
        from qtpy import QtGui as qt_gui
    qt_gui.QGuiApplication.setApplicationName(TITLE)
    qt_gui.QGuiApplication.setApplicationDisplayName(TITLE)
    qt_gui.QGuiApplication.setDesktopFileName(APP_ID)


def run(server: DashboardServer, webview_module=None, icon: Path = ICON_PATH) -> None:
    """Show the window until it is closed; the dashboard stops with it."""
    if webview_module is None:
        import webview as webview_module
        set_desktop_identity()
    window = webview_module.create_window(TITLE, html=LOADING_HTML, width=WINDOW_SIZE[0],
                                          height=WINDOW_SIZE[1], min_size=MIN_SIZE)
    window.events.closed += server.stop

    def boot() -> None:  # pywebview runs this in a background thread
        try:
            window.load_url(server.start())
        except DashboardStartError as error:
            window.load_html(error_html(error))

    try:
        webview_module.start(boot, gui="qt", icon=str(icon) if Path(icon).exists() else None)
    finally:
        server.stop()
