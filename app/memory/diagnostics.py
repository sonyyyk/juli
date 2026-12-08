"""Read checks inside an incident (memory step M3).

``run_read_check`` runs one read tool from the Tool Registry and records the
chain DiagnosticAction -> tool_result -> Evidence:

1. everything is validated before the first write (incident under
   investigation, a registered read tool, parameters matching its metadata);
2. the action is planned by the initiator (the user from the CLI);
3. the Tool Layer (actor ``rule``) runs the tool, stores its sanitized result,
   finishes the action (``succeeded`` = the tool ran, not "problem solved";
   ``failed`` for an error result) and, for ``success`` / ``partial``, records
   evidence with a deterministic summary.

With ``hypothesis_id``, a check that yields evidence moves a ``proposed``
hypothesis to ``testing`` (M4, actor ``rule``, the reason names the action and
the evidence). It never links evidence to hypotheses (the user does that), never
calls the LLM (M5), and refuses any tool that is not a read tool.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
import re
from typing import Any

from app.memory.errors import InvalidTransition
from app.memory.evidence_summary import summarize_tool_result
from app.memory.models import DiagnosticAction, Evidence, Hypothesis, StoredToolResult
from app.memory.repository import MemoryRepository
from app.tools.registry import get_tool, get_tool_metadata, list_registered_tools
from app.tools.result import make_tool_result

TOOL_LAYER = "rule"
EVIDENCE_QUALITY = {"success": "fresh", "partial": "partial"}
_INTEGER = re.compile(r"[+-]?\d+")
_TOOL_STATUSES = ("success", "partial", "error")


@dataclass(frozen=True)
class CheckOutcome:
    action: DiagnosticAction
    tool_result: StoredToolResult
    evidence: Evidence | None
    hypothesis: Hypothesis | None = None


def read_tool_names() -> list[str]:
    """Registered tools whose metadata marks them as read operations."""
    return [name for name in list_registered_tools() if _is_read_tool(name)]


def run_read_check(
    repository: MemoryRepository,
    incident_id: str,
    tool_name: str,
    parameters: Mapping[str, object] | None = None,
    hypothesis_id: str | None = None,
    initiator: str = "user",
    reason: str | None = None,
) -> CheckOutcome:
    """Run one read check for an incident under investigation and record it."""
    incident = repository.get("incident", incident_id)
    if incident.status != "investigating":
        short = incident.id[: len("inc_") + 8]
        hint = (f"start the investigation first: main.py incident start {short}"
                if incident.status == "open"
                else f"reopen it first: main.py incident reopen {short} --reason ...")
        raise InvalidTransition(
            f"checks run only while an incident is investigating; {incident.id} is "
            f"{incident.status}: {hint}"
        )
    if not _is_read_tool(tool_name):
        raise ValueError(
            f"{tool_name!r} is not a read tool in the Tool Registry; only read checks are "
            f"allowed. Read tools: {', '.join(read_tool_names())}"
        )
    tool = get_tool(tool_name)
    if tool is None:
        raise ValueError(f"tool {tool_name!r} is not in the Tool Registry")
    arguments = validate_parameters(tool_name, parameters or {})

    action = repository.plan_action(
        incident.id, "read_check", tool_name, actor=initiator, parameters=arguments,
        hypothesis_id=hypothesis_id, reason=reason,
    )
    repository.change_action_status(action.id, "running", actor=TOOL_LAYER)
    result = _call(tool, tool_name, arguments)
    stored = repository.record_tool_result(result, actor=TOOL_LAYER, parameters=arguments)
    action = repository.change_action_status(
        action.id, "failed" if result["status"] == "error" else "succeeded",
        actor=TOOL_LAYER, tool_result_id=stored.id,
    )
    evidence = None
    if result["status"] in EVIDENCE_QUALITY:
        # Summarized from the sanitized, untruncated data: a long payload is
        # stored as a preview, but the summary still sees the full values.
        summary = summarize_tool_result(
            tool_name, result["status"], repository.sanitizer(result["data"]))
        evidence = repository.add_evidence(
            incident.id, summary, "tool_result", EVIDENCE_QUALITY[result["status"]],
            actor=TOOL_LAYER, source_ref=stored.id,
        )
    hypothesis = None
    if hypothesis_id is not None:
        hypothesis = repository.get("hypothesis", hypothesis_id)
        # Only with evidence: the reason must name it (M4 plan, Q3). A final
        # hypothesis moves back only after a new link or by the user (C11).
        if evidence is not None and hypothesis.status == "proposed":
            hypothesis = repository.change_hypothesis_status(
                hypothesis.id, "testing", actor=TOOL_LAYER,
                reason=f"check {action.id} produced evidence {evidence.id}",
            )
    return CheckOutcome(action=action, tool_result=stored, evidence=evidence,
                        hypothesis=hypothesis)


def validate_parameters(tool_name: str, parameters: Mapping[str, object]) -> dict[str, Any]:
    """Check parameters against the tool metadata; integer strings are converted."""
    schema = (get_tool_metadata(tool_name) or {}).get("parameters") or {}
    unknown = sorted(set(parameters) - set(schema))
    if unknown:
        allowed = ", ".join(sorted(schema)) or "none"
        raise ValueError(f"unknown parameter(s) for {tool_name}: {', '.join(unknown)}; "
                         f"allowed: {allowed}")
    arguments: dict[str, Any] = {}
    for name, spec in schema.items():
        if name not in parameters:
            if spec.get("required"):
                raise ValueError(f"{tool_name} needs the parameter {name!r}")
            continue
        arguments[name] = _convert(tool_name, name, spec, parameters[name])
    return arguments


def parse_parameter_pairs(pairs: list[str] | None) -> dict[str, str]:
    """``["pid=42"]`` -> ``{"pid": "42"}``; a missing ``=``, an empty key or a repeat is an error."""
    parsed: dict[str, str] = {}
    for pair in pairs or []:
        key, separator, value = pair.partition("=")
        key = key.strip()
        if not separator or not key:
            raise ValueError(f"--param must look like key=value, got {pair!r}")
        if key in parsed:
            raise ValueError(f"--param {key!r} is given more than once")
        parsed[key] = value.strip()
    return parsed


def _convert(tool_name: str, name: str, spec: Mapping[str, Any], value: object) -> object:
    kind = spec.get("type")
    if kind == "integer":
        if isinstance(value, int) and not isinstance(value, bool):
            number = value
        elif isinstance(value, str) and _INTEGER.fullmatch(value.strip()):
            number = int(value.strip())
        else:
            raise ValueError(f"{tool_name} parameter {name!r} must be an integer, got {value!r}")
        low, high = spec.get("minimum"), spec.get("maximum")
        if (low is not None and number < low) or (high is not None and number > high):
            raise ValueError(f"{tool_name} parameter {name!r} must be from {low} to {high}, "
                             f"got {number}")
        return number
    if kind == "string":
        if not isinstance(value, str):
            raise ValueError(f"{tool_name} parameter {name!r} must be a string, got {value!r}")
        choices = spec.get("choices")
        if choices is not None and value not in choices:
            raise ValueError(f"{tool_name} parameter {name!r} must be one of "
                             f"{', '.join(choices)}, got {value!r}")
        return value
    raise ValueError(f"{tool_name} parameter {name!r} has an unsupported type {kind!r}")


def _is_read_tool(name: object) -> bool:
    metadata = get_tool_metadata(name) if isinstance(name, str) else None
    return metadata is not None and metadata.get("operation") == "read"


def _call(tool: Callable[..., Any], tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Run the tool; an exception or a malformed result becomes an ``error`` result."""
    try:
        result = tool(**arguments)
    except Exception as exc:  # the tool contract forbids raising; record it, do not crash
        return make_tool_result(tool_name, "error", error={
            "code": "TOOL_EXCEPTION", "message": f"{type(exc).__name__}: {exc}"})
    problem = _result_problem(tool_name, result)
    if problem is not None:
        return make_tool_result(tool_name, "error", error={
            "code": "INVALID_TOOL_RESULT", "message": problem})
    return result


def _result_problem(tool_name: str, result: object) -> str | None:
    if not isinstance(result, dict):
        return "the tool result is not a mapping"
    if set(result) != {"tool", "status", "data", "error"}:
        return "the tool result does not have exactly the keys tool, status, data, error"
    if result["tool"] != tool_name:
        return f"the tool result names another tool: {result['tool']!r}"
    if result["status"] not in _TOOL_STATUSES:
        return f"unknown tool status {result['status']!r}"
    if result["data"] is not None and not isinstance(result["data"], dict):
        return "the tool data is not a mapping"
    if result["error"] is not None and not isinstance(result["error"], dict):
        return "the tool error is not a mapping"
    if result["status"] == "error" and result["data"] is not None:
        return "an error result carries data"
    if result["status"] == "success" and result["error"] is not None:
        return "a successful result carries an error"
    if result["status"] != "error" and result["data"] is None:
        return f"a {result['status']} result carries no data"
    return None
