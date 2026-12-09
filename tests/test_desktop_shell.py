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
        self.scripts, self.page_takes_url = [], False
        self.window = SimpleNamespace(events=SimpleNamespace(closed=Event(), minimized=Event(),
                                                             restored=Event()),
                                      load_url=lambda url: self.loaded.append(("url", url)),
                                      load_html=lambda html: self.loaded.append(("html", html)),
                                      evaluate_js=self.evaluate_js)

    def evaluate_js(self, script):
        self.scripts.append(script)
        return self.page_takes_url if "juliGo" in script else None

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
    assert [s for s in webview.scripts if "juliGo" not in s] == [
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
    assert webview.started["icon"] == str(shell_webview.WINDOW_ICON_PATH)
    assert server.stops >= 1  # closed event (and the final stop)


def test_the_start_page_takes_the_url_and_fades_over_itself():
    webview = FakeWebview()
    webview.page_takes_url = True

    shell_webview.run(FakeServer(), webview_module=webview)

    assert webview.loaded == []  # the page opens the dashboard after its animation
    assert any('window.juliGo("http://127.0.0.1:5555/")' in s for s in webview.scripts)


def test_the_start_page_plays_the_reference_once():
    reference = (PROJECT / "docs" / "design" / "brand" / "juli-start-anim.html").read_text()
    assert shell_webview.START_ANIMATION_PATH.read_text() == reference  # the copy is exact
    html = shell_webview.LOADING_HTML
    script = reference.split("<script>")[1].split("</script>")[0]
    svg = reference[reference.index("<svg"):reference.index("</svg>") + 6]
    assert script in html and svg in html  # the reference's mark and renderAt, unchanged
    driver = shell_webview.START_DRIVER
    assert "requestAnimationFrame(step)" in driver and "renderAt(0)" in driver
    assert "renderAt(TOTAL)" in driver and "prefers-reduced-motion: reduce" in driver
    assert "setInterval" not in driver and "loop" not in driver  # once, then the mark stays
    assert "background:#0E0909" in html and "justify-content:center" in html


def test_a_page_without_the_animation_still_opens_the_dashboard(tmp_path):
    html = shell_webview.start_html(tmp_path / "missing.html")
    assert "juliGo" not in html and "data:image/svg+xml;base64," in html


def test_a_failed_start_shows_an_error_page_with_escaped_log():
    webview = FakeWebview()

    shell_webview.run(FakeServer(fail=True), webview_module=webview)

    kind, html = webview.loaded[0]
    assert kind == "html" and "не вдалося запустити" in html
    assert "Traceback &lt;b&gt;" in html


def test_the_window_icon_is_a_transparent_png_of_the_mark():
    from PIL import Image
    image = Image.open(shell_webview.WINDOW_ICON_PATH)
    assert image.mode == "RGBA" and image.size == (256, 256)
    assert image.getpixel((0, 0))[3] == 0  # no background
    left, top, right, bottom = image.getchannel("A").getbbox()  # the mark fills the square
    assert max(right - left, bottom - top) >= 0.95 * 256      # a thin margin (1.5 %)
    assert min(left, top, 256 - right, 256 - bottom) >= 1
    assert abs(left - (256 - right)) <= 2 and abs(top - (256 - bottom)) <= 2  # centred


@pytest.mark.parametrize("size", [16, 24, 32, 48, 64, 128, 256, 512])
def test_png_icons_come_from_the_small_mark_up_to_32_px(size, tmp_path):
    pytest.importorskip("PySide6")
    import sys
    from PIL import Image
    sys.path.insert(0, str(PROJECT / "deploy" / "desktop"))
    import render_icons
    source = render_icons.source_for(size)
    assert source.name == ("juli-small.svg" if size <= 32 else "juli.svg")
    fresh = tmp_path / "fresh.png"
    assert render_icons.render_image(source, size).save(str(fresh), "PNG")
    committed = Image.open(PROJECT / "assets" / "icons" / "png" / f"juli-{size}.png")
    assert committed.mode == "RGBA" and committed.size == (size, size)
    assert committed.getpixel((0, 0))[3] == 0  # transparent
    assert Image.open(fresh).convert("RGBA").tobytes() == committed.tobytes()  # up to date


def test_the_scalable_icon_is_the_mark_with_a_tight_square_view_box():
    pytest.importorskip("PySide6")
    import re
    import sys
    sys.path.insert(0, str(PROJECT / "deploy" / "desktop"))
    import render_icons
    icons = PROJECT / "assets" / "icons"
    tight = (icons / "juli-icon.svg").read_text()
    strip = lambda text: re.sub(r'viewBox="[^"]*"', "", text)
    assert strip(tight) == strip((icons / "juli.svg").read_text())  # the design is untouched
    x, y, width, height = map(float, re.search(r'viewBox="([^"]*)"', tight).group(1).split())
    assert width == height
    bounds = render_icons.drawn_bounds(icons / "juli.svg")
    assert max(bounds.width(), bounds.height()) / width >= 0.96
    assert x < bounds.left() and bounds.right() < x + width
    assert y < bounds.top() and bounds.bottom() < y + height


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
    assert "\nIcon=juli\n" in template  # from the hicolor theme (install.sh)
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
    assert "\nIcon=juli\n" in text and "@PROJECT@" not in text
    icons = tmp_path / "data" / "icons" / "hicolor"
    for size in (16, 24, 32, 48, 64, 128, 256, 512):
        assert (icons / f"{size}x{size}" / "apps" / "juli.png").read_bytes() == (
            PROJECT / "assets" / "icons" / "png" / f"juli-{size}.png").read_bytes()
    assert (icons / "scalable" / "apps" / "juli.svg").read_bytes() == (
        PROJECT / "assets" / "icons" / "juli-icon.svg").read_bytes()
    if shutil.which("desktop-file-validate"):
        assert subprocess.run(["desktop-file-validate", str(entry)]).returncode == 0

    undone = subprocess.run([str(script / "uninstall.sh")], env=env, capture_output=True,
                            text=True, timeout=60)
    assert undone.returncode == 0 and not entry.exists()
    assert not list(icons.rglob("juli.*"))
