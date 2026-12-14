"""Database encryption (SQLCipher): driver, migration, backups, readers, guard.

Skipped without the sqlcipher3 package. The keyring is a dictionary here: no test
runs secret-tool or touches the real keyring, and none touches data/juli.db.
"""

import hashlib
import re
import os
import secrets
import sqlite3
import stat

import pytest

pytest.importorskip("sqlcipher3")

from conftest import REAL_DB_PATH  # noqa: E402

from app.core import database, db_driver, encryption, keystore  # noqa: E402
from app.core.database import ensure_schema, get_connection  # noqa: E402
from app.memory.map.reader import MemoryMapError, MemoryReader, connect_read_only  # noqa: E402
import main  # noqa: E402
from map_helpers import build_demo, memory_rows  # noqa: E402


class FakeKeyring:
    def __init__(self):
        self.entries = {}
        self.fail_store = False

    def load(self, path):
        return self.entries.get(str(path.resolve()))

    def store(self, path, key):
        if self.fail_store:
            raise db_driver.KeystoreError("secret-tool store failed: locked")
        self.entries[str(path.resolve())] = db_driver.normalize_key(key)


@pytest.fixture
def keyring(monkeypatch):
    fake = FakeKeyring()
    monkeypatch.setattr(keystore, "load_key", fake.load)
    monkeypatch.setattr(keystore, "store_key", fake.store)
    monkeypatch.setattr(encryption, "active_collector_units", lambda: [])
    return fake


@pytest.fixture
def demo_db(memory_db, monkeypatch):
    """A plaintext database with snapshots and a full demo incident."""
    build_demo(monkeypatch)
    return memory_db


def files_in(folder):
    return sorted(path.name for path in folder.iterdir())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def counts(path, **kwargs):
    connection = db_driver.connect(path, read_only=True, **kwargs)
    try:
        return database.table_counts(connection)
    finally:
        connection.close()


def encrypted_db(keyring, tmp_path, monkeypatch, name="juli.db"):
    path = tmp_path / name
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    keyring.entries[str(path.resolve())] = secrets.token_hex(32)
    ensure_schema()
    return path


# --- the driver -------------------------------------------------------------------

def test_encrypted_database_does_not_open_without_the_key(keyring, tmp_path, monkeypatch):
    path = encrypted_db(keyring, tmp_path, monkeypatch)
    assert db_driver.file_state(path) == "encrypted"
    assert not path.read_bytes().startswith(b"SQLite format 3")

    plain = sqlite3.connect(path)
    with pytest.raises(sqlite3.DatabaseError):
        plain.execute("SELECT * FROM sqlite_master").fetchall()
    plain.close()

    with pytest.raises(db_driver.DatabaseKeyError):
        db_driver.connect(path, key=secrets.token_hex(32), encrypted=True)
    keyring.entries.clear()
    with pytest.raises(db_driver.DatabaseKeyError, match="restore-key"):
        get_connection()


def test_encryption_on_refuses_a_plaintext_file(keyring, memory_db, monkeypatch):
    keyring.entries[str(memory_db.resolve())] = secrets.token_hex(32)
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    before = digest(memory_db)
    with pytest.raises(db_driver.EncryptionStateError, match="db encrypt"):
        get_connection()
    with pytest.raises(MemoryMapError, match="not encrypted"):
        connect_read_only(memory_db)
    assert digest(memory_db) == before


def test_encryption_off_refuses_an_encrypted_file(keyring, tmp_path, monkeypatch):
    path = encrypted_db(keyring, tmp_path, monkeypatch)
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "off")
    with pytest.raises(db_driver.EncryptionStateError, match="JULI_DB_ENCRYPTION=on"):
        get_connection()


def test_no_key_creates_no_database(keyring, tmp_path, monkeypatch):
    path = tmp_path / "data" / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    with pytest.raises(db_driver.DatabaseKeyError):
        get_connection()
    assert not path.exists()


def test_new_database_is_created_encrypted(keyring, tmp_path, monkeypatch):
    path = encrypted_db(keyring, tmp_path, monkeypatch)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert counts(path)["system_snapshots"] == 0


def test_invalid_setting_and_key_are_refused(monkeypatch):
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "maybe")
    with pytest.raises(ValueError, match="on or off"):
        get_connection()
    with pytest.raises(ValueError) as error:
        db_driver.normalize_key("x'00'; DROP TABLE incidents; --")
    assert "DROP" not in str(error.value)


def test_collector_without_key_skips_with_one_line(keyring, tmp_path, monkeypatch, capsys):
    path = tmp_path / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    monkeypatch.setattr("app.core.collector.get_system_state", lambda: {
        "status": "success", "data": {"cpu": {"percent": 1}, "memory": {"percent": 2},
                                      "disk": {"percent": 3}}})
    monkeypatch.setattr("app.core.collector._validated_usage_percent", lambda data, name: 1.0)
    assert main.main(["collect", "--once"]) == 1
    err = capsys.readouterr().err
    assert err.count("\n") == 1 and "DatabaseKeyError" in err and "Traceback" not in err
    assert not path.exists()


# --- encrypt / decrypt ------------------------------------------------------------

def test_encrypt_keeps_every_row_and_the_plaintext_original(keyring, demo_db, monkeypatch,
                                                            capsys):
    before_rows = memory_rows()
    before_counts = counts(demo_db, encrypted=False)
    original = digest(demo_db)

    assert main.main(["db", "encrypt"]) == 0
    out = capsys.readouterr().out
    key = keyring.entries[str(demo_db.resolve())]
    assert db_driver.format_recovery_key(key) in out
    assert out.count(key[:8]) == 1  # shown once

    assert db_driver.file_state(demo_db) == "encrypted"
    assert counts(demo_db, key=key, encrypted=True) == before_counts
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    assert memory_rows() == before_rows

    kept = [p for p in demo_db.parent.iterdir() if ".plaintext-" in p.name]
    assert len(kept) == 1 and digest(kept[0]) == original
    assert stat.S_IMODE(kept[0].stat().st_mode) == 0o600
    assert stat.S_IMODE(demo_db.stat().st_mode) == 0o600
    backups = [p for p in demo_db.parent.iterdir() if ".backup-" in p.name]
    assert len(backups) == 1 and db_driver.file_state(backups[0]) == "plaintext"
    assert not (demo_db.parent / "juli.db.encrypting").exists()


def test_encrypt_dry_run_writes_nothing(keyring, demo_db, capsys):
    before = files_in(demo_db.parent)
    original = digest(demo_db)
    assert main.main(["db", "encrypt", "--dry-run"]) == 0
    assert "nothing was written" in capsys.readouterr().out
    assert files_in(demo_db.parent) == before and digest(demo_db) == original
    assert keyring.entries == {}


def test_encrypt_refuses_while_the_collector_runs(keyring, demo_db, monkeypatch, capsys):
    monkeypatch.setattr(encryption, "active_collector_units", lambda: ["juli-collector.timer"])
    before = files_in(demo_db.parent)
    assert main.main(["db", "encrypt"]) == 1
    assert encryption.STOP_HINT in capsys.readouterr().err
    assert files_in(demo_db.parent) == before and keyring.entries == {}


def test_failed_keyring_store_leaves_the_database_plaintext(keyring, demo_db):
    keyring.fail_store = True
    original = digest(demo_db)
    with pytest.raises(db_driver.KeystoreError):
        encryption.encrypt_database()
    assert digest(demo_db) == original and db_driver.file_state(demo_db) == "plaintext"
    assert not any(".plaintext-" in name for name in files_in(demo_db.parent))


def test_a_new_file_that_does_not_verify_replaces_nothing(keyring, demo_db, monkeypatch):
    def damaged(*args, **kwargs):
        raise RuntimeError("verification failed (row counts differ in incidents)")

    original = digest(demo_db)
    monkeypatch.setattr(encryption, "verify_database_file", damaged)
    with pytest.raises(encryption.EncryptionError, match="unchanged"):
        encryption.encrypt_database()
    assert digest(demo_db) == original and keyring.entries == {}
    # the half-made file is kept for inspection and blocks a silent retry
    with pytest.raises(encryption.EncryptionError, match="earlier attempt"):
        encryption.encrypt_database()


def test_encrypt_then_decrypt_keeps_every_row(keyring, demo_db, monkeypatch, capsys):
    before_rows = memory_rows()
    encryption.encrypt_database()
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    assert main.main(["db", "decrypt"]) == 0
    capsys.readouterr()
    assert db_driver.file_state(demo_db) == "plaintext"
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "off")
    assert memory_rows() == before_rows
    kept = [p for p in demo_db.parent.iterdir() if ".encrypted-" in p.name]
    assert len(kept) == 1 and db_driver.file_state(kept[0]) == "encrypted"
    assert len(keyring.entries) == 1  # the key stays

    # encrypting again reuses the key the user has already written down
    key = next(iter(keyring.entries.values()))
    assert encryption.encrypt_database().key == key


# --- backups ------------------------------------------------------------------------

def test_migration_backup_of_an_encrypted_database_is_encrypted(keyring, tmp_path, monkeypatch):
    path = tmp_path / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    key = secrets.token_hex(32)
    keyring.entries[str(path.resolve())] = key
    connection = get_connection()
    database.MIGRATIONS[0][1](connection)
    connection.execute("INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, "
                       "disk_usage) VALUES ('2026-12-01T00:00:00+00:00', 1, 2, 3)")
    connection.execute("PRAGMA user_version = 1")
    connection.commit()
    connection.close()

    assert ensure_schema() == database.MIGRATIONS[-1][0]
    [backup] = [p for p in tmp_path.iterdir() if ".backup-" in p.name]
    assert db_driver.file_state(backup) == "encrypted"
    assert stat.S_IMODE(backup.stat().st_mode) == 0o600
    database._verify_backup(backup, 1, expected_counts={"system_snapshots": 1}, key=key,
                            encrypted=True)
    with pytest.raises(db_driver.DatabaseKeyError):
        db_driver.connect(backup, read_only=True, key=secrets.token_hex(32), encrypted=True)


def test_backup_verification_compares_row_counts(keyring, tmp_path, monkeypatch):
    path = encrypted_db(keyring, tmp_path, monkeypatch)
    key = keyring.entries[str(path.resolve())]
    with pytest.raises(RuntimeError, match="row counts differ in system_snapshots"):
        database._verify_backup(path, database.MIGRATIONS[-1][0], expected_counts={**counts(path), "system_snapshots": 5},
                                key=key, encrypted=True)


def test_encrypt_backups_writes_verified_copies_and_keeps_the_originals(
        keyring, demo_db, capsys):
    old = demo_db.with_name("juli.db.backup-20261103")
    old.write_bytes(demo_db.read_bytes())
    os.chmod(old, 0o600)
    encryption.encrypt_database()
    capsys.readouterr()
    plaintext = encryption.plaintext_copies(demo_db)
    assert len(plaintext) == 3  # the old backup, the migration backup, the .plaintext file
    digests = {path: digest(path) for path in plaintext}

    before = files_in(demo_db.parent)
    assert main.main(["db", "encrypt-backups", "--dry-run"]) == 0
    assert files_in(demo_db.parent) == before
    capsys.readouterr()

    assert main.main(["db", "encrypt-backups"]) == 0
    out = capsys.readouterr().out
    key = next(iter(keyring.entries.values()))
    for path in plaintext:
        enc = path.with_name(path.name + ".enc")
        assert f"{path.name} -> {enc.name}: encrypted" in out
        assert db_driver.file_state(enc) == "encrypted"
        assert stat.S_IMODE(enc.stat().st_mode) == 0o600
        assert counts(enc, key=key, encrypted=True) == counts(path, encrypted=False)
        assert digest(path) == digests[path]  # untouched, not removed
    assert "shred -u -- " in out and key not in out

    assert main.main(["db", "encrypt-backups"]) == 0  # again: checks, writes nothing new
    again = capsys.readouterr().out
    assert again.count(": already encrypted") == 3
    assert all(digest(path) == digests[path] for path in plaintext)


def test_status_counts_unencrypted_files_and_never_shows_the_key(keyring, demo_db, capsys):
    encryption.encrypt_database()
    capsys.readouterr()
    key = next(iter(keyring.entries.values()))
    assert main.main(["db", "status"]) == 0
    out = capsys.readouterr().out
    assert re.search(r"Unencrypted database files in .*: 2\n", out)
    assert "does not protect against theft" in out
    assert "Key opens the database: yes" in out
    assert key not in out and key[:8] not in out


# --- readers --------------------------------------------------------------------------

def test_memory_map_and_maintenance_dry_run_read_an_encrypted_database(
        keyring, demo_db, monkeypatch, capsys):
    before_rows = memory_rows()
    encryption.encrypt_database()
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    capsys.readouterr()
    encrypted_digest = digest(demo_db)

    reader = MemoryReader(demo_db)
    incidents = reader.incident_summaries()
    assert len(incidents) == 1 and incidents[0].title == "CPU overloaded (run 2)"
    assert reader.incident_records(incidents[0].id).hypotheses
    connection = connect_read_only(demo_db)
    with pytest.raises(Exception):
        connection.execute("DELETE FROM incidents")
    connection.close()

    monkeypatch.setenv("JULI_SNAPSHOT_RETENTION_DAYS", "1")
    assert main.main(["maintenance", "--dry-run"]) == 0
    assert "Snapshots: 2" in capsys.readouterr().out

    from app.ui.iso.data import memory_count
    assert memory_count(demo_db) == 1
    assert digest(demo_db) == encrypted_digest and memory_rows() == before_rows


def test_memory_map_reports_a_missing_key_as_its_own_error(keyring, tmp_path, monkeypatch):
    path = encrypted_db(keyring, tmp_path, monkeypatch)
    keyring.entries.clear()
    with pytest.raises(MemoryMapError, match="no key"):
        connect_read_only(path)


# --- recovery key ---------------------------------------------------------------------

def test_restore_key_checks_the_key_and_never_overwrites(keyring, demo_db, monkeypatch, capsys):
    key = encryption.encrypt_database().key
    keyring.entries.clear()
    with pytest.raises(db_driver.DatabaseKeyError):
        encryption.restore_key(secrets.token_hex(32))
    assert keyring.entries == {}

    monkeypatch.setattr("app.core.db_cli.getpass",
                        lambda prompt: db_driver.format_recovery_key(key))
    assert main.main(["db", "restore-key"]) == 0
    assert key not in capsys.readouterr().out
    assert keyring.entries[str(demo_db.resolve())] == key
    assert encryption.restore_key(key) == "already stored"

    keyring.entries[str(demo_db.resolve())] = secrets.token_hex(32)
    with pytest.raises(encryption.EncryptionError, match="does not overwrite"):
        encryption.restore_key(key)


def test_keystore_passes_the_key_only_through_stdin(monkeypatch, tmp_path):
    calls = []

    class Done:
        def __init__(self, stdout=""):
            self.returncode, self.stdout, self.stderr = 0, stdout, ""

    key = secrets.token_hex(32)

    def fake_run(command, input="", **kwargs):
        calls.append((command, input, kwargs.get("env")))
        return Done(stdout=key if command[1] == "lookup" else "")

    monkeypatch.setattr(keystore.subprocess, "run", fake_run)
    keystore.store_key(tmp_path / "juli.db", key)
    assert all(key not in " ".join(command) for command, _, _ in calls)
    assert calls[0][1] == key and calls[0][2] is None
    assert keystore.load_key(tmp_path / "juli.db") == key


def test_keystore_without_secret_tool_is_a_clear_error(monkeypatch, tmp_path):
    def missing(*args, **kwargs):
        raise FileNotFoundError("secret-tool")

    monkeypatch.setattr(keystore.subprocess, "run", missing)
    with pytest.raises(db_driver.KeystoreError, match="apt install libsecret-tools"):
        keystore.load_key(tmp_path / "juli.db")


# --- rekey ------------------------------------------------------------------------------

def test_rekey_keeps_the_data_and_only_the_new_key_opens(keyring, demo_db, monkeypatch, capsys):
    old_key = encryption.encrypt_database().key
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    before_rows = memory_rows()
    capsys.readouterr()

    assert main.main(["db", "rekey"]) == 0
    out = capsys.readouterr().out
    new_key = keyring.entries[str(demo_db.resolve())]
    assert new_key != old_key
    assert out.count(db_driver.format_recovery_key(new_key)) == 1
    assert old_key not in out and old_key[:8] not in out

    assert memory_rows() == before_rows
    with pytest.raises(db_driver.DatabaseKeyError):
        db_driver.connect(demo_db, read_only=True, key=old_key, encrypted=True)
    database.verify_database_file(demo_db, database.MIGRATIONS[-1][0], expected_counts=counts(demo_db), key=new_key,
                                  encrypted=True)

    # the verified copy made before the change is still under the old key and is listed
    backups = [p for p in demo_db.parent.iterdir() if ".backup-" in p.name
               and db_driver.file_state(p) == "encrypted"]
    assert len(backups) == 1
    assert counts(backups[0], key=old_key, encrypted=True) == counts(demo_db)
    assert "Still encrypted with the OLD key (1)" in out and backups[0].name in out


def test_rekey_with_a_failing_keyring_leaves_the_old_key_working(keyring, demo_db, monkeypatch):
    old_key = encryption.encrypt_database().key
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    before_rows = memory_rows()
    keyring.fail_store = True

    with pytest.raises(encryption.EncryptionError, match="back on the old key"):
        encryption.rekey_database()
    assert keyring.entries[str(demo_db.resolve())] == old_key
    assert memory_rows() == before_rows  # opened with the keyring's (old) key


def test_rekey_that_does_not_verify_goes_back_to_the_old_key(keyring, demo_db, monkeypatch):
    old_key = encryption.encrypt_database().key
    monkeypatch.setenv("JULI_DB_ENCRYPTION", "on")
    before_rows = memory_rows()
    real_verify = encryption.verify_database_file
    calls = []

    def fail_first(*args, **kwargs):
        calls.append(kwargs.get("key"))
        if len(calls) == 1:  # the check under the new key (the backup's goes through database)
            raise RuntimeError("verification failed (row counts differ in incidents)")
        return real_verify(*args, **kwargs)

    monkeypatch.setattr(encryption, "verify_database_file", fail_first)
    with pytest.raises(encryption.EncryptionError, match="back on the old key"):
        encryption.rekey_database()
    assert keyring.entries[str(demo_db.resolve())] == old_key
    assert memory_rows() == before_rows


def test_rekey_dry_run_and_refusals_change_nothing(keyring, demo_db, monkeypatch, capsys):
    with pytest.raises(encryption.EncryptionError, match="not encrypted"):
        encryption.rekey_database()
    old_key = encryption.encrypt_database().key
    capsys.readouterr()
    before = files_in(demo_db.parent)
    original = digest(demo_db)

    assert main.main(["db", "rekey", "--dry-run"]) == 0
    assert "key is unchanged" in capsys.readouterr().out
    monkeypatch.setattr(encryption, "active_collector_units", lambda: ["juli-collector.timer"])
    assert main.main(["db", "rekey"]) == 1
    assert encryption.STOP_HINT in capsys.readouterr().err

    assert files_in(demo_db.parent) == before and digest(demo_db) == original
    assert keyring.entries[str(demo_db.resolve())] == old_key


# --- the real-database guard and the single connection path -------------------------

def test_guard_keeps_encryption_commands_away_from_the_real_database(keyring, monkeypatch):
    monkeypatch.delenv("JULI_DB_PATH")
    with pytest.raises(pytest.fail.Exception, match="real database"):
        encryption.encrypt_database(dry_run=True)
    with pytest.raises(pytest.fail.Exception, match="real database"):
        db_driver.connect(REAL_DB_PATH, read_only=True, encrypted=False)


# Driver-specific names: a sqlite3 class used on a sqlcipher3 connection fails at run time
# (sqlite3.Row on a sqlcipher3 cursor raised TypeError in the repository).
_DRIVER_ONLY = re.compile(
    r"sqlite3\.(connect|Row|Error|DatabaseError|IntegrityError|OperationalError|"
    r"ProgrammingError|InterfaceError|NotSupportedError|Cursor)\b"
    r"|isinstance\([^)]*sqlite3|import sqlcipher3|from sqlcipher3")
# Deliberate: encryption.py proves that a new file is unreadable by plain SQLite.
_ALLOWED = {("encryption.py", "sqlite3.connect(db_driver._target(path, read_only=True), uri=True)"),
            ("encryption.py", "except sqlite3.DatabaseError:")}


def test_application_code_uses_sqlite_only_through_the_driver():
    from app.config import PROJECT_ROOT

    offenders = []
    for path in list((PROJECT_ROOT / "app").rglob("*.py")) + [PROJECT_ROOT / "main.py"]:
        if path.name == "db_driver.py":
            continue
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if _DRIVER_ONLY.search(line) and not any(
                    path.name == name and fragment in line for name, fragment in _ALLOWED):
                offenders.append(f"{path.relative_to(PROJECT_ROOT)}:{number}: {line.strip()}")
    assert offenders == []


def test_the_static_check_catches_the_repository_bug():
    assert _DRIVER_ONLY.search("            connection.row_factory = sqlite3.Row")
    assert _DRIVER_ONLY.search("    except sqlite3.IntegrityError:")
    assert _DRIVER_ONLY.search("isinstance(error, sqlite3.OperationalError)")
    assert not _DRIVER_ONLY.search("def _open(self) -> sqlite3.Connection:")
