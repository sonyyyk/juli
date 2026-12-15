"""M5 schema v3: migration from v2 with data, CHECK lists, proposal constraints, models,
claims and the proposal transitions (docs/memory_m5_spec.md, sections 2 and 12)."""

import re

import pytest

from conftest import BOTH_DB_MODES, raw_connect

from app.config import get_db_encryption
from app.core import database, db_driver
from app.core.db_driver import ERRORS as DB_ERRORS
from app.memory import models
from app.memory.claims import check_claim, claim_problem, format_claim, parse_claim
from app.memory.errors import ActorNotAllowed, InvalidTransition
from app.memory.models import Hypothesis, IncidentMessage, LLMProposal, Translation
from app.memory.transitions import check_create, check_transition

pytestmark = BOTH_DB_MODES
LATEST = database.MIGRATIONS[-1][0]

AT = "2026-12-14T10:00:00+00:00"
V2_TABLES = ("incidents", "observations", "hypotheses", "diagnostic_actions", "tool_results",
             "evidence", "memory_relations", "knowledge", "memory_events", "system_snapshots")
NEW_TABLES = {"incident_messages", "llm_proposals", "translations"}


@pytest.fixture
def db_path(tmp_path, monkeypatch):
    path = tmp_path / "juli.db"
    monkeypatch.setenv("JULI_DB_PATH", str(path))
    return path


def run(path, sql, params=()):
    connection = raw_connect(path)
    try:
        rows = connection.execute(sql, params).fetchall()
        connection.commit()
        return [tuple(row) for row in rows]
    finally:
        connection.close()


def version_two_database(path):
    """A database as M4.1 left it (schema v2) with an incident and a hypothesis."""
    connection = raw_connect(path)
    try:
        for version, migrate in database.MIGRATIONS[:2]:
            migrate(connection)
        connection.execute("PRAGMA user_version = 2")
        connection.execute("INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, "
                           "disk_usage) VALUES (?, 99.0, 40.0, 60.0)", (AT,))
        connection.execute("INSERT INTO incidents (id, title, symptom_text, status, opened_by, "
                           "host_context, created_at, updated_at) VALUES ('inc_a', 'CPU', 'CPU', "
                           "'resolved', 'user', '{}', ?, ?)", (AT, AT))
        connection.execute("INSERT INTO hypotheses (id, incident_id, statement, origin, status, "
                           "created_at, updated_at) VALUES ('hyp_a', 'inc_a', 'Chrome uses CPU', "
                           "'user', 'supported', ?, ?)", (AT, AT))
        connection.execute("INSERT INTO memory_events (id, entity_type, entity_id, event, actor, "
                           "at) VALUES ('evt_a', 'incident', 'inc_a', 'created', 'user', ?)", (AT,))
        connection.commit()
    finally:
        connection.close()


def rows(path):
    return {table: run(path, f"SELECT * FROM {table} ORDER BY rowid") for table in V2_TABLES}


# --- migration v2 -> v3 ---------------------------------------------------------------


def test_v2_database_migrates_keeps_rows_and_backs_up_a_verified_v2_copy(db_path):
    version_two_database(db_path)
    before = rows(db_path)

    assert database.ensure_schema() == LATEST

    assert run(db_path, "PRAGMA user_version") == [(LATEST,)]
    tables = {name for (name,) in run(db_path, "SELECT name FROM sqlite_master "
                                               "WHERE type = 'table'")}
    assert NEW_TABLES <= tables
    after = rows(db_path)
    # every old row is kept; hypotheses gain a NULL claim (v3), incidents a 0 mark (v4)
    changed = ("hypotheses", "incidents")
    assert {t: after[t] for t in V2_TABLES if t not in changed} == \
        {t: before[t] for t in V2_TABLES if t not in changed}
    assert after["incidents"] == [(*row, 0) for row in before["incidents"]]
    assert [row[:-1] for row in after["hypotheses"]] == before["hypotheses"]
    assert run(db_path, "SELECT claim FROM hypotheses") == [(None,)]

    [backup] = sorted(db_path.parent.glob("juli.db.backup-*-v2*"))
    expected = {t: len(r) for t, r in before.items()}
    # an encrypted backup is encrypted with the database's own key (S2)
    key = db_driver.load_required_key(db_path) if get_db_encryption() else None
    database._verify_backup(backup, 2, expected_counts=expected, key=key)
    copy = db_driver.connect(backup, read_only=True, key=key)
    try:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == 2
        names = {row[0] for row in copy.execute("SELECT name FROM sqlite_master")}
        assert not NEW_TABLES & names
    finally:
        copy.close()


def test_second_ensure_schema_makes_no_new_backup(db_path):
    version_two_database(db_path)
    database.ensure_schema()
    copies = sorted(db_path.parent.glob("juli.db.backup-*"))
    assert database.ensure_schema() == LATEST
    assert sorted(db_path.parent.glob("juli.db.backup-*")) == copies


def test_new_tables_enforce_foreign_keys(db_path):
    database.ensure_schema()
    connection = database.get_connection()
    try:
        with pytest.raises(DB_ERRORS, match="FOREIGN KEY"):
            connection.execute("INSERT INTO incident_messages (id, incident_id, role, content, "
                               "created_at) VALUES ('msg_x', 'inc_missing', 'user', 'hi', ?)",
                               (AT,))
    finally:
        connection.close()


CHECKED_COLUMNS = [
    ("incident_messages", "role", models.MESSAGE_ROLES),
    ("incident_messages", "parse_status", models.PARSE_STATUSES),
    ("llm_proposals", "kind", models.PROPOSAL_KINDS),
    ("llm_proposals", "validation", models.PROPOSAL_VALIDATIONS),
    ("llm_proposals", "consistency", models.PROPOSAL_CONSISTENCY),
    ("llm_proposals", "status", models.PROPOSAL_STATUSES),
    ("llm_proposals", "decided_by", models.PROPOSAL_DECIDERS),
    ("llm_proposals", "result_type", models.PROPOSAL_RESULT_TYPES),
    ("translations", "lang", models.TRANSLATION_LANGS),
]


@pytest.mark.parametrize(("table", "column", "values"), CHECKED_COLUMNS)
def test_schema_check_lists_match_the_python_models(db_path, table, column, values):
    database.ensure_schema()
    [(sql,)] = run(db_path, "SELECT sql FROM sqlite_master WHERE name = ?", (table,))
    match = re.search(rf"{column}\s+IN\s*\((.*?)\)", sql, re.DOTALL)
    assert match, f"no CHECK list for {table}.{column}"
    assert set(re.findall(r"'([a-z_]+)'", match.group(1))) == set(values)


# --- proposal constraints in the database ----------------------------------------------


def chat_rows(path):
    run(path, "INSERT INTO incidents (id, title, symptom_text, status, opened_by, host_context, "
              "created_at, updated_at) VALUES ('inc_c', 'CPU', 'CPU', 'investigating', 'user', "
              "'{}', ?, ?)", (AT, AT))
    run(path, "INSERT INTO incident_messages (id, incident_id, role, content, model, "
              "parse_status, created_at) VALUES ('msg_c', 'inc_c', 'assistant', 'Hi', 'm', 'ok', "
              "?)", (AT,))


def insert_proposal(path, **values):
    row = {"id": "prop_c", "incident_id": "inc_c", "message_id": "msg_c", "kind": "link",
           "payload": "{}", "validation": "valid", "status": "pending", "model": "m",
           "created_at": AT, **values}
    run(path, f"INSERT INTO llm_proposals ({', '.join(row)}) VALUES "
              f"({', '.join('?' for _ in row)})", tuple(row.values()))


DECIDED = {"decided_at": AT}


@pytest.mark.parametrize("values", [
    {"status": "accepted", "decided_by": "rule", "result_type": "hypothesis",
     "result_id": "hyp_1", **DECIDED},                                 # only the user accepts
    {"status": "accepted", "decided_by": "user", **DECIDED},           # accepted names a record
    {"status": "expired", "decided_by": "user", **DECIDED},            # only a rule expires
    {"validation": "invalid"},                                          # invalid is never pending
    {"status": "rejected"},                                             # decided needs who/when
    {"decided_by": "user", **DECIDED},                                  # pending is undecided
    {"kind": "check", "consistency": "consistent"},                     # consistency: links only
    {"status": "rejected", "decided_by": "rule", "result_type": "hypothesis", **DECIDED},
    {"payload": "not json"},
])
def test_database_refuses_impossible_proposals(db_path, values):
    database.ensure_schema()
    chat_rows(db_path)
    with pytest.raises(DB_ERRORS, match="CHECK"):
        insert_proposal(db_path, **values)


def test_database_accepts_the_valid_proposal_states(db_path):
    database.ensure_schema()
    chat_rows(db_path)
    insert_proposal(db_path, id="prop_1")
    insert_proposal(db_path, id="prop_2", status="accepted", decided_by="user",
                    result_type="memory_relation", result_id="rel_1", consistency="consistent",
                    **DECIDED)
    insert_proposal(db_path, id="prop_3", validation="duplicate", status="rejected",
                    decided_by="rule", **DECIDED)
    insert_proposal(db_path, id="prop_4", status="expired", decided_by="rule", **DECIDED)
    assert len(run(db_path, "SELECT id FROM llm_proposals")) == 4


def test_message_parse_status_only_for_the_assistant(db_path):
    database.ensure_schema()
    chat_rows(db_path)
    with pytest.raises(DB_ERRORS, match="CHECK"):
        run(db_path, "INSERT INTO incident_messages (id, incident_id, role, content, "
                     "parse_status, created_at) VALUES ('msg_u', 'inc_c', 'user', 'hi', 'ok', ?)",
            (AT,))
    with pytest.raises(DB_ERRORS, match="CHECK"):
        run(db_path, "INSERT INTO incident_messages (id, incident_id, role, content, "
                     "created_at) VALUES ('msg_a', 'inc_c', 'assistant', 'hi', ?)", (AT,))


def test_claim_column_holds_json_only(db_path):
    database.ensure_schema()
    chat_rows(db_path)
    with pytest.raises(DB_ERRORS, match="CHECK"):
        run(db_path, "INSERT INTO hypotheses (id, incident_id, statement, origin, status, "
                     "created_at, updated_at, claim) VALUES ('hyp_c', 'inc_c', 'x', 'user', "
                     "'proposed', ?, ?, 'chrome')", (AT, AT))


# --- models ------------------------------------------------------------------------------


def proposal(**values):
    base = dict(id="prop_1", incident_id="inc_1", message_id="msg_1", kind="link",
                payload={"evidence": "ev_1"}, validation="valid", status="pending", model="m",
                created_at=AT)
    return LLMProposal(**{**base, **values})


@pytest.mark.parametrize("values", [
    {"status": "accepted", "decided_by": "rule", "decided_at": AT,
     "result_type": "hypothesis", "result_id": "hyp_1"},
    {"status": "accepted", "decided_by": "user", "decided_at": AT},
    {"status": "expired", "decided_by": "user", "decided_at": AT},
    {"validation": "invalid"},
    {"status": "rejected", "decided_by": "rule"},
    {"kind": "hypothesis", "consistency": "consistent"},
    {"status": "accepted", "decided_by": "user", "decided_at": AT,
     "result_type": "hypothesis", "result_id": "rel_1"},
    {"message_id": "inc_1"},
])
def test_proposal_model_refuses_impossible_states(values):
    with pytest.raises(ValueError):
        proposal(**values)


def test_proposal_model_round_trip_through_a_row():
    record = proposal(status="accepted", decided_by="user", decided_at=AT,
                      result_type="memory_relation", result_id="rel_1",
                      consistency="consistent", validation_errors=[])
    assert LLMProposal.from_row(record.to_row()) == record


def test_message_model():
    IncidentMessage(id="msg_1", incident_id="inc_1", role="user", content="Чому?",
                    created_at=AT)
    IncidentMessage(id="msg_2", incident_id="inc_1", role="assistant", content="Тому",
                    created_at=AT, model="m", parse_status="invalid_json",
                    usage={"latency_ms": 10, "raw_preview": "{"})
    with pytest.raises(ValueError, match="parse_status"):
        IncidentMessage(id="msg_3", incident_id="inc_1", role="assistant", content="x",
                        created_at=AT)
    with pytest.raises(ValueError):
        IncidentMessage(id="msg_4", incident_id="inc_1", role="system", content="x",
                        created_at=AT)


def test_translation_model_needs_a_sha1():
    Translation(entity_type="hypothesis", entity_id="hyp_1", field="statement", lang="uk",
                text="Chrome навантажує CPU", source_hash="a" * 40, model="m", created_at=AT)
    with pytest.raises(ValueError, match="sha1"):
        Translation(entity_type="hypothesis", entity_id="hyp_1", field="statement", lang="uk",
                    text="x", source_hash="abc", model="m", created_at=AT)


def test_hypothesis_claim_is_checked():
    base = dict(id="hyp_1", incident_id="inc_1", statement="Chrome uses the most CPU",
                origin="user", status="proposed", created_at=AT, updated_at=AT)
    claim = {"type": "top_process", "resource": "cpu", "process": "chrome"}
    assert Hypothesis(**base, claim=claim).claim == claim
    assert Hypothesis(**base).claim is None
    with pytest.raises(ValueError, match="claim"):
        Hypothesis(**base, claim={"type": "top_process", "resource": "disk", "process": "x"})


# --- claims --------------------------------------------------------------------------------


@pytest.mark.parametrize(("text", "claim"), [
    ("top_process:cpu:chrome", {"type": "top_process", "resource": "cpu", "process": "chrome"}),
    ("top_process:memory:gnome-shell",
     {"type": "top_process", "resource": "memory", "process": "gnome-shell"}),
    ("resource_above:disk:90", {"type": "resource_above", "resource": "disk", "threshold": 90}),
    ("resource_above:cpu:85.5",
     {"type": "resource_above", "resource": "cpu", "threshold": 85.5}),
])
def test_parse_claim(text, claim):
    assert parse_claim(text) == claim


@pytest.mark.parametrize("text", [
    "top_process:disk:chrome", "top_process:cpu:", "top_process:cpu:bad name",
    "resource_above:disk:0", "resource_above:disk:101", "resource_above:disk:lots",
    "resource_above:gpu:90", "bottom_process:cpu:x", "top_process:cpu", "",
    "top_process:cpu:" + "x" * 65,
])
def test_parse_claim_refuses(text):
    with pytest.raises(ValueError):
        parse_claim(text)


@pytest.mark.parametrize("claim", [
    "chrome", [], {"type": "top_process", "resource": "cpu"},
    {"type": "top_process", "resource": "cpu", "process": "x", "extra": 1},
    {"type": "resource_above", "resource": "disk", "threshold": True},
    {"type": "resource_above", "resource": "disk", "threshold": float("nan")},
])
def test_claim_problem_names_bad_claims(claim):
    assert claim_problem(claim) is not None
    with pytest.raises(ValueError, match="invalid claim"):
        check_claim(claim)


def test_format_claim():
    assert format_claim(None) == "none"
    assert format_claim(parse_claim("top_process:cpu:yes")) == "top_process cpu yes"
    assert format_claim({"type": "resource_above", "resource": "disk",
                         "threshold": 90.0}) == "resource_above disk 90"


# --- transitions ----------------------------------------------------------------------------


def test_proposal_transitions_and_who_decides():
    check_transition("llm_proposal", "status", "pending", "accepted", "user")
    check_transition("llm_proposal", "status", "pending", "rejected", "user")
    check_transition("llm_proposal", "status", "pending", "rejected", "rule")
    check_transition("llm_proposal", "status", "pending", "expired", "rule")
    for new, actor in [("accepted", "rule"), ("accepted", "llm"), ("rejected", "llm"),
                       ("expired", "user")]:
        with pytest.raises(ActorNotAllowed):
            check_transition("llm_proposal", "status", "pending", new, actor)
    with pytest.raises(InvalidTransition):
        check_transition("llm_proposal", "status", "accepted", "rejected", "user")


def test_only_the_llm_creates_proposals():
    check_create("llm_proposal", "llm")
    for actor in ("user", "rule"):
        with pytest.raises(ActorNotAllowed):
            check_create("llm_proposal", actor)
    check_create("incident_message", "user")
    check_create("incident_message", "llm")
    with pytest.raises(ActorNotAllowed):
        check_create("incident_message", "rule")
