"""Encrypting and decrypting the JULI database file (``main.py db ...``).

Nothing here deletes a file. ``encrypt`` keeps the original plaintext file as
``<db>.plaintext-YYYYMMDD`` (mode 0600), ``decrypt`` keeps the encrypted one as
``<db>.encrypted-YYYYMMDD``, and ``encrypt_backups`` writes ``<copy>.enc`` beside
each plaintext copy and leaves the copy where it is. The user removes these files
when they decide to.

Every new file is checked by content before it is used: ``user_version``,
``integrity_check`` and the row count of every table equal to the source. The
sources are opened read-only.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess

from app.config import get_db_encryption
from app.core import database, db_driver, keystore
from app.core.database import (
    _free_backup_path, copy_database, table_counts, verify_database_file,
)
from app.core.files import PRIVATE_FILE_MODE, create_private_file

COLLECTOR_UNITS = ("juli-collector.timer", "juli-collector.service")
STOP_HINT = "systemctl --user stop juli-collector.timer"
_SIDE_FILES = ("-journal", "-wal", "-shm")
_ACTIVE_STATES = {"active", "activating", "reloading", "deactivating"}


class EncryptionError(RuntimeError):
    """A precondition failed or a new file did not verify; the database is unchanged."""


@dataclass
class ConversionResult:
    database: Path
    kept_original: Path | None  # the previous file, kept under a new name
    backup: Path | None
    counts: dict[str, int]
    version: int
    dry_run: bool
    key: str | None = field(default=None, repr=False)  # encrypt only; shown once
    key_reused: bool = False


@dataclass
class BackupConversion:
    source: Path
    target: Path
    status: str  # 'would encrypt', 'encrypted', 'already encrypted', 'failed'
    detail: str = ""


@dataclass
class Status:
    database: Path
    setting: bool
    state: str
    sqlcipher: bool
    key_in_keyring: bool | None
    keyring_error: str | None
    key_opens: bool | None
    version: int | None
    counts: dict[str, int] | None
    plaintext_files: list[Path]


# --- preconditions -----------------------------------------------------------------

def active_collector_units() -> list[str]:
    """Collector units that are running or scheduled; empty without systemd."""
    active = []
    for unit in COLLECTOR_UNITS:
        try:
            result = subprocess.run(["systemctl", "--user", "is-active", unit],
                                    capture_output=True, text=True, timeout=10, check=False)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
        if result.stdout.strip() in _ACTIVE_STATES:
            active.append(unit)
    return active


def _require_collector_stopped() -> None:
    active = active_collector_units()
    if active:
        raise EncryptionError(
            f"the Collector is active ({', '.join(active)}); stop it first: {STOP_HINT}")


def _require_quiet_file(path: Path) -> None:
    if not path.is_file():
        raise EncryptionError(f"no database at {path}")
    for suffix in _SIDE_FILES:
        side = path.with_name(path.name + suffix)
        if side.exists():
            raise EncryptionError(
                f"{side} exists: a JULI process may still use the database; close every "
                "JULI window and process and try again")


def _free_name(path: Path, label: str, stamp: datetime) -> Path:
    base = f"{path.name}.{label}-{stamp:%Y%m%d}"
    for name in [base, f"{base}-{stamp:%H%M%S}"] + [
            f"{base}-{stamp:%H%M%S}-{n}" for n in range(2, 100)]:
        candidate = path.with_name(name)
        if not candidate.exists():
            return candidate
    raise EncryptionError(f"no free file name for {base}")


def _work_file(path: Path, label: str) -> Path:
    work = path.with_name(f"{path.name}.{label}")
    if work.exists():
        raise EncryptionError(
            f"{work} is left from an earlier attempt; JULI does not delete it. Check and "
            "remove it yourself, then try again")
    return work


# --- encrypt / decrypt ------------------------------------------------------------

def encrypt_database(*, dry_run: bool = False, path: Path | None = None,
                     new_key: str | None = None) -> ConversionResult:
    """Encrypt the plaintext database in place; the original stays as ``.plaintext-*``.

    The key in the keyring for this database is reused (e.g. after ``decrypt``);
    otherwise a new random key is made and stored before the file is replaced.
    """
    module = db_driver.require_sqlcipher()
    path = Path(path) if path is not None else database.get_db_path()
    _require_collector_stopped()
    _require_quiet_file(path)
    if db_driver.file_state(path) != "plaintext":
        raise EncryptionError(f"{path} is not a plaintext SQLite database (already encrypted?)")
    stored = keystore.load_key(path)  # also proves that the keyring answers
    work = _work_file(path, "encrypting")
    version, counts = _read_source(path, key=None, encrypted=False)
    if dry_run:
        return ConversionResult(path, None, None, counts, version, dry_run=True,
                                key_reused=stored is not None)

    key = stored or (db_driver.normalize_key(new_key) if new_key else secrets.token_hex(32))
    stamp = datetime.now(timezone.utc)
    backup = _backup(path, version, key=None, encrypted=False, stamp=stamp)
    _export(module, path, work, version, source_key=None, target_key=key)
    _verify_new_file(work, version, counts, key=key, encrypted=True)
    if stored is None:
        keystore.store_key(path, key)  # read back inside; before anything is replaced
    elif keystore.load_key(path) != key:
        raise EncryptionError("the keyring entry changed during encryption; nothing replaced")
    kept = _swap(path, work, _free_name(path, "plaintext", stamp))
    verify_database_file(path, version, expected_counts=counts, key=None, encrypted=True)
    return ConversionResult(path, kept, backup, counts, version, dry_run=False, key=key,
                            key_reused=stored is not None)


def decrypt_database(*, dry_run: bool = False, path: Path | None = None) -> ConversionResult:
    """Decrypt the database in place; the encrypted file stays as ``.encrypted-*``.

    The key stays in the keyring."""
    module = db_driver.require_sqlcipher()
    path = Path(path) if path is not None else database.get_db_path()
    _require_collector_stopped()
    _require_quiet_file(path)
    if db_driver.file_state(path) != "encrypted":
        raise EncryptionError(f"{path} is not encrypted")
    key = db_driver.load_required_key(path)
    work = _work_file(path, "decrypting")
    version, counts = _read_source(path, key=key, encrypted=True)
    if dry_run:
        return ConversionResult(path, None, None, counts, version, dry_run=True)

    stamp = datetime.now(timezone.utc)
    backup = _backup(path, version, key=key, encrypted=True, stamp=stamp)
    _export(module, path, work, version, source_key=key, target_key=None)
    _verify_new_file(work, version, counts, key=None, encrypted=False)
    kept = _swap(path, work, _free_name(path, "encrypted", stamp))
    verify_database_file(path, version, expected_counts=counts, encrypted=False)
    return ConversionResult(path, kept, backup, counts, version, dry_run=False)


@dataclass
class RekeyResult:
    database: Path
    backup: Path | None  # verified copy, still under the old key
    counts: dict[str, int]
    version: int
    dry_run: bool
    old_key_copies: list[Path]  # encrypted files that the old key still opens
    key: str | None = field(default=None, repr=False)  # the new key; shown once


def rekey_database(*, dry_run: bool = False, path: Path | None = None,
                   new_key: str | None = None) -> RekeyResult:
    """Change the key of the encrypted database in place (``PRAGMA rekey``).

    Order: verified copy under the old key -> rekey -> check by content with the new
    key, and that the old key no longer opens the file -> store the new key in the
    keyring and read it back. If the keyring does not take it, the database goes
    back to the old key, so the keyring entry still opens it. Copies under the old
    key are listed, never changed or removed.
    """
    db_driver.require_sqlcipher()
    path = Path(path) if path is not None else database.get_db_path()
    _require_collector_stopped()
    _require_quiet_file(path)
    if db_driver.file_state(path) != "encrypted":
        raise EncryptionError(f"{path} is not encrypted; there is no key to change")
    old_key = db_driver.load_required_key(path)
    version, counts = _read_source(path, key=old_key, encrypted=True)
    if dry_run:
        return RekeyResult(path, None, counts, version, True,
                           _copies_opened_by(path, old_key))

    key = db_driver.normalize_key(new_key) if new_key else secrets.token_hex(32)
    if key == old_key:
        raise EncryptionError("the new key equals the old one")
    backup = _backup(path, version, key=old_key, encrypted=True,
                     stamp=datetime.now(timezone.utc))
    _rekey(path, old_key, key)
    try:
        verify_database_file(path, version, expected_counts=counts, key=key, encrypted=True)
        if _opens(path, old_key):
            raise EncryptionError("the old key still opens the database after rekey")
    except (RuntimeError, *db_driver.ERRORS) as exc:
        _rekey(path, key, old_key)
        raise EncryptionError(f"the database did not verify under the new key ({exc}); it "
                              f"is back on the old key (verified copy: {backup.name})") from None
    try:
        keystore.store_key(path, key)
    except BaseException as exc:
        _rekey(path, key, old_key)
        verify_database_file(path, version, expected_counts=counts, key=old_key, encrypted=True)
        if keystore.load_key(path) != old_key:  # the entry may have changed before the failure
            keystore.store_key(path, old_key)
        raise EncryptionError(
            f"the keyring did not accept the new key ({exc}); the database is back on the "
            "old key and unchanged") from None
    verify_database_file(path, version, expected_counts=counts, key=None, encrypted=True)
    return RekeyResult(path, backup, counts, version, False, _copies_opened_by(path, old_key),
                       key=key)


def _rekey(path: Path, old_key: str, new_key: str) -> None:
    connection = db_driver.connect(path, key=old_key, encrypted=True)
    try:
        connection.isolation_level = None
        connection.execute(f"PRAGMA rekey = \"x'{db_driver.normalize_key(new_key)}'\"")
    finally:
        connection.close()
    _fsync(path)


def _opens(path: Path, key: str) -> bool:
    try:
        db_driver.connect(path, read_only=True, key=key, encrypted=True).close()
        return True
    except db_driver.DatabaseKeyError:
        return False


def _copies_opened_by(path: Path, key: str) -> list[Path]:
    """Encrypted files beside the database (not the database itself) that ``key`` opens."""
    found = []
    for candidate in sorted(path.parent.glob(f"{path.name}.*")):
        if (candidate.is_file() and not candidate.name.endswith(_SIDE_FILES)
                and db_driver.file_state(candidate) == "encrypted"):
            try:
                if _opens(candidate, key):
                    found.append(candidate)
            except (RuntimeError, *db_driver.ERRORS):
                continue
    return found


def _read_source(path: Path, *, key, encrypted) -> tuple[int, dict[str, int]]:
    connection = db_driver.connect(path, read_only=True, key=key, encrypted=encrypted)
    try:
        check = connection.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise EncryptionError(f"{path} fails integrity_check ({check!r}); nothing changed")
        return connection.execute("PRAGMA user_version").fetchone()[0], table_counts(connection)
    finally:
        connection.close()


def _backup(path: Path, version: int, *, key, encrypted, stamp: datetime) -> Path:
    """A verified copy in the database's own mode; old backups are never rotated here."""
    target = _free_backup_path(path, stamp, version)
    connection = db_driver.connect(path, key=key, encrypted=encrypted)
    try:
        copy_database(connection, target, key=key, encrypted=encrypted)
    except (OSError, RuntimeError, *db_driver.ERRORS) as exc:
        raise EncryptionError(f"could not back up the database to {target}: {exc}") from None
    finally:
        connection.close()
    return target


def _export(module, source: Path, target: Path, version: int, *,
            source_key: str | None, target_key: str | None) -> None:
    """sqlcipher_export from ``source`` (read-only) into the new file ``target``."""
    create_private_file(target)
    connection = module.connect(db_driver._target(source, read_only=True), uri=True)
    connection.isolation_level = None
    try:
        if source_key is not None:
            db_driver.apply_key(connection, source_key)
        if target_key is None:
            key_sql = "''"  # an empty key: a plaintext database
        else:
            key_sql = f"\"x'{db_driver.normalize_key(target_key)}'\""
        connection.execute(f"ATTACH DATABASE ? AS converted KEY {key_sql}",
                           (str(target),))
        try:
            connection.execute("SELECT sqlcipher_export('converted')")
            connection.execute(f"PRAGMA converted.user_version = {int(version)}")
        finally:
            connection.execute("DETACH DATABASE converted")
    finally:
        connection.close()
    _fsync(target)


def _verify_new_file(path: Path, version: int, counts: dict[str, int], *, key, encrypted) -> None:
    try:
        verify_database_file(path, version, expected_counts=counts, key=key, encrypted=encrypted)
    except (RuntimeError, *db_driver.ERRORS) as exc:
        raise EncryptionError(f"the new file {path} did not verify ({exc}); the database is "
                              f"unchanged and {path} is left for you to inspect") from None
    if encrypted and _plain_sqlite_reads(path):
        raise EncryptionError(f"{path} can be read without the key; the database is unchanged")


def _plain_sqlite_reads(path: Path) -> bool:
    if db_driver.file_state(path) == "plaintext":
        return True
    connection = sqlite3.connect(db_driver._target(path, read_only=True), uri=True)
    try:
        connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
        return True
    except sqlite3.DatabaseError:
        return False
    finally:
        connection.close()


def _swap(path: Path, work: Path, keep_as: Path) -> Path:
    """Keep the current file under ``keep_as`` (a hard link, mode 0600), then put
    ``work`` in its place atomically."""
    os.link(path, keep_as)
    os.chmod(keep_as, PRIVATE_FILE_MODE)
    os.chmod(work, PRIVATE_FILE_MODE)
    os.replace(work, path)
    _fsync_dir(path.parent)
    return keep_as


def _fsync(path: Path) -> None:
    descriptor = os.open(path, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def _fsync_dir(folder: Path) -> None:
    descriptor = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


# --- old plaintext copies ---------------------------------------------------------

def plaintext_copies(path: Path) -> list[Path]:
    """``<db>.backup-*`` and ``<db>.plaintext-*`` files that are plaintext SQLite."""
    found = []
    for pattern in (f"{path.name}.backup-*", f"{path.name}.plaintext-*"):
        for candidate in path.parent.glob(pattern):
            if (candidate.is_file() and not candidate.name.endswith((".enc", *_SIDE_FILES))
                    and db_driver.file_state(candidate) == "plaintext"):
                found.append(candidate)
    return sorted(found)


def encrypt_backups(*, dry_run: bool = False, path: Path | None = None) -> list[BackupConversion]:
    """Write a verified encrypted ``<copy>.enc`` beside every plaintext copy.

    Uses the database's key from the keyring (the database must be encrypted and the
    key must open it). The plaintext copies are opened read-only and never removed.
    """
    module = db_driver.require_sqlcipher()
    path = Path(path) if path is not None else database.get_db_path()
    if db_driver.file_state(path) != "encrypted":
        raise EncryptionError(f"{path} is not encrypted; run main.py db encrypt first")
    key = db_driver.load_required_key(path)
    db_driver.connect(path, read_only=True, key=key, encrypted=True).close()  # key opens it

    results = []
    for source in plaintext_copies(path):
        target = source.with_name(source.name + ".enc")
        try:
            version, counts = _read_source(source, key=None, encrypted=False)
            if target.exists():
                _verify_new_file(target, version, counts, key=key, encrypted=True)
                results.append(BackupConversion(source, target, "already encrypted"))
                continue
            if dry_run:
                results.append(BackupConversion(source, target, "would encrypt"))
                continue
            _export(module, source, target, version, source_key=None, target_key=key)
            _verify_new_file(target, version, counts, key=key, encrypted=True)
            results.append(BackupConversion(source, target, "encrypted"))
        except (OSError, RuntimeError, *db_driver.ERRORS) as exc:
            results.append(BackupConversion(source, target, "failed", str(exc)))
    return results


def removal_command(paths: list[Path]) -> str:
    """The command the user may run to remove plaintext files; JULI never runs it."""
    return "shred -u -- " + " ".join(f"'{p}'" for p in paths)


# --- key recovery and status ------------------------------------------------------

def restore_key(key_text: str, *, path: Path | None = None) -> str:
    """Store a recovery key in the keyring after it has opened the database.

    Returns 'stored' or 'already stored'. A different existing entry is never
    overwritten."""
    path = Path(path) if path is not None else database.get_db_path()
    key = db_driver.normalize_key(key_text)
    if db_driver.file_state(path) != "encrypted":
        raise EncryptionError(f"{path} is not encrypted")
    db_driver.connect(path, read_only=True, key=key, encrypted=True).close()  # wrong key raises
    stored = keystore.load_key(path)
    if stored == key:
        return "already stored"
    if stored is not None:
        raise EncryptionError(
            "the keyring already holds a different key for this database; JULI does not "
            f"overwrite it. Remove it yourself if it is wrong: {keystore.clear_command(path)}")
    keystore.store_key(path, key)
    return "stored"


def database_status(path: Path | None = None) -> Status:
    """What ``main.py db status`` shows; never prints or returns the key."""
    path = Path(path) if path is not None else database.get_db_path()
    state = db_driver.file_state(path)
    in_keyring = opens = version = counts = keyring_error = None
    try:
        in_keyring = keystore.load_key(path) is not None
    except db_driver.KeystoreError as exc:
        keyring_error = str(exc)
    if state in ("plaintext", "encrypted"):
        encrypted = state == "encrypted"
        try:
            connection = db_driver.connect(path, read_only=True, encrypted=encrypted)
            try:
                version = connection.execute("PRAGMA user_version").fetchone()[0]
                counts = table_counts(connection)
            finally:
                connection.close()
            opens = True if encrypted else None
        except db_driver.DatabaseKeyError:
            opens = False
        except (RuntimeError, *db_driver.ERRORS):
            opens = False if encrypted else None
    plaintext = sorted(candidate for candidate in path.parent.iterdir()
                       if candidate.is_file() and db_driver.file_state(candidate) == "plaintext") \
        if path.parent.is_dir() else []
    return Status(path, get_db_encryption(), state, db_driver.sqlcipher_available(),
                  in_keyring, keyring_error, opens, version, counts, plaintext)
