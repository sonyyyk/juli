"""LLM proposals in an incident chat: parsing, aliases and validation (M5, sections 3-4).

The model answers one chat turn with JSON (``RESPONSE_SCHEMA``)::

    {"reply": "...", "proposals": [{"kind": "hypothesis" | "check" | "link", ...}]}

and refers to records by the short aliases of the incident context (H1, E2, ...;
``AliasMap``), because a 4B model does not copy uuids reliably. This module turns
that output into ``ProposalDraft`` records: aliases replaced by ids, every
proposal validated, at most ``MAX_PROPOSALS`` per turn. The repository adds the
consistency of link proposals and stores the drafts (``llm_proposals``).

``validate_payload`` checks a normalized payload against the incident as it is
now; the repository calls it again when the user accepts a proposal, so a
proposal that went stale is rejected by a rule.

Pure functions: no database and no LLM. Read tools come from the Tool Registry.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
import json
import re
from typing import Any

from app.memory.claims import claim_problem

MAX_PROPOSALS = 3
MAX_STATEMENT = 200
RAW_PREVIEW_BYTES = 2048
KINDS = ("hypothesis", "check", "link")
LINK_RELATIONS = ("supports", "contradicts")
_CYRILLIC = re.compile(r"[Ѐ-ԯⷠ-ⷿꙀ-ꚟ]")
_ALIAS = re.compile(r"\s*([HEOA])(\d{1,4})\s*", re.IGNORECASE)
_ALIAS_TYPES = {"H": "hypothesis", "E": "evidence", "O": "observation", "A": "diagnostic_action"}

# Ollama ``format`` (structured output). ``reply`` comes first, so a model that
# runs out of tokens has at least written the answer. Limits that Ollama may not
# enforce are checked again in code.
_CLAIM_SCHEMA: dict[str, Any] = {
    "anyOf": [
        {"type": "null"},
        {"type": "object", "properties": {
            "type": {"type": "string", "enum": ["top_process"]},
            "resource": {"type": "string", "enum": ["cpu", "memory"]},
            "process": {"type": "string"},
        }, "required": ["type", "resource", "process"]},
        {"type": "object", "properties": {
            "type": {"type": "string", "enum": ["resource_above"]},
            "resource": {"type": "string", "enum": ["cpu", "memory", "disk"]},
            "threshold": {"type": "number"},
        }, "required": ["type", "resource", "threshold"]},
    ],
}
# What a proposal relies on: aliases of the context (O1, E1, ...). Unknown ones are dropped
# with a warning; they never make a proposal invalid (M5b decision, 14.12).
_BASED_ON_SCHEMA: dict[str, Any] = {"type": "array", "items": {"type": "string"}}

# One variant per kind with its own required fields: with one flat object a small
# model wrote link proposals without evidence or hypothesis (live run, 14.12).
_ITEM_VARIANTS: list[dict[str, Any]] = [
    {"type": "object", "properties": {
        "kind": {"type": "string", "enum": ["hypothesis"]},
        # English first: with "statement" before "statement_uk" the model wrote Ukrainian in
        # both (live run, 14.12). Parsed into the payload's "statement" (C12).
        "statement_en": {"type": "string", "description": "English only; Cyrillic is rejected"},
        "statement_uk": {"type": "string"},
        "claim": _CLAIM_SCHEMA,
        "based_on": _BASED_ON_SCHEMA,
        "rationale": {"type": "string"},
    }, "required": ["kind", "statement_en", "statement_uk", "claim", "based_on", "rationale"]},
    {"type": "object", "properties": {
        "kind": {"type": "string", "enum": ["check"]},
        "tool": {"type": "string"},
        "parameters": {"type": "object"},
        "hypothesis": {"type": ["string", "null"]},
        "based_on": _BASED_ON_SCHEMA,
        "rationale": {"type": "string"},
    }, "required": ["kind", "tool", "parameters", "hypothesis", "based_on", "rationale"]},
    {"type": "object", "properties": {
        "kind": {"type": "string", "enum": ["link"]},
        "evidence": {"type": "string"},
        "relation": {"type": "string", "enum": list(LINK_RELATIONS)},
        "hypothesis": {"type": "string"},
        "based_on": _BASED_ON_SCHEMA,
        "rationale": {"type": "string"},
    }, "required": ["kind", "evidence", "relation", "hypothesis", "based_on", "rationale"]},
]

# Ollama ``format`` (structured output). ``reply`` comes first, so a model that
# runs out of tokens has at least written the answer. Limits that Ollama may not
# enforce are checked again in code.
RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "reply": {"type": "string"},
        "proposals": {"type": "array", "maxItems": MAX_PROPOSALS,
                      "items": {"anyOf": _ITEM_VARIANTS}},
    },
    "required": ["reply", "proposals"],
}


def response_schema(read_tools: Iterable[str]) -> dict[str, Any]:
    """``RESPONSE_SCHEMA`` with the check's ``tool`` limited to these read tool names.
    Without the list a small model copied call signatures such as ``get_cpu_usage()``
    into ``tool`` (live run, 14.12)."""
    import copy

    schema = copy.deepcopy(RESPONSE_SCHEMA)
    for variant in schema["properties"]["proposals"]["items"]["anyOf"]:
        if variant["properties"]["kind"]["enum"] == ["check"]:
            variant["properties"]["tool"] = {"type": "string", "enum": sorted(read_tools)}
    return schema


# --- aliases -------------------------------------------------------------------------------


@dataclass
class AliasMap:
    """Short aliases of one incident's records (``H1`` -> ``hyp_...``), in creation
    order, so they stay the same from turn to turn."""

    ids: dict[str, str] = field(default_factory=dict)

    def add(self, letter: str, record_id: str) -> str:
        number = sum(1 for alias in self.ids if alias[0] == letter) + 1
        alias = f"{letter}{number}"
        self.ids[alias] = record_id
        return alias

    def alias_of(self, record_id: str) -> str | None:
        for alias, value in self.ids.items():
            if value == record_id:
                return alias
        return None

    def resolve(self, reference: object, letter: str) -> str | None:
        """The id behind ``H2`` / ``h2`` (or a full id of this incident), if it is a
        known record of the kind ``letter`` (H, E, O, A); otherwise ``None``."""
        if not isinstance(reference, str):
            return None
        match = _ALIAS.fullmatch(reference)
        if match is not None:
            if match.group(1).upper() != letter:
                return None
            return self.ids.get(f"{letter}{int(match.group(2))}")
        reference = reference.strip()
        alias = self.alias_of(reference)
        return reference if alias is not None and alias[0] == letter else None


def build_alias_map(observations: Iterable[Any], hypotheses: Iterable[Any],
                    actions: Iterable[Any], evidence: Iterable[Any]) -> AliasMap:
    """Aliases O*, H*, A*, E* for an incident's records, each list in creation order."""
    aliases = AliasMap()
    for letter, records in (("O", observations), ("H", hypotheses), ("A", actions),
                            ("E", evidence)):
        for record in records:
            aliases.add(letter, record.id)
    return aliases


# --- parsing --------------------------------------------------------------------------------


@dataclass(frozen=True)
class ModelOutput:
    """What one model answer gave: ``parse_status`` ok / invalid_json / schema_error."""

    parse_status: str
    reply: str | None
    items: list[Any]
    problem: str | None = None


def parse_model_output(text: str) -> ModelOutput:
    """Read the model's JSON answer; never raises. Nothing is retried (section 3.2)."""
    try:
        data = json.loads(text)
    except (TypeError, ValueError) as error:
        return ModelOutput("invalid_json", None, [], f"not JSON: {error}")
    if not isinstance(data, dict):
        return ModelOutput("schema_error", None, [], "the answer is not a JSON object")
    reply = data.get("reply")
    reply = reply.strip() if isinstance(reply, str) and reply.strip() else None
    items = data.get("proposals", [])
    if items is None:
        items = []
    if reply is None:
        return ModelOutput("schema_error", None, [], "reply is missing or empty")
    if not isinstance(items, list):
        return ModelOutput("schema_error", reply, [], "proposals is not a list")
    return ModelOutput("ok", reply, items)


def raw_preview(text: object) -> str:
    """The first ``RAW_PREVIEW_BYTES`` of a failed answer, for later analysis."""
    raw = text if isinstance(text, str) else repr(text)
    return raw.encode("utf-8")[:RAW_PREVIEW_BYTES].decode("utf-8", errors="ignore")


# --- validation -------------------------------------------------------------------------------


@dataclass(frozen=True)
class HypothesisInfo:
    id: str
    alias: str
    statement: str
    status: str


@dataclass(frozen=True)
class IncidentState:
    """What validation needs to know about the incident right now."""

    status: str
    hypotheses: tuple[HypothesisInfo, ...] = ()
    live_links: frozenset[tuple[str, str]] = frozenset()  # (evidence id, hypothesis id)


def incident_state(status: str, hypotheses: Iterable[Any],
                   live_links: Iterable[tuple[str, str]], aliases: AliasMap) -> IncidentState:
    """An ``IncidentState`` from stored records (``Hypothesis`` objects)."""
    return IncidentState(
        status=status,
        hypotheses=tuple(HypothesisInfo(item.id, aliases.alias_of(item.id) or item.id,
                                        item.statement, item.status) for item in hypotheses),
        live_links=frozenset(live_links),
    )


@dataclass
class ProposalDraft:
    """A proposal ready to be stored: ``validation`` valid / invalid / duplicate."""

    kind: str
    payload: dict[str, Any]
    rationale: str | None
    validation: str
    errors: list[dict[str, str]]
    # Stored with the errors but never decide the validation (e.g. an unknown based_on alias).
    warnings: list[dict[str, str]] = field(default_factory=list)


def normalize_statement(text: str) -> str:
    """For duplicate detection: lower case, single spaces, no final full stop."""
    return re.sub(r"\s+", " ", text).strip().lower().rstrip(".").rstrip()


def review_proposals(items: Iterable[Any], aliases: AliasMap,
                     state: IncidentState) -> tuple[list[ProposalDraft], list[dict[str, str]]]:
    """Drafts for the proposals of one turn, and the items that are not proposals at
    all (no known ``kind``), which cannot be stored as proposals."""
    drafts: list[ProposalDraft] = []
    dropped: list[dict[str, str]] = []
    seen_statements: dict[str, str] = {}
    seen_links: set[tuple[str, str]] = set()
    for item in items:
        if not isinstance(item, dict) or item.get("kind") not in KINDS:
            kind = item.get("kind") if isinstance(item, dict) else None
            dropped.append({"code": "bad_kind", "message": f"not a proposal: kind {kind!r}"})
            continue
        payload, errors = normalize(item, aliases)
        warnings = _based_on(item, payload, aliases)
        rationale = item.get("rationale")
        rationale = rationale.strip() if isinstance(rationale, str) and rationale.strip() else None
        if len(drafts) >= MAX_PROPOSALS:
            errors = [_error("too_many", f"at most {MAX_PROPOSALS} proposals per turn")]
        else:
            errors += validate_payload(item["kind"], payload, state, aliases,
                                       skip_alias_checks=bool(errors))
            errors += _same_turn(item["kind"], payload, seen_statements, seen_links)
        drafts.append(ProposalDraft(item["kind"], payload, rationale, _verdict(errors), errors,
                                    warnings))
    return drafts, dropped


def normalize(item: dict[str, Any], aliases: AliasMap) -> tuple[dict[str, Any], list]:
    """The stored payload: aliases replaced by ids (and kept for display)."""
    kind = item["kind"]
    errors: list[dict[str, str]] = []
    if kind == "hypothesis":
        # statement_en in the answer is the payload's statement ("statement": older answers)
        english = item.get("statement_en") if "statement_en" in item else item.get("statement")
        payload: dict[str, Any] = {"statement": _text(english), "claim": item.get("claim")}
        uk = _text(item.get("statement_uk"))
        if uk:
            payload["statement_uk"] = uk
        return payload, errors
    if kind == "check":
        parameters = item.get("parameters")
        payload = {"tool": _text(item.get("tool")),
                   "parameters": parameters if parameters is not None else {},
                   "hypothesis_id": None}
        reference = item.get("hypothesis")
        if reference not in (None, ""):
            payload["hypothesis_id"] = aliases.resolve(reference, "H")
            payload["aliases"] = {"hypothesis": _text(reference)}
            if payload["hypothesis_id"] is None:
                errors.append(_error("unknown_alias", f"unknown hypothesis {reference!r}"))
        return payload, errors
    evidence, hypothesis = item.get("evidence"), item.get("hypothesis")
    payload = {"evidence_id": aliases.resolve(evidence, "E"),
               "relation": item.get("relation"),
               "hypothesis_id": aliases.resolve(hypothesis, "H"),
               "aliases": {"evidence": _text(evidence), "hypothesis": _text(hypothesis)}}
    if payload["evidence_id"] is None:
        errors.append(_error("unknown_alias", f"unknown evidence {evidence!r}"))
    if payload["hypothesis_id"] is None:
        errors.append(_error("unknown_alias", f"unknown hypothesis {hypothesis!r}"))
    return payload, errors


def _based_on(item: dict[str, Any], payload: dict[str, Any],
              aliases: AliasMap) -> list[dict[str, str]]:
    """Put the known ``based_on`` aliases into the payload as ids; warn about the rest."""
    if "based_on" not in item:
        return []
    references = item["based_on"] if isinstance(item["based_on"], list) else [item["based_on"]]
    ids: list[str] = []
    unknown: list[str] = []
    for reference in references:
        found = None
        if isinstance(reference, str):
            match = _ALIAS.fullmatch(reference)
            letter = match.group(1).upper() if match else None
            found = aliases.resolve(reference, letter) if letter else None
            if found is None:  # a full id of this incident
                alias = aliases.alias_of(reference.strip())
                found = reference.strip() if alias else None
        if found is None:
            unknown.append(str(reference))
        elif found not in ids:
            ids.append(found)
    payload["based_on"] = ids
    if not unknown:
        return []
    return [{"code": "unknown_based_on", "level": "warning",
             "message": f"dropped unknown based_on: {', '.join(unknown)}"}]


def validate_payload(kind: str, payload: dict[str, Any], state: IncidentState,
                     aliases: AliasMap | None = None,
                     skip_alias_checks: bool = False) -> list[dict[str, str]]:
    """Errors of a normalized proposal against the incident as it is now."""
    errors: list[dict[str, str]] = []
    if state.status != "investigating":
        errors.append(_error("incident_not_active",
                             f"the incident is {state.status}, not investigating"))
    known = {item.id: item for item in state.hypotheses}
    if kind == "hypothesis":
        statement = payload.get("statement") or ""
        if not statement.strip():
            errors.append(_error("empty", "the statement is empty"))
        else:
            if _CYRILLIC.search(statement):
                errors.append(_error("not_english", "the statement must be in English"))
            if len(statement) > MAX_STATEMENT:
                errors.append(_error("too_long", f"the statement is longer than "
                                                 f"{MAX_STATEMENT} characters"))
            normalized = normalize_statement(statement)
            for item in state.hypotheses:  # K6: any hypothesis of the incident, refuted too
                if normalize_statement(item.statement) == normalized:
                    errors.append(_error("duplicate", f"already {item.status}: {item.alias}"))
                    break
        problem = claim_problem(payload.get("claim"))
        if problem is not None:
            errors.append(_error("bad_claim", problem))
    elif kind == "check":
        from app.memory.diagnostics import read_tool_names, validate_parameters

        tool = payload.get("tool")
        if tool not in read_tool_names():
            errors.append(_error("unknown_tool", f"{tool!r} is not a read tool"))
        elif not isinstance(payload.get("parameters"), dict):
            errors.append(_error("bad_parameters", "parameters must be an object"))
        else:
            try:
                payload["parameters"] = validate_parameters(tool, payload["parameters"])
            except ValueError as error:
                errors.append(_error("bad_parameters", str(error)))
        hypothesis_id = payload.get("hypothesis_id")
        if not skip_alias_checks and hypothesis_id is not None and hypothesis_id not in known:
            errors.append(_error("unknown_alias", f"hypothesis {hypothesis_id} is gone"))
    elif kind == "link":
        if payload.get("relation") not in LINK_RELATIONS:
            errors.append(_error("bad_relation", "relation must be supports or contradicts"))
        evidence_id, hypothesis_id = payload.get("evidence_id"), payload.get("hypothesis_id")
        if not skip_alias_checks and hypothesis_id is not None and hypothesis_id not in known:
            errors.append(_error("unknown_alias", f"hypothesis {hypothesis_id} is gone"))
        if (evidence_id, hypothesis_id) in state.live_links:
            shown = aliases.alias_of(hypothesis_id) if aliases is not None else None
            errors.append(_error("duplicate", f"the evidence is already linked to "
                                              f"{shown or hypothesis_id}"))
    else:
        raise ValueError(f"unknown proposal kind {kind!r}")
    return errors


def _same_turn(kind: str, payload: dict[str, Any], statements: dict[str, str],
               links: set[tuple[str, str]]) -> list[dict[str, str]]:
    if kind == "hypothesis" and payload.get("statement"):
        normalized = normalize_statement(payload["statement"])
        if normalized in statements:
            return [_error("duplicate", "proposed twice in this answer")]
        statements[normalized] = payload["statement"]
    if kind == "link":
        key = (payload.get("evidence_id"), payload.get("hypothesis_id"))
        if None not in key:
            if key in links:
                return [_error("duplicate", "proposed twice in this answer")]
            links.add(key)
    return []


def _verdict(errors: list[dict[str, str]]) -> str:
    if not errors:
        return "valid"
    return "duplicate" if all(item["code"] == "duplicate" for item in errors) else "invalid"


def _error(code: str, message: str) -> dict[str, str]:
    return {"code": code, "message": message}


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""
