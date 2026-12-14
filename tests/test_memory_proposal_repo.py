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
