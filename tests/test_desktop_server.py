"""``DashboardServer`` (desktop app): start, health, stop of the whole group."""

import os
from pathlib import Path
import signal
import stat
import socket
import sys
import time

import pytest

from app.desktop import server as server_module
from app.desktop.server import DashboardServer, DashboardStartError, free_port

FAKE = '''
import http.server, os, subprocess, sys
port, child_file = int(sys.argv[1]), sys.argv[2]
mode = sys.argv[3] if len(sys.argv) > 3 else "ok"
child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])
open(child_file, "w").write(str(child.pid))
print("fake dashboard on", port, flush=True)
if mode == "crash":
    sys.exit(3)
class Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = b"ok" if mode == "ok" else b"starting"
        self.send_response(200); self.end_headers(); self.wfile.write(body)
    def log_message(self, *args):
        pass
http.server.HTTPServer(("127.0.0.1", port), Health).serve_forever()
'''


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    try:  # a zombie is not alive
        return Path(f"/proc/{pid}/stat").read_text().split()[2] != "Z"
    except OSError:
        return False


@pytest.fixture
def fake(tmp_path):
    script = tmp_path / "fake_dashboard.py"
    script.write_text(FAKE)
    child_file = tmp_path / "child.pid"

    def make(mode="ok", **kwargs):
        return DashboardServer(
            command=lambda port: [sys.executable, str(script), str(port), str(child_file), mode],
            cwd=tmp_path, log_dir=tmp_path / "state", **kwargs)

    make.child_pid = lambda: int(child_file.read_text())
    return make


def test_start_returns_a_local_url_once_healthy_and_stop_kills_the_group(fake):
    server = fake()

    url = server.start()

    assert url == f"http://127.0.0.1:{server.port}/"
    leader, child = server.process.pid, fake.child_pid()
    assert alive(leader) and alive(child)
    assert "fake dashboard on" in server.log_path.read_text()
    server.stop()
    for _ in range(50):
        if not alive(child):
            break
        time.sleep(0.05)
    assert not alive(leader) and not alive(child)
    assert server.process is None
    server.stop()  # idempotent


def test_the_port_is_bound_to_localhost_only(fake):
    server = fake()
    server.start()
    try:
        with socket.create_connection(("127.0.0.1", server.port), timeout=2):
            pass
        assert server_module.HOST == "127.0.0.1"
    finally:
        server.stop()


def test_a_dashboard_that_never_gets_healthy_times_out_and_is_cleaned_up(fake):
    server = fake(mode="starting", start_timeout=1.5)

    with pytest.raises(DashboardStartError, match="did not answer within 1.5 s") as error:
        server.start()

    assert "fake dashboard on" in error.value.log_tail
    assert server.process is None
    time.sleep(0.2)
    assert not alive(fake.child_pid())


def test_a_crashing_dashboard_reports_its_exit_code(fake):
    with pytest.raises(DashboardStartError, match="exited with code 3"):
        fake(mode="crash", start_timeout=10).start()


def test_sigterm_is_followed_by_sigkill(fake, monkeypatch):
    server = fake(stop_timeout=0.5)
    server.start()
    sent = []
    real_killpg = os.killpg

    def killpg(group, sig):
        sent.append(sig)
        if sig != signal.SIGTERM:  # ignore SIGTERM to force the second step
            real_killpg(group, sig)

    monkeypatch.setattr(server_module.os, "killpg", killpg)
    server.stop()

    assert sent[:2] == [signal.SIGTERM, signal.SIGKILL]


def test_signal_handlers_stop_the_dashboard(fake, monkeypatch):
    server = fake()
    installed = {}
    monkeypatch.setattr(server_module.signal, "signal",
                        lambda signum, handler: installed.setdefault(signum, handler))
    server_module.install_signal_handlers(server)
    server.start()

    with pytest.raises(SystemExit) as exit_info:
        installed[signal.SIGTERM](signal.SIGTERM, None)

    assert exit_info.value.code == 128 + signal.SIGTERM
    assert server.process is None
    assert set(installed) == {signal.SIGINT, signal.SIGTERM, signal.SIGHUP}


def test_streamlit_command_and_state_dir(monkeypatch, tmp_path):
    command = server_module.streamlit_command(8765)
    assert command[:5] == [sys.executable, "-m", "streamlit", "run", "app/dashboard.py"]
    joined = " ".join(command)
    for flag in ("--server.address 127.0.0.1", "--server.port 8765",
                 "--server.headless true", "--browser.gatherUsageStats false",
                 "--client.toolbarMode minimal"):
        assert flag in joined
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path))
    assert server_module.state_dir() == tmp_path / "juli"
    assert 1024 < free_port() < 65536


def test_url_before_start_is_an_error(fake):
    with pytest.raises(RuntimeError, match="not started"):
        fake().url


def test_a_large_log_is_rotated(fake):
    server = fake()
    server.log_path.parent.mkdir(parents=True)
    server.log_path.write_bytes(b"x" * (server_module.LOG_MAX_BYTES + 1))
    server.start()
    server.stop()

    assert (server.log_path.parent / "desktop.log.1").exists()
    assert server.log_path.stat().st_size < server_module.LOG_MAX_BYTES


def test_a_new_log_folder_is_private_and_an_existing_one_is_left(fake, tmp_path):
    previous = os.umask(0o022)
    try:
        server = fake()  # log_dir = tmp_path / "state", not created yet
        server.start()
        server.stop()
        assert stat.S_IMODE((tmp_path / "state").stat().st_mode) == 0o700

        (tmp_path / "state").chmod(0o755)
        server = fake()
        server.start()
        server.stop()
        assert stat.S_IMODE((tmp_path / "state").stat().st_mode) == 0o755
    finally:
        os.umask(previous)
