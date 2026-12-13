"""Every free-text field of a memory record is sanitized when it is written (layer 4).

The repository uses a sanitizer for user ``alice`` with home ``/home/alice``. Each test
writes the user's name or home through one public method and reads the raw row back:
neither may reach the database, and the returned record equals what was stored.
"""

from dataclasses import fields
import json
import sqlite3

import pytest

from app.core.database import get_connection
from app.memory import MemoryRepository
from app.memory.models import TABLES
from app.memory.repository import HOST_PLACEHOLDER, NOT_FREE_TEXT, SANITIZED_FIELDS
from app.memory.sanitize import Sanitizer

from conftest import StepClock

SECRET = "alice at /home/alice/notes"
CLEAN = "<user> at ~/notes"


@pytest.fixture
def repo(memory_db):
    return MemoryRepository(clock=StepClock(),
                            sanitizer=Sanitizer(home="/home/alice", username="alice"))


def row(table, record_id):
    connection = get_connection()
    connection.row_factory = sqlite3.Row
    try:
        return dict(connection.execute(f"SELECT * FROM {table} WHERE id = ?",
                                       (record_id,)).fetchone())
    finally:
        connection.close()


def all_text(table):
    connection = get_connection()
    try:
        return json.dumps(connection.execute(f"SELECT * FROM {table}").fetchall())
    finally:
        connection.close()


def events(repo, entity_type, entity_id):
    return [e.reason for e in repo.list_events(entity_type, entity_id)]


def investigating(repo, **kwargs):
    incident = repo.open_incident("Laptop of alice is hot", SECRET, actor="user", **kwargs)
    return repo.change_incident_status(incident.id, "investigating", actor="user",
                                       reason=SECRET)


def tool_evidence(repo, incident_id):
    action = repo.plan_action(incident_id, "read_check", "get_disk_usage", actor="user")
    repo.change_action_status(action.id, "running", actor="rule")
    result = repo.record_tool_result({"tool": "get_disk_usage", "status": "success",
                                      "data": {"usage_percent": 90.0}, "error": None},
                                     actor="rule")
    repo.change_action_status(action.id, "succeeded", actor="rule", tool_result_id=result.id)
    return repo.add_evidence(incident_id, "Disk usage is 90%; " + SECRET, "tool_result",
                             "fresh", actor="rule", source_ref=result.id)


# --- incidents -------------------------------------------------------------------------------


def test_incident_title_symptom_and_open_reason(repo):
    incident = repo.open_incident("Laptop of alice is hot", SECRET, actor="user", reason=SECRET)

    stored = row("incidents", incident.id)
    assert stored["title"] == "Laptop of <user> is hot"
    assert stored["symptom_text"] == CLEAN
    assert (incident.title, incident.symptom_text) == (stored["title"], stored["symptom_text"])
    assert events(repo, "incident", incident.id) == [CLEAN]


def test_incident_resolution_summary_and_status_reason(repo):
    incident = investigating(repo)

    closed = repo.change_incident_status(incident.id, "unresolved", actor="user",
                                         reason=SECRET, resolution_summary=SECRET)

    assert row("incidents", incident.id)["resolution_summary"] == CLEAN
    assert closed.resolution_summary == CLEAN
    assert events(repo, "incident", incident.id)[1:] == [CLEAN, CLEAN]


def test_host_context_is_sanitized_and_the_host_name_is_never_stored(repo):
    context = {"hostname": "alice", "os": "Ubuntu", "kernel": "7.0", "home": "/home/alice/x"}

    incident = repo.open_incident("Hot", "Hot", actor="user", host_context=context)

    stored = json.loads(row("incidents", incident.id)["host_context"])
    assert stored == {"hostname": HOST_PLACEHOLDER, "os": "Ubuntu", "kernel": "7.0",
                      "home": "~/x"}
    assert incident.host_context == stored


def test_an_unknown_host_name_stays_unknown(repo):
    incident = repo.open_incident("Hot", "Hot", actor="user", host_context={"hostname": None})

    assert incident.host_context == {"hostname": None}


# --- observations, hypotheses ------------------------------------------------------------


def test_observation_statement_and_labels(repo):
    incident = investigating(repo)

    observation = repo.add_observation(
        incident.id, "user_report", SECRET, "2026-12-13T10:00:00+00:00", "fresh", "user",
        actor="user", resource="alice", metric="alice", unit="alice")

    stored = row("observations", observation.id)
    assert (stored["statement"], stored["resource"], stored["metric"], stored["unit"]) == (
        CLEAN, "<user>", "<user>", "<user>")
    assert observation.statement == CLEAN


def test_observations_added_together(repo):
    incident = investigating(repo)

    created = repo.add_observations(incident.id, [{
        "kind": "user_report", "statement": SECRET, "observed_at": "2026-12-13T10:00:00+00:00",
        "freshness": "fresh", "source_type": "user"}], actor="user", reason=SECRET)

    assert row("observations", created[0].id)["statement"] == CLEAN
    assert events(repo, "observation", created[0].id) == [CLEAN]


def test_hypothesis_statement_status_reason_and_events(repo):
    incident = investigating(repo)

    hypothesis = repo.propose_hypothesis(incident.id, "Process of alice loads the CPU",
                                         actor="user", reason=SECRET)
    testing = repo.change_hypothesis_status(hypothesis.id, "testing", actor="user", reason=SECRET)
    concluded = repo.conclude_hypothesis(hypothesis.id, actor="user", reason=SECRET)

    stored = row("hypotheses", hypothesis.id)
    assert stored["statement"] == "Process of <user> loads the CPU"
    assert stored["status_reason"] == CLEAN
    assert hypothesis.statement == stored["statement"]
    assert testing.status_reason == concluded.status_reason == CLEAN
    assert set(events(repo, "hypothesis", hypothesis.id)) == {CLEAN}


# --- actions, tool results, evidence, links ----------------------------------------------


def test_action_parameters_and_reason(repo):
    incident = investigating(repo)

    action = repo.plan_action(incident.id, "read_check", "get_disk_usage", actor="user",
                              parameters={"path": "/home/alice/data", "owner": "alice"},
                              reason=SECRET)

    stored = json.loads(row("diagnostic_actions", action.id)["parameters"])
    assert stored == {"path": "~/data", "owner": "<user>"}
    assert action.parameters == stored
    assert events(repo, "diagnostic_action", action.id) == [CLEAN]


def test_tool_result_and_evidence_summary(repo):
    incident = investigating(repo)

    evidence = tool_evidence(repo, incident.id)

    assert row("evidence", evidence.id)["summary"] == "Disk usage is 90%; " + CLEAN
    assert evidence.summary == "Disk usage is 90%; " + CLEAN
    assert "alice" not in all_text("tool_results")


def test_user_evidence_summary(repo):
    incident = investigating(repo)

    evidence = repo.add_evidence(incident.id, SECRET, "user", "fresh", actor="user")

    assert row("evidence", evidence.id)["summary"] == CLEAN


def test_link_and_refute_reasons(repo):
    incident = investigating(repo)
    hypothesis = repo.propose_hypothesis(incident.id, "Disk is full", actor="user")
    evidence = tool_evidence(repo, incident.id)

    outcome = repo.link_evidence(evidence.id, "supports", hypothesis.id, actor="user",
                                 reason=SECRET)
    repo.refute_evidence_link(outcome.relation.id, actor="user", reason=SECRET)

    assert set(events(repo, "memory_relation", outcome.relation.id)) == {CLEAN}
    assert "alice" not in all_text("memory_events")


def test_knowledge_statement_and_json_fields(repo):
    knowledge = repo.create_knowledge(
        "procedure", "Ask alice before cleaning /home/alice/cache", actor="user",
        symptom_signature={"note": SECRET}, verification_procedure=[SECRET],
        scope={"path": "/home/alice"}, reason=SECRET)
    repo.change_knowledge_status(knowledge.id, "deprecated", actor="user", reason=SECRET)

    stored = row("knowledge", knowledge.id)
    assert stored["statement"] == "Ask <user> before cleaning ~/cache"
    assert json.loads(stored["symptom_signature"]) == {"note": CLEAN}
    assert json.loads(stored["verification_procedure"]) == [CLEAN]
    assert json.loads(stored["scope"]) == {"path": "~"}
    assert knowledge.statement == stored["statement"]
    assert set(events(repo, "knowledge", knowledge.id)) == {CLEAN}


# --- nothing escapes, nothing old is rewritten -------------------------------------------


def test_a_whole_investigation_leaves_no_user_name_in_memory(repo):
    incident = investigating(repo, host_context={"hostname": "alice"}, reason=SECRET)
    hypothesis = repo.propose_hypothesis(incident.id, "Disk of alice is full", actor="user",
                                         reason=SECRET)
    evidence = tool_evidence(repo, incident.id)
    repo.link_evidence(evidence.id, "supports", hypothesis.id, actor="user", reason=SECRET)
    repo.change_incident_status(incident.id, "resolved", actor="user", reason=SECRET,
                                resolution_summary=SECRET)

    for table, _ in TABLES.values():
        text = all_text(table)
        assert "alice" not in text, table


def test_existing_rows_are_not_rewritten(repo):
    incident = repo.open_incident("Hot", "Hot", actor="user")
    connection = get_connection()
    try:  # a row written before sanitization existed
        connection.execute("UPDATE incidents SET title = 'Laptop of alice' WHERE id = ?",
                           (incident.id,))
        connection.commit()
    finally:
        connection.close()

    repo.change_incident_status(incident.id, "investigating", actor="user", reason=SECRET)

    stored = row("incidents", incident.id)
    assert stored["title"] == "Laptop of alice"  # only the changed fields are cleaned
    assert stored["status"] == "investigating"


def test_every_field_of_every_model_is_classified():
    for table, model in TABLES.values():
        names = {item.name for item in fields(model)}
        sanitized, plain = set(SANITIZED_FIELDS[table]), set(NOT_FREE_TEXT[table])
        assert not sanitized & plain, table
        assert names == sanitized | plain, (
            f"{table}: classify {sorted(names - sanitized - plain)} in SANITIZED_FIELDS or "
            f"NOT_FREE_TEXT (app/memory/repository.py); unknown {sorted(sanitized | plain - names)}")
