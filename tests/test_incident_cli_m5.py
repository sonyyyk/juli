"""``main.py incident ...`` commands added or changed in M5a."""

import pytest

import main
from app.memory import MemoryRepository
from app.memory import incident_cli

from conftest import BOTH_DB_MODES

pytestmark = BOTH_DB_MODES


@pytest.fixture
def cli(tmp_path, monkeypatch, capsys):
    """Run ``main.py incident`` with a temporary database; returns (code, stdout, stderr)."""
    monkeypatch.setenv("JULI_DB_PATH", str(tmp_path / "juli.db"))
    monkeypatch.setattr(incident_cli, "collect_host_context", lambda schema_version: {})

    def run(*argv):
        code = main.main(["incident", *argv])
        out, err = capsys.readouterr()
        return code, out, err

    return run


def investigating(cli):
    code, out, _ = cli("open", "CPU overloaded", "--symptom", "Вентилятор шумить")
    incident_id = out.split()[2]
    assert cli("start", incident_id)[0] == 0
    return incident_id


# --- hypothesis add --claim -------------------------------------------------------------


def test_hypothesis_add_with_a_claim(cli):
    incident_id = investigating(cli)
    code, out, _ = cli("hypothesis", "add", incident_id, "Chrome uses the most CPU",
                       "--claim", "top_process:cpu:chrome")
    assert code == 0 and "Claim: top_process cpu chrome" in out
    [hypothesis] = MemoryRepository().list_for_incident("hypothesis", incident_id)
    assert hypothesis.claim == {"type": "top_process", "resource": "cpu", "process": "chrome"}

    code, out, _ = cli("hypothesis", "list", incident_id)
    assert "claim: top_process cpu chrome" in out
    code, out, _ = cli("show", incident_id)
    assert "    claim: top_process cpu chrome" in out


def test_hypothesis_add_without_a_claim_still_works(cli):
    incident_id = investigating(cli)
    code, out, _ = cli("hypothesis", "add", incident_id, "Something is wrong")
    assert code == 0 and "Claim: none" in out
    assert MemoryRepository().list_for_incident("hypothesis", incident_id)[0].claim is None


@pytest.mark.parametrize("claim", ["top_process:disk:chrome", "resource_above:disk:500",
                                   "chrome", "top_process:cpu:bad name"])
def test_hypothesis_add_refuses_a_bad_claim_and_writes_nothing(cli, claim):
    incident_id = investigating(cli)
    code, _, err = cli("hypothesis", "add", incident_id, "Chrome uses the most CPU",
                       "--claim", claim)
    assert code == 1 and "ValueError" in err
    assert MemoryRepository().list_for_incident("hypothesis", incident_id) == []


# --- link --override (the consistency guard for manual links) ----------------------------------


def chrome_case(cli):
    from test_memory_consistency import YES_TOP, top_evidence

    incident_id = investigating(cli)
    repo = MemoryRepository()
    evidence = top_evidence(repo, incident_id, YES_TOP)
    code, out, _ = cli("hypothesis", "add", incident_id, "Chrome uses the most CPU",
                       "--claim", "top_process:cpu:chrome")
    hypothesis_id = out.split()[2]
    return repo, evidence.id, hypothesis_id


def test_link_contradicting_the_evidence_is_refused(cli):
    repo, evidence_id, hypothesis_id = chrome_case(cli)
    code, out, err = cli("link", evidence_id, "supports", hypothesis_id, "--reason", "Chrome")
    assert code == 1 and "Refused:" in err and "--override" in err
    assert "'chrome' is not among the top-5 CPU processes" in err
    assert repo.list_relations("hypothesis", hypothesis_id) == []


def test_link_override_is_marked(cli):
    repo, evidence_id, hypothesis_id = chrome_case(cli)
    code, out, _ = cli("link", evidence_id, "supports", hypothesis_id, "--reason",
                       "I saw it in htop", "--override")
    assert code == 0
    assert "why: I saw it in htop  (OVERRIDE)" in out
    assert "check: inconsistent: 'chrome' is not among" in out
    code, out, _ = cli("show", repo.get("hypothesis", hypothesis_id).incident_id)
    assert "OVERRIDE: I saw it in htop" in out


def test_consistent_link_prints_the_check(cli):
    repo, evidence_id, hypothesis_id = chrome_case(cli)
    code, out, _ = cli("link", evidence_id, "contradicts", hypothesis_id, "--reason", "not there")
    assert code == 0 and "check: consistent:" in out and "(OVERRIDE)" not in out


# --- chat, proposals, accept, reject ------------------------------------------------------------


@pytest.fixture
def chatting(cli, monkeypatch):
    """``incident chat`` with a FakeProvider; returns (cli, incident id, evidence id, provider)."""
    from app.agent.incident_chat import IncidentChat
    from test_incident_chat import Clock, FakeProvider

    repo, evidence_id, hypothesis_id = chrome_case(cli)
    provider = FakeProvider()
    monkeypatch.setattr(incident_cli, "_make_chat", lambda repository: IncidentChat(
        provider=provider, repository=repository, clock=Clock(),
        monitoring_provider=lambda: {}))
    incident_id = repo.get("hypothesis", hypothesis_id).incident_id
    return cli, incident_id, evidence_id, provider


ANSWER = {"reply": "Chrome у топі немає, зверху yes.", "proposals": [
    {"kind": "hypothesis", "statement": "yes processes load the CPU",
     "statement_uk": "Процеси yes навантажують CPU",
     "claim": {"type": "top_process", "resource": "cpu", "process": "yes"},
     "rationale": "п'ять yes"},
    {"kind": "link", "evidence": "E1", "relation": "supports", "hypothesis": "H1",
     "rationale": "приманка"},
    {"kind": "check", "tool": "get_cpu_usage", "parameters": {}, "hypothesis": "H1",
     "based_on": ["E1"], "rationale": "загальне навантаження"},
]}


def proposal_ids(out):
    return [line.split()[1] for line in out.splitlines() if line.startswith("P")]


def test_chat_prints_the_answer_and_numbered_proposals(chatting):
    cli, incident_id, _, provider = chatting
    provider.answers.append(ANSWER)
    code, out, err = cli("chat", incident_id, "Чи винен Chrome?")
    assert code == 0 and "JULI is thinking" in err
    assert "JULI: Chrome у топі немає, зверху yes." in out
    assert len(proposal_ids(out)) == 3 and out.count("\nP") == 3
    assert '    "yes processes load the CPU"' in out
    assert "    uk (machine translation): Процеси yes навантажують CPU" in out
    assert "    E1 supports H1" in out
    assert "[x] contradicts the evidence: can only be rejected: 'chrome' is not among" in out
    assert "    get_cpu_usage  tests H1" in out
    assert "    based on: E1" in out
    assert "Next: main.py incident accept" in out
    assert "(qwen3.5:4b, 4.2 s)" in out


def test_accept_reject_and_stats(chatting):
    cli, incident_id, evidence_id, provider = chatting
    provider.answers.append(ANSWER)
    hypothesis, link, check = proposal_ids(cli("chat", incident_id, "Чи винен Chrome?")[1])

    code, _, err = cli("accept", link)
    assert code == 1 and "Refused:" in err and "incident reject" in err
    code, out, _ = cli("reject", link, "--reason", "Chrome is not in the top")
    assert code == 0 and "rejected (Chrome is not in the top)" in out

    code, out, _ = cli("accept", hypothesis)
    assert code == 0 and "Added hypothesis hyp_" in out and "origin llm" in out
    assert "Claim: top_process cpu yes" in out

    code, out, _ = cli("proposals", incident_id)
    assert [line.split()[0] for line in out.splitlines() if line.startswith("prop_")] == [check]
    code, out, _ = cli("proposals", incident_id, "--all")
    assert out.count("prop_") >= 3 and "decision: Chrome is not in the top" in out

    code, _, err = cli("accept", hypothesis)
    assert code == 1 and "already decided: accepted" in err

    code, out, _ = cli("proposals", incident_id, "--stats")
    assert "Turns:        1 (ok 1)" in out
    assert "Proposals:    3 (hypothesis 1, link 1, check 1)" in out
    assert "Status:       accepted 1, rejected 1, pending 1; accepted of valid 33%" in out
    assert "Consistency:  inconsistent 1 (inconsistent links are caught by the guard)" in out
    assert "Median latency: 4.2 s" in out


def test_accept_check_runs_the_tool(chatting, monkeypatch):
    from app.tools import registry

    cli, incident_id, _, provider = chatting
    monkeypatch.setitem(registry.TOOL_REGISTRY, "get_cpu_usage", lambda: {
        "tool": "get_cpu_usage", "status": "success", "data": {"usage_percent": 99.0},
        "error": None})
    provider.answers.append({"reply": "Перевірмо", "proposals": [ANSWER["proposals"][2]]})
    [check] = proposal_ids(cli("chat", incident_id, "Що перевірити?")[1])
    code, out, _ = cli("accept", check)
    assert code == 0 and "Proposal prop_" in out and ": accepted" in out
    assert "Action    act_" in out and "Evidence  ev_" in out


def test_unparsed_answer_is_reported(chatting):
    cli, incident_id, _, provider = chatting
    provider.answers.append("Не JSON")
    code, out, _ = cli("chat", incident_id, "Привіт")
    assert code == 0 and "JULI: Не JSON" in out and "(invalid_json; no proposals)" in out


def test_chat_refuses_a_closed_incident(chatting):
    cli, incident_id, _, provider = chatting
    cli("close", incident_id, "--unresolved", "--summary", "gone")
    code, _, err = cli("chat", incident_id, "Привіт")
    assert code == 1 and "investigating" in err and provider.calls == []
