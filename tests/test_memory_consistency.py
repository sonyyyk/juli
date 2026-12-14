"""The consistency guard (M5 specification, section 5) and the "Chrome" regression
from Case study 002: a link that contradicts the stored evidence is refused."""

import pytest

from conftest import BOTH_DB_MODES, investigating_incident

from app.memory import ActorNotAllowed
from app.memory.consistency import check_link, process_matches
from app.memory.errors import InconsistentLink

CHROME = {"type": "top_process", "resource": "cpu", "process": "chrome"}
YES = {"type": "top_process", "resource": "cpu", "process": "yes"}
DISK_90 = {"type": "resource_above", "resource": "disk", "threshold": 90}


def top(processes, sort_by="cpu"):
    """A stored list_top_processes payload; ``processes`` = [(name, value), ...]."""
    key = "cpu_percent" if sort_by == "cpu" else "memory_rss_bytes"
    return {"sort_by": sort_by, "limit": len(processes), "process_count": 496,
            "processes": [{"pid": 100 + n, "name": name, key: value, "status": "running"}
                          for n, (name, value) in enumerate(processes)]}


YES_TOP = top([("yes", 99.9), ("yes", 99.8), ("yes", 99.7), ("yes", 99.6), ("yes", 99.6)])


# --- pure checks ---------------------------------------------------------------------------


@pytest.mark.parametrize(("name", "claimed", "matches"), [
    ("chrome", "chrome", True),
    ("Chrome", "chrome", True),
    ("yesod", "yes", False),                                   # not a prefix match
    ("chrome_crashpad", "chrome_crashpad_handler", True),      # cut to 15 by Linux
    ("chrome_crashpa", "chrome_crashpad_handler", False),      # 14 characters: not cut
    ("chrome_crashpad", "chrome", False),
    (None, "chrome", False),
])
def test_process_name_rule(name, claimed, matches):
    assert process_matches(name, claimed) is matches


def test_chrome_not_in_the_top_refutes_supports_and_confirms_contradicts():
    found = check_link(CHROME, "supports", "list_top_processes", YES_TOP)
    assert found.result == "inconsistent"
    assert found.reason == ("'chrome' is not among the top-5 CPU processes; "
                            "top is 'yes' 498.6%")
    assert check_link(CHROME, "contradicts", "list_top_processes", YES_TOP).result == "consistent"


def test_the_largest_group_supports():
    payload = top([("chrome", 30.0), ("gnome-shell", 45.0), ("chrome", 20.0)])
    found = check_link(CHROME, "supports", "list_top_processes", payload)
    assert found.result == "consistent"
    assert "50.0%" in found.reason and "'gnome-shell' 45.0%" in found.reason
    assert check_link(CHROME, "contradicts", "list_top_processes",
                      payload).result == "inconsistent"


def test_in_the_top_but_not_the_largest_cannot_be_checked():
    payload = top([("yes", 99.0), ("chrome", 10.0)])
    for relation in ("supports", "contradicts"):
        assert check_link(CHROME, relation, "list_top_processes",
                          payload).result == "not_checkable"


def test_memory_claims_compare_rss():
    claim = {"type": "top_process", "resource": "memory", "process": "ollama"}
    payload = top([("ollama", 3 * 1024 ** 3), ("chrome", 1024 ** 3)], sort_by="memory")
    found = check_link(claim, "supports", "list_top_processes", payload)
    assert found.result == "consistent" and "3072.0 MiB" in found.reason
    # a CPU-sorted list cannot answer a memory claim
    assert check_link(claim, "supports", "list_top_processes",
                      YES_TOP).result == "not_checkable"


@pytest.mark.parametrize(("tool", "payload"), [
    ("get_disk_usage", {"usage_percent": 93.5}),
    ("get_system_state", {"cpu": {"usage_percent": 5}, "memory": {"usage_percent": 40},
                          "disk": {"usage_percent": 93.5}}),
])
def test_resource_above(tool, payload):
    assert check_link(DISK_90, "supports", tool, payload).result == "consistent"
    assert check_link(DISK_90, "contradicts", tool, payload).result == "inconsistent"
    low = {"usage_percent": 67.0} if tool == "get_disk_usage" else {
        **payload, "disk": {"usage_percent": 67.0}}
    found = check_link(DISK_90, "supports", tool, low)
    assert found.result == "inconsistent"
    assert found.reason == "disk usage 67% is below the claimed 90%"


@pytest.mark.parametrize(("claim", "tool", "payload", "kwargs"), [
    (None, "list_top_processes", YES_TOP, {}),                                 # no claim
    (CHROME, "get_cpu_usage", {"usage_percent": 99}, {}),                      # other tool
    (CHROME, "list_top_processes", YES_TOP, {"tool_status": "partial"}),       # partial
    (CHROME, "list_top_processes", YES_TOP, {"evidence_quality": "partial"}),
    (CHROME, "list_top_processes", {"truncated": True, "preview": "{"}, {}),   # truncated
    (CHROME, "list_top_processes", top([]), {}),                               # empty
    (DISK_90, "get_cpu_usage", {"usage_percent": 99}, {}),                     # other resource
    (DISK_90, "get_disk_usage", {"usage_percent": None}, {}),
    (CHROME, None, None, {}),                                                  # user evidence
])
def test_not_checkable(claim, tool, payload, kwargs):
    assert check_link(claim, "supports", tool, payload, **kwargs).result == "not_checkable"


# --- the guard in the repository ------------------------------------------------------------


def top_evidence(repo, incident_id, payload, tool="list_top_processes"):
    action = repo.plan_action(incident_id, "read_check", tool, actor="user")
    repo.change_action_status(action.id, "running", actor="rule")
    result = repo.record_tool_result({"tool": tool, "status": "success", "data": payload,
                                      "error": None}, actor="rule")
    repo.change_action_status(action.id, "succeeded", actor="rule", tool_result_id=result.id)
    return repo.add_evidence(incident_id, "Top 5 of 496 processes by CPU: yes ...",
                             "tool_result", "fresh", actor="rule", source_ref=result.id)


@pytest.fixture
def case_002(repo):
    """Case study 002: 20 x yes load the CPU; the user suspects Chrome."""
    incident = investigating_incident(repo)
    evidence = top_evidence(repo, incident.id, YES_TOP)
    chrome = repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user",
                                     claim=CHROME)
    return repo, incident, evidence, chrome


@BOTH_DB_MODES
def test_chrome_regression_manual_link_is_refused(case_002):
    repo, incident, evidence, chrome = case_002
    events = repo.list_events()
    with pytest.raises(InconsistentLink, match="'chrome' is not among the top-5"):
        repo.link_evidence(evidence.id, "supports", chrome.id, actor="user",
                           reason="Chrome is always the problem")
    assert repo.list_events() == events
    assert repo.get("hypothesis", chrome.id).status == "proposed"
    assert repo.assess_link(evidence.id, "supports", chrome.id).result == "inconsistent"


@BOTH_DB_MODES
def test_chrome_override_is_recorded_and_runs_the_rules(case_002):
    repo, incident, evidence, chrome = case_002
    with pytest.raises(ValueError, match="reason"):
        repo.link_evidence(evidence.id, "supports", chrome.id, actor="user", override=True)
    outcome = repo.link_evidence(evidence.id, "supports", chrome.id, actor="user",
                                 reason="I checked by hand", override=True)
    assert outcome.consistency.result == "inconsistent"
    assert outcome.relation.created_by == "user"
    linked = [e for e in repo.list_events("memory_relation", outcome.relation.id)
              if e.event == "linked"]
    assert [e.reason for e in linked] == [
        "OVERRIDE: I checked by hand [\'chrome\' is not among the top-5 CPU processes; "
        "top is \'yes\' 498.6%]"]
    assert outcome.after.status == "supported"  # the rules still decide (R3)


@BOTH_DB_MODES
def test_only_the_user_overrides(case_002):
    repo, incident, evidence, chrome = case_002
    with pytest.raises(ActorNotAllowed):
        repo.link_evidence(evidence.id, "supports", chrome.id, actor="rule",
                           reason="x", override=True)


@BOTH_DB_MODES
def test_consistent_link_passes_without_override_and_reports_it(case_002):
    repo, incident, evidence, _ = case_002
    yes = repo.propose_hypothesis(incident.id, "yes processes load the CPU", actor="user",
                                  claim=YES)
    outcome = repo.link_evidence(evidence.id, "supports", yes.id, actor="user",
                                 reason="20 yes at the top")
    assert outcome.consistency.result == "consistent"
    assert outcome.after.status == "supported"
    linked = [e for e in repo.list_events("memory_relation", outcome.relation.id)
              if e.event == "linked"]
    assert linked[0].reason == "20 yes at the top"


@BOTH_DB_MODES
def test_contradicts_for_chrome_is_consistent(case_002):
    repo, incident, evidence, chrome = case_002
    outcome = repo.link_evidence(evidence.id, "contradicts", chrome.id, actor="user",
                                 reason="not in the top")
    assert outcome.consistency.result == "consistent"
    assert outcome.after.status == "refuted"


@BOTH_DB_MODES
def test_generic_link_cannot_bypass_the_guard(case_002):
    repo, incident, evidence, chrome = case_002
    for actor in ("user", "llm", "rule"):
        with pytest.raises(InconsistentLink):
            repo.link("evidence", evidence.id, "supports", "evidential", "hypothesis",
                      chrome.id, actor=actor)
    # a hypothesis without a claim is not checkable and links as before
    plain = repo.propose_hypothesis(incident.id, "Something loads the CPU", actor="user")
    assert repo.link("evidence", evidence.id, "supports", "evidential", "hypothesis",
                     plain.id, actor="llm").relation == "supports"
