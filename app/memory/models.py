"""Dataclasses for the Memory Data Model v1 (docs/MEMORY_DATA_MODEL_v1.md).

Each class mirrors one table from section 2 and validates its own fields:
allowed values, ISO 8601 UTC timestamps, finite numbers, JSON-serializable
structures, and English-only ``statement`` fields (section 9, C12). The
classes hold data only; status rules live in ``transitions`` and the
repository.
"""

from dataclasses import dataclass, field, fields
from datetime import datetime, timezone
import json
import math
import re
from typing import Any

from app.memory.claims import claim_problem
from app.memory.ids import has_prefix


ACTORS = ("rule", "llm", "user")

INCIDENT_STATUSES = ("open", "investigating", "resolved", "unresolved")
INCIDENT_OPENED_BY = ("user", "juli_suggested")
OBSERVATION_KINDS = ("symptom", "metric", "state", "log", "user_report")
OBSERVATION_FRESHNESS = ("fresh", "stale", "unknown")
OBSERVATION_SOURCES = ("snapshot", "tool_result", "psi", "user")
HYPOTHESIS_ORIGINS = ("llm", "memory", "user")
HYPOTHESIS_STATUSES = ("proposed", "testing", "supported", "refuted", "inconclusive")
ACTION_KINDS = ("read_check", "action")
ACTION_INITIATORS = ("llm", "user", "memory_reverification")
ACTION_APPROVALS = ("not_required", "pending", "approved", "rejected")
ACTION_STATUSES = ("planned", "running", "succeeded", "failed", "skipped")
TOOL_RESULT_STATUSES = ("success", "partial", "error")
EVIDENCE_SOURCES = ("tool_result", "observation", "user")
EVIDENCE_QUALITY = ("fresh", "stale", "partial")
RELATIONS = (
    "supports", "contradicts", "causes", "verified_by", "resolved_by",
    "depends_on", "derived_from", "similar_to",
)
RELATION_CLASSES = ("associative", "semantic", "evidential", "causal")
# C15: what evidence supports or contradicts is an evidential relation.
EVIDENTIAL_RELATIONS = ("supports", "contradicts")
RELATION_STATUSES = ("asserted", "verified", "refuted")
KNOWLEDGE_KINDS = (
    "root_cause_pattern", "procedure", "dependency", "failed_attempt", "unverified_hypothesis",
)
KNOWLEDGE_STATUSES = ("verified", "failed", "unverified", "deprecated")
EVENT_TYPES = ("created", "status_changed", "linked", "consolidated", "reopened")
ENTITY_TYPES = (
    "incident", "observation", "hypothesis", "diagnostic_action",
    "tool_result", "evidence", "memory_relation", "knowledge",
)

# M5: incident chat and LLM proposals (docs/memory_m5_spec.md, section 2).
MESSAGE_ROLES = ("user", "assistant")
PARSE_STATUSES = ("ok", "invalid_json", "schema_error", "llm_error")
PROPOSAL_KINDS = ("hypothesis", "check", "link")
PROPOSAL_VALIDATIONS = ("valid", "invalid", "duplicate")
PROPOSAL_CONSISTENCY = ("consistent", "inconsistent", "not_checkable")
PROPOSAL_STATUSES = ("pending", "accepted", "rejected", "expired")
PROPOSAL_DECIDERS = ("user", "rule")
PROPOSAL_RESULT_TYPES = ("hypothesis", "diagnostic_action", "memory_relation")
TRANSLATION_LANGS = ("uk",)

_CYRILLIC = re.compile(r"[Ѐ-ԯⷠ-ⷿꙀ-ꚟ]")


def utc_now() -> str:
    """Return the current time as ISO 8601 UTC with microseconds."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def parse_utc(value: object) -> datetime | None:
    """Parse an ISO 8601 timestamp with a zero UTC offset; return None otherwise."""
    if not isinstance(value, str):
        return None
    try:
        moment = datetime.fromisoformat(value)
    except ValueError:
        return None
    if moment.tzinfo is None or moment.utcoffset().total_seconds() != 0:
        return None
    return moment


# --- field validators ----------------------------------------------------------


def _choice(name: str, value: object, allowed: tuple[str, ...]) -> None:
    if value not in allowed:
        raise ValueError(f"{name} must be one of {', '.join(allowed)}; got {value!r}")


def _text(name: str, value: object, required: bool = True) -> None:
    if value is None and not required:
        return
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be non-empty text")


def _english(name: str, value: object) -> None:
    _text(name, value)
    if _CYRILLIC.search(value):  # type: ignore[arg-type]
        raise ValueError(f"{name} must be written in English (Cyrillic text found)")


def _timestamp(name: str, value: object, required: bool = True) -> None:
    if value is None and not required:
        return
    if parse_utc(value) is None:
        raise ValueError(f"{name} must be an ISO 8601 timestamp in UTC; got {value!r}")


def _id(name: str, entity_type: str, value: object, required: bool = True) -> None:
    if value is None and not required:
        return
    if not has_prefix(entity_type, value):
        raise ValueError(f"{name} must be a {entity_type} id; got {value!r}")


def _json(name: str, value: object, kind: type | tuple[type, ...] = (dict, list)) -> None:
    if not isinstance(value, kind):
        raise ValueError(f"{name} must be a JSON {kind}")
    try:
        json.dumps(value, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be JSON-serializable: {exc}") from None


def _finite(name: str, value: object) -> None:
    if value is None:
        return
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number")


def _count(name: str, value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")


# --- row conversion ------------------------------------------------------------


class _Record:
    """Shared conversion between dataclasses and SQLite rows."""

    JSON_FIELDS: tuple[str, ...] = ()

    @classmethod
    def from_row(cls, row):  # a sqlite3 or sqlcipher3 Row (app.core.db_driver)
        values = {}
        for item in fields(cls):  # type: ignore[arg-type]
            value = row[item.name]
            if item.name in cls.JSON_FIELDS and value is not None:
                value = json.loads(value)
            values[item.name] = value
        return cls(**values)

    def to_row(self) -> dict[str, Any]:
        values = {}
        for item in fields(self):  # type: ignore[arg-type]
            value = getattr(self, item.name)
            if item.name in self.JSON_FIELDS and value is not None:
                value = dump_json(value)
            values[item.name] = value
        return values


def dump_json(value: object) -> str:
    """Serialize deterministically, keeping non-ASCII text readable."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


# --- entities (section 2) --------------------------------------------------------


@dataclass(frozen=True)
class Incident(_Record):
    id: str
    title: str
    symptom_text: str
    status: str
    opened_by: str
    host_context: dict[str, Any]
    created_at: str
    updated_at: str
    root_cause_hypothesis_id: str | None = None
    resolution_summary: str | None = None
    closed_at: str | None = None
    # 1: closed as "opened by mistake"; hidden from the lists and left out of the statistics.
    opened_by_mistake: int = 0

    JSON_FIELDS = ("host_context",)

    def __post_init__(self) -> None:
        _id("id", "incident", self.id)
        _text("title", self.title)
        _text("symptom_text", self.symptom_text)  # the user's own words, any language
        _choice("status", self.status, INCIDENT_STATUSES)
        _choice("opened_by", self.opened_by, INCIDENT_OPENED_BY)
        _json("host_context", self.host_context, dict)
        _id("root_cause_hypothesis_id", "hypothesis", self.root_cause_hypothesis_id, False)
        _text("resolution_summary", self.resolution_summary, required=False)
        _timestamp("created_at", self.created_at)
        _timestamp("updated_at", self.updated_at)
        _timestamp("closed_at", self.closed_at, required=False)
        if type(self.opened_by_mistake) is not int or self.opened_by_mistake not in (0, 1):
            raise ValueError("opened_by_mistake must be 0 or 1")
        if self.opened_by_mistake and self.status != "unresolved":
            raise ValueError("only an unresolved incident can be opened by mistake")


@dataclass(frozen=True)
class IncidentObservation(_Record):
    """A memory observation (table ``observations``); not ``app.models.Observation`` (C2)."""

    id: str
    incident_id: str
    kind: str
    statement: str
    observed_at: str
    freshness: str
    source_type: str
    source_ref: str | None = None
    resource: str | None = None
    metric: str | None = None
    value: float | None = None
    unit: str | None = None

    def __post_init__(self) -> None:
        _id("id", "observation", self.id)
        _id("incident_id", "incident", self.incident_id)
        _choice("kind", self.kind, OBSERVATION_KINDS)
        _english("statement", self.statement)
        _timestamp("observed_at", self.observed_at)
        _choice("freshness", self.freshness, OBSERVATION_FRESHNESS)
        _choice("source_type", self.source_type, OBSERVATION_SOURCES)
        _text("source_ref", self.source_ref, required=False)
        if self.source_type in ("snapshot", "tool_result") and self.source_ref is None:
            raise ValueError(f"source_ref is required for source_type {self.source_type!r}")
        for name in ("resource", "metric", "unit"):
            _text(name, getattr(self, name), required=False)
        _finite("value", self.value)


@dataclass(frozen=True)
class Hypothesis(_Record):
    id: str
    incident_id: str
    statement: str
    origin: str
    status: str
    created_at: str
    updated_at: str
    origin_knowledge_id: str | None = None
    status_reason: str | None = None
    # M5: a structured claim the consistency guard can check (app.memory.claims).
    claim: dict[str, Any] | None = None

    JSON_FIELDS = ("claim",)

    def __post_init__(self) -> None:
        _id("id", "hypothesis", self.id)
        _id("incident_id", "incident", self.incident_id)
        _english("statement", self.statement)
        _choice("origin", self.origin, HYPOTHESIS_ORIGINS)
        _choice("status", self.status, HYPOTHESIS_STATUSES)
        _id("origin_knowledge_id", "knowledge", self.origin_knowledge_id, False)
        if (self.origin == "memory") != (self.origin_knowledge_id is not None):
            raise ValueError("origin_knowledge_id is required for origin 'memory' and only for it")
        _text("status_reason", self.status_reason, required=False)
        problem = claim_problem(self.claim)
        if problem is not None:
            raise ValueError(f"claim: {problem}")
        _timestamp("created_at", self.created_at)
        _timestamp("updated_at", self.updated_at)


@dataclass(frozen=True)
class DiagnosticAction(_Record):
    id: str
    incident_id: str
    kind: str
    tool_name: str
    parameters: dict[str, Any]
    initiator: str
    approval: str
    status: str
    hypothesis_id: str | None = None
    risk_level: str | None = None
    tool_result_id: str | None = None
    started_at: str | None = None
    finished_at: str | None = None

    JSON_FIELDS = ("parameters",)

    def __post_init__(self) -> None:
        _id("id", "diagnostic_action", self.id)
        _id("incident_id", "incident", self.incident_id)
        _choice("kind", self.kind, ACTION_KINDS)
        _text("tool_name", self.tool_name)
        _json("parameters", self.parameters, dict)
        _choice("initiator", self.initiator, ACTION_INITIATORS)
        _choice("approval", self.approval, ACTION_APPROVALS)
        _choice("status", self.status, ACTION_STATUSES)
        _id("hypothesis_id", "hypothesis", self.hypothesis_id, False)
        _text("risk_level", self.risk_level, required=False)  # reserved for the Risk Analyzer
        _id("tool_result_id", "tool_result", self.tool_result_id, False)
        _timestamp("started_at", self.started_at, required=False)
        _timestamp("finished_at", self.finished_at, required=False)


@dataclass(frozen=True)
class StoredToolResult(_Record):
    """A persisted ToolResult (D4): ``payload`` = ``data``, ``error`` = ``error`` (C1)."""

    id: str
    tool_name: str
    status: str
    parameters: dict[str, Any]
    created_at: str
    payload: dict[str, Any] | None = None
    error: dict[str, Any] | None = None

    JSON_FIELDS = ("parameters", "payload", "error")

    def __post_init__(self) -> None:
        _id("id", "tool_result", self.id)
        _text("tool_name", self.tool_name)
        _choice("status", self.status, TOOL_RESULT_STATUSES)
        _json("parameters", self.parameters, dict)
        if self.payload is not None:
            _json("payload", self.payload, dict)
        if self.error is not None:
            _json("error", self.error, dict)
        if self.status == "error" and self.payload is not None:
            raise ValueError("an error tool result carries no payload")
        if self.status == "success" and self.error is not None:
            raise ValueError("a successful tool result carries no error")
        _timestamp("created_at", self.created_at)


@dataclass(frozen=True)
class Evidence(_Record):
    id: str
    incident_id: str
    summary: str
    source_type: str
    quality: str
    assessed_by: str
    created_at: str
    source_ref: str | None = None

    def __post_init__(self) -> None:
        _id("id", "evidence", self.id)
        _id("incident_id", "incident", self.incident_id)
        _text("summary", self.summary)
        _choice("source_type", self.source_type, EVIDENCE_SOURCES)
        if self.source_type == "tool_result":
            _id("source_ref", "tool_result", self.source_ref)
        elif self.source_type == "observation":
            _id("source_ref", "observation", self.source_ref)
        elif self.source_ref is not None:
            raise ValueError("user evidence has no source_ref")
        _choice("quality", self.quality, EVIDENCE_QUALITY)
        _choice("assessed_by", self.assessed_by, ACTORS)
        _timestamp("created_at", self.created_at)


@dataclass(frozen=True)
class MemoryRelation(_Record):
    id: str
    src_type: str
    src_id: str
    relation: str
    relation_class: str
    dst_type: str
    dst_id: str
    status: str
    created_by: str
    created_at: str
    basis_evidence_id: str | None = None

    def __post_init__(self) -> None:
        _id("id", "memory_relation", self.id)
        for side in ("src", "dst"):
            entity_type = getattr(self, f"{side}_type")
            _choice(f"{side}_type", entity_type, ENTITY_TYPES)
            _id(f"{side}_id", entity_type, getattr(self, f"{side}_id"))
        _choice("relation", self.relation, RELATIONS)
        _choice("relation_class", self.relation_class, RELATION_CLASSES)
        _choice("status", self.status, RELATION_STATUSES)
        _choice("created_by", self.created_by, ACTORS)
        _id("basis_evidence_id", "evidence", self.basis_evidence_id, False)
        _timestamp("created_at", self.created_at)


@dataclass(frozen=True)
class Knowledge(_Record):
    id: str
    kind: str
    statement: str
    status: str
    created_at: str
    updated_at: str
    symptom_signature: dict[str, Any] = field(default_factory=dict)
    verification_procedure: list[Any] = field(default_factory=list)
    scope: dict[str, Any] = field(default_factory=dict)
    source_incident_ids: list[str] = field(default_factory=list)
    times_confirmed: int = 0
    times_refuted: int = 0
    last_confirmed_at: str | None = None
    superseded_by: str | None = None

    JSON_FIELDS = ("symptom_signature", "verification_procedure", "scope", "source_incident_ids")

    def __post_init__(self) -> None:
        _id("id", "knowledge", self.id)
        _choice("kind", self.kind, KNOWLEDGE_KINDS)
        _english("statement", self.statement)
        _choice("status", self.status, KNOWLEDGE_STATUSES)
        _json("symptom_signature", self.symptom_signature, dict)
        _json("verification_procedure", self.verification_procedure, list)
        _json("scope", self.scope, dict)
        _json("source_incident_ids", self.source_incident_ids, list)
        for incident_id in self.source_incident_ids:
            _id("source_incident_ids item", "incident", incident_id)
        _count("times_confirmed", self.times_confirmed)
        _count("times_refuted", self.times_refuted)
        _timestamp("last_confirmed_at", self.last_confirmed_at, required=False)
        _id("superseded_by", "knowledge", self.superseded_by, False)
        if self.superseded_by == self.id:
            raise ValueError("knowledge cannot supersede itself")
        _timestamp("created_at", self.created_at)
        _timestamp("updated_at", self.updated_at)


@dataclass(frozen=True)
class MemoryEvent(_Record):
    id: str
    entity_type: str
    entity_id: str
    event: str
    actor: str
    at: str
    old_value: str | None = None
    new_value: str | None = None
    reason: str | None = None

    def __post_init__(self) -> None:
        _id("id", "memory_event", self.id)
        _choice("entity_type", self.entity_type, ENTITY_TYPES)
        _id("entity_id", self.entity_type, self.entity_id)
        _choice("event", self.event, EVENT_TYPES)
        _choice("actor", self.actor, ACTORS)
        _text("reason", self.reason, required=False)
        _timestamp("at", self.at)


@dataclass(frozen=True)
class IncidentMessage(_Record):
    """One turn of an incident chat (M5): what the user wrote or what JULI answered.

    For the assistant ``content`` is the ``reply`` the user sees; ``parse_status``
    says whether the model's structured output could be used, and ``usage`` holds
    the provider counters with ``latency_ms`` (and ``raw_preview`` for a failed
    parse only)."""

    id: str
    incident_id: str
    role: str
    content: str
    created_at: str
    model: str | None = None
    parse_status: str | None = None
    usage: dict[str, Any] | None = None

    JSON_FIELDS = ("usage",)

    def __post_init__(self) -> None:
        _id("id", "incident_message", self.id)
        _id("incident_id", "incident", self.incident_id)
        _choice("role", self.role, MESSAGE_ROLES)
        _text("content", self.content)
        _timestamp("created_at", self.created_at)
        _text("model", self.model, required=False)
        if (self.role == "assistant") != (self.parse_status is not None):
            raise ValueError("parse_status is set for assistant messages and only for them")
        if self.parse_status is not None:
            _choice("parse_status", self.parse_status, PARSE_STATUSES)
        if self.usage is not None:
            _json("usage", self.usage, dict)


@dataclass(frozen=True)
class LLMProposal(_Record):
    """A record the LLM proposed in an incident chat and what became of it (M5).

    The row is the proposal's own journal (C16): it changes once, from
    ``pending`` to a final status, with who decided, why and when."""

    id: str
    incident_id: str
    message_id: str
    kind: str
    payload: dict[str, Any]
    validation: str
    status: str
    model: str
    created_at: str
    rationale: str | None = None
    validation_errors: list[Any] | None = None
    consistency: str | None = None
    consistency_reason: str | None = None
    decided_by: str | None = None
    decision_reason: str | None = None
    result_type: str | None = None
    result_id: str | None = None
    decided_at: str | None = None

    JSON_FIELDS = ("payload", "validation_errors")

    def __post_init__(self) -> None:
        _id("id", "llm_proposal", self.id)
        _id("incident_id", "incident", self.incident_id)
        _id("message_id", "incident_message", self.message_id)
        _choice("kind", self.kind, PROPOSAL_KINDS)
        _json("payload", self.payload, dict)
        _choice("validation", self.validation, PROPOSAL_VALIDATIONS)
        _choice("status", self.status, PROPOSAL_STATUSES)
        _text("model", self.model)
        _timestamp("created_at", self.created_at)
        _text("rationale", self.rationale, required=False)
        if self.validation_errors is not None:
            _json("validation_errors", self.validation_errors, list)
        if self.consistency is not None:
            _choice("consistency", self.consistency, PROPOSAL_CONSISTENCY)
            if self.kind != "link":
                raise ValueError("only link proposals have a consistency")
        _text("consistency_reason", self.consistency_reason, required=False)
        if self.decided_by is not None:
            _choice("decided_by", self.decided_by, PROPOSAL_DECIDERS)
        _text("decision_reason", self.decision_reason, required=False)
        _timestamp("decided_at", self.decided_at, required=False)
        pending = self.status == "pending"
        if pending != (self.decided_by is None) or pending != (self.decided_at is None):
            raise ValueError("decided_by and decided_at are set exactly when the proposal "
                             "is no longer pending")
        if self.validation != "valid" and self.status != "rejected":
            raise ValueError("a proposal that is not valid is recorded as rejected")
        if self.status == "accepted" and (self.decided_by != "user" or self.result_id is None):
            raise ValueError("only the user accepts a proposal, and it names the record made")
        if self.status == "expired" and self.decided_by != "rule":
            raise ValueError("only a rule expires a proposal")
        if (self.result_type is None) != (self.result_id is None):
            raise ValueError("result_type and result_id are set together")
        if self.result_type is not None:
            _choice("result_type", self.result_type, PROPOSAL_RESULT_TYPES)
            _id("result_id", self.result_type, self.result_id)


@dataclass(frozen=True)
class Translation(_Record):
    """A machine translation of an English field, for display only (M5c). Rules and
    the LLM context never read it; ``source_hash`` (sha1 of the English text) marks
    it stale when the original changes."""

    entity_type: str
    entity_id: str
    field: str
    lang: str
    text: str
    source_hash: str
    model: str
    created_at: str

    def __post_init__(self) -> None:
        _text("entity_type", self.entity_type)
        _text("entity_id", self.entity_id)
        _text("field", self.field)
        _choice("lang", self.lang, TRANSLATION_LANGS)
        _text("text", self.text)
        if not isinstance(self.source_hash, str) or not re.fullmatch(r"[0-9a-f]{40}",
                                                                      self.source_hash):
            raise ValueError("source_hash must be a sha1 hex digest")
        _text("model", self.model)
        _timestamp("created_at", self.created_at)


TABLES: dict[str, tuple[str, type[_Record]]] = {
    "incident": ("incidents", Incident),
    "observation": ("observations", IncidentObservation),
    "hypothesis": ("hypotheses", Hypothesis),
    "diagnostic_action": ("diagnostic_actions", DiagnosticAction),
    "tool_result": ("tool_results", StoredToolResult),
    "evidence": ("evidence", Evidence),
    "memory_relation": ("memory_relations", MemoryRelation),
    "knowledge": ("knowledge", Knowledge),
    "memory_event": ("memory_events", MemoryEvent),
    "incident_message": ("incident_messages", IncidentMessage),
    "llm_proposal": ("llm_proposals", LLMProposal),
    "translation": ("translations", Translation),
}
