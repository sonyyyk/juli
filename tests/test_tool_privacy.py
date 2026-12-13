"""Tools never collect secrets (data hygiene, layer 4).

Every registered tool is called for real and its result is searched, at any depth,
for keys that would carry a command line, the environment, the executable path,
the user of a process, its working folder, open files or connections. A source
scan also forbids the psutil calls that read them. A new tool with a required
parameter must get its arguments in ``ARGUMENTS`` here, so it cannot skip the check.
"""

import inspect
import os
from pathlib import Path
import re

import pytest

from app.tools.registry import TOOL_REGISTRY

FORBIDDEN_KEYS = frozenset({
    "cmdline", "environ", "env", "exe", "username",
    "cwd", "open_files", "connections", "uids", "gids", "terminal",
})
FORBIDDEN_CALLS = re.compile(
    r"\.(cmdline|environ|username|exe|open_files|connections|net_connections|cwd|uids|gids"
    r"|terminal)\s*\(")
TOOLS_DIR = Path(__file__).resolve().parent.parent / "app" / "tools"

# Arguments for tools with required parameters; every other tool is called without any.
ARGUMENTS = {"get_process_info": {"pid": os.getpid()}}


def forbidden_keys(value, path="data"):
    """Paths of forbidden keys in a JSON-like value, case-insensitively."""
    found = []
    if isinstance(value, dict):
        for key, item in value.items():
            if isinstance(key, str) and key.lower() in FORBIDDEN_KEYS:
                found.append(f"{path}.{key}")
            found.extend(forbidden_keys(item, f"{path}.{key}"))
    elif isinstance(value, (list, tuple)):
        for index, item in enumerate(value):
            found.extend(forbidden_keys(item, f"{path}[{index}]"))
    return found


def required_parameters(tool) -> set[str]:
    return {name for name, parameter in inspect.signature(tool).parameters.items()
            if parameter.default is inspect.Parameter.empty
            and parameter.kind not in (parameter.VAR_POSITIONAL, parameter.VAR_KEYWORD)}


@pytest.mark.parametrize("name", sorted(TOOL_REGISTRY))
def test_tool_result_has_no_secret_keys(name):
    tool = TOOL_REGISTRY[name]
    missing = required_parameters(tool) - set(ARGUMENTS.get(name, {}))
    assert not missing, (f"add arguments for {name} ({', '.join(sorted(missing))}) to "
                         "ARGUMENTS in tests/test_tool_privacy.py")

    result = tool(**ARGUMENTS.get(name, {}))

    assert result["status"] in ("success", "partial", "error")
    found = forbidden_keys(result["data"]) + forbidden_keys(result["error"], "error")
    assert not found, f"{name} returns secret keys: {', '.join(found)}"


def test_the_key_search_sees_nested_keys():
    assert forbidden_keys({"processes": [{"pid": 1, "Cmdline": "x"}], "a": {"env": {}}}) == [
        "data.processes[0].Cmdline", "data.a.env"]


def test_tool_code_does_not_read_secret_process_attributes():
    offenders = []
    for path in sorted(TOOLS_DIR.rglob("*.py")):
        for number, line in enumerate(path.read_text().splitlines(), start=1):
            if FORBIDDEN_CALLS.search(line):
                offenders.append(f"{path.relative_to(TOOLS_DIR)}:{number}: {line.strip()}")
    assert not offenders, "tools must not read these process attributes:\n" + "\n".join(offenders)


def test_tools_ask_psutil_only_for_safe_attributes():
    """``process_iter(attrs=[...])`` / ``as_dict(attrs=[...])`` must not list secret attributes."""
    for path in sorted(TOOLS_DIR.rglob("*.py")):
        for match in re.finditer(r"attrs\s*=\s*[\[(]([^\])]*)[\])]", path.read_text()):
            attributes = set(re.findall(r"[\"'](\w+)[\"']", match.group(1)))
            assert not attributes & FORBIDDEN_KEYS, f"{path.name}: {attributes & FORBIDDEN_KEYS}"
