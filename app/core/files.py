"""Private folders and files for JULI's data (owner only).

Only what JULI creates gets these modes: an existing folder or file is never
changed, because a configured path may point into a shared place such as /tmp.
"""

import os
from pathlib import Path

PRIVATE_DIR_MODE = 0o700
PRIVATE_FILE_MODE = 0o600


def make_private_dirs(path: Path) -> None:
    """Create ``path`` and its missing parents with mode 0700; existing folders stay as they are."""
    missing = []
    current = Path(path)
    while not current.exists():
        missing.append(current)
        current = current.parent
    for folder in reversed(missing):
        try:
            folder.mkdir(mode=PRIVATE_DIR_MODE)
        except FileExistsError:
            continue  # created meanwhile by another process: not ours to change
        os.chmod(folder, PRIVATE_DIR_MODE)  # the umask may have cut the mode


def create_private_file(path: Path) -> None:
    """Create an empty file with mode 0600; raise ``FileExistsError`` if it exists."""
    descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, PRIVATE_FILE_MODE)
    os.close(descriptor)
