"""Hypothesis status rules (memory step M4; specification invariants 3-5, C3, C10).

``decide`` is a pure function: given the live (not refuted) ``supports`` /
``contradicts`` links from evidence of the hypothesis' own incident, it
returns the status the evidence calls for and why. The repository applies
the decision with ``actor = rule`` and the allowed transitions (C11).

Rules, in priority order:

* R1a: live supports **and** contradicts from tool evidence -> ``testing``
  ("conflicting evidence"); the user or new evidence resolves the conflict;
* R1b: live contradicts from tool evidence, no live tool supports -> ``refuted``;
* R2: contradicts from evidence that is not from a tool -> ``testing``
  (it blocks ``supported``, invariant 4, but does not refute);
* R3: live supports from tool evidence -> ``supported``; for a hypothesis from
  memory only a new check of this incident counts (invariant 5, C10);
* R4: otherwise -> ``testing`` (no tool evidence in either direction).

Evidence quality does not change the decision.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class LinkedEvidence:
    """One live supports / contradicts link from evidence to the hypothesis."""

    relation: str  # "supports" | "contradicts"
    relation_id: str
    evidence_id: str
    from_tool: bool  # evidence.source_type == "tool_result"
    new_check: bool = False  # C10, only meaningful for tool evidence


@dataclass(frozen=True)
class Decision:
    target: str  # "testing" | "supported" | "refuted"
    rule: str
    reason: str


def decide(origin: str, links: list[LinkedEvidence]) -> Decision:
    supports = [link for link in links if link.relation == "supports" and link.from_tool]
    contradicts = [link for link in links if link.relation == "contradicts" and link.from_tool]
    other_contradicts = [
        link for link in links if link.relation == "contradicts" and not link.from_tool
    ]
    if supports and contradicts:
        return Decision("testing", "R1a", "conflicting evidence: supports "
                        + _ids(supports) + "; contradicts " + _ids(contradicts))
    if contradicts:
        return Decision("refuted", "R1b", "contradicted by tool evidence " + _ids(contradicts)
                        + "; no live supporting tool evidence")
    if other_contradicts:
        return Decision("testing", "R2", "contradicting evidence " + _ids(other_contradicts)
                        + " is not from a tool; it blocks supported but does not refute")
    eligible = supports if origin != "memory" else [link for link in supports if link.new_check]
    if eligible:
        return Decision("supported", "R3", "supported by tool evidence " + _ids(eligible)
                        + "; no live contradicts")
    if supports:
        return Decision("testing", "R3", "supporting tool evidence " + _ids(supports)
                        + " is not a new check in this incident (invariant 5, C10)")
    return Decision("testing", "R4", "no tool evidence in either direction")


def _ids(links: list[LinkedEvidence]) -> str:
    return ", ".join(f"{link.evidence_id} ({link.relation_id})" for link in links)
