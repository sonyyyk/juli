"""The consistency guard for evidence links (M5 specification, section 5).

Case study 002 showed that the hypothesis rules check structure, not content: a
wrong hypothesis ("Chrome") became supported because a person linked evidence that
did not name Chrome at all. When a hypothesis has a structured claim
(``app.memory.claims``) and the evidence comes from a tool whose stored payload can
answer it, ``check_link`` compares the two deterministically:

* ``consistent``: the stored result shows what the relation says;
* ``inconsistent``: the stored result shows the opposite relation;
* ``not_checkable``: anything else (no claim, another tool, a partial or truncated
  result, a process in the top list that is not the largest).

| claim          | evidence                               | ``supports`` holds when      | ``contradicts`` holds when |
|----------------|----------------------------------------|------------------------------|----------------------------|
| top_process    | list_top_processes, same ``sort_by``   | the claimed name group has   | the name is not in the     |
|                |                                        | the largest value in the top | top at all                 |
| resource_above | get_cpu/memory/disk_usage,             | value >= threshold           | value < threshold          |
|                | get_system_state                       |                              |                            |

**Process names (decision of 2026-12-14, refines K8).** A process belongs to the
claimed group when ``name.lower() == claim.lower()``, or when ``len(name) == 15``
and ``claim.lower().startswith(name.lower())``: Linux cuts process names to 15
characters. A name that merely starts with the claim does not count (claim ``yes``
must not take in ``yesod``), and there is no synonym list. A group's value is the
sum over its processes in the top list; "largest" means larger than the sum of
every other name group in that list. Absence from the top-N is enough for
``contradicts`` because the claim says "the largest consumer".

Payloads are compared as stored, i.e. already sanitized, like the claim.
Pure functions; no database access.
"""

from dataclasses import dataclass
import math
from typing import Any

CONSISTENT, INCONSISTENT, NOT_CHECKABLE = "consistent", "inconsistent", "not_checkable"
LINUX_COMM_LENGTH = 15
_USAGE_TOOLS = {"get_cpu_usage": "cpu", "get_memory_usage": "memory", "get_disk_usage": "disk"}
_RESOURCE_LABEL = {"cpu": "CPU", "memory": "memory"}
_MIB = 1024 ** 2


@dataclass(frozen=True)
class LinkConsistency:
    result: str  # consistent / inconsistent / not_checkable
    reason: str  # English, deterministic


def process_matches(name: object, claimed: str) -> bool:
    """Whether a process ``name`` belongs to the ``claimed`` process group (see above)."""
    if not isinstance(name, str) or not name or not isinstance(claimed, str):
        return False
    name, claimed = name.lower(), claimed.lower()
    return name == claimed or (len(name) == LINUX_COMM_LENGTH and claimed.startswith(name))


def check_link(
    claim: dict[str, Any] | None, relation: str, tool_name: str | None,
    tool_payload: dict[str, Any] | None, tool_status: str = "success",
    evidence_quality: str = "fresh",
) -> LinkConsistency:
    """Compare a ``supports`` / ``contradicts`` link with the stored tool result."""
    if relation not in ("supports", "contradicts"):
        raise ValueError(f"relation must be supports or contradicts; got {relation!r}")
    if not claim:
        return LinkConsistency(NOT_CHECKABLE, "the hypothesis has no claim")
    if tool_name is None:
        return LinkConsistency(NOT_CHECKABLE, "the evidence does not come from a tool result")
    if tool_status != "success" or evidence_quality == "partial":
        return LinkConsistency(NOT_CHECKABLE, f"the {tool_name} result is partial")
    if not isinstance(tool_payload, dict) or tool_payload.get("truncated") is True:
        return LinkConsistency(NOT_CHECKABLE, f"the stored {tool_name} result is truncated "
                                              "or missing")
    if claim.get("type") == "top_process":
        holds = _top_process(claim, tool_name, tool_payload)
    elif claim.get("type") == "resource_above":
        holds = _resource_above(claim, tool_name, tool_payload)
    else:
        return LinkConsistency(NOT_CHECKABLE, f"unknown claim type {claim.get('type')!r}")
    if holds is None or holds[0] is None:
        reason = holds[1] if holds is not None else (
            f"{tool_name} cannot test a {claim.get('type')} claim")
        return LinkConsistency(NOT_CHECKABLE, reason)
    supported, reason = holds
    if supported == (relation == "supports"):
        return LinkConsistency(CONSISTENT, reason)
    return LinkConsistency(INCONSISTENT, reason)


def _top_process(claim: dict[str, Any], tool_name: str,
                 payload: dict[str, Any]) -> tuple[bool | None, str] | None:
    """(True, why) when the claim holds, (False, why) when it is refuted,
    (None, why) when the result cannot tell; None for another tool."""
    if tool_name != "list_top_processes":
        return None
    resource = claim["resource"]
    if payload.get("sort_by") != resource:
        return (None, f"the top list is sorted by {payload.get('sort_by')!r}, "
                      f"not by {resource!r}")
    processes = [item for item in payload.get("processes") or [] if isinstance(item, dict)]
    if not processes:
        return (None, "the top list is empty")
    key = "cpu_percent" if resource == "cpu" else "memory_rss_bytes"
    label = _RESOURCE_LABEL[resource]
    claimed = claim["process"]
    groups: dict[str, float] = {}
    claimed_total = 0.0
    found = False
    for item in processes:
        value = item.get(key)
        value = float(value) if _finite(value) else 0.0
        if process_matches(item.get("name"), claimed):
            found = True
            claimed_total += value
        else:
            name = item.get("name") if isinstance(item.get("name"), str) else "unknown"
            groups[name.lower()] = groups.get(name.lower(), 0.0) + value
    top = f"top-{len(processes)} {label} processes"
    leader = max(groups.items(), key=lambda pair: pair[1]) if groups else None
    if not found:
        lead = (f"; top is {leader[0]!r} {_value(leader[1], resource)}"
                if leader is not None else "")
        return (False, f"{claimed!r} is not among the {top}{lead}")
    if leader is None or claimed_total > leader[1]:
        after = (f" (next {leader[0]!r} {_value(leader[1], resource)})"
                 if leader is not None else "")
        return (True, f"{claimed!r} is the largest of the {top}: "
                      f"{_value(claimed_total, resource)}{after}")
    return (None, f"{claimed!r} is among the {top} but not the largest: "
                  f"{_value(claimed_total, resource)} vs {leader[0]!r} "
                  f"{_value(leader[1], resource)}")


def _resource_above(claim: dict[str, Any], tool_name: str,
                    payload: dict[str, Any]) -> tuple[bool | None, str] | None:
    resource = claim["resource"]
    if tool_name == "get_system_state":
        section = payload.get(resource)
        value = section.get("usage_percent") if isinstance(section, dict) else None
    elif _USAGE_TOOLS.get(tool_name) == resource:
        value = payload.get("usage_percent")
    else:
        return None
    threshold = claim["threshold"]
    if not _finite(value):
        return (None, f"the {tool_name} result has no {resource} usage")
    shown = _number(threshold)
    if value >= threshold:
        return (True, f"{resource} usage {_number(value)}% is at or above the claimed {shown}%")
    return (False, f"{resource} usage {_number(value)}% is below the claimed {shown}%")


def _finite(value: object) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))


def _number(value: float) -> str:
    return f"{value:g}"


def _value(value: float, resource: str) -> str:
    if resource == "memory":
        return f"{value / _MIB:.1f} MiB"
    return f"{value:.1f}%"
