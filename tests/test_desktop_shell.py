"""The JULI window (pywebview shell), the single instance lock and desktop files."""

import os
from pathlib import Path
import shutil
import subprocess
import threading
from types import SimpleNamespace

import pytest

from app.desktop import __main__ as desktop_main
from app.desktop import shell_webview
from app.desktop.server import DashboardStartError

PROJECT = Path(__file__).resolve().parent.parent


class Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def fire(self):
        for handler in self.handlers:
            handler()


class FakeWebview:
    """Records what the shell does; ``start`` runs the boot function, then
    "closes" the window."""

    def __init__(self):
        self.created, self.loaded, self.started = None, [], None
        self.scripts = []
        self.window = SimpleNamespace(events=SimpleNamespace(closed=Event(), minimized=Event(),
                                                             restored=Event()),
                                      load_url=lambda url: self.loaded.append(("url", url)),
                                      load_html=lambda html: self.loaded.append(("html", html)),
                                      evaluate_js=self.scripts.append)

    def create_window(self, title, **kwargs):
        self.created = (title, kwargs)
        return self.window

    def start(self, func, **kwargs):
        self.started = kwargs
        thread = threading.Thread(target=func)
        thread.start()
        thread.join()
        self.window.events.closed.fire()  # the user closes the window


class FakeServer:
    def __init__(self, fail=False):
        self.fail, self.stops = fail, 0

    def start(self):
        if self.fail:
            raise DashboardStartError("the dashboard exited with code 1; log: x", "Traceback <b>")
        return "http://127.0.0.1:5555/"

    def stop(self):
        self.stops += 1


def test_minimizing_the_window_tells_the_page():
    webview = FakeWebview()
    shell_webview.run(FakeServer(), webview_module=webview)
    webview.window.events.minimized.fire()
    webview.window.events.restored.fire()
    assert webview.scripts == [
        "window.dispatchEvent(new CustomEvent('juli-window', {detail: 'minimized'}))",
        "window.dispatchEvent(new CustomEvent('juli-window', {detail: 'restored'}))"]


def test_window_shows_the_start_page_then_the_dashboard_and_closing_stops_it():
    webview, server = FakeWebview(), FakeServer()

    shell_webview.run(server, webview_module=webview)

    title, options = webview.created
    assert title == "JULI"
    assert "JULI запускається" in options["html"]
    assert (options["width"], options["height"], options["min_size"]) == (1400, 900, (900, 600))
    assert webview.loaded == [("url", "http://127.0.0.1:5555/")]
    assert webview.started["gui"] == "qt"
    assert webview.started["icon"] == str(shell_webview.ICON_PATH)
    assert server.stops >= 1  # closed event (and the final stop)


def test_a_failed_start_shows_an_error_page_with_escaped_log():
    webview = FakeWebview()

    shell_webview.run(FakeServer(fail=True), webview_module=webview)

    kind, html = webview.loaded[0]
    assert kind == "html" and "не вдалося запустити" in html
    assert "Traceback &lt;b&gt;" in html


def test_missing_icon_is_not_passed(tmp_path):
    webview = FakeWebview()
    shell_webview.run(FakeServer(), webview_module=webview, icon=tmp_path / "none.svg")
    assert webview.started["icon"] is None


def test_desktop_identity_names_the_qt_application():
    calls = {}
    gui = SimpleNamespace(QGuiApplication=SimpleNamespace(
        setApplicationName=lambda name: calls.setdefault("name", name),
        setApplicationDisplayName=lambda name: calls.setdefault("display", name),
        setDesktopFileName=lambda name: calls.setdefault("desktop", name)))

    shell_webview.set_desktop_identity(gui)

    assert calls == {"name": "JULI", "display": "JULI", "desktop": "juli"}


def test_the_real_qt_binding_accepts_the_identity():
    pytest.importorskip("PySide6")
    shell_webview.set_desktop_identity()
    from qtpy.QtGui import QGuiApplication
    assert QGuiApplication.desktopFileName() == "juli"


def test_only_one_instance_holds_the_lock(tmp_path):
    path = tmp_path / "run" / "juli-desktop.lock"
    first = desktop_main.acquire_single_instance(path)
    assert first is not None
    assert desktop_main.acquire_single_instance(path) is None
    first.close()
    again = desktop_main.acquire_single_instance(path)
    assert again is not None
    again.close()


def test_second_instance_exits_with_a_message(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("XDG_RUNTIME_DIR", str(tmp_path))
    monkeypatch.setattr(desktop_main, "_notify", lambda text: None)
    held = desktop_main.acquire_single_instance()
    try:
        assert desktop_main.main() == 1
    finally:
        held.close()
    assert "already open" in capsys.readouterr().err


def test_the_icon_is_one_replaceable_svg_file():
    icon = PROJECT / "assets" / "icons" / "juli.svg"
    import xml.etree.ElementTree as ET
    root = ET.parse(icon).getroot()  # any valid SVG file, with or without <?xml ...?>
    assert root.tag.endswith("svg")
    assert not any(el.tag.split("}")[-1] in ("script", "foreignObject") for el in root.iter())
    template = (PROJECT / "deploy" / "desktop" / "juli.desktop.in").read_text()
    assert "Icon=@PROJECT@/assets/icons/juli.svg" in template
    assert shell_webview.ICON_PATH == icon


def test_install_and_uninstall_touch_only_the_given_home(tmp_path):
    env = {**os.environ, "HOME": str(tmp_path), "XDG_DATA_HOME": str(tmp_path / "data")}
    script = PROJECT / "deploy" / "desktop"

    done = subprocess.run([str(script / "install.sh")], env=env, capture_output=True, text=True,
                          timeout=60)

    assert done.returncode == 0, done.stderr
    entry = tmp_path / "data" / "applications" / "juli.desktop"
    text = entry.read_text()
    assert f"Exec={PROJECT}/.venv/bin/python -m app.desktop" in text
    assert f"Icon={PROJECT}/assets/icons/juli.svg" in text and "@PROJECT@" not in text
    if shutil.which("desktop-file-validate"):
        assert subprocess.run(["desktop-file-validate", str(entry)]).returncode == 0

    undone = subprocess.run([str(script / "uninstall.sh")], env=env, capture_output=True,
                            text=True, timeout=60)
    assert undone.returncode == 0 and not entry.exists()
