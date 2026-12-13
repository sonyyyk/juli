"""``python -m app.desktop`` — open the JULI window (one instance at a time)."""

import fcntl
import os
from pathlib import Path
import subprocess
import sys

from app.core.files import make_private_dirs
from app.desktop.server import DashboardServer, install_signal_handlers, state_dir


def lock_path() -> Path:
    runtime = os.environ.get("XDG_RUNTIME_DIR")
    return (Path(runtime) if runtime else state_dir()) / "juli-desktop.lock"


def acquire_single_instance(path: Path | None = None):
    """An exclusive lock held for the life of the process, or ``None`` if JULI
    is already open. The kernel releases it when the process ends."""
    path = path or lock_path()
    make_private_dirs(path.parent)  # 0700 if new; an existing folder stays
    handle = open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    handle.write(str(os.getpid()))
    handle.flush()
    return handle


def main() -> int:
    lock = acquire_single_instance()
    if lock is None:
        print("JULI is already open.", file=sys.stderr)
        _notify("JULI вже відкрита")
        return 1
    from app.desktop.shell_webview import run  # imports Qt only when really needed

    server = DashboardServer()
    install_signal_handlers(server)
    try:
        run(server)
    finally:
        server.stop()
        lock.close()
    return 0


def _notify(text: str) -> None:
    """A desktop notification when started from the menu (no terminal); optional."""
    try:
        subprocess.run(["notify-send", "JULI", text], timeout=5, check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


if __name__ == "__main__":
    raise SystemExit(main())
