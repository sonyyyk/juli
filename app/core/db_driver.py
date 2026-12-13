"""The one place that opens JULI's SQLite database, plain or encrypted (SQLCipher).

``JULI_DB_ENCRYPTION`` (off by default) chooses the mode. When it is on:

* the key is a random 32-byte raw key (``PRAGMA key = "x'<64 hex>'"``, no KDF), read
  from the system keyring on every connection (``app.core.keystore``) or passed as
  ``key=`` (tests, ``main.py db ...``); it never comes from the environment;
* a plaintext database file is refused, never opened, and no database is created
  without the key;
* a wrong or missing key gives ``DatabaseKeyError`` at once, not a connection that
  fails later.

When it is off, a file that is not a plaintext SQLite database (most likely an
encrypted one) is refused with ``EncryptionStateError``.

The key never appears in messages, logs or ``repr``.
"""

from pathlib import Path
import re
import sqlite3
from urllib.parse import quote

from app.config import get_db_encryption

try:  # optional: only needed when the database is encrypted
    import sqlcipher3.dbapi2 as sqlcipher
except ImportError:  # pragma: no cover - depends on the environment
    sqlcipher = None

SQLITE_HEADER = b"SQLite format 3\x00"
_KEY_PATTERN = re.compile(r"[0-9a-f]{64}")

def _both(name: str) -> tuple[type[BaseException], ...]:
    return (getattr(sqlite3, name),) + (
        (getattr(sqlcipher, name),) if sqlcipher is not None else ())


# Exceptions of both drivers: catch these, never the sqlite3 classes alone.
ERRORS = _both("Error")
DATABASE_ERRORS = _both("DatabaseError")
INTEGRITY_ERRORS = _both("IntegrityError")
OPERATIONAL_ERRORS = _both("OperationalError")


class DatabaseAccessError(RuntimeError):
    """The database cannot be opened in the configured encryption mode."""


class KeystoreError(DatabaseAccessError):
    """The system keyring (secret-tool) is missing, locked or failed."""


class DatabaseKeyError(DatabaseAccessError):
    """No key, or the key does not open the database."""


class EncryptionStateError(DatabaseAccessError):
    """The file's state (plaintext / encrypted) does not match JULI_DB_ENCRYPTION."""


def sqlcipher_available() -> bool:
    return sqlcipher is not None


def require_sqlcipher():
    if sqlcipher is None:
        raise DatabaseAccessError(
            "JULI_DB_ENCRYPTION is on but the sqlcipher3 package is not installed "
            "(pip install -r requirements.txt)")
    return sqlcipher


def normalize_key(text: str) -> str:
    """A key typed as 64 hex digits, spaces and dashes allowed -> lowercase hex.

    Raises ``ValueError`` without echoing the input."""
    key = re.sub(r"[\s-]", "", text).lower()
    if not _KEY_PATTERN.fullmatch(key):
        raise ValueError("a database key is 64 hexadecimal digits")
    return key


def format_recovery_key(key: str) -> str:
    """64 hex digits in 8 groups of 8, easier to write down and type."""
    key = normalize_key(key)
    return " ".join(key[i:i + 8] for i in range(0, 64, 8))


def file_state(path: Path) -> str:
    """'missing', 'empty', 'plaintext' (SQLite header) or 'encrypted' (anything else)."""
    try:
        with open(path, "rb") as handle:
            head = handle.read(len(SQLITE_HEADER))
    except FileNotFoundError:
        return "missing"
    if not head:
        return "empty"
    return "plaintext" if head == SQLITE_HEADER else "encrypted"


def connect(path: Path, *, read_only: bool = False, key: str | None = None,
            encrypted: bool | None = None):
    """Open ``path`` in the configured (or given) mode and return the connection.

    ``read_only`` opens with ``mode=ro`` (the file must exist). ``key`` overrides
    the keyring; ``encrypted`` overrides ``JULI_DB_ENCRYPTION``. The caller sets
    pragmas such as ``foreign_keys``; the connection is closed on any failure here.
    """
    path = Path(path)
    if encrypted is None:
        encrypted = get_db_encryption()
    state = file_state(path)
    if not encrypted:
        if state == "encrypted":
            raise EncryptionStateError(
                f"{path} is not a plaintext SQLite database (it looks encrypted); "
                "set JULI_DB_ENCRYPTION=on to open it")
        return sqlite3.connect(_target(path, read_only), uri=read_only)

    module = require_sqlcipher()
    if state == "plaintext":
        raise EncryptionStateError(
            f"JULI_DB_ENCRYPTION is on but {path} is not encrypted; "
            "encrypt it with: main.py db encrypt")
    if key is None:
        key = load_required_key(path)
    key = normalize_key(key)
    connection = module.connect(_target(path, read_only), uri=read_only)
    try:
        apply_key(connection, key)
        try:
            connection.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except module.DatabaseError:
            raise DatabaseKeyError(f"the key does not open {path}") from None
    except BaseException:
        connection.close()
        raise
    return connection


def load_required_key(path: Path) -> str:
    """The keyring's key for ``path``; ``DatabaseKeyError`` when there is none."""
    from app.core import keystore

    key = keystore.load_key(path)
    if key is None:
        raise DatabaseKeyError(
            f"no key for {path} in the system keyring; restore it with: main.py db restore-key")
    return key


def apply_key(connection, key: str) -> None:
    """Key a fresh SQLCipher connection (raw key, no KDF); quiet SQLCipher's own log."""
    key = normalize_key(key)  # only hex digits reach the SQL text
    try:
        connection.execute("PRAGMA cipher_log_level = NONE")
    except Exception:  # older SQLCipher without the pragma
        pass
    connection.execute(f"PRAGMA key = \"x'{key}'\"")


def row_factory(connection):
    """The ``Row`` class that matches ``connection``'s driver."""
    if sqlcipher is not None and isinstance(connection, sqlcipher.Connection):
        return sqlcipher.Row
    return sqlite3.Row


def _target(path: Path, read_only: bool) -> str:
    if read_only:
        return f"file:{quote(str(Path(path).resolve()))}?mode=ro"
    return str(path)
