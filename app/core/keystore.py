"""The database key in the system keyring (GNOME Secret Service via ``secret-tool``).

``secret-tool`` comes from the ``libsecret-tools`` package. The key passes only
through the tool's stdin and stdout: never in its arguments, the environment, a
file or a log. The entry's attributes are ``application = juli-database`` and
``db = <absolute database path>``, so moving the database needs
``main.py db restore-key``.

Every call asks the keyring again; nothing is cached.
"""

from pathlib import Path
import subprocess

from app.core.db_driver import KeystoreError, normalize_key

APPLICATION = "juli-database"
LABEL = "JULI database key"
TIMEOUT_SECONDS = 15
INSTALL_HINT = "install it with: sudo apt install libsecret-tools"


def attributes(path: Path) -> list[str]:
    return ["application", APPLICATION, "db", str(Path(path).resolve())]


def load_key(path: Path) -> str | None:
    """The key stored for ``path``, or None when there is none."""
    result = _run(["lookup", *attributes(path)])
    secret = result.stdout.strip()
    if result.returncode != 0 or not secret:
        if result.stderr.strip():
            raise KeystoreError(f"secret-tool lookup failed: {result.stderr.strip()}")
        return None
    try:
        return normalize_key(secret)
    except ValueError:
        raise KeystoreError("the keyring entry for the database is not a valid key") from None


def store_key(path: Path, key: str) -> None:
    """Store ``key`` for ``path`` and read it back; raise ``KeystoreError`` on any mismatch."""
    key = normalize_key(key)
    result = _run(["store", f"--label={LABEL}", *attributes(path)], stdin=key)
    if result.returncode != 0:
        raise KeystoreError(f"secret-tool store failed: {result.stderr.strip() or 'no details'}")
    if load_key(path) != key:
        raise KeystoreError("the key read back from the keyring differs from the stored one")


def check_available() -> None:
    """Raise ``KeystoreError`` unless the keyring answers (a lookup; nothing is written)."""
    result = _run(["lookup", "application", APPLICATION, "probe", "availability"])
    if result.returncode != 0 and result.stderr.strip():
        raise KeystoreError(f"the system keyring does not answer: {result.stderr.strip()}")


def clear_command(path: Path) -> str:
    """The command that removes the entry (for messages; JULI never runs it)."""
    return "secret-tool clear " + " ".join(f"'{part}'" for part in attributes(path))


def _run(arguments: list[str], stdin: str = "") -> subprocess.CompletedProcess:
    try:
        return subprocess.run(
            ["secret-tool", *arguments], input=stdin, capture_output=True, text=True,
            timeout=TIMEOUT_SECONDS, check=False)
    except FileNotFoundError:
        raise KeystoreError(f"secret-tool is not installed; {INSTALL_HINT}") from None
    except subprocess.TimeoutExpired:
        raise KeystoreError("the system keyring did not answer in time (is it unlocked?)") from None
