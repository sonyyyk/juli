"""Sanitization of stored tool output (memory step M3, open question 8.2).

Rules, applied to every string in a JSON-like value (dict keys included), in
this order:

1. the current user's home directory at a path boundary -> ``~``
   (``/home/alice/x`` -> ``~/x``; ``/home/alice2`` is not her home);
2. any other ``/home/<name>`` -> ``/home/<user>``;
3. the current user's name as a separate word -> ``<user>`` (skipped for names
   shorter than 3 characters, which would match by accident).

Numbers, booleans and ``None`` are returned unchanged. The functions are pure;
the repository applies them before the 64 KiB payload limit (C13).
"""

from dataclasses import dataclass
import getpass
import os
from pathlib import Path
import re
from typing import Any

USER_PLACEHOLDER = "<user>"
MIN_USERNAME_LENGTH = 3

# A path component: what may appear in a user name or directory name.
_NAME = r"[\w.-]"
# Not preceded by a path or name character: "/mnt/home/alice" is not a home path.
_START = r"(?<![\w.\-/~])"
_OTHER_HOME = re.compile(_START + r"/home/" + _NAME + r"+")


@dataclass(frozen=True)
class Sanitizer:
    """Replaces the user's home, other home directories, and the user name."""

    home: str | None
    username: str | None

    def __post_init__(self) -> None:
        home = self.home.rstrip("/") if isinstance(self.home, str) else None
        # "/" or a relative path would turn every path into "~".
        if not home or not home.startswith("/"):
            home = None
        object.__setattr__(self, "home", home)
        username = self.username if isinstance(self.username, str) else None
        if username is not None and len(username) < MIN_USERNAME_LENGTH:
            username = None
        object.__setattr__(self, "username", username)
        object.__setattr__(self, "_home_pattern", None if home is None else re.compile(
            _START + re.escape(home) + r"(?!" + _NAME + r")"))
        object.__setattr__(self, "_user_pattern", None if username is None else re.compile(
            r"(?<!" + _NAME + r")" + re.escape(username) + r"(?!" + _NAME + r")"))

    def text(self, value: str) -> str:
        if self._home_pattern is not None:
            value = self._home_pattern.sub("~", value)
        value = _OTHER_HOME.sub("/home/" + USER_PLACEHOLDER, value)
        if self._user_pattern is not None:
            value = self._user_pattern.sub(USER_PLACEHOLDER, value)
        return value

    def __call__(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.text(value)
        if isinstance(value, dict):
            return {
                (self.text(key) if isinstance(key, str) else key): self(item)
                for key, item in value.items()
            }
        if isinstance(value, (list, tuple)):
            return [self(item) for item in value]
        return value


def current_sanitizer() -> Sanitizer:
    """A sanitizer for the user running JULI; unknown parts are simply not replaced."""
    try:
        home: str | None = str(Path.home())
    except (RuntimeError, KeyError, OSError):
        home = None
    try:
        username: str | None = getpass.getuser()
    except (KeyError, OSError, ImportError):
        username = os.environ.get("USER")
    return Sanitizer(home=home, username=username)
