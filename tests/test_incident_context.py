"""The incident context with aliases (M5 specification, section 3.1)."""

import pytest

from conftest import BOTH_DB_MODES, investigating_incident

from app.agent.incident_context import (
    DEFAULT_INCIDENT_CONTEXT_MAX_CHARS, build_incident_context, load_incident_context,
)
from test_memory_consistency import CHROME, YES, YES_TOP, top_evidence

pytestmark = BOTH_DB_MODES


@pytest.fixture
def cpu(repo):
    incident = investigating_incident(repo)
    evidence = top_evidence(repo, incident.id, YES_TOP)
    chrome = repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user",
                                     claim=CHROME)
    yes = repo.propose_hypothesis(incident.id, "yes processes load the CPU", actor="llm",
                                  claim=YES)
    repo.link_evidence(evidence.id, "supports", yes.id, actor="user", reason="20 yes on top")
    return repo, incident, evidence, chrome, yes


def test_context_shows_records_by_alias(cpu):
    repo, incident, evidence, chrome, yes = cpu
    context = load_incident_context(repo, incident.id)
    text = context.text
    assert text.startswith('Incident: "Disk almost full" (investigating). '
                           'Symptom (the user\'s words): "Диск майже заповнений"')
    assert '  H1 [proposed, origin user] "Chrome uses the most CPU" claim: top_process cpu chrome' \
        in text
    assert '  H2 [supported, origin llm] "yes processes load the CPU" claim: top_process cpu yes' \
        in text
    assert "  E1 (check A1 list_top_processes, fresh, " in text
    assert "  A1 list_top_processes succeeded, by user" in text
    assert '  E1 supports H2 (user, why: "20 yes on top")' in text
    assert ("  list_top_processes returns: the N processes with the highest CPU (over 1 s, "
            "100% = one core) or resident memory: pid, name, status, CPU percent, memory; "
            "parameters: sort_by (cpu|memory, optional); limit (1..50, optional)") in text
    assert "  get_process_info returns: one process: " in text and "parameters: pid (integer)" in text
    assert ("  get_system_state returns: CPU, memory and disk usage percent together; nothing "
            "else; parameters: none") in text
    assert ("JULI does not measure: temperature, fan speed, battery, power draw, GPU load, "
            "CPU frequency, disk health (SMART), logs, services, containers.") in text
    assert "hyp_" not in text and "ev_" not in text  # no uuids for the model
    assert context.aliases.ids == {"H1": chrome.id, "H2": yes.id,
                                   "A1": repo.list_for_incident("diagnostic_action",
                                                                incident.id)[0].id,
                                   "E1": evidence.id}
    assert context.state.live_links == {(evidence.id, yes.id)}
    assert [(h.alias, h.status) for h in context.state.hypotheses] == [
        ("H1", "proposed"), ("H2", "supported")]


def test_aliases_are_stable_between_turns(cpu):
    repo, incident, *_ = cpu
    first = load_incident_context(repo, incident.id).aliases.ids
    repo.propose_hypothesis(incident.id, "Docker loads the CPU", actor="user")
    second = load_incident_context(repo, incident.id).aliases.ids
    assert {key: value for key, value in second.items() if key in first} == first
    assert "H3" in second


def records_with(repo, incident_id, observations, events):
    from app.agent.incident_context import IncidentRecords

    context_records = IncidentRecords(
        incident=repo.get("incident", incident_id), observations=observations,
        hypotheses=repo.list_for_incident("hypothesis", incident_id),
        actions=repo.list_for_incident("diagnostic_action", incident_id),
        evidence=repo.list_for_incident("evidence", incident_id), links=[], link_reasons={},
        events=events, read_tools={"get_cpu_usage": {"returns": "CPU percent"}})
    return context_records


def test_limit_cuts_old_events_then_old_observations_never_hypotheses(cpu):
    repo, incident, *_ = cpu
    for n in range(30):
        repo.add_observation(incident.id, "metric", f"CPU usage sample {n:02d} is 99%",
                             "2026-12-14T10:00:00+00:00", "fresh", "user", actor="user")
    observations = repo.list_for_incident("observation", incident.id)
    events = repo.list_incident_events(incident.id)
    records = records_with(repo, incident.id, observations, events)
    full = build_incident_context(records, max_chars=100_000).text
    assert "omitted" not in full

    some = build_incident_context(records, max_chars=len(full) - 200).text
    assert "older events omitted" in some and "observations omitted" not in some
    assert len(some) <= len(full) - 200

    tight = build_incident_context(records, max_chars=1200).text
    assert "older observations omitted" in tight
    assert "sample 29" in tight and "sample 00" not in tight  # the newest stay
    assert "Chrome uses the most CPU" in tight and "yes processes load the CPU" in tight
    assert len(tight) <= 1200


def test_default_limit_and_env(cpu, monkeypatch):
    repo, incident, *_ = cpu
    assert DEFAULT_INCIDENT_CONTEXT_MAX_CHARS == 6000
    monkeypatch.setenv("JULI_INCIDENT_CONTEXT_MAX_CHARS", "1")
    text = load_incident_context(repo, incident.id).text
    assert "H1" in text and "E1" in text  # never cut, even over the limit
    monkeypatch.setenv("JULI_INCIDENT_CONTEXT_MAX_CHARS", "lots")
    with pytest.raises(ValueError, match="JULI_INCIDENT_CONTEXT_MAX_CHARS"):
        load_incident_context(repo, incident.id)


def test_every_read_tool_says_what_it_returns_and_nothing_unmeasured():
    from app.agent.incident_context import NOT_MEASURED
    from app.memory.diagnostics import read_tool_names
    from app.tools.registry import get_tool_metadata

    for name in read_tool_names():
        returns = get_tool_metadata(name).get("returns")
        assert isinstance(returns, str) and returns.strip(), name
        for thing in NOT_MEASURED:
            assert thing.split(" (")[0].lower() not in returns.lower(), (name, thing)
