"""Incidents opened by mistake: schema v4, the repository, where they are hidden, statistics
and the CLI. Nothing is ever deleted."""

import pytest

from conftest import BOTH_DB_MODES, investigating_incident, raw_connect

from app.core import database, db_driver
from app.core.db_driver import ERRORS as DB_ERRORS
from app.memory import home_view
from app.memory.errors import ActorNotAllowed, InvalidTransition
from app.memory.map import views
from app.memory.map.reader import MemoryReader
from app.memory.models import Incident
from app.memory.repository import MISTAKE_PREFIX
from app.ui.iso import data as iso_data
from test_memory_proposal_repo import turn

pytestmark = BOTH_DB_MODES
AT = "2026-12-14T10:00:00+00:00"


def rows(path, table):
    connection = raw_connect(path)
    try:
        return [tuple(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY rowid")]
    finally:
        connection.close()


# --- schema v3 -> v4 ---------------------------------------------------------------------------


@pytest.fixture
def version_three(tmp_path, monkeypatch):
    path = tmp_path / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    connection = raw_connect(path)
    for _, migrate in database.MIGRATIONS[:3]:
        migrate(connection)
    connection.execute("PRAGMA user_version = 3")
    for number, status in enumerate(("open", "investigating", "resolved", "unresolved")):
        connection.execute(
            "INSERT INTO incidents (id, title, symptom_text, status, opened_by, host_context, "
            "created_at, updated_at) VALUES (?, 'CPU', 'гальмує', ?, 'user', '{}', ?, ?)",
            (f"inc_{number}", status, AT, AT))
    connection.execute("INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, "
                       "disk_usage) VALUES (?, 99.5, 40.0, 60.0)", (AT,))
    connection.commit()
    connection.close()
    return path


def test_v3_migrates_with_a_backup_of_the_same_content(version_three):
    tables = [name for name in database.table_counts(raw_connect(version_three))]
    before = {table: rows(version_three, table) for table in tables}
    assert database.ensure_schema() == 4
    after = {table: rows(version_three, table) for table in tables}
    assert after.pop("incidents") == [(*row, 0) for row in before["incidents"]]
    assert after == {table: before[table] for table in after}
    [backup] = version_three.parent.glob("juli.db.backup-*-v3*")
    key = db_driver.load_required_key(version_three) if database.get_db_encryption() else None
    copy = db_driver.connect(backup, read_only=True, key=key)
    try:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == 3
        assert {table: [tuple(r) for r in copy.execute(f"SELECT * FROM {table} ORDER BY rowid")]
                for table in tables} == before
    finally:
        copy.close()
    assert database.ensure_schema() == 4  # again: nothing to do, no second copy
    assert len(list(version_three.parent.glob("juli.db.backup-*"))) == 1


def test_a_copy_with_other_content_stops_the_migration(version_three, monkeypatch):
    """Same row counts, one changed value: only the content check can see it."""
    real = database.table_digests
    calls = []

    def changed(connection):
        digests = real(connection)
        calls.append(1)
        return {**digests, "incidents": "0" * 64} if len(calls) == 2 else digests

    monkeypatch.setattr(database, "table_digests", changed)
    with pytest.raises(RuntimeError, match="content differs in incidents; migration not applied"
                                           "|content differs in incidents.*migration not applied"):
        database.ensure_schema()
    connection = raw_connect(version_three)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 3
    assert "opened_by_mistake" not in {r[1] for r in connection.execute(
        "PRAGMA table_info(incidents)")}
    connection.close()


def test_digests_see_one_changed_value(version_three):
    connection = raw_connect(version_three)
    before = database.table_digests(connection)
    connection.execute("UPDATE incidents SET title = 'CPu' WHERE id = 'inc_2'")
    after = database.table_digests(connection)
    connection.close()
    assert {name for name in before if before[name] != after[name]} == {"incidents"}


def test_the_database_keeps_the_mark_on_unresolved_incidents_only(version_three):
    database.ensure_schema()
    connection = database.get_connection()
    try:
        for ident in ("inc_0", "inc_1", "inc_2"):
            with pytest.raises(DB_ERRORS, match="CHECK"):
                connection.execute("UPDATE incidents SET opened_by_mistake = 1 WHERE id = ?",
                                   (ident,))
        with pytest.raises(DB_ERRORS, match="CHECK"):
            connection.execute("UPDATE incidents SET opened_by_mistake = 2 WHERE id = 'inc_3'")
        connection.execute("UPDATE incidents SET opened_by_mistake = 1 WHERE id = 'inc_3'")
        with pytest.raises(DB_ERRORS, match="CHECK"):
            connection.execute("UPDATE incidents SET status = 'investigating' WHERE id = 'inc_3'")
    finally:
        connection.close()


@pytest.mark.parametrize("change", [{"opened_by_mistake": 2}, {"opened_by_mistake": True},
                                    {"opened_by_mistake": 1, "status": "resolved"}])
def test_the_model_refuses_a_wrong_mark(change):
    values = {"id": "inc_" + "a" * 32, "title": "T", "symptom_text": "S", "status": "unresolved",
              "opened_by": "user", "host_context": {}, "created_at": AT, "updated_at": AT}
    Incident(**values, opened_by_mistake=1)
    with pytest.raises(ValueError):
        Incident(**{**values, **change})


# --- the repository ----------------------------------------------------------------------------


def test_an_open_incident_is_closed_hidden_and_kept(repo, memory_db):
    incident = repo.open_incident("Oops", "нічого", actor="user")
    closed = repo.close_as_mistake(incident.id, actor="user", reason="натиснула випадково")
    assert (closed.status, closed.opened_by_mistake, closed.resolution_summary) == (
        "unresolved", 1, "натиснула випадково")
    assert closed.closed_at is not None and repo.get("incident", incident.id) == closed
    event = repo.list_events("incident", incident.id)[-1]
    assert (event.event, event.old_value, event.new_value, event.actor, event.reason) == (
        "status_changed", "open", "unresolved", "user", MISTAKE_PREFIX + "натиснула випадково")
    assert len(rows(memory_db, "incidents")) == 1


def test_pending_proposals_expire_and_other_records_stay(repo, memory_db):
    incident = investigating_incident(repo)
    _, [decided, pending] = turn(repo, incident.id, {"kind": "hypothesis", "statement": "A b c"},
                                 {"kind": "check", "tool": "get_cpu_usage"})
    repo.accept_proposal(decided.id, actor="user")
    kept = {table: rows(memory_db, table) for table in ("hypotheses", "incident_messages")}
    repo.close_as_mistake(incident.id, actor="user", reason="duplicate")
    assert repo.get("llm_proposal", decided.id).status == "accepted"
    expired = repo.get("llm_proposal", pending.id)
    assert (expired.status, expired.decision_reason) == ("expired",
                                                         "incident closed (opened by mistake)")
    assert {table: rows(memory_db, table) for table in kept} == kept


def test_who_when_and_why(repo):
    incident = repo.open_incident("Oops", "нічого", actor="user")
    for actor in ("llm", "rule"):
        with pytest.raises(ActorNotAllowed):
            repo.close_as_mistake(incident.id, actor=actor, reason="x")
    with pytest.raises(ValueError):
        repo.close_as_mistake(incident.id, actor="user", reason="  ")
    with pytest.raises(InvalidTransition):  # the ordinary close still needs an investigation
        repo.change_incident_status(incident.id, "unresolved", actor="user",
                                    resolution_summary="x")
    assert repo.get("incident", incident.id).status == "open"
    repo.close_as_mistake(incident.id, actor="user", reason="x")
    with pytest.raises(InvalidTransition):
        repo.close_as_mistake(incident.id, actor="user", reason="again")


def test_reopening_clears_the_mark(repo):
    incident = repo.open_incident("Oops", "нічого", actor="user")
    repo.close_as_mistake(incident.id, actor="user", reason="duplicate")
    again = repo.change_incident_status(incident.id, "investigating", actor="user",
                                        reason="it was real")
    assert (again.status, again.opened_by_mistake, again.resolution_summary, again.closed_at) == (
        "investigating", 0, None, None)
    reasons = [event.reason for event in repo.list_events("incident", incident.id)]
    assert reasons[-2:] == [MISTAKE_PREFIX + "duplicate", "it was real"]


# --- where it is hidden -------------------------------------------------------------------------


@pytest.fixture
def two(repo):
    """A real and a mistaken incident, each with a hypothesis."""
    real, wrong = investigating_incident(repo), investigating_incident(repo)
    for incident, text in ((real, "Real load"), (wrong, "Wrong load")):
        repo.propose_hypothesis(incident.id, text, actor="user")
        turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage"})
    repo.close_as_mistake(wrong.id, actor="user", reason="duplicate")
    return repo, real, wrong


def test_the_lists_and_the_graph_leave_it_out(two):
    _, real, wrong = two
    reader = MemoryReader()
    shown = reader.incident_summaries()
    assert [item.id for item in shown] == [real.id]
    everything = reader.incident_summaries(mistakes=True)
    assert {item.id: item.opened_by_mistake for item in everything} == {real.id: False,
                                                                       wrong.id: True}
    assert [hit.incident_id for hit in reader.search_hypotheses("load")] == [real.id]
    assert len(reader.search_hypotheses("load", mistakes=True)) == 2
    decisions = reader.hypothesis_decisions()
    assert [item.hypothesis.incident_id for item in decisions] == [real.id]
    assert [item.incident_id for item in reader.cases_to_check()] == [real.id]
    # even when the summaries hold it
    assert [case.id for case in home_view.open_cases(everything, decisions)] == [real.id]
    assert home_view.closed_cases(everything) == []
    assert views.memory_totals(everything, 0)["cases"] == 1


def test_its_supported_hypotheses_are_not_confirmed_memory(repo):
    from test_memory_consistency import YES, YES_TOP, top_evidence

    incident = investigating_incident(repo)
    evidence = top_evidence(repo, incident.id, YES_TOP)
    item = repo.propose_hypothesis(incident.id, "yes loads", actor="user", claim=YES)
    repo.link_evidence(evidence.id, "supports", item.id, actor="user", reason="top")
    assert iso_data.memory_count() == 1
    repo.close_as_mistake(incident.id, actor="user", reason="duplicate")
    assert iso_data.memory_count() == 0


def test_statistics_leave_it_out_and_count_it(two):
    repo, real, wrong = two
    overall = repo.proposal_stats()
    assert (overall["turns"], overall["proposals"], overall["excluded_mistakes"]) == (1, 1, 1)
    assert overall["status"] == {"pending": 1}
    own = repo.proposal_stats(wrong.id)
    assert own["proposals"] == 1 and own["opened_by_mistake"]
    assert not repo.proposal_stats(real.id)["opened_by_mistake"]


# --- the CLI --------------------------------------------------------------------------------------


def test_cli(two, capsys):
    import main

    repo, real, wrong = two
    assert main.main(["incident", "list"]) == 0
    out, err = capsys.readouterr()
    assert real.id in out and wrong.id not in out and "1 incident(s) opened by mistake" in err
    assert main.main(["incident", "list", "--all"]) == 0
    assert "[opened by mistake]" in capsys.readouterr().out
    assert main.main(["incident", "show", wrong.id]) == 0
    assert "unresolved (opened by mistake)" in capsys.readouterr().out
    assert main.main(["incident", "proposals", "--stats"]) == 0
    assert "Opened by mistake: 1 incident(s), not counted above" in capsys.readouterr().out
    assert main.main(["incident", "proposals", wrong.id, "--stats"]) == 0
    assert "does not count in the overall" in capsys.readouterr().out
    assert main.main(["incident", "proposals", real.id, "--stats"]) == 0
    assert "mistake" not in capsys.readouterr().out
    assert main.main(["incident", "mistake", real.id, "--reason", "oops"]) == 0
    assert "nothing was deleted" in capsys.readouterr().out
    assert repo.get("incident", real.id).opened_by_mistake == 1
    assert main.main(["incident", "proposals"]) != 0
