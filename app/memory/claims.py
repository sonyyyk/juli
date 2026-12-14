"""Structured hypothesis claims (M5 specification, section 2.3).

A claim says in a fixed form what a hypothesis states, so that the consistency
guard (``app.memory.consistency``) can compare it with stored evidence. Free
text cannot be parsed reliably; a hypothesis without a claim stays valid, but
its evidence links are ``not_checkable``. Version 1 knows two types::

    {"type": "top_process", "resource": "cpu" | "memory", "process": "chrome"}
    {"type": "resource_above", "resource": "cpu" | "memory" | "disk", "threshold": 90}

Pure functions; no database access.
"""

import math
import re
from typing import Any


CLAIM_TYPES = ("top_process", "resource_above")
TOP_PROCESS_RESOURCES = ("cpu", "memory")
RESOURCE_ABOVE_RESOURCES = ("cpu", "memory", "disk")
PROCESS_NAME = re.compile(r"[A-Za-z0-9._+-]{1,64}")
THRESHOLD_RANGE = (1, 100)


def claim_problem(claim: object) -> str | None:
    """Why ``claim`` is not a valid claim, or ``None`` when it is (``None`` itself is valid)."""
    if claim is None:
        return None
    if not isinstance(claim, dict):
        return "a claim must be a JSON object"
    kind = claim.get("type")
    if kind == "top_process":
        expected = {"type", "resource", "process"}
        if set(claim) != expected:
            return "a top_process claim has exactly the keys type, resource, process"
        if claim["resource"] not in TOP_PROCESS_RESOURCES:
            return f"top_process resource must be one of {', '.join(TOP_PROCESS_RESOURCES)}"
        process = claim["process"]
        if not isinstance(process, str) or not PROCESS_NAME.fullmatch(process):
            return "process must be a process name: 1-64 characters A-Z a-z 0-9 . _ + -"
        return None
    if kind == "resource_above":
        expected = {"type", "resource", "threshold"}
        if set(claim) != expected:
            return "a resource_above claim has exactly the keys type, resource, threshold"
        if claim["resource"] not in RESOURCE_ABOVE_RESOURCES:
            return f"resource_above resource must be one of {', '.join(RESOURCE_ABOVE_RESOURCES)}"
        threshold = claim["threshold"]
        low, high = THRESHOLD_RANGE
        if (isinstance(threshold, bool) or not isinstance(threshold, (int, float))
                or not math.isfinite(threshold) or not low <= threshold <= high):
            return f"threshold must be a number from {low} to {high}"
        return None
    return f"claim type must be one of {', '.join(CLAIM_TYPES)}"


def check_claim(claim: object) -> dict[str, Any] | None:
    """Return ``claim`` unchanged or raise ``ValueError`` naming the problem."""
    problem = claim_problem(claim)
    if problem is not None:
        raise ValueError(f"invalid claim: {problem}")
    return claim  # type: ignore[return-value]


def parse_claim(text: str) -> dict[str, Any]:
    """``top_process:cpu:chrome`` or ``resource_above:disk:90`` -> a checked claim."""
    parts = [part.strip() for part in text.split(":")] if isinstance(text, str) else []
    if len(parts) != 3 or not all(parts):
        raise ValueError("a claim looks like top_process:cpu|memory:NAME or "
                         "resource_above:cpu|memory|disk:THRESHOLD")
    kind, resource, value = parts
    if kind == "top_process":
        return check_claim({"type": kind, "resource": resource, "process": value})
    if kind == "resource_above":
        try:
            number: float | int = int(value) if re.fullmatch(r"\d+", value) else float(value)
        except ValueError:
            raise ValueError(f"threshold must be a number, got {value!r}") from None
        return check_claim({"type": kind, "resource": resource, "threshold": number})
    return check_claim({"type": kind})


def format_claim(claim: dict[str, Any] | None) -> str:
    """A short line for the CLI and the LLM context, e.g. ``top_process cpu chrome``."""
    if not claim:
        return "none"
    if claim.get("type") == "top_process":
        return f"top_process {claim.get('resource')} {claim.get('process')}"
    if claim.get("type") == "resource_above":
        threshold = claim.get("threshold")
        if isinstance(threshold, float) and threshold.is_integer():
            threshold = int(threshold)
        return f"resource_above {claim.get('resource')} {threshold}"
    return str(claim.get("type"))
