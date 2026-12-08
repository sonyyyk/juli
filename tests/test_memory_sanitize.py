"""Sanitization of stored tool output (memory step M3, open question 8.2)."""

import json

import pytest

from app.memory import repository as repository_module
from app.memory.repository import MemoryRepository
from app.memory.sanitize import Sanitizer, current_sanitizer

from conftest import StepClock

ALICE = Sanitizer(home="/home/alice", username="alice")


@pytest.mark.parametrize("text, expected", [
    ("/home/alice", "~"),
    ("/home/alice/", "~/"),
    ("/home/alice/.cache/x.log", "~/.cache/x.log"),
    ("cd /home/alice && ls", "cd ~ && ls"),
    ("'/home/alice/a b'", "'~/a b'"),
    # Any other home directory, including one that only starts like hers.
    ("/home/bob/notes.txt", "/home/<user>/notes.txt"),
    ("/home/alice2/x", "/home/<user>/x"),
    ("/home/alice.old", "/home/<user>"),
    ("/home/bob", "/home/<user>"),
    # Not a home path: /home is preceded by another path component.
    ("/mnt/home/bob/x", "/mnt/home/bob/x"),
    ("/home/", "/home/"),
    # The user name as a separate word.
    ("owner alice", "owner <user>"),
    ("alice@laptop", "<user>@laptop"),
    ("/var/lib/alice/data", "/var/lib/<user>/data"),
    ("user=alice,", "user=<user>,"),
    # Not inside other words.
    ("malice", "malice"),
    ("alice_bot", "alice_bot"),
    ("alice-dev", "alice-dev"),
    ("alice.old", "alice.old"),
    ("", ""),
])
def test_text_rules(text, expected):
    assert ALICE.text(text) == expected


def test_nested_values_and_keys_are_sanitized_and_other_types_kept():
    value = {
        "/home/alice/a": [{"owner": "alice", "size": 10, "ok": True, "none": None}],
        "ratio": 0.5,
        "paths": ("/home/bob/x", "/tmp/y"),
    }

    assert ALICE(value) == {
        "~/a": [{"owner": "<user>", "size": 10, "ok": True, "none": None}],
        "ratio": 0.5,
        "paths": ["/home/<user>/x", "/tmp/y"],
    }
    assert value["/home/alice/a"][0]["owner"] == "alice"  # the input is not modified


def test_short_user_names_are_not_replaced_but_the_home_still_is():
    short = Sanitizer(home="/home/al", username="al")

    assert short.text("al runs /home/al/x and also") == "al runs ~/x and also"


@pytest.mark.parametrize("home", ["/", "", "relative/home", None])
def test_an_unusable_home_is_ignored(home):
    sanitizer = Sanitizer(home=home, username=None)

    assert sanitizer.text("/usr/bin/x") == "/usr/bin/x"
    assert sanitizer.text("/home/bob/x") == "/home/<user>/x"


def test_a_home_outside_home_is_replaced_too():
    root = Sanitizer(home="/root", username="root")

    assert root.text("/root/.bashrc owned by root") == "~/.bashrc owned by <user>"
    assert root.text("/rootfs/x") == "/rootfs/x"


def test_current_sanitizer_uses_the_running_user(monkeypatch, tmp_path):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    sanitizer = current_sanitizer()

    assert sanitizer.home == str(tmp_path / "home")
    assert sanitizer.text(str(tmp_path / "home" / "x")) == "~/x"


# --- in the repository ------------------------------------------------------------------


@pytest.fixture
def alice_repo(memory_db):
    return MemoryRepository(clock=StepClock(), sanitizer=ALICE)


def test_payload_error_and_parameters_are_sanitized_when_stored(alice_repo):
    stored = alice_repo.record_tool_result({
        "tool": "get_system_state", "status": "partial",
        "data": {"cwd": "/home/alice/projects", "user": "alice", "memory": None},
        "error": {"code": "X", "message": "cannot read /home/bob/.config",
                  "details": {"path": "/home/alice/x"}},
    }, actor="rule", parameters={"path": "/home/alice/logs"})

    saved = alice_repo.get("tool_result", stored.id)
    assert saved.payload == {"cwd": "~/projects", "user": "<user>", "memory": None}
    assert saved.error == {"code": "X", "message": "cannot read /home/<user>/.config",
                           "details": {"path": "~/x"}}
    assert saved.parameters == {"path": "~/logs"}


def test_action_parameters_are_sanitized(alice_repo):
    from conftest import investigating_incident

    incident = investigating_incident(alice_repo)
    action = alice_repo.plan_action(incident.id, "read_check", "get_process_info", actor="user",
                                    parameters={"pid": 1, "note": "/home/alice/x"})

    assert alice_repo.get("diagnostic_action", action.id).parameters == {"pid": 1, "note": "~/x"}


def test_the_limit_applies_after_sanitization(alice_repo, monkeypatch):
    monkeypatch.setattr(repository_module, "PAYLOAD_LIMIT_BYTES", 300)
    # Over the limit before sanitization, under it after ("/home/alice" -> "~").
    data = {"paths": [f"/home/alice/projects/juli/{i:04d}" for i in range(10)]}
    assert len(json.dumps(data).encode()) > 300
    assert len(json.dumps(ALICE(data)).encode()) < 300

    stored = alice_repo.record_tool_result({"tool": "list_processes", "status": "success",
                                            "data": data, "error": None}, actor="rule")

    payload = alice_repo.get("tool_result", stored.id).payload
    assert payload == {"paths": [f"~/projects/juli/{i:04d}" for i in range(10)]}


def test_a_truncated_payload_reports_the_sanitized_size(alice_repo, monkeypatch):
    monkeypatch.setattr(repository_module, "PAYLOAD_LIMIT_BYTES", 300)
    data = {"paths": [f"/home/alice/{i:04d}" for i in range(40)]}

    stored = alice_repo.record_tool_result({"tool": "list_processes", "status": "success",
                                            "data": data, "error": None}, actor="rule")

    payload = alice_repo.get("tool_result", stored.id).payload
    sanitized_size = len(json.dumps(ALICE(data), ensure_ascii=False, sort_keys=True).encode())
    assert payload["truncated"] is True
    assert payload["original_size_bytes"] == sanitized_size
    assert "/home/alice" not in payload["preview"]
    assert payload["preview"].startswith('{"paths": ["~/0000"')
