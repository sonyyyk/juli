"""Retention of snapshots and backups (layer 4): off by default, memory never touched."""

from datetime import datetime, timedelta, timezone
import os
import sqlite3

import pytest

import main
from app import config
from app.core import database
from app.core.database import get_connection
from app.core.retention import apply_retention, list_backups, plan_retention, rotate_backups
from app.memory import MemoryRepository

from conftest import StepClock

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
MEMORY_TABLES = ("incidents", "observations", "hypotheses", "diagnostic_actions", "tool_results",
                 "evidence", "memory_relations", "knowledge", "memory_events",
                 # M5 (S5): the incident chat is memory too
                 "incident_messages", "llm_proposals", "translations")


def add_chat_rows() -> None:
    """One incident with a chat turn, a proposal and a translation (raw rows)."""
    at = (NOW - timedelta(days=60)).isoformat()
    connection = get_connection()
    try:
        connection.execute("INSERT INTO incidents (id, title, symptom_text, status, opened_by, "
                           "host_context, created_at, updated_at) VALUES ('inc_r', 'Hot', 'Hot', "
                           "'investigating', 'user', '{}', ?, ?)", (at, at))
        connection.execute("INSERT INTO incident_messages (id, incident_id, role, content, model, "
                           "parse_status, created_at) VALUES ('msg_r', 'inc_r', 'assistant', "
                           "'Hi', 'm', 'ok', ?)", (at,))
        connection.execute("INSERT INTO llm_proposals (id, incident_id, message_id, kind, payload, "
                           "validation, status, model, created_at) VALUES ('prop_r', 'inc_r', "
                           "'msg_r', 'hypothesis', '{}', 'valid', 'pending', 'm', ?)", (at,))
        connection.execute("INSERT INTO translations VALUES ('incident', 'inc_r', 'title', 'uk', "
                           "'Гаряче', ?, 'm', ?)", ("0" * 40, at))
        connection.commit()
    finally:
        connection.close()


def add_snapshot(days_ago: float) -> int:
    moment = (NOW - timedelta(days=days_ago)).isoformat()
    connection = get_connection()
    try:
        cursor = connection.execute(
            "INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, disk_usage) "
            "VALUES (?, 10, 20, 30)", (moment,))
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def snapshot_ids() -> set[int]:
    connection = get_connection()
    try:
        return {row[0] for row in connection.execute("SELECT id FROM system_snapshots")}
    finally:
        connection.close()


def memory_contents() -> dict[str, list]:
    connection = get_connection()
    try:
        return {table: connection.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                for table in MEMORY_TABLES}
    finally:
        connection.close()


@pytest.fixture
def snapshots(memory_db):
    """Old (40 and 35 days), an old one memory refers to (50 days), and a recent one."""
    old, older, referenced, recent = add_snapshot(40), add_snapshot(35), add_snapshot(50), \
        add_snapshot(1)
    repo = MemoryRepository(clock=StepClock())
    incident = repo.open_incident("CPU overloaded", "Fan is loud", actor="user")
    repo.change_incident_status(incident.id, "investigating", actor="user")
    repo.add_observation(incident.id, "metric", "CPU usage was 10%", NOW.isoformat(), "stale",
                         "snapshot", actor="rule", source_ref=str(referenced))
    return {"old": old, "older": older, "referenced": referenced, "recent": recent}


def make_backups(folder, count: int) -> list:
    """``count`` backup files of juli.db, oldest first (by modification time)."""
    paths = []
    for index in range(count):
        path = folder / f"juli.db.backup-202611{index + 10:02d}-v1"
        path.write_bytes(b"copy")
        os.utime(path, (1_000_000 + index * 100, 1_000_000 + index * 100))
        paths.append(path)
    return paths


# --- defaults: nothing is deleted ----------------------------------------------------------


def test_retention_is_off_by_default(monkeypatch):
    monkeypatch.delenv("JULI_SNAPSHOT_RETENTION_DAYS", raising=False)
    monkeypatch.delenv("JULI_BACKUP_KEEP", raising=False)
    assert config.get_snapshot_retention_days() == 0
    assert config.get_backup_keep() == 0


def test_by_default_maintenance_deletes_nothing(snapshots, memory_db, monkeypatch):
    monkeypatch.delenv("JULI_SNAPSHOT_RETENTION_DAYS", raising=False)
    monkeypatch.delenv("JULI_BACKUP_KEEP", raising=False)
    backups = make_backups(memory_db.parent, 5)
    before = snapshot_ids()

    plan = plan_retention(now=NOW)
    result = apply_retention(plan)

    assert plan.cutoff is None and plan.backups_to_delete == []
    assert result.snapshots_deleted == 0 and result.backups_deleted == []
    assert snapshot_ids() == before
    assert all(path.exists() for path in backups)


def test_by_default_a_migration_keeps_every_backup(tmp_path, monkeypatch):
    monkeypatch.delenv("JULI_BACKUP_KEEP", raising=False)
    path = tmp_path / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE system_snapshots (id INTEGER PRIMARY KEY, timestamp TEXT, "
                "cpu_usage REAL, memory_usage REAL, disk_usage REAL)")
    raw.close()
    old = make_backups(tmp_path, 4)

    database.ensure_schema()

    assert all(backup.exists() for backup in old)
    assert len(list_backups(path)) == 5


# --- explicit values ----------------------------------------------------------------------


def test_old_snapshots_go_and_referenced_and_recent_ones_stay(snapshots):
    plan = plan_retention(now=NOW, retention_days=30)

    assert (plan.snapshots_total, plan.snapshots_old, plan.snapshots_referenced,
            plan.snapshots_to_delete) == (4, 3, 1, 2)
    result = apply_retention(plan)

    assert result.snapshots_deleted == 2
    assert snapshot_ids() == {snapshots["referenced"], snapshots["recent"]}


def test_retention_never_touches_memory_tables(snapshots, memory_db):
    make_backups(memory_db.parent, 4)
    add_chat_rows()
    before = memory_contents()
    assert all(before[table] for table in ("incident_messages", "llm_proposals", "translations"))

    apply_retention(plan_retention(now=NOW, retention_days=1, backup_keep=1))

    assert memory_contents() == before


def test_dry_run_deletes_nothing_and_shows_the_numbers(snapshots, memory_db, monkeypatch,
                                                       capsys):
    monkeypatch.setenv("JULI_SNAPSHOT_RETENTION_DAYS", "30")
    monkeypatch.setenv("JULI_BACKUP_KEEP", "2")
    backups = make_backups(memory_db.parent, 4)
    before, memory_before = snapshot_ids(), memory_contents()

    assert main.main(["maintenance", "--dry-run"]) == 0

    out = capsys.readouterr().out
    assert "kept because memory refers to them: 1" in out
    assert "Backups: 4; keep the newest 2, to delete: 2" in out
    assert "Dry run: nothing was deleted." in out
    assert snapshot_ids() == before and memory_contents() == memory_before
    assert all(path.exists() for path in backups)


def test_maintenance_with_values_deletes(snapshots, memory_db, monkeypatch, capsys):
    monkeypatch.setenv("JULI_SNAPSHOT_RETENTION_DAYS", "30")
    monkeypatch.setenv("JULI_BACKUP_KEEP", "2")
    oldest, older, newer, newest = make_backups(memory_db.parent, 4)

    assert main.main(["maintenance"]) == 0

    assert "Deleted" in capsys.readouterr().out
    assert len(snapshot_ids()) == 2
    assert (oldest.exists(), older.exists(), newer.exists(), newest.exists()) == (
        False, False, True, True)


def test_rotation_keeps_the_newest_copies_and_skips_side_files(tmp_path):
    database_path = tmp_path / "juli.db"
    oldest, middle, newest = make_backups(tmp_path, 3)
    side = tmp_path / "juli.db.backup-20261101-v1-journal"
    side.write_bytes(b"")
    other = tmp_path / "other.db.backup-20261101-v1"
    other.write_bytes(b"")

    assert rotate_backups(database_path, 0) == []
    assert rotate_backups(database_path, 2) == [oldest]

    assert (middle.exists(), newest.exists(), side.exists(), other.exists()) == (
        True, True, True, True)


def test_a_migration_rotates_only_after_a_verified_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("JULI_BACKUP_KEEP", "2")
    path = tmp_path / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE system_snapshots (id INTEGER PRIMARY KEY, timestamp TEXT, "
                "cpu_usage REAL, memory_usage REAL, disk_usage REAL)")
    raw.close()
    old = make_backups(tmp_path, 3)

    database.ensure_schema()

    kept = list_backups(path)
    assert len(kept) == 2
    assert old[2] in kept and not old[0].exists() and not old[1].exists()


def test_a_failed_backup_deletes_no_old_copy(tmp_path, monkeypatch):
    monkeypatch.setenv("JULI_BACKUP_KEEP", "1")
    path = tmp_path / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    raw = sqlite3.connect(path)
    raw.execute("CREATE TABLE t (x)")
    raw.close()
    old = make_backups(tmp_path, 3)

    def broken(*args, **kwargs):
        raise RuntimeError("verification failed")

    monkeypatch.setattr(database, "_verify_backup", broken)
    with pytest.raises(RuntimeError, match="migration not applied"):
        database.ensure_schema()

    assert all(backup.exists() for backup in old)


def test_a_snapshot_with_an_unreadable_time_is_never_deleted(memory_db):
    connection = get_connection()
    try:
        connection.execute("INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, "
                           "disk_usage) VALUES ('not a time', 1, 1, 1)")
        connection.commit()
    finally:
        connection.close()

    apply_retention(plan_retention(now=NOW, retention_days=1))

    assert len(snapshot_ids()) == 1


def test_dry_run_opens_the_database_read_only(snapshots, memory_db):
    memory_db.chmod(0o400)  # a write would fail
    try:
        plan = plan_retention(now=NOW, retention_days=30)
    finally:
        memory_db.chmod(0o600)
    assert plan.snapshots_to_delete == 2


@pytest.mark.parametrize("name", ["JULI_SNAPSHOT_RETENTION_DAYS", "JULI_BACKUP_KEEP"])
@pytest.mark.parametrize("value", ["-1", "abc", "1.5"])
def test_invalid_values_name_the_variable(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    getter = (config.get_snapshot_retention_days if name == "JULI_SNAPSHOT_RETENTION_DAYS"
              else config.get_backup_keep)
    with pytest.raises(ValueError, match=name):
        getter()
