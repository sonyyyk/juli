"""Repository changes for M5a: claims, status checks moved from the CLI (K5),
closing and reopening as the M5b buttons will call them."""

import pytest

from conftest import BOTH_DB_MODES, investigating_incident

from app.memory import InvalidTransition, InvariantViolation

pytestmark = BOTH_DB_MODES

CHROME = {"type": "top_process", "resource": "cpu", "process": "chrome"}


# --- hypotheses (K5) ----------------------------------------------------------------------


def test_hypothesis_needs_an_investigating_incident(repo):
    incident = repo.open_incident("CPU", "CPU", actor="user")
    with pytest.raises(InvalidTransition, match="investigating"):
        repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="llm")
    repo.change_incident_status(incident.id, "investigating", actor="user")
    repo.change_incident_status(incident.id, "unresolved", actor="user",
                                resolution_summary="gone")
    with pytest.raises(InvalidTransition, match="investigating"):
        repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user")
    assert repo.list_for_incident("hypothesis", incident.id) == []


def test_hypothesis_keeps_its_claim(repo):
    incident = investigating_incident(repo)
    hypothesis = repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user",
                                         claim=CHROME)
    assert repo.get("hypothesis", hypothesis.id).claim == CHROME


def test_bad_claim_writes_nothing(repo):
    incident = investigating_incident(repo)
    events = repo.list_events()
    with pytest.raises(ValueError, match="claim"):
        repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user",
                                claim={"type": "top_process", "resource": "disk",
                                       "process": "chrome"})
    assert repo.list_events() == events


# --- incident buttons for M5b ----------------------------------------------------------------


def test_closing_needs_a_summary(repo):
    incident = investigating_incident(repo)
    for summary in (None, "  "):
        with pytest.raises(ValueError, match="resolution_summary"):
            repo.change_incident_status(incident.id, "resolved", actor="user",
                                        resolution_summary=summary)
    assert repo.get("incident", incident.id).status == "investigating"
    closed = repo.change_incident_status(incident.id, "unresolved", actor="user",
                                         resolution_summary="  Load went away  ")
    assert closed.resolution_summary == "Load went away"


def test_reopening_needs_a_reason(repo):
    incident = investigating_incident(repo)
    repo.change_incident_status(incident.id, "resolved", actor="user", resolution_summary="ok")
    with pytest.raises(ValueError, match="reason"):
        repo.change_incident_status(incident.id, "investigating", actor="user")
    reopened = repo.change_incident_status(incident.id, "investigating", actor="user",
                                           reason="It is hot again")
    assert reopened.status == "investigating"
    assert repo.list_events("incident", incident.id)[-1].reason == "It is hot again"


def test_resolving_with_a_root_cause_needs_a_supported_hypothesis(repo):
    incident = investigating_incident(repo)
    hypothesis = repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user")
    with pytest.raises(InvariantViolation, match="C14"):
        repo.change_incident_status(incident.id, "resolved", actor="user",
                                    resolution_summary="Chrome", root_cause_hypothesis_id=hypothesis.id)


# --- the proposal journal (M5a, commit 5) --------------------------------------------------------

from app.memory import ActorNotAllowed  # noqa: E402
from app.memory import proposals as rules  # noqa: E402
from app.memory.errors import InconsistentLink, ProposalDecided  # noqa: E402
from app.tools import registry  # noqa: E402

from test_memory_consistency import YES, YES_TOP, top_evidence  # noqa: E402


def turn(repo, incident_id, *items, content="Ось що я пропоную", parse_status="ok"):
    """Store one assistant turn with ``items`` as the model's proposals."""
    hypotheses = repo.list_for_incident("hypothesis", incident_id)
    aliases = rules.build_alias_map(repo.list_for_incident("observation", incident_id),
                                    hypotheses,
                                    repo.list_for_incident("diagnostic_action", incident_id),
                                    repo.list_for_incident("evidence", incident_id))
    links = [(link.src_id, link.dst_id) for item in hypotheses
             for link in repo.list_relations("hypothesis", item.id)
             if link.relation in ("supports", "contradicts") and link.status != "refuted"]
    state = rules.incident_state(repo.get("incident", incident_id).status, hypotheses, links,
                                 aliases)
    drafts, _ = rules.review_proposals(list(items), aliases, state)
    return repo.record_turn(incident_id, content, "qwen3.5:4b", parse_status,
                            {"latency_ms": 8000}, drafts)


@pytest.fixture
def cpu_case(repo):
    """An investigating CPU incident: E1 = top-5 with 'yes', H1 = Chrome (claim), A1."""
    incident = investigating_incident(repo)
    evidence = top_evidence(repo, incident.id, YES_TOP)
    chrome = repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user",
                                     claim=CHROME)
    return repo, incident, evidence, chrome


def test_user_message_is_stored(repo):
    incident = investigating_incident(repo)
    message = repo.add_message(incident.id, "  Чому гуде вентилятор?  ")
    assert (message.role, message.content, message.parse_status) == (
        "user", "Чому гуде вентилятор?", None)
    with pytest.raises(ValueError):
        repo.add_message(incident.id, "  ")
    with pytest.raises(ActorNotAllowed):
        repo.add_message(incident.id, "hi", actor="llm")
    assert repo.list_messages(incident.id) == [message]


def test_turn_stores_message_and_proposals_together(cpu_case):
    repo, incident, evidence, chrome = cpu_case
    message, stored = turn(
        repo, incident.id,
        {"kind": "hypothesis", "statement": "yes processes load the CPU", "claim": YES,
         "rationale": "п'ять yes зверху"},
        {"kind": "link", "evidence": "E1", "relation": "supports", "hypothesis": "H1"},
        {"kind": "check", "tool": "rm_rf"},
    )
    assert message.role == "assistant" and message.usage == {"latency_ms": 8000}
    assert [(p.kind, p.validation, p.status, p.decided_by) for p in stored] == [
        ("hypothesis", "valid", "pending", None),
        ("link", "valid", "pending", None),
        ("check", "invalid", "rejected", "rule"),
    ]
    assert stored[1].consistency == "inconsistent"
    assert stored[1].consistency_reason.startswith("'chrome' is not among the top-5")
    assert stored[2].decision_reason == "unknown_tool: 'rm_rf' is not a read tool"
    assert stored[2].validation_errors == [{"code": "unknown_tool",
                                            "message": "'rm_rf' is not a read tool"}]
    assert repo.list_proposals(incident.id, status="pending") == stored[:2]
    assert repo.list_proposals(message_id=message.id) == stored


def test_chrome_regression_inconsistent_proposal_cannot_be_accepted(cpu_case):
    repo, incident, evidence, chrome = cpu_case
    _, [proposal] = turn(repo, incident.id, {"kind": "link", "evidence": "E1",
                                             "relation": "supports", "hypothesis": "H1"})
    events = repo.list_events()
    with pytest.raises(InconsistentLink, match="can only be rejected"):
        repo.accept_proposal(proposal.id, actor="user", reason="I am sure")
    assert repo.list_events() == events
    assert repo.get("llm_proposal", proposal.id).status == "pending"
    assert repo.get("hypothesis", chrome.id).status == "proposed"
    rejected = repo.reject_proposal(proposal.id, actor="user", reason="Chrome is not there")
    assert (rejected.status, rejected.decided_by, rejected.decision_reason) == (
        "rejected", "user", "Chrome is not there")


def test_consistent_link_proposal_is_accepted_by_the_user_and_runs_r3(cpu_case):
    repo, incident, evidence, _ = cpu_case
    yes = repo.propose_hypothesis(incident.id, "yes processes load the CPU", actor="user",
                                  claim=YES)
    _, [proposal] = turn(repo, incident.id, {"kind": "link", "evidence": "E1",
                                             "relation": "supports", "hypothesis": "H2"})
    assert proposal.consistency == "consistent"
    outcome = repo.accept_proposal(proposal.id, actor="user")
    assert outcome.record.created_by == "user"
    assert outcome.rules.after.status == "supported"
    assert repo.get("hypothesis", yes.id).status == "supported"
    linked = [e for e in repo.list_events("memory_relation", outcome.record.id)
              if e.event == "linked"]
    assert linked[0].reason == (f"accepted LLM proposal {proposal.id}: 'yes' is the largest "
                                "of the top-5 CPU processes: 498.6%")
    assert (outcome.proposal.status, outcome.proposal.decided_by, outcome.proposal.result_type,
            outcome.proposal.result_id) == ("accepted", "user", "memory_relation",
                                             outcome.record.id)


def test_not_checkable_link_needs_the_users_reason(cpu_case):
    repo, incident, evidence, _ = cpu_case
    plain = repo.propose_hypothesis(incident.id, "Something loads the CPU", actor="user")
    _, [proposal] = turn(repo, incident.id, {"kind": "link", "evidence": "E1",
                                             "relation": "supports", "hypothesis": "H2"})
    assert proposal.consistency == "not_checkable"
    with pytest.raises(ValueError, match="say why you agree"):
        repo.accept_proposal(proposal.id, actor="user")
    outcome = repo.accept_proposal(proposal.id, actor="user", reason="Load is visible")
    linked = [e for e in repo.list_events("memory_relation", outcome.record.id)
              if e.event == "linked"]
    assert linked[0].reason == f"accepted LLM proposal {proposal.id}: Load is visible"
    assert outcome.proposal.decision_reason == "Load is visible"
    assert repo.get("hypothesis", plain.id).status == "supported"


def test_accepted_hypothesis_keeps_the_llm_as_author(cpu_case):
    repo, incident, *_ = cpu_case
    _, [proposal] = turn(repo, incident.id, {
        "kind": "hypothesis", "statement": "yes processes load the CPU", "claim": YES,
        "statement_uk": "Процеси yes навантажують CPU"})
    outcome = repo.accept_proposal(proposal.id, actor="user")
    hypothesis = outcome.record
    assert (hypothesis.origin, hypothesis.status, hypothesis.claim) == ("llm", "proposed", YES)
    [created] = repo.list_events("hypothesis", hypothesis.id)
    assert (created.actor, created.reason) == ("llm", f"proposal {proposal.id} accepted by user")
    assert outcome.proposal.result_id == hypothesis.id


def test_stale_proposal_is_rejected_by_a_rule(cpu_case):
    repo, incident, evidence, chrome = cpu_case
    _, [hypothesis, link] = turn(
        repo, incident.id,
        {"kind": "hypothesis", "statement": "yes processes load the CPU"},
        {"kind": "link", "evidence": "E1", "relation": "contradicts", "hypothesis": "H1"})
    # meanwhile the user does both by hand
    repo.propose_hypothesis(incident.id, "yes processes load the CPU.", actor="user")
    repo.link_evidence(evidence.id, "contradicts", chrome.id, actor="user", reason="not there")

    for proposal in (hypothesis, link):
        outcome = repo.accept_proposal(proposal.id, actor="user")
        assert outcome.record is None
        assert (outcome.proposal.status, outcome.proposal.decided_by) == ("rejected", "rule")
        assert outcome.proposal.decision_reason.startswith("stale: duplicate")
    assert len(repo.list_for_incident("hypothesis", incident.id)) == 2


def test_closing_expires_pending_proposals_in_the_same_transaction(cpu_case):
    repo, incident, *_ = cpu_case
    _, stored = turn(repo, incident.id,
                     {"kind": "hypothesis", "statement": "yes processes load the CPU"},
                     {"kind": "check", "tool": "get_cpu_usage"},
                     {"kind": "check", "tool": "nope"})
    repo.change_incident_status(incident.id, "unresolved", actor="user",
                                resolution_summary="Load stopped by itself")
    after = {p.id: p for p in repo.list_proposals(incident.id)}
    assert [(after[p.id].status, after[p.id].decided_by, after[p.id].decision_reason)
            for p in stored] == [
        ("expired", "rule", "incident closed (unresolved)"),
        ("expired", "rule", "incident closed (unresolved)"),
        ("rejected", "rule", "unknown_tool: 'nope' is not a read tool"),
    ]
    with pytest.raises(ProposalDecided, match="expired"):
        repo.accept_proposal(stored[0].id, actor="user")


def test_failed_close_leaves_proposals_pending(cpu_case):
    repo, incident, evidence, chrome = cpu_case
    _, [proposal] = turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage"})
    with pytest.raises(InvariantViolation, match="C14"):
        repo.change_incident_status(incident.id, "resolved", actor="user",
                                    resolution_summary="Chrome",
                                    root_cause_hypothesis_id=chrome.id)
    assert repo.get("llm_proposal", proposal.id).status == "pending"
    assert repo.get("incident", incident.id).status == "investigating"


def test_only_the_user_decides_and_only_once(cpu_case):
    repo, incident, *_ = cpu_case
    _, [first, second] = turn(repo, incident.id, {"kind": "hypothesis", "statement": "A b c"},
                              {"kind": "hypothesis", "statement": "D e f"})
    for actor in ("llm", "rule"):
        with pytest.raises(ActorNotAllowed):
            repo.accept_proposal(first.id, actor=actor)
        with pytest.raises(ActorNotAllowed):
            repo.reject_proposal(first.id, actor=actor, reason="x")
    with pytest.raises(ValueError, match="reason"):
        repo.reject_proposal(first.id, actor="user", reason=" ")
    repo.accept_proposal(first.id, actor="user")
    with pytest.raises(ProposalDecided, match="already decided: accepted"):
        repo.accept_proposal(first.id, actor="user")
    with pytest.raises(ProposalDecided):
        repo.reject_proposal(first.id, actor="user", reason="changed my mind")
    repo.reject_proposal(second.id, actor="user", reason="No")
    with pytest.raises(ProposalDecided, match="rejected"):
        repo.accept_proposal(second.id, actor="user")


def test_accepted_check_runs_the_tool_only_now(cpu_case, monkeypatch):
    repo, incident, evidence, chrome = cpu_case
    calls = []

    def fake_cpu():
        calls.append(1)
        return {"tool": "get_cpu_usage", "status": "success", "data": {"usage_percent": 99.5},
                "error": None}

    monkeypatch.setitem(registry.TOOL_REGISTRY, "get_cpu_usage", fake_cpu)
    _, [proposal] = turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage",
                                             "hypothesis": "H1"})
    assert calls == []  # nothing runs until the user accepts (P2)
    outcome = repo.accept_proposal(proposal.id, actor="user")
    assert calls == [1]
    action = outcome.record
    assert (action.initiator, action.status, action.hypothesis_id) == ("llm", "succeeded",
                                                                       chrome.id)
    assert outcome.check.evidence is not None
    assert repo.get("hypothesis", chrome.id).status == "testing"  # rule, with evidence
    assert (outcome.proposal.result_type, outcome.proposal.result_id) == (
        "diagnostic_action", action.id)


def test_check_accepted_again_after_a_failure_does_not_run_twice(cpu_case, monkeypatch):
    repo, incident, *_ = cpu_case
    _, [proposal] = turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage"})
    # an earlier accept got as far as planning the action, then the process died
    earlier = repo.plan_action(incident.id, "read_check", "get_cpu_usage", actor="llm",
                               reason=f"proposal {proposal.id}")

    def explode():
        raise AssertionError("the tool must not run again")

    monkeypatch.setitem(registry.TOOL_REGISTRY, "get_cpu_usage", explode)
    outcome = repo.accept_proposal(proposal.id, actor="user")
    assert outcome.record.id == earlier.id and outcome.check is None
    assert outcome.proposal.result_id == earlier.id


def test_stats(cpu_case):
    repo, incident, *_ = cpu_case
    turn(repo, incident.id, {"kind": "hypothesis", "statement": "A b c"},
         {"kind": "link", "evidence": "E1", "relation": "supports", "hypothesis": "H1"})
    _, [check] = turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage"})
    repo.record_turn(incident.id, "Не вдалося", "qwen3.5:4b", "invalid_json",
                     {"latency_ms": 12000, "raw_preview": "{"}, [])
    repo.reject_proposal(check.id, actor="user", reason="later")
    stats = repo.proposal_stats(incident.id)
    assert stats == {
        "turns": 3, "parse_status": {"ok": 2, "invalid_json": 1}, "proposals": 3,
        "by_kind": {"hypothesis": 1, "link": 1, "check": 1}, "validation": {"valid": 3},
        "status": {"pending": 2, "rejected": 1}, "consistency": {"inconsistent": 1},
        "valid_share": 1.0, "accepted_share_of_valid": 0.0, "inconsistent": 1,
        "median_latency_ms": 8000.0, "excluded_mistakes": 0, "opened_by_mistake": False,
    }


def test_chat_text_is_sanitized_on_write(memory_db):
    """S3: messages and proposals pass the sanitizer like every memory record."""
    from app.memory import MemoryRepository
    from app.memory.sanitize import Sanitizer
    from conftest import StepClock

    repo = MemoryRepository(clock=StepClock(),
                            sanitizer=Sanitizer(home="/home/alice", username="alice"))
    incident = investigating_incident(repo)
    message = repo.add_message(incident.id, "Що в /home/alice/.cache?")
    _, [proposal] = turn(repo, incident.id, {
        "kind": "hypothesis", "statement": "The cache of alice fills /home/alice",
        "rationale": "alice має великий кеш"}, content="Перевір /home/alice/.cache")
    stored = repo.list_messages(incident.id)
    assert message.content == "Що в ~/.cache?" and stored[1].content == "Перевір ~/.cache"
    assert "alice" not in repr(repo.get("llm_proposal", proposal.id))


def test_based_on_warnings_are_stored_but_the_proposal_stays_pending(cpu_case):
    repo, incident, evidence, chrome = cpu_case
    _, [proposal] = turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage",
                                             "based_on": ["E1", "O9"]})
    assert (proposal.validation, proposal.status) == ("valid", "pending")
    assert proposal.payload["based_on"] == [evidence.id]
    assert proposal.validation_errors == [{"code": "unknown_based_on", "level": "warning",
                                           "message": "dropped unknown based_on: O9"}]
