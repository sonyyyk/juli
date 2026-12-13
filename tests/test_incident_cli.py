"""``main.py incident ...`` (memory steps M2, M3)."""

import pytest

import main
from app import __version__
from app.memory import MemoryRepository
from app.memory import incident_cli
from app.memory.host_context import collect_host_context

from conftest import BOTH_DB_MODES, StepClock

pytestmark = BOTH_DB_MODES

HOST = {"hostname": "testbox", "os": "Ubuntu 24.04.3 LTS", "kernel": "7.0.0-42-generic",
        "architecture": "x86_64", "python": "3.12.3", "juli_version": __version__,
        "schema_version": 2, "collected_at": "2026-11-07T10:00:00.000000+00:00"}


@pytest.fixture
def cli(tmp_path, monkeypatch, capsys):
    """Run ``main.py`` with a temporary database; returns (exit code, stdout, stderr)."""
    monkeypatch.setenv("JULI_DB_PATH", str(tmp_path / "juli.db"))
    monkeypatch.setattr(incident_cli, "collect_host_context", lambda schema_version: dict(HOST))

    def explode(*args, **kwargs):
        raise AssertionError("incident commands must not use the LLM or AgentCore")

    monkeypatch.setattr(main, "AgentCore", explode)
    monkeypatch.setattr(main, "OllamaProvider", explode)

    def run(*argv):
        code = main.main(["incident", *argv])
        out, err = capsys.readouterr()
        return code, out, err

    return run


@pytest.fixture
def repo(tmp_path):
    return MemoryRepository()


def opened(cli):
    code, out, _ = cli("open", "Disk almost full", "--symptom", "Диск майже заповнений")
    assert code == 0
    return out.split()[2]  # "Opened incident <id>"


def events(incident_id):
    return [(e.event, e.old_value, e.new_value, e.actor, e.reason)
            for e in MemoryRepository().list_incident_events(incident_id)]


# --- open -----------------------------------------------------------------------------


def test_open_creates_an_open_user_incident_with_host_context(cli):
    code, out, _ = cli("open", "Disk almost full", "--symptom", "Диск майже заповнений")

    assert code == 0
    incident_id = out.split()[2]
    assert "Status: open" in out and f"incident start {incident_id[:12]}" in out
    incident = MemoryRepository().get("incident", incident_id)
    assert (incident.status, incident.opened_by, incident.title) == ("open", "user", "Disk almost full")
    assert incident.symptom_text == "Диск майже заповнений"
    assert incident.host_context == {**HOST, "hostname": "<host>"}  # the host name is never stored
    assert events(incident_id) == [("created", None, "open", "user", None)]


@pytest.mark.parametrize("argv", [
    ("open", "", "--symptom", "disk"),
    ("open", "Disk", "--symptom", "   "),
])
def test_open_rejects_empty_text(cli, argv):
    code, _, err = cli(*argv)
    assert code == 1 and "error: ValueError" in err
    assert MemoryRepository().list_incidents() == []


def test_open_requires_a_symptom(cli):
    with pytest.raises(SystemExit) as exit_info:
        cli("open", "Disk almost full")
    assert exit_info.value.code == 2


# --- lifecycle ------------------------------------------------------------------------


def test_full_lifecycle_writes_one_user_event_per_change(cli):
    incident_id = opened(cli)
    short = incident_id[:12]

    assert cli("start", short)[0] == 0
    code, out, _ = cli("close", short, "--resolved", "--summary", "Old journal logs removed")
    assert code == 0 and "investigating -> resolved" in out
    closed = MemoryRepository().get("incident", incident_id)
    assert closed.closed_at is not None
    assert closed.resolution_summary == "Old journal logs removed"

    code, out, _ = cli("reopen", short, "--reason", "Disk filled up again")
    assert code == 0 and "resolved -> investigating" in out
    assert MemoryRepository().get("incident", incident_id).closed_at is None
    assert cli("close", short, "--unresolved", "--summary", "Cause still unknown")[0] == 0

    assert events(incident_id) == [
        ("created", None, "open", "user", None),
        ("status_changed", "open", "investigating", "user", None),
        ("status_changed", "investigating", "resolved", "user", None),
        ("reopened", "resolved", "investigating", "user", "Disk filled up again"),
        ("status_changed", "investigating", "unresolved", "user", None),
    ]
    final = MemoryRepository().get("incident", incident_id)
    assert (final.status, final.resolution_summary) == ("unresolved", "Cause still unknown")


@pytest.mark.parametrize("setup,argv,message", [
    ([], ("close", "{id}", "--resolved", "--summary", "s"), "start the investigation first"),
    ([], ("reopen", "{id}", "--reason", "r"), "not closed"),
    ([("start", "{id}")], ("start", "{id}"), "only an open incident"),
    ([("start", "{id}")], ("reopen", "{id}", "--reason", "r"), "not closed"),
    ([("start", "{id}"), ("close", "{id}", "--resolved", "--summary", "s")],
     ("start", "{id}"), "closed ones are reopened"),
    ([("start", "{id}"), ("close", "{id}", "--resolved", "--summary", "s")],
     ("close", "{id}", "--unresolved", "--summary", "s"), "not allowed"),
])
def test_forbidden_transitions_change_nothing(cli, setup, argv, message):
    incident_id = opened(cli)
    for step in setup:
        assert cli(*(part.format(id=incident_id) for part in step))[0] == 0
    before_status = MemoryRepository().get("incident", incident_id).status
    before_events = events(incident_id)

    code, _, err = cli(*(part.format(id=incident_id) for part in argv))

    assert code == 1 and "InvalidTransition" in err and message in err
    assert "Traceback" not in err
    assert MemoryRepository().get("incident", incident_id).status == before_status
    assert events(incident_id) == before_events


@pytest.mark.parametrize("argv", [
    ("close", "{id}", "--summary", "s"),                                  # no outcome
    ("close", "{id}", "--resolved", "--unresolved", "--summary", "s"),   # both outcomes
    ("close", "{id}", "--resolved"),                                     # no summary
    ("reopen", "{id}"),                                                  # no reason
])
def test_close_and_reopen_require_their_options(cli, argv):
    incident_id = opened(cli)
    with pytest.raises(SystemExit) as exit_info:
        cli(*(part.format(id=incident_id) for part in argv))
    assert exit_info.value.code == 2


@pytest.mark.parametrize("argv", [
    ("close", "{id}", "--resolved", "--summary", "  "),
    ("reopen", "{id}", "--reason", ""),
])
def test_empty_summary_or_reason_is_rejected(cli, argv):
    incident_id = opened(cli)
    cli("start", incident_id)
    if argv[0] == "reopen":
        cli("close", incident_id, "--resolved", "--summary", "done")
    before = events(incident_id)

    code, _, err = cli(*(part.format(id=incident_id) for part in argv))

    assert code == 1 and "must not be empty" in err
    assert events(incident_id) == before


# --- list and show ----------------------------------------------------------------------


def test_list_shows_all_or_filters_by_status(cli):
    assert cli("list")[1] == "No incidents.\n"
    first, second = opened(cli), opened(cli)
    cli("start", first)

    code, out, _ = cli("list")
    lines = out.splitlines()
    assert code == 0 and lines[0].split() == ["ID", "STATUS", "OPENED", "(UTC)", "TITLE"]
    assert [line.split()[0] for line in lines[1:]] == [first, second]

    assert [line.split()[0] for line in cli("list", "--status", "open")[1].splitlines()[1:]] == [second]
    assert cli("list", "--status", "resolved")[1] == "No incidents with status resolved.\n"
    with pytest.raises(SystemExit) as exit_info:
        cli("list", "--status", "closed")
    assert exit_info.value.code == 2


def test_show_prints_incident_records_and_full_event_history(cli, repo):
    incident_id = opened(cli)
    cli("start", incident_id)
    observation = repo.add_observation(incident_id, "user_report", "Disk is almost full",
                                       "2026-11-07T09:59:00+00:00", "unknown", "user", actor="user")
    hypothesis = repo.propose_hypothesis(incident_id, "Journal logs fill the disk", actor="llm")
    other = opened(cli)  # events of another incident must not appear

    code, out, _ = cli("show", incident_id)

    assert code == 0
    for text in (f"Incident {incident_id}", "Status:     investigating", "Opened by:  user",
                 "Диск майже заповнений", "Resolution summary:\n  none", "hostname: <host>",
                 "juli_version: 0.2.0", "schema_version: 2", "Observations (1):",
                 observation.id, "Disk is almost full", "Hypotheses (1):", hypothesis.id,
                 "origin llm", "Events (4):"):
        assert text in out
    history = out.split("Events (4):")[1]
    assert history.index("created") < history.index("open -> investigating")
    assert history.index(observation.id) < history.index(hypothesis.id)
    assert other not in out


# --- ids --------------------------------------------------------------------------------


def test_ids_can_be_given_as_unique_prefixes(cli):
    incident_id = opened(cli)
    for reference in (incident_id, incident_id[:12], incident_id[4:12]):
        assert cli("show", reference)[0] == 0


@pytest.mark.parametrize("reference,message", [
    ("inc_1234567", "too short"),
    ("1234", "too short"),
    ("inc_ffffffffffff", "no incident matches"),
])
def test_bad_ids_are_reported(cli, reference, message):
    opened(cli)
    code, _, err = cli("show", reference)
    assert code == 1 and message in err and "Traceback" not in err


def test_ambiguous_prefix_lists_the_matches(cli, monkeypatch):
    from app.memory import ids

    counter = iter(range(100))
    monkeypatch.setattr(ids.uuid, "uuid4",
                        lambda: type("U", (), {"hex": f"abcdef12{next(counter):024x}"})())
    first, second = opened(cli), opened(cli)

    code, _, err = cli("show", "inc_abcdef12")

    assert code == 1 and "ambiguous" in err and first in err and second in err
    assert cli("show", first)[0] == 0


# --- host context -------------------------------------------------------------------------


def test_host_context_is_collected_from_the_system(tmp_path):
    os_release = tmp_path / "os-release"
    os_release.write_text('NAME="Ubuntu"\nPRETTY_NAME="Ubuntu 24.04.3 LTS"\n')

    context = collect_host_context(
        schema_version=2, node=lambda: "box", release=lambda: "7.0.0-42-generic",
        machine=lambda: "x86_64", python_version=lambda: "3.12.3", os_release=os_release,
        clock=StepClock(),
    )

    assert context == {
        "hostname": "box", "os": "Ubuntu 24.04.3 LTS", "kernel": "7.0.0-42-generic",
        "architecture": "x86_64", "python": "3.12.3", "juli_version": "0.2.0",
        "schema_version": 2, "collected_at": "2026-11-07T10:00:01.000000+00:00",
    }


def test_unknown_host_values_are_none_not_guessed(tmp_path):
    def broken():
        raise OSError("not available")

    no_pretty_name = tmp_path / "os-release"
    no_pretty_name.write_text("NAME=Ubuntu\n")
    for os_release in (tmp_path / "missing", no_pretty_name):
        context = collect_host_context(schema_version=None, node=lambda: "", release=broken,
                                       machine=lambda: "  ", python_version=lambda: None,
                                       os_release=os_release)
        assert {key: context[key] for key in
                ("hostname", "os", "kernel", "architecture", "python", "schema_version")} == dict.fromkeys(
            ("hostname", "os", "kernel", "architecture", "python", "schema_version"))
        assert context["juli_version"] == __version__


def test_real_host_context_has_every_key():
    context = collect_host_context(schema_version=2)
    assert set(context) == set(incident_cli.HOST_CONTEXT_KEYS)
    assert context["juli_version"] == "0.2.0" and context["schema_version"] == 2


# --- check (M3) ---------------------------------------------------------------------------


DISK = {"total_bytes": 100 * 1024 ** 3, "used_bytes": 89 * 1024 ** 3,
        "free_bytes": 11 * 1024 ** 3, "usage_percent": 89.3}


@pytest.fixture
def disk_tool(monkeypatch):
    from app.tools import registry

    calls = []

    def stub(**kwargs):
        calls.append(kwargs)
        return {"tool": "get_disk_usage", "status": "success", "data": dict(DISK), "error": None}

    monkeypatch.setitem(registry.TOOL_REGISTRY, "get_disk_usage", stub)
    return calls


def investigating(cli):
    incident_id = opened(cli)
    assert cli("start", incident_id)[0] == 0
    return incident_id


def test_check_records_and_prints_the_chain(cli, disk_tool):
    incident_id = investigating(cli)

    code, out, err = cli("check", incident_id[4:12], "get_disk_usage")

    assert (code, err) == (0, "")
    repo = MemoryRepository()
    [action] = repo.list_for_incident("diagnostic_action", incident_id)
    [evidence] = repo.list_for_incident("evidence", incident_id)
    assert f"Action    {action.id}  read_check get_disk_usage  succeeded" in out
    assert f"Result    {action.tool_result_id}  success" in out
    assert (f"Evidence  {evidence.id}  fresh  Disk usage 89.3% (11.00 GiB free of 100.00 GiB)"
            in out)
    assert "Payload (sanitized, as stored):" in out and '"usage_percent": 89.3' in out
    assert action.initiator == "user" and evidence.assessed_by == "rule"


def test_check_without_payload_and_with_parameters_and_hypothesis(cli, monkeypatch):
    from app.tools import registry

    monkeypatch.setitem(registry.TOOL_REGISTRY, "get_process_info", lambda pid: {
        "tool": "get_process_info", "status": "success", "error": None,
        "data": {"pid": pid, "name": "python", "status": "running", "memory_rss_bytes": 1024 ** 2}})
    incident_id = investigating(cli)
    hypothesis = MemoryRepository().propose_hypothesis(incident_id, "A process leaks memory",
                                                       actor="user")

    code, out, _ = cli("check", incident_id, "get_process_info", "--param", "pid=77",
                       "--hypothesis", hypothesis.id, "--no-payload")

    assert code == 0
    assert "get_process_info(pid=77)  succeeded" in out
    assert "Process 77 (python): running, RSS 1.00 MiB" in out
    assert f"Tests     {hypothesis.id}  status testing" in out  # M4: proposed -> testing
    assert "Payload" not in out
    assert MemoryRepository().get("hypothesis", hypothesis.id).status == "testing"


def test_check_of_a_failing_tool_returns_1_and_records_no_evidence(cli, monkeypatch):
    from app.tools import registry

    monkeypatch.setitem(registry.TOOL_REGISTRY, "get_cpu_usage", lambda: {
        "tool": "get_cpu_usage", "status": "error", "data": None,
        "error": {"code": "CPU_READ_ERROR", "message": "denied"}})
    incident_id = investigating(cli)

    code, out, err = cli("check", incident_id, "get_cpu_usage")

    assert code == 1 and err == ""
    assert "failed" in out and "Error     CPU_READ_ERROR: denied" in out
    assert "Evidence  none (an error result is not evidence)" in out
    assert MemoryRepository().list_for_incident("evidence", incident_id) == []


@pytest.mark.parametrize("setup, argv, message", [
    ("open", ["get_disk_usage"], "incident start"),
    ("investigating", ["get_process_info"], "needs the parameter 'pid'"),
    ("investigating", ["get_process_info", "--param", "pid=x"], "must be an integer"),
    ("investigating", ["get_process_info", "--param", "pid"], "key=value"),
    ("investigating", ["get_disk_usage", "--hypothesis", "hyp_" + "0" * 32],
     "no hypothesis matches"),
])
def test_check_errors_return_1_and_write_nothing(cli, disk_tool, setup, argv, message):
    incident_id = opened(cli) if setup == "open" else investigating(cli)
    before = events(incident_id)

    code, _, err = cli("check", incident_id, *argv)

    assert code == 1 and message in err and "Traceback" not in err
    assert events(incident_id) == before
    assert MemoryRepository().list_for_incident("diagnostic_action", incident_id) == []
    assert disk_tool == []


def test_check_accepts_only_registered_read_tools(cli, capsys):
    incident_id = opened(cli)
    with pytest.raises(SystemExit) as exit_info:
        cli("check", incident_id, "restart_service")
    assert exit_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_show_lists_actions_and_evidence(cli, disk_tool):
    incident_id = investigating(cli)
    cli("check", incident_id, "get_disk_usage")
    repo = MemoryRepository()
    [action] = repo.list_for_incident("diagnostic_action", incident_id)
    [evidence] = repo.list_for_incident("evidence", incident_id)

    code, out, _ = cli("show", incident_id)

    assert code == 0
    assert "Diagnostic actions (1):" in out
    assert (f"{action.id}  read_check  succeeded  get_disk_usage  by user  "
            f"result {action.tool_result_id}") in out
    assert "Evidence (1):" in out
    assert (f"{evidence.id}  fresh    by rule  Disk usage 89.3% (11.00 GiB free of 100.00 GiB)"
            f"  [tool_result: {action.tool_result_id}]") in out
    assert "Events (7):" in out  # created, start + 5 chain events


# --- hypotheses and links (M4) -------------------------------------------------------------


def added_hypothesis(cli, incident_id, statement="Journal logs fill the disk"):
    code, out, err = cli("hypothesis", "add", incident_id, statement)
    assert code == 0, err
    return out.split()[2]  # "Added hypothesis <id>"


def evidence_of(incident_id):
    return [item.id for item in MemoryRepository().list_for_incident("evidence", incident_id)]


def test_hypothesis_add_and_list(cli):
    incident_id = investigating(cli)

    code, out, _ = cli("hypothesis", "add", incident_id, "Journal logs fill the disk")

    assert code == 0
    hypothesis = MemoryRepository().list_for_incident("hypothesis", incident_id)[0]
    assert (hypothesis.status, hypothesis.origin) == ("proposed", "user")
    assert f"Added hypothesis {hypothesis.id}" in out
    assert f"--hypothesis {hypothesis.id[:12]}" in out
    code, out, _ = cli("hypothesis", "list", incident_id)
    assert code == 0
    assert "STATUS" in out and "+S" in out and "-C" in out
    assert f"{hypothesis.id}  proposed      user     0   0  Journal logs fill the disk" in out


def test_hypothesis_add_rejects_cyrillic_and_inactive_incidents(cli):
    incident_id = investigating(cli)
    code, _, err = cli("hypothesis", "add", incident_id, "Логи заповнюють диск")
    assert code == 1 and "English" in err
    opened_only = opened(cli)
    code, _, err = cli("hypothesis", "add", opened_only, "Journal logs fill the disk")
    assert code == 1 and "only while it is investigating" in err
    assert MemoryRepository().list_for_incident("hypothesis", incident_id) == []


def test_end_to_end_check_link_conflict_and_refute(cli, disk_tool):
    incident_id = investigating(cli)
    hypothesis_id = added_hypothesis(cli, incident_id)

    code, out, _ = cli("check", incident_id, "get_disk_usage", "--hypothesis",
                       hypothesis_id[:12], "--no-payload")
    assert code == 0 and "status testing" in out
    first = evidence_of(incident_id)[0]

    code, out, _ = cli("link", first[:11], "supports", hypothesis_id[4:12], "--reason",
                       "Disk is above 85 percent")
    assert code == 0
    assert f"{first} supports {hypothesis_id}" in out
    assert f"{hypothesis_id}: testing -> supported by rule" in out

    cli("check", incident_id, "get_disk_usage", "--no-payload")
    second = evidence_of(incident_id)[1]
    code, out, _ = cli("link", second, "contradicts", hypothesis_id, "--reason", "Logs are small")
    assert code == 0
    assert f"{hypothesis_id}: supported -> testing by rule" in out
    assert "conflicting evidence" in out
    assert MemoryRepository().get("hypothesis", hypothesis_id).status == "testing"

    links = MemoryRepository().list_relations("hypothesis", hypothesis_id)
    supports = next(link for link in links if link.relation == "supports")
    code, out, _ = cli("link", "refute", supports.id, "--reason", "Measured the wrong disk")
    assert code == 0
    assert f"Link {supports.id}: asserted -> refuted" in out
    assert f"{hypothesis_id}: testing -> refuted by rule" in out

    code, out, _ = cli("show", incident_id)
    assert f"{hypothesis_id}  refuted" in out
    assert "reason: contradicted by tool evidence" in out
    assert f"supports     {first}" in out and f"[{supports.id} refuted by user]" in out
    assert f"contradicts  {second}" in out
    assert "why: Disk is above 85 percent   refuted: Measured the wrong disk" in out
    assert "why: Logs are small" in out
    assert "checks: act_" in out
    assert f"-> contradicts {hypothesis_id}" in out

    hypothesis_events = [(e.old_value, e.new_value, e.actor)
                         for e in MemoryRepository().list_events("hypothesis", hypothesis_id)
                         if e.event == "status_changed"]
    assert hypothesis_events == [("proposed", "testing", "rule"), ("testing", "supported", "rule"),
                                 ("supported", "testing", "rule"), ("testing", "refuted", "rule")]


def test_refuted_link_on_final_hypothesis_needs_retest(cli, disk_tool):
    incident_id = investigating(cli)
    hypothesis_id = added_hypothesis(cli, incident_id)
    cli("check", incident_id, "get_disk_usage", "--no-payload")
    evidence = evidence_of(incident_id)[0]
    cli("link", evidence, "contradicts", hypothesis_id, "--reason", "Process is idle")
    link = MemoryRepository().list_relations("hypothesis", hypothesis_id)[0]

    code, out, _ = cli("link", "refute", link.id, "--reason", "Wrong process")
    assert code == 0 and "stays refuted" in out and "hypothesis retest" in out

    code, out, _ = cli("hypothesis", "retest", hypothesis_id, "--reason", "Link withdrawn")
    assert code == 0
    assert f"{hypothesis_id}: refuted -> testing by user (Link withdrawn)" in out
    assert (f"{hypothesis_id}: the rules keep testing "
            "(R4: no tool evidence in either direction)") in out
    assert MemoryRepository().get("hypothesis", hypothesis_id).status == "testing"


def test_conclude_inconclusive(cli, disk_tool):
    incident_id = investigating(cli)
    hypothesis_id = added_hypothesis(cli, incident_id)
    code, _, err = cli("hypothesis", "conclude", hypothesis_id, "inconclusive", "--reason", "x")
    assert code == 1 and "run a check with --hypothesis" in err

    cli("check", incident_id, "get_disk_usage", "--hypothesis", hypothesis_id, "--no-payload")
    code, out, _ = cli("hypothesis", "conclude", hypothesis_id, "inconclusive",
                       "--reason", "No way to tell")
    assert code == 0
    assert f"Hypothesis {hypothesis_id}: testing -> inconclusive" in out


@pytest.mark.parametrize("argv", [
    ["hypothesis", "conclude", "hyp_00000000", "supported", "--reason", "x"],
    ["hypothesis", "conclude", "hyp_00000000", "inconclusive"],
    ["hypothesis", "retest", "hyp_00000000"],
    ["link", "ev_00000000", "causes", "hyp_00000000"],
    ["link", "ev_00000000", "supports"],
    ["link", "refute"],
    ["link", "ev_00000000", "supports", "hyp_00000000"],  # M4.1: --reason is required
    ["link", "refute", "rel_00000000"],
])
def test_bad_hypothesis_and_link_usage_exits_2(cli, argv):
    with pytest.raises(SystemExit) as exit_info:
        cli(*argv)
    assert exit_info.value.code == 2


def test_link_errors_return_1_and_write_nothing(cli, disk_tool):
    incident_id = investigating(cli)
    hypothesis_id = added_hypothesis(cli, incident_id)
    cli("check", incident_id, "get_disk_usage", "--no-payload")
    evidence = evidence_of(incident_id)[0]
    cli("link", evidence, "supports", hypothesis_id, "--reason", "Disk is full")
    before = events(incident_id)

    for argv, message in (
        (["link", evidence, "contradicts", hypothesis_id, "--reason", "x"], "already supports"),
        (["link", "ev_ffffffff", "supports", hypothesis_id, "--reason", "x"],
         "no evidence matches"),
        (["link", "refute", "rel_ffffffff", "--reason", "x"], "no relation matches"),
        (["link", "refute", "rel_ffffffff", "--reason", "  "], "--reason must not be empty"),
        (["link", evidence, "supports", hypothesis_id, "--reason", ""],
         "--reason must not be empty"),
    ):
        code, _, err = cli(*argv)
        assert code == 1 and message in err and "Traceback" not in err, (argv, err)
    assert events(incident_id) == before


# --- M4.1: observe and why --------------------------------------------------------------------


def _insert_snapshot(timestamp="2026-12-08T12:00:00.000000+00:00", cpu=97.2):
    from app.core.database import get_connection

    connection = get_connection()
    cursor = connection.execute(
        "INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, disk_usage) "
        "VALUES (?, ?, 40.0, 55.0)", (timestamp, cpu))
    connection.commit()
    connection.close()
    return cursor.lastrowid


def test_observe_snapshot_and_show(cli):
    incident_id = investigating(cli)  # creates the database
    snapshot_id = _insert_snapshot()

    code, out, _ = cli("observe", incident_id, "--snapshot", "latest", "--dry-run")
    assert code == 0 and "Would add 3 observation(s):" in out
    assert MemoryRepository().list_for_incident("observation", incident_id) == []

    code, out, _ = cli("observe", incident_id, "--snapshot", str(snapshot_id))
    assert code == 0 and "Added 3 observation(s):" in out
    assert f"cpu usage 97.2% (snapshot {snapshot_id})  [snapshot: {snapshot_id}]" in out

    code, out, _ = cli("observe", incident_id, "--snapshot", "latest")
    assert "Added 0 observation(s):\n  none" in out and "Skipped 3 already recorded." in out

    code, out, _ = cli("show", incident_id)
    assert "Observations (3):" in out and f"[snapshot: {snapshot_id}]" in out


def test_observe_anomalies(cli, monkeypatch):
    timestamp = "2026-12-08T12:00:00.000000+00:00"
    incident_id = investigating(cli)
    snapshot_id = _insert_snapshot(timestamp)
    monkeypatch.setattr(incident_cli.monitoring_import, "run_monitoring_cycle", lambda: {
        "freshness": {"state": "fresh"},
        "recent": {"persistent_anomalies": [], "threshold_anomalies": [
            {"timestamp": timestamp, "metric": "cpu_usage", "value": 97.2, "threshold": 85.0}]},
    })

    code, out, _ = cli("observe", incident_id, "--anomalies")

    assert code == 0
    assert f"cpu usage 97.2% exceeded threshold 85.0%  [snapshot: {snapshot_id}]" in out


@pytest.mark.parametrize("argv", [["observe", "x" * 12], ["observe", "x" * 12, "--anomalies",
                                                         "--snapshot", "latest"]])
def test_observe_needs_exactly_one_source(cli, argv):
    with pytest.raises(SystemExit) as exit_info:
        cli(*argv)
    assert exit_info.value.code == 2


def test_observe_errors_return_1(cli):
    incident_id = opened(cli)  # creates the database
    _insert_snapshot()
    code, _, err = cli("observe", incident_id, "--snapshot", "latest")
    assert code == 1 and "only while it is investigating" in err
    other = investigating(cli)
    code, _, err = cli("observe", other, "--snapshot", "999")
    assert code == 1 and "does not exist" in err


def test_link_prints_why_and_old_links_show_none_recorded(cli, disk_tool):
    incident_id = investigating(cli)
    hypothesis_id = added_hypothesis(cli, incident_id)
    cli("check", incident_id, "get_disk_usage", "--no-payload")
    evidence = evidence_of(incident_id)[0]

    code, out, _ = cli("link", evidence, "supports", hypothesis_id, "--reason",
                       "  Disk is at 89%,   above the threshold ")
    assert code == 0 and "  why: Disk is at 89%, above the threshold\n" in out

    # A link made before M4.1 (no reason) is shown honestly.
    second_hypothesis = added_hypothesis(cli, incident_id, "Old logs fill the disk")
    MemoryRepository().link_evidence(evidence, "contradicts", second_hypothesis, actor="user")
    code, out, _ = cli("show", incident_id)
    assert "why: Disk is at 89%, above the threshold" in out
    assert "why: none recorded" in out


def test_end_to_end_like_the_live_cpu_test(cli, monkeypatch):
    """observe -> check list_top_processes --hypothesis -> link with reason -> show."""
    from app.tools import registry

    timestamp = "2026-12-08T12:00:00.000000+00:00"
    incident_id = investigating(cli)
    snapshot_id = _insert_snapshot(timestamp, cpu=99.4)
    monkeypatch.setattr(incident_cli.monitoring_import, "run_monitoring_cycle", lambda: {
        "freshness": {"state": "fresh"},
        "recent": {"persistent_anomalies": [], "threshold_anomalies": [
            {"timestamp": timestamp, "metric": "cpu_usage", "value": 99.4, "threshold": 85.0}]},
    })
    monkeypatch.setitem(registry.TOOL_REGISTRY, "list_top_processes",
                        lambda sort_by="cpu", limit=10: {
        "tool": "list_top_processes", "status": "success", "error": None, "data": {
            "sort_by": sort_by, "limit": limit, "interval_seconds": 1.0, "cpu_count": 20,
            "cpu_percent_scale": "percent of one CPU core (100 = one full core)",
            "process_count": 493, "inaccessible_count": 0, "processes": [
                {"pid": 4242, "name": "yes", "status": "running", "cpu_percent": 99.0,
                 "memory_rss_bytes": 1835008},
                {"pid": 812, "name": "ollama", "status": "sleeping", "cpu_percent": 0.0,
                 "memory_rss_bytes": 900 * 1024 ** 2}][:limit]}})

    assert cli("observe", incident_id, "--anomalies")[0] == 0
    yes = added_hypothesis(cli, incident_id, "CPU load is caused by yes processes")
    ollama = added_hypothesis(cli, incident_id, "CPU load is caused by Ollama inference")
    code, out, _ = cli("check", incident_id, "list_top_processes", "--param", "limit=5",
                       "--hypothesis", yes, "--no-payload")
    assert code == 0
    assert ("Top 2 of 493 processes by CPU over 1.0 s (100% = one core): "
            "yes (pid 4242) 99.0%, ollama (pid 812) 0.0%") in out
    evidence = evidence_of(incident_id)[0]
    assert cli("link", evidence, "supports", yes, "--reason", "yes uses a full core")[0] == 0
    assert cli("link", evidence, "contradicts", ollama, "--reason", "ollama is at 0%")[0] == 0

    code, out, _ = cli("show", incident_id)

    assert "Observations (1):" in out and f"[snapshot: {snapshot_id}]" in out
    assert f"{yes}  supported" in out and f"{ollama}  refuted" in out
    assert "why: yes uses a full core" in out and "why: ollama is at 0%" in out
    assert "list_top_processes(limit=5) succeeded" in out
