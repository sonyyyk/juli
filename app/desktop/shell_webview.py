"""The desktop window "JULI" with pywebview (Qt backend).

The only module that imports ``webview``: it shows a start page, starts the
dashboard through ``DashboardServer`` in the background, then loads its URL.
Closing the window stops the dashboard. A native Qt shell can replace this
module without touching ``server.py`` or the UI.
"""

from html import escape
from pathlib import Path

from app.config import PROJECT_ROOT
from app.desktop.server import DashboardServer, DashboardStartError

TITLE = "JULI"
APP_ID = "juli"  # = juli.desktop: the dock matches the window to the menu entry
ICON_PATH = PROJECT_ROOT / "assets" / "icons" / "juli.svg"  # the one file to replace
WINDOW_SIZE = (1400, 900)
MIN_SIZE = (900, 600)

PAGE_STYLE = ("font-family:'DejaVu Sans',sans-serif;display:flex;align-items:center;"
              "justify-content:center;height:100vh;margin:0;background:#fafafa;color:#333")
LOADING_HTML = (f'<html><body style="{PAGE_STYLE}"><div style="text-align:center">'
                '<div style="font-size:64px">🌼</div><h2>JULI запускається…</h2>'
                '<p>Готую dashboard, це займе кілька секунд.</p></div></body></html>')


def error_html(error: DashboardStartError) -> str:
    return (f'<html><body style="{PAGE_STYLE}"><div style="max-width:900px">'
            f'<h2>JULI не вдалося запустити dashboard</h2><p>{escape(str(error))}</p>'
            f'<pre style="background:#eee;padding:12px;white-space:pre-wrap">'
            f'{escape(error.log_tail)}</pre></div></body></html>')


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
