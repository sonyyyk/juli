"""The dashboard as a background process for the desktop app (no GUI imports).

``DashboardServer`` starts Streamlit on a free port bound to 127.0.0.1 only,
waits until its health endpoint answers, and stops it together with every
child process (its own process group). The desktop window only needs
``url``, ``start()`` and ``stop()``, so a later native Qt shell can reuse it.
"""

import atexit
from collections.abc import Callable, Sequence
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

from app.config import PROJECT_ROOT
from app.core.files import make_private_dirs

HOST = "127.0.0.1"
HEALTH_PATH = "/_stcore/health"
START_TIMEOUT_SECONDS = 30.0
STOP_TIMEOUT_SECONDS = 5.0
LOG_MAX_BYTES = 1_000_000


class DashboardStartError(RuntimeError):
    """The dashboard did not become healthy in time; ``log_tail`` says why."""

    def __init__(self, message: str, log_tail: str = "") -> None:
        super().__init__(message)
        self.log_tail = log_tail


def state_dir() -> Path:
    """``$XDG_STATE_HOME/juli`` (default ``~/.local/state/juli``)."""
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "juli"


def free_port(host: str = HOST) -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind((host, 0))
        return probe.getsockname()[1]


def streamlit_command(port: int, page: str = "app/dashboard.py") -> list[str]:
    return [
        sys.executable, "-m", "streamlit", "run", page,
        "--server.headless", "true",
        "--server.address", HOST,
        "--server.port", str(port),
        "--server.runOnSave", "false",
        "--browser.gatherUsageStats", "false",
        "--client.toolbarMode", "minimal",
        # Colours: .streamlit/config.toml in the repository root (cwd), the JULI theme.
    ]


class DashboardServer:
    """Starts and stops the dashboard process; safe to stop more than once."""

    def __init__(
        self,
        command: Callable[[int], Sequence[str]] = streamlit_command,
        cwd: Path = PROJECT_ROOT,
        log_dir: Path | None = None,
        start_timeout: float = START_TIMEOUT_SECONDS,
        stop_timeout: float = STOP_TIMEOUT_SECONDS,
    ) -> None:
        self._command = command
        self._cwd = Path(cwd)
        self.log_path = (log_dir or state_dir()) / "desktop.log"
        self._start_timeout = start_timeout
        self._stop_timeout = stop_timeout
        self.port: int | None = None
        self.process: subprocess.Popen | None = None
        self._log = None

    @property
    def url(self) -> str:
        if self.port is None:
            raise RuntimeError("the dashboard is not started")
        return f"http://{HOST}:{self.port}/"

    def start(self) -> str:
        """Start the dashboard and return its URL once it is healthy."""
        if self.process is not None:
            return self.url
        self.port = free_port()
        self._rotate_log()
        make_private_dirs(self.log_path.parent)  # 0700 if new; an existing folder stays
        self._log = open(self.log_path, "ab")
        self._log.write(f"\n--- start {time.strftime('%Y-%m-%d %H:%M:%S')} port {self.port}"
                        f" ---\n".encode())
        self._log.flush()
        self.process = subprocess.Popen(
            list(self._command(self.port)), cwd=self._cwd, stdin=subprocess.DEVNULL,
            stdout=self._log, stderr=subprocess.STDOUT,
            start_new_session=True,  # own process group: stop() reaches every child
        )
        atexit.register(self.stop)
        deadline = time.monotonic() + self._start_timeout
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                break
            if self._healthy():
                return self.url
            time.sleep(0.2)
        exited = self.process.poll()
        self.stop()
        reason = (f"exited with code {exited}" if exited is not None
                  else f"did not answer within {self._start_timeout:g} s")
        raise DashboardStartError(f"the dashboard {reason}; log: {self.log_path}",
                                  self.log_tail())

    def stop(self) -> None:
        """Stop the whole process group: SIGTERM, then SIGKILL after the timeout."""
        process, self.process = self.process, None
        if process is not None and process.poll() is None:
            try:
                group = os.getpgid(process.pid)
                os.killpg(group, signal.SIGTERM)
                try:
                    process.wait(timeout=self._stop_timeout)
                except subprocess.TimeoutExpired:
                    os.killpg(group, signal.SIGKILL)
                    process.wait(timeout=self._stop_timeout)
            except ProcessLookupError:
                pass
            # Children may outlive the leader for a moment; make sure the group is gone.
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        if self._log is not None:
            self._log.close()
            self._log = None

    def log_tail(self, lines: int = 20) -> str:
        try:
            text = self.log_path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return ""
        return "\n".join(text.splitlines()[-lines:])

    def _healthy(self) -> bool:
        try:
            with urllib.request.urlopen(f"http://{HOST}:{self.port}{HEALTH_PATH}",
                                        timeout=1) as response:
                return response.status == 200 and response.read().strip() == b"ok"
        except (urllib.error.URLError, OSError, ValueError):
            return False

    def _rotate_log(self) -> None:
        try:
            if self.log_path.stat().st_size > LOG_MAX_BYTES:
                handler = RotatingFileHandler(self.log_path, maxBytes=LOG_MAX_BYTES,
                                              backupCount=2)
                handler.doRollover()
                handler.close()
        except OSError:
            pass


def install_signal_handlers(server: DashboardServer) -> None:
    """Ctrl+C / kill of the app stops the dashboard too."""
    def handler(signum, frame):
        server.stop()
        raise SystemExit(128 + signum)

    for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, handler)
