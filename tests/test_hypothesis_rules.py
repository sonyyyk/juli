"""The pure hypothesis status rule ``decide`` (memory step M4)."""

import pytest

from app.memory.hypothesis_rules import LinkedEvidence, decide


def sup(n, tool=True, new=True):
    return LinkedEvidence("supports", f"rel_s{n}", f"ev_s{n}", from_tool=tool, new_check=new)


def con(n, tool=True):
    return LinkedEvidence("contradicts", f"rel_c{n}", f"ev_c{n}", from_tool=tool, new_check=True)


@pytest.mark.parametrize("links, target, rule", [
    ([], "testing", "R4"),
    ([sup(1)], "supported", "R3"),
    ([sup(1), sup(2)], "supported", "R3"),
    ([con(1)], "refuted", "R1b"),
    ([con(1), con(2)], "refuted", "R1b"),
    # Q1 (changed): mixed tool evidence is a conflict, not a refutation.
    ([sup(1), con(1)], "testing", "R1a"),
    ([sup(1), sup(2), con(1)], "testing", "R1a"),
    # Q2: contradicts that is not from a tool blocks supported but does not refute.
    ([con(1, tool=False)], "testing", "R2"),
    ([sup(1), con(1, tool=False)], "testing", "R2"),
    # Supports that are not from a tool never make a hypothesis supported (invariant 4).
    ([sup(1, tool=False)], "testing", "R4"),
    # Non-tool supports do not create a conflict with tool contradicts.
    ([sup(1, tool=False), con(1)], "refuted", "R1b"),
])
def test_rules(links, target, rule):
    decision = decide("user", links)

    assert (decision.target, decision.rule) == (target, rule)


def test_conflict_reason_names_every_evidence_and_link():
    decision = decide("user", [sup(1), sup(2), con(1)])

    assert decision.reason == ("conflicting evidence: supports ev_s1 (rel_s1), ev_s2 (rel_s2); "
                               "contradicts ev_c1 (rel_c1)")


def test_refuted_and_supported_reasons_name_the_evidence():
    assert decide("user", [con(3)]).reason == (
        "contradicted by tool evidence ev_c3 (rel_c3); no live supporting tool evidence")
    assert decide("llm", [sup(4)]).reason == (
        "supported by tool evidence ev_s4 (rel_s4); no live contradicts")


def test_memory_hypotheses_need_a_new_check():
    old = sup(1, new=False)

    decision = decide("memory", [old])
    assert (decision.target, decision.rule) == ("testing", "R3")
    assert "not a new check" in decision.reason
    assert decide("memory", [old, sup(2, new=True)]).target == "supported"
    assert decide("memory", [sup(2, new=True)]).reason == (
        "supported by tool evidence ev_s2 (rel_s2); no live contradicts")
    # Old evidence still counts as a supports in a conflict.
    assert decide("memory", [old, con(1)]).rule == "R1a"
