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
