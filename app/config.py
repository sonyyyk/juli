"""Central JULI configuration.

Every setting is read from its ``JULI_*`` environment variable when the getter
is called, not at import time, so changes to the environment take effect
immediately. Invalid values raise ``ValueError`` naming the variable.
"""

import math
import os
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parent.parent

DEFAULT_COLLECTOR_INTERVAL_SECONDS = 10
DEFAULT_RECENT_WINDOW_MINUTES = 15
DEFAULT_MONITORING_CONTEXT_MAX_CHARS = 4000
# Retention is off by default: nothing is deleted until the user sets a value >= 1.
DEFAULT_SNAPSHOT_RETENTION_DAYS = 0
DEFAULT_BACKUP_KEEP = 0


def get_db_path() -> Path:
    """Return the SQLite path: ``JULI_DB_PATH`` or ``PROJECT_ROOT/data/juli.db``.

    A relative ``JULI_DB_PATH`` is resolved against the current directory.
    """
    raw = os.environ.get("JULI_DB_PATH")
    if raw is None:
        return PROJECT_ROOT / "data" / "juli.db"
    if not raw.strip():
        raise ValueError("JULI_DB_PATH must be a non-empty path")
    return Path(raw.strip()).expanduser().resolve()


def get_db_encryption() -> bool:
    """Whether the database is encrypted with SQLCipher (``JULI_DB_ENCRYPTION``: on/off).

    Off by default. When on, every connection needs the key from the system keyring
    (``app.core.keystore``) and a plaintext database is refused, never opened.
    """
    name = "JULI_DB_ENCRYPTION"
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return False
    value = raw.strip().lower()
    if value in ("on", "1", "true", "yes"):
        return True
    if value in ("off", "0", "false", "no"):
        return False
    raise ValueError(f"{name} must be on or off")


def get_collector_interval_seconds() -> int:
    """Return the Collector interval in seconds (``JULI_COLLECTOR_INTERVAL_SECONDS``)."""
    return _positive_int(
        "JULI_COLLECTOR_INTERVAL_SECONDS", DEFAULT_COLLECTOR_INTERVAL_SECONDS
    )


def get_recent_window_minutes() -> float:
    """Return the "recent" monitoring window in minutes (``JULI_RECENT_WINDOW_MINUTES``)."""
    name = "JULI_RECENT_WINDOW_MINUTES"
    raw = os.environ.get(name)
    if raw is None:
        return DEFAULT_RECENT_WINDOW_MINUTES
    try:
        value = float(raw.strip())
    except (ValueError, OverflowError):
        raise ValueError(f"{name} must be a finite positive number") from None
    if not math.isfinite(value) or value <= 0:
        raise ValueError(f"{name} must be a finite positive number")
    return value


def get_monitoring_context_max_chars() -> int:
    """Return the monitoring context size limit (``JULI_MONITORING_CONTEXT_MAX_CHARS``)."""
    return _positive_int(
        "JULI_MONITORING_CONTEXT_MAX_CHARS", DEFAULT_MONITORING_CONTEXT_MAX_CHARS
    )


def get_reduce_motion() -> bool:
    """Show the monitoring page without motion (``JULI_REDUCE_MOTION``: 1/0, true/false).

    The CSS ``prefers-reduced-motion`` query covers browsers; the desktop window (Qt
    WebEngine on Linux) may not pass the system setting on, so this switch does the same.
    """
    name = "JULI_REDUCE_MOTION"
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return False
    value = raw.strip().lower()
    if value in ("1", "true", "yes", "on"):
        return True
    if value in ("0", "false", "no", "off"):
        return False
    raise ValueError(f"{name} must be 1/0, true/false, yes/no or on/off")


def get_snapshot_retention_days() -> int:
    """Days to keep monitoring snapshots (``JULI_SNAPSHOT_RETENTION_DAYS``); 0 keeps all.

    Snapshots that memory refers to are kept regardless (``main.py maintenance``)."""
    return _non_negative_int("JULI_SNAPSHOT_RETENTION_DAYS", DEFAULT_SNAPSHOT_RETENTION_DAYS)


def get_backup_keep() -> int:
    """How many database backups to keep (``JULI_BACKUP_KEEP``); 0 keeps all."""
    return _non_negative_int("JULI_BACKUP_KEEP", DEFAULT_BACKUP_KEEP)


def _non_negative_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        raise ValueError(f"{name} must be an integer >= 0 (0 = keep everything)") from None
    if value < 0:
        raise ValueError(f"{name} must be an integer >= 0 (0 = keep everything)")
    return value


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw.strip())
    except ValueError:
        raise ValueError(f"{name} must be a positive integer") from None
    if value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value
