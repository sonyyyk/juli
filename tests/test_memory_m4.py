"""Hypothesis rules applied by the repository, evidence links, retest, conclude (M4)."""

import pytest

from app.core.database import get_connection
from app.memory.diagnostics import run_read_check
from app.memory.errors import ActorNotAllowed, InvalidTransition, InvariantViolation
from app.tools import registry

from conftest import BOTH_DB_MODES, disk_check, investigating_incident

pytestmark = BOTH_DB_MODES

MEMORY_TABLES = ("incidents", "observations", "hypotheses", "diagnostic_actions", "tool_results",
                 "evidence", "memory_relations", "knowledge", "memory_events")


def counts():
    connection = get_connection()
    try:
        return {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in MEMORY_TABLES}
    finally:
        connection.close()


def hyp_events(repo, hypothesis_id):
    return [(e.old_value, e.new_value, e.actor, e.reason)
            for e in repo.list_events("hypothesis", hypothesis_id) if e.event == "status_changed"]


@pytest.fixture
def case(repo):
    """An investigating incident with a user hypothesis and two tool evidence records."""
    incident = investigating_incident(repo)
    hypothesis = repo.propose_hypothesis(incident.id, "Journal logs fill the disk", actor="user")
    _, _, first = disk_check(repo, incident.id)
    _, _, second = disk_check(repo, incident.id)
    return incident, hypothesis, first, second


# --- links and the rules ------------------------------------------------------------------


def test_supports_on_a_proposed_hypothesis_goes_through_testing_to_supported(repo, case):
    _, hypothesis, evidence, _ = case

    outcome = repo.link_evidence(evidence.id, "supports", hypothesis.id, actor="user")

    link = outcome.relation
    assert (link.relation, link.relation_class, link.status, link.created_by) == (
        "supports", "evidential", "asserted", "user")
    assert outcome.after.status == "supported"
    assert hyp_events(repo, hypothesis.id) == [
        ("proposed", "testing", "rule", f"new evidence {evidence.id} linked as supports ({link.id})"),
        ("testing", "supported", "rule",
         f"supported by tool evidence {evidence.id} ({link.id}); no live contradicts"),
    ]
    assert repo.get("hypothesis", hypothesis.id).status_reason.startswith("supported by")


def test_contradicts_alone_refutes(repo, case):
    _, hypothesis, evidence, _ = case

    outcome = repo.link_evidence(evidence.id, "contradicts", hypothesis.id, actor="user")

    assert outcome.after.status == "refuted"
    assert hyp_events(repo, hypothesis.id)[-1] == (
        "testing", "refuted", "rule",
        f"contradicted by tool evidence {evidence.id} ({outcome.relation.id}); "
        "no live supporting tool evidence")


def test_mixed_evidence_is_a_conflict_that_keeps_testing(repo, case):
    """Q1: supports and contradicts from tool evidence -> testing, not refuted."""
    _, hypothesis, first, second = case
    supports = repo.link_evidence(first.id, "supports", hypothesis.id, actor="user").relation

    outcome = repo.link_evidence(second.id, "contradicts", hypothesis.id, actor="user")

    contradicts = outcome.relation
    conflict = (f"conflicting evidence: supports {first.id} ({supports.id}); "
                f"contradicts {second.id} ({contradicts.id})")
    assert outcome.after.status == "testing"
    assert outcome.decision.reason == conflict
    assert hyp_events(repo, hypothesis.id)[-1] == (
        "supported", "testing", "rule",
        f"new evidence {second.id} linked as contradicts ({contradicts.id}); {conflict}")
    assert repo.get("hypothesis", hypothesis.id).status_reason.endswith(conflict)
    # Refuting the supports link resolves the conflict: only the contradicts is left.
    resolved = repo.refute_evidence_link(supports.id, actor="user", reason="wrong disk")
    assert resolved.after.status == "refuted"


def test_more_evidence_during_a_conflict_changes_nothing_but_reports_it(repo, case):
    incident, hypothesis, first, second = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    repo.link_evidence(second.id, "contradicts", hypothesis.id, actor="user")  # -> testing
    _, _, third = disk_check(repo, incident.id)
    before = hyp_events(repo, hypothesis.id)

    outcome = repo.link_evidence(third.id, "supports", hypothesis.id, actor="user")

    assert (outcome.after.status, outcome.changes, outcome.decision.rule) == ("testing", [], "R1a")
    assert third.id in outcome.decision.reason
    assert hyp_events(repo, hypothesis.id) == before


def test_supported_plus_new_contradicts_and_resolution_by_conclude(repo, case):
    _, hypothesis, first, second = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    repo.link_evidence(second.id, "contradicts", hypothesis.id, actor="user")  # conflict

    concluded = repo.conclude_hypothesis(hypothesis.id, actor="user",
                                         reason="Evidence disagrees")

    assert concluded.status == "inconclusive"
    assert hyp_events(repo, hypothesis.id)[-1] == (
        "testing", "inconclusive", "user", "Evidence disagrees")


def test_same_direction_evidence_on_a_final_hypothesis_changes_nothing(repo, case):
    _, hypothesis, first, second = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    before = hyp_events(repo, hypothesis.id)

    outcome = repo.link_evidence(second.id, "supports", hypothesis.id, actor="user")

    assert (outcome.after.status, outcome.changes) == ("supported", [])
    assert hyp_events(repo, hypothesis.id) == before


def test_inconclusive_moves_only_after_a_new_link(repo, case):
    _, hypothesis, first, second = case
    repo.change_hypothesis_status(hypothesis.id, "testing", actor="user")
    repo.conclude_hypothesis(hypothesis.id, actor="user", reason="Nothing to check")

    outcome = repo.link_evidence(first.id, "contradicts", hypothesis.id, actor="user")

    assert [change[:3] for change in outcome.changes] == [
        ("inconclusive", "testing", "rule"), ("testing", "refuted", "rule")]


def test_every_rule_change_names_evidence_and_link(repo, case):
    _, hypothesis, first, second = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    repo.link_evidence(second.id, "contradicts", hypothesis.id, actor="user")

    for _, _, actor, reason in hyp_events(repo, hypothesis.id):
        assert actor == "rule"
        assert "ev_" in reason and "rel_" in reason


# --- link validation: nothing is written -------------------------------------------------


def test_invalid_links_write_nothing(repo, case):
    incident, hypothesis, first, _ = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    other = investigating_incident(repo)
    foreign_hypothesis = repo.propose_hypothesis(other.id, "Something else", actor="user")
    before = counts()

    with pytest.raises(InvariantViolation, match="already supports"):
        repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    with pytest.raises(InvariantViolation, match="already supports"):
        repo.link_evidence(first.id, "contradicts", hypothesis.id, actor="user")
    with pytest.raises(InvariantViolation, match="different incidents"):
        repo.link_evidence(first.id, "supports", foreign_hypothesis.id, actor="user")
    with pytest.raises(ValueError, match="relation must be one of"):
        repo.link_evidence(first.id, "similar_to", hypothesis.id, actor="user")
    with pytest.raises(ActorNotAllowed):
        repo.link_evidence(first.id, "supports", hypothesis.id, actor="llm")

    assert counts() == before


def test_links_need_an_investigating_incident(repo, case):
    incident, hypothesis, first, _ = case
    repo.change_incident_status(incident.id, "unresolved", actor="user",
                                resolution_summary="stopped")
    before = counts()

    with pytest.raises(InvalidTransition, match="only while it is investigating"):
        repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    assert counts() == before


def test_link_and_rule_are_atomic(repo, case):
    """If the rule's status change is refused (C14 root cause), the link is not kept."""
    incident, hypothesis, first, second = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    connection = get_connection()
    connection.execute("UPDATE incidents SET root_cause_hypothesis_id = ? WHERE id = ?",
                       (hypothesis.id, incident.id))
    connection.commit()
    connection.close()
    before = counts()

    with pytest.raises(InvariantViolation, match="root cause"):
        repo.link_evidence(second.id, "contradicts", hypothesis.id, actor="user")

    assert counts() == before
    assert repo.get("hypothesis", hypothesis.id).status == "supported"


# --- refute, retest, conclude -------------------------------------------------------------


def test_refuting_a_link_keeps_it_and_does_not_move_a_final_hypothesis(repo, case):
    _, hypothesis, first, _ = case
    link = repo.link_evidence(first.id, "contradicts", hypothesis.id, actor="user").relation

    outcome = repo.refute_evidence_link(link.id, actor="user", reason="Wrong process")

    stored = repo.get("memory_relation", link.id)
    assert stored.status == "refuted"
    assert repo.list_events("memory_relation", link.id)[-1].reason == "Wrong process"
    assert outcome.blocked is True
    assert (outcome.after.status, outcome.decision.target) == ("refuted", "testing")


def test_retest_after_refuting_applies_the_rules(repo, case):
    _, hypothesis, first, second = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    wrong = repo.link_evidence(second.id, "contradicts", hypothesis.id, actor="user").relation
    repo.conclude_hypothesis(hypothesis.id, actor="user", reason="conflict")
    repo.refute_evidence_link(wrong.id, actor="user", reason="Measured the wrong disk")

    outcome = repo.retest_hypothesis(hypothesis.id, actor="user", reason="Conflict resolved")

    assert [change[:3] for change in outcome.changes] == [
        ("inconclusive", "testing", "user"), ("testing", "supported", "rule")]
    assert outcome.after.status == "supported"


def test_retest_is_refused_when_nothing_changed(repo, case):
    _, hypothesis, first, _ = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    before = counts()

    with pytest.raises(InvalidTransition, match="gives supported again"):
        repo.retest_hypothesis(hypothesis.id, actor="user", reason="again")
    assert counts() == before


@pytest.mark.parametrize("call", [
    lambda repo, h, rel: repo.refute_evidence_link(rel, actor="rule", reason="x"),
    lambda repo, h, rel: repo.retest_hypothesis(h, actor="llm", reason="x"),
    lambda repo, h, rel: repo.conclude_hypothesis(h, actor="rule", reason="x"),
])
def test_refute_retest_and_conclude_are_user_only(repo, case, call):
    _, hypothesis, first, _ = case
    rel = repo.link_evidence(first.id, "contradicts", hypothesis.id, actor="user").relation

    with pytest.raises(ActorNotAllowed):
        call(repo, hypothesis.id, rel.id)


def test_reasons_are_required(repo, case):
    _, hypothesis, first, _ = case
    rel = repo.link_evidence(first.id, "contradicts", hypothesis.id, actor="user").relation
    for call in (lambda: repo.refute_evidence_link(rel.id, actor="user", reason=" "),
                 lambda: repo.retest_hypothesis(hypothesis.id, actor="user", reason=""),
                 lambda: repo.conclude_hypothesis(hypothesis.id, actor="user", reason=None)):
        with pytest.raises(ValueError, match="non-empty reason"):
            call()


def test_conclude_only_from_testing(repo, case):
    _, hypothesis, first, _ = case
    with pytest.raises(InvalidTransition, match="run a check with --hypothesis"):
        repo.conclude_hypothesis(hypothesis.id, actor="user", reason="x")
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    with pytest.raises(InvalidTransition, match="is supported"):
        repo.conclude_hypothesis(hypothesis.id, actor="user", reason="x")


# --- memory hypotheses (invariant 5, C10) ---------------------------------------------------


def test_memory_hypothesis_needs_a_new_check(repo):
    incident = investigating_incident(repo)
    _, _, old = disk_check(repo, incident.id)
    knowledge = repo.create_knowledge("root_cause_pattern", "Journal logs fill the disk",
                                      actor="rule")
    hypothesis = repo.propose_hypothesis(incident.id, "Journal logs fill the disk", actor="rule",
                                         origin_knowledge_id=knowledge.id)

    first = repo.link_evidence(old.id, "supports", hypothesis.id, actor="user")
    assert first.after.status == "testing"
    assert "not a new check" in first.decision.reason

    _, _, new = disk_check(repo, incident.id)
    second = repo.link_evidence(new.id, "supports", hypothesis.id, actor="user")
    assert second.after.status == "supported"


# --- check --hypothesis -------------------------------------------------------------------


def _disk_tool(monkeypatch, status="success"):
    result = ({"tool": "get_disk_usage", "status": "success", "error": None,
               "data": {"usage_percent": 91.0, "free_bytes": 1, "total_bytes": 2}}
              if status == "success" else
              {"tool": "get_disk_usage", "status": "error", "data": None,
               "error": {"code": "DISK_READ_ERROR", "message": "x"}})
    monkeypatch.setitem(registry.TOOL_REGISTRY, "get_disk_usage", lambda: result)


def test_check_moves_a_proposed_hypothesis_to_testing(repo, monkeypatch):
    _disk_tool(monkeypatch)
    incident = investigating_incident(repo)
    hypothesis = repo.propose_hypothesis(incident.id, "Journal logs fill the disk", actor="user")

    outcome = run_read_check(repo, incident.id, "get_disk_usage", hypothesis_id=hypothesis.id)

    assert outcome.hypothesis.status == "testing"
    assert hyp_events(repo, hypothesis.id) == [
        ("proposed", "testing", "rule",
         f"check {outcome.action.id} produced evidence {outcome.evidence.id}")]
    assert repo.list_relations("hypothesis", hypothesis.id) == []  # no direction without a link


def test_a_failed_check_does_not_start_testing(repo, monkeypatch):
    """Q3: without evidence there is nothing for the reason to name."""
    _disk_tool(monkeypatch, status="error")
    incident = investigating_incident(repo)
    hypothesis = repo.propose_hypothesis(incident.id, "Journal logs fill the disk", actor="user")

    outcome = run_read_check(repo, incident.id, "get_disk_usage", hypothesis_id=hypothesis.id)

    assert outcome.action.status == "failed"
    assert outcome.hypothesis.status == "proposed"
    assert outcome.action.hypothesis_id == hypothesis.id


def test_check_does_not_move_a_final_hypothesis(repo, monkeypatch, case):
    _disk_tool(monkeypatch)
    incident, hypothesis, first, _ = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    before = hyp_events(repo, hypothesis.id)

    outcome = run_read_check(repo, incident.id, "get_disk_usage", hypothesis_id=hypothesis.id)

    assert outcome.hypothesis.status == "supported"
    assert hyp_events(repo, hypothesis.id) == before


def test_assess_is_read_only(repo, case):
    _, hypothesis, first, second = case
    repo.link_evidence(first.id, "supports", hypothesis.id, actor="user")
    before = counts()

    decision = repo.assess_hypothesis(hypothesis.id)

    assert (decision.target, decision.rule) == ("supported", "R3")
    assert counts() == before


def test_resolve_id_by_prefix(repo, case):
    _, hypothesis, first, _ = case
    assert repo.resolve_id("hypothesis", hypothesis.id[4:12]) == hypothesis.id
    assert repo.resolve_id("evidence", first.id[:11]) == first.id
    with pytest.raises(ValueError, match="too short"):
        repo.resolve_id("hypothesis", "hyp_123")
