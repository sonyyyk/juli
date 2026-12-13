"""Retention of monitoring snapshots and database backups (data hygiene, layer 4).

Off by default: ``JULI_SNAPSHOT_RETENTION_DAYS = 0`` and ``JULI_BACKUP_KEEP = 0`` keep
everything. With a value >= 1:

* snapshots older than the limit are deleted, except those memory refers to
  (``observations.source_type = 'snapshot'``); a timestamp SQLite cannot read is
  never deleted;
* only the newest N backup files ``<db>.backup-*`` are kept.

Only ``system_snapshots`` rows and backup files are ever deleted: the memory tables
are not touched. ``plan_retention`` reads the database read-only (``mode=ro``) and is
what ``main.py maintenance --dry-run`` shows; ``apply_retention`` deletes, with
``secure_delete`` so the deleted rows are overwritten in the file. Both open the
database through ``app.core.db_driver``, so they work with an encrypted one.
"""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
import sqlite3

from app.config import get_backup_keep, get_db_path, get_snapshot_retention_days
from app.core import db_driver

logger = logging.getLogger(__name__)

# Files SQLite may keep beside a backup copy; they are not backups themselves.
_SIDE_FILES = ("-journal", "-wal", "-shm")

# A plain subquery, not a CTE: Python's sqlite3 reports no rowcount for "WITH ... DELETE".
_OLD_UNREFERENCED = """
    FROM system_snapshots
    WHERE julianday(timestamp) < julianday(:cutoff)
      AND id NOT IN (
          SELECT CAST(source_ref AS INTEGER) FROM observations
          WHERE source_type = 'snapshot' AND source_ref IS NOT NULL
      )
"""


@dataclass(frozen=True)
class RetentionPlan:
    database: Path
    retention_days: int
    cutoff: str | None  # ISO 8601 UTC; None when snapshot retention is off
    snapshots_total: int
    snapshots_old: int  # older than the cutoff
    snapshots_referenced: int  # old ones kept because memory refers to them
    backup_keep: int
    backups: list[Path] = field(default_factory=list)  # newest first
    backups_to_delete: list[Path] = field(default_factory=list)

    @property
    def snapshots_to_delete(self) -> int:
        return self.snapshots_old - self.snapshots_referenced


@dataclass(frozen=True)
class RetentionResult:
    snapshots_deleted: int
    backups_deleted: list[Path]


def plan_retention(
    now: datetime | None = None,
    retention_days: int | None = None,
    backup_keep: int | None = None,
) -> RetentionPlan:
    """What retention would delete now; the database is opened read-only."""
    days = get_snapshot_retention_days() if retention_days is None else retention_days
    keep = get_backup_keep() if backup_keep is None else backup_keep
    if days < 0 or keep < 0:
        raise ValueError("retention values must be >= 0")
    database = get_db_path()
    if not database.exists():
        raise RuntimeError(f"no database at {database}")
    cutoff = None
    if days >= 1:
        moment = (now or datetime.now(timezone.utc)) - timedelta(days=days)
        cutoff = moment.astimezone(timezone.utc).isoformat(timespec="microseconds")
    connection = db_driver.connect(database, read_only=True)
    try:
        total = old = referenced = 0
        if _has_table(connection, "system_snapshots"):
            total = connection.execute("SELECT count(*) FROM system_snapshots").fetchone()[0]
            if cutoff is not None:
                old = connection.execute(
                    "SELECT count(*) FROM system_snapshots "
                    "WHERE julianday(timestamp) < julianday(?)", (cutoff,)).fetchone()[0]
                to_delete = _count_to_delete(connection, cutoff)
                referenced = old - to_delete
    finally:
        connection.close()
    backups = list_backups(database)
    return RetentionPlan(
        database=database, retention_days=days, cutoff=cutoff, snapshots_total=total,
        snapshots_old=old, snapshots_referenced=referenced, backup_keep=keep,
        backups=backups, backups_to_delete=backups[keep:] if keep >= 1 else [],
    )


def apply_retention(plan: RetentionPlan) -> RetentionResult:
    """Delete what ``plan`` lists; the snapshot query is repeated under the write lock."""
    from app.core.database import get_connection  # the database module imports this one

    deleted = 0
    if plan.cutoff is not None:
        connection = get_connection()
        connection.isolation_level = None
        try:
            connection.execute("PRAGMA secure_delete = ON")
            connection.execute("BEGIN IMMEDIATE")
            try:
                if _has_table(connection, "system_snapshots"):
                    if _has_table(connection, "observations"):
                        sql = "DELETE" + _OLD_UNREFERENCED
                    else:
                        sql = ("DELETE FROM system_snapshots "
                               "WHERE julianday(timestamp) < julianday(:cutoff)")
                    deleted = connection.execute(sql, {"cutoff": plan.cutoff}).rowcount
                connection.execute("COMMIT")
            except BaseException:
                connection.execute("ROLLBACK")
                raise
        finally:
            connection.close()
    removed = []
    for path in plan.backups_to_delete:
        path.unlink(missing_ok=True)
        removed.append(path)
    return RetentionResult(snapshots_deleted=deleted, backups_deleted=removed)


def list_backups(database: Path) -> list[Path]:
    """Backup copies of ``database``, newest first (by modification time, then name)."""
    candidates = [path for path in database.parent.glob(f"{database.name}.backup-*")
                  if path.is_file() and not path.name.endswith(_SIDE_FILES)]
    return sorted(candidates, key=lambda path: (path.stat().st_mtime, path.name), reverse=True)


def rotate_backups(database: Path, keep: int) -> list[Path]:
    """Keep the newest ``keep`` backups (0 keeps all); return the deleted ones.

    Called after a new backup was made and verified, so the new copy is the newest."""
    if keep < 1:
        return []
    removed = []
    for path in list_backups(database)[keep:]:
        try:
            path.unlink()
        except OSError as exc:  # a failed deletion never stops the migration
            logger.warning("could not delete old backup %s: %s", path, exc)
            continue
        removed.append(path)
    return removed


def _count_to_delete(connection: sqlite3.Connection, cutoff: str) -> int:
    if not _has_table(connection, "observations"):
        return connection.execute(
            "SELECT count(*) FROM system_snapshots WHERE julianday(timestamp) < julianday(?)",
            (cutoff,)).fetchone()[0]
    return connection.execute("SELECT count(*)" + _OLD_UNREFERENCED,
                              {"cutoff": cutoff}).fetchone()[0]


def _has_table(connection: sqlite3.Connection, name: str) -> bool:
    return connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone() is not None
