"""Read checks: DiagnosticAction -> tool_result -> Evidence (memory step M3)."""

import pytest

from app.core.database import get_connection
from app.memory import diagnostics
from app.memory.diagnostics import (
    parse_parameter_pairs,
    read_tool_names,
    run_read_check,
    validate_parameters,
)
from app.memory.errors import InvalidTransition, InvariantViolation, NotFound
from app.memory.evidence_summary import summarize_tool_result
from app.memory.repository import MemoryRepository
from app.memory.sanitize import Sanitizer
from app.tools import registry

from conftest import BOTH_DB_MODES, StepClock, hypothesis_in_testing, investigating_incident

pytestmark = BOTH_DB_MODES

MEMORY_TABLES = ("incidents", "observations", "hypotheses", "diagnostic_actions", "tool_results",
                 "evidence", "memory_relations", "knowledge", "memory_events")
DISK = {"total_bytes": 100 * 1024 ** 3, "used_bytes": 89 * 1024 ** 3,
        "free_bytes": 11 * 1024 ** 3, "usage_percent": 89.3}


@pytest.fixture
def repo(memory_db):
    return MemoryRepository(clock=StepClock(),
                            sanitizer=Sanitizer(home="/home/alice", username="alice"))


@pytest.fixture
def tools(monkeypatch):
    """Replace registry tools with deterministic stubs: tools(name, result_or_callable)."""
    calls = []

    def install(name, result):
        def stub(**kwargs):
            calls.append((name, kwargs))
            if isinstance(result, BaseException):
                raise result
            return result(**kwargs) if callable(result) else result
        monkeypatch.setitem(registry.TOOL_REGISTRY, name, stub)

    install.calls = calls
    return install


def ok(tool, data, status="success", error=None):
    return {"tool": tool, "status": status, "data": data, "error": error}


def counts():
    connection = get_connection()
    try:
        return {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in MEMORY_TABLES}
    finally:
        connection.close()


def chain_events(repo, outcome):
    ids = [outcome.action.id, outcome.tool_result.id]
    if outcome.evidence is not None:
        ids.append(outcome.evidence.id)
    return [(e.entity_type, e.event, e.old_value, e.new_value, e.actor)
            for e in repo.list_events() if e.entity_id in ids]


# --- the chain ---------------------------------------------------------------------------


def test_success_records_action_result_and_fresh_rule_evidence(repo, tools):
    tools("get_disk_usage", ok("get_disk_usage", DISK))
    incident = investigating_incident(repo)

    outcome = run_read_check(repo, incident.id, "get_disk_usage")

    action = repo.get("diagnostic_action", outcome.action.id)
    assert (action.kind, action.tool_name, action.initiator, action.approval, action.status) == (
        "read_check", "get_disk_usage", "user", "not_required", "succeeded")
    assert action.tool_result_id == outcome.tool_result.id
    assert action.started_at is not None and action.finished_at is not None
    stored = repo.get("tool_result", outcome.tool_result.id)
    assert (stored.status, stored.payload, stored.error) == ("success", DISK, None)
    evidence = repo.get("evidence", outcome.evidence.id)
    assert (evidence.source_type, evidence.source_ref, evidence.quality, evidence.assessed_by) == (
        "tool_result", stored.id, "fresh", "rule")
    assert evidence.summary == "Disk usage 89.3% (11.00 GiB free of 100.00 GiB)"
    assert chain_events(repo, outcome) == [
        ("diagnostic_action", "created", None, "planned", "user"),
        ("diagnostic_action", "status_changed", "planned", "running", "rule"),
        ("tool_result", "created", None, "success", "rule"),
        ("diagnostic_action", "status_changed", "running", "succeeded", "rule"),
        ("evidence", "created", None, None, "rule"),
    ]
    assert all(event.actor != "llm" for event in repo.list_events())


def test_partial_result_gives_partial_evidence(repo, tools):
    data = {"cpu": {"usage_percent": 12.5}, "memory": None, "disk": {"usage_percent": 40.0}}
    tools("get_system_state", ok("get_system_state", data, "partial",
                                 {"code": "SYSTEM_STATE_PARTIAL", "message": "memory failed"}))
    incident = investigating_incident(repo)

    outcome = run_read_check(repo, incident.id, "get_system_state")

    assert outcome.action.status == "succeeded"
    assert outcome.evidence.quality == "partial"
    assert outcome.evidence.summary == "CPU 12.5%, memory unknown, disk 40.0% (partial result)"
    assert repo.get("tool_result", outcome.tool_result.id).error["code"] == "SYSTEM_STATE_PARTIAL"


def test_error_result_fails_the_action_and_is_not_evidence(repo, tools):
    tools("get_disk_usage", ok("get_disk_usage", None, "error",
                               {"code": "DISK_READ_ERROR", "message": "no /home/alice/x"}))
    incident = investigating_incident(repo)

    outcome = run_read_check(repo, incident.id, "get_disk_usage")

    assert outcome.action.status == "failed"
    assert outcome.action.tool_result_id == outcome.tool_result.id
    assert outcome.evidence is None
    stored = repo.get("tool_result", outcome.tool_result.id)
    assert (stored.status, stored.payload) == ("error", None)
    assert stored.error == {"code": "DISK_READ_ERROR", "message": "no ~/x"}
    assert repo.list_for_incident("evidence", incident.id) == []


@pytest.mark.parametrize("behaviour, code", [
    (RuntimeError("boom"), "TOOL_EXCEPTION"),
    (lambda: "not a mapping", "INVALID_TOOL_RESULT"),
    (lambda: ok("get_cpu_usage", {"usage_percent": 1.0}), "INVALID_TOOL_RESULT"),  # other tool
    (lambda: ok("get_disk_usage", None, "success"), "INVALID_TOOL_RESULT"),
    (lambda: ok("get_disk_usage", DISK, "ok"), "INVALID_TOOL_RESULT"),
])
def test_a_misbehaving_tool_becomes_a_failed_action(repo, tools, behaviour, code):
    tools("get_disk_usage", behaviour)
    incident = investigating_incident(repo)

    outcome = run_read_check(repo, incident.id, "get_disk_usage")

    assert outcome.action.status == "failed"
    assert outcome.evidence is None
    assert outcome.tool_result.error["code"] == code


def test_parameters_are_validated_converted_and_passed(repo, tools):
    tools("get_process_info", lambda pid: ok("get_process_info", {
        "pid": pid, "name": "alice-agent", "status": "sleeping", "memory_rss_bytes": 3 * 1024 ** 2,
        "exe": "/home/alice/bin/agent"}))
    incident = investigating_incident(repo)

    outcome = run_read_check(repo, incident.id, "get_process_info", {"pid": "4242"})

    assert tools.calls == [("get_process_info", {"pid": 4242})]
    assert repo.get("diagnostic_action", outcome.action.id).parameters == {"pid": 4242}
    assert repo.get("tool_result", outcome.tool_result.id).parameters == {"pid": 4242}
    assert outcome.tool_result.payload["exe"] == "~/bin/agent"
    assert outcome.evidence.summary == "Process 4242 (alice-agent): sleeping, RSS 3.00 MiB"


def test_the_hypothesis_is_recorded_but_not_changed_or_linked(repo, tools):
    tools("get_disk_usage", ok("get_disk_usage", DISK))
    incident = investigating_incident(repo)
    hypothesis = hypothesis_in_testing(repo, incident.id)

    outcome = run_read_check(repo, incident.id, "get_disk_usage", hypothesis_id=hypothesis.id)

    assert outcome.action.hypothesis_id == hypothesis.id
    assert repo.get("hypothesis", hypothesis.id) == hypothesis
    assert repo.list_relations("hypothesis", hypothesis.id) == []
    assert repo.list_relations("evidence", outcome.evidence.id) == []


def test_check_does_not_touch_the_llm_or_agent(repo, tools, monkeypatch):
    import app.agent.core as core
    import app.llm.ollama as ollama

    def explode(*args, **kwargs):
        raise AssertionError("checks must not use the LLM or AgentCore")

    monkeypatch.setattr(core.AgentCore, "__init__", explode)
    monkeypatch.setattr(ollama.OllamaProvider, "__init__", explode)
    tools("get_cpu_usage", ok("get_cpu_usage", {"usage_percent": 3.0}))
    incident = investigating_incident(repo)

    assert run_read_check(repo, incident.id, "get_cpu_usage").evidence.summary == "CPU usage 3.0%"


def test_real_cpu_tool_smoke(repo):
    incident = investigating_incident(repo)

    outcome = run_read_check(repo, incident.id, "get_cpu_usage")

    assert outcome.action.status == "succeeded"
    assert outcome.evidence.summary.startswith("CPU usage ")


# --- refusals: nothing is written --------------------------------------------------------


def _open_incident(repo):
    return repo.open_incident("Disk almost full", "Диск майже заповнений", actor="user")


def _closed_incident(repo):
    incident = investigating_incident(repo)
    return repo.change_incident_status(incident.id, "resolved", actor="user",
                                       resolution_summary="done")


@pytest.mark.parametrize("make, message", [
    (_open_incident, "incident start"),
    (_closed_incident, "incident reopen"),
])
def test_only_an_investigating_incident_can_be_checked(repo, tools, make, message):
    tools("get_disk_usage", ok("get_disk_usage", DISK))
    incident = make(repo)
    before = counts()

    with pytest.raises(InvalidTransition, match=message):
        run_read_check(repo, incident.id, "get_disk_usage")

    assert counts() == before
    assert tools.calls == []


def _install_action_tool(monkeypatch):
    monkeypatch.setitem(registry.TOOL_REGISTRY, "restart_service", lambda **kw: 1 / 0)
    monkeypatch.setitem(registry.TOOL_METADATA, "restart_service", {
        "category": "services", "description": "Restart a service.", "operation": "action",
        "parameters": {}})


@pytest.mark.parametrize("tool_name, parameters, error, message", [
    ("no_such_tool", None, ValueError, "not a read tool"),
    ("restart_service", None, ValueError, "only read checks are allowed"),
    ("get_process_info", None, ValueError, "needs the parameter 'pid'"),
    ("get_process_info", {"pid": "12a"}, ValueError, "must be an integer"),
    ("get_process_info", {"pid": True}, ValueError, "must be an integer"),
    ("get_process_info", {"pid": "1", "user": "x"}, ValueError, "unknown parameter"),
    ("get_disk_usage", {"path": "/"}, ValueError, "allowed: none"),
])
def test_invalid_requests_write_nothing(repo, tools, monkeypatch, tool_name, parameters, error,
                                        message):
    _install_action_tool(monkeypatch)
    tools("get_disk_usage", ok("get_disk_usage", DISK))
    incident = investigating_incident(repo)
    before = counts()

    with pytest.raises(error, match=message):
        run_read_check(repo, incident.id, tool_name, parameters)

    assert counts() == before
    assert tools.calls == []


def test_a_foreign_or_missing_hypothesis_writes_nothing(repo, tools):
    tools("get_disk_usage", ok("get_disk_usage", DISK))
    incident = investigating_incident(repo)
    other = investigating_incident(repo)
    foreign = hypothesis_in_testing(repo, other.id)
    before = counts()

    with pytest.raises(InvariantViolation, match="another incident"):
        run_read_check(repo, incident.id, "get_disk_usage", hypothesis_id=foreign.id)
    with pytest.raises(NotFound):
        run_read_check(repo, incident.id, "get_disk_usage",
                       hypothesis_id="hyp_" + "0" * 32)

    assert counts() == before
    assert tools.calls == []


def test_read_tool_names_exclude_non_read_tools(monkeypatch):
    _install_action_tool(monkeypatch)

    names = read_tool_names()

    assert "restart_service" not in names
    assert set(names) == set(registry.list_registered_tools()) - {"restart_service"}


# --- helpers -----------------------------------------------------------------------------


def test_parameter_pairs():
    assert parse_parameter_pairs(None) == {}
    assert parse_parameter_pairs(["pid=42", "name = a=b "]) == {"pid": "42", "name": "a=b"}
    for bad, message in ((["pid"], "key=value"), (["=1"], "key=value"),
                         (["pid=1", "pid=2"], "more than once")):
        with pytest.raises(ValueError, match=message):
            parse_parameter_pairs(bad)


def test_validate_parameters_accepts_ints_and_signed_strings():
    assert validate_parameters("get_process_info", {"pid": 7}) == {"pid": 7}
    assert validate_parameters("get_process_info", {"pid": " -3 "}) == {"pid": -3}
    assert validate_parameters("get_cpu_usage", {}) == {}


@pytest.mark.parametrize("tool, data, expected", [
    ("get_cpu_usage", {"usage_percent": 7.5}, "CPU usage 7.5%"),
    ("get_cpu_usage", {}, "CPU usage unknown"),
    ("get_memory_usage", {"usage_percent": 50.0, "used_bytes": 8 * 1024 ** 3,
                          "total_bytes": 16 * 1024 ** 3},
     "Memory usage 50.0% (8.00 GiB used of 16.00 GiB)"),
    ("get_memory_usage", {"usage_percent": float("nan")},
     "Memory usage unknown (unknown used of unknown)"),
    ("get_system_pressure", {"resources": {"cpu": {"some": {"avg10": 1.5}}, "io": None}},
     "PSI some avg10: cpu 1.5, memory unknown, io unknown"),
    ("list_processes", {"processes": [{}, {}], "process_count": 2, "inaccessible_count": 0},
     "2 processes listed"),
    ("list_processes", {"processes": [{}], "inaccessible_count": 3},
     "1 processes listed (3 inaccessible)"),
    ("get_process_info", {"pid": True}, "Process unknown (unknown): unknown, RSS unknown"),
    ("future_tool", {"x": 1}, "future_tool returned success"),
])
def test_summaries_never_guess(tool, data, expected):
    assert summarize_tool_result(tool, "success", data) == expected


def test_the_diagnostics_module_does_not_import_the_llm():
    source = open(diagnostics.__file__, encoding="utf-8").read()
    assert "app.llm" not in source and "app.agent" not in source


# --- M4.1: choices and limits, top-process summaries ------------------------------------


@pytest.mark.parametrize("parameters, message", [
    ({"sort_by": "disk"}, "must be one of cpu, memory"),
    ({"limit": "0"}, "must be from 1 to 50"),
    ({"limit": 51}, "must be from 1 to 50"),
])
def test_choices_and_limits_are_validated(parameters, message):
    with pytest.raises(ValueError, match=message):
        validate_parameters("list_top_processes", parameters)


def test_optional_parameters_may_be_omitted():
    assert validate_parameters("list_top_processes", {}) == {}
    assert validate_parameters("list_top_processes", {"sort_by": "memory", "limit": "5"}) == {
        "sort_by": "memory", "limit": 5}


TOP = {"sort_by": "cpu", "interval_seconds": 1.0, "process_count": 493, "processes": [
    {"pid": 4242 + i, "name": "yes", "cpu_percent": 99.0 - i, "memory_rss_bytes": 1024 ** 2}
    for i in range(7)]}


def test_top_cpu_summary_names_the_top_five():
    assert summarize_tool_result("list_top_processes", "success", TOP) == (
        "Top 5 of 493 processes by CPU over 1.0 s (100% = one core): yes (pid 4242) 99.0%, "
        "yes (pid 4243) 98.0%, yes (pid 4244) 97.0%, yes (pid 4245) 96.0%, yes (pid 4246) 95.0%")


def test_top_memory_and_unknown_values():
    data = {"sort_by": "memory", "process_count": 2, "processes": [
        {"pid": 1, "name": "ollama", "memory_rss_bytes": 512 * 1024 ** 2},
        {"pid": None, "name": "", "memory_rss_bytes": None}]}
    assert summarize_tool_result("list_top_processes", "partial", data) == (
        "Top 2 of 2 processes by memory (RSS): ollama (pid 1) 512.00 MiB, "
        "unknown (pid unknown) unknown (partial result)")
    assert summarize_tool_result("list_top_processes", "success", {"processes": []}) == (
        "Top 0 of unknown processes by CPU over unknown s (100% = one core): none")
    assert summarize_tool_result("list_top_processes", "success",
                                 {**TOP, "processes": [{"pid": 1, "name": "x",
                                                        "cpu_percent": None}]}).endswith(
        "x (pid 1) unknown")


def test_process_info_summary_includes_measured_cpu():
    assert summarize_tool_result("get_process_info", "success", {
        "pid": 4242, "name": "yes", "status": "running", "cpu_percent": 99.5,
        "cpu_percent_interval_seconds": 1.0, "memory_rss_bytes": 2 * 1024 ** 2,
    }) == "Process 4242 (yes): running, CPU 99.5% over 1.0 s, RSS 2.00 MiB"
