"""Repository for the Memory Data Model v1: create, read, and change status.

Every write runs in one ``BEGIN IMMEDIATE`` transaction together with its
``memory_events`` row, so a status never changes without a journal entry
(invariant 7). Status changes go through ``transitions`` (allowed moves and
actor rights, invariant 3) and the invariant checks below (1, 2, 4, 5, C11,
C14). Invariant 6 is served by ``list_recommendable_knowledge`` and
``list_knowledge_warnings``.

The repository never calls tools or the LLM; it only records what callers
report. Stored tool output is sanitized (``app.memory.sanitize``) before the
payload limit (C13). It needs schema version 4 (``ensure_schema()``).
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
import json
import sqlite3
from typing import Any

from app.core import db_driver
from app.core.database import get_connection
from app.memory.claims import check_claim
from app.memory.consistency import INCONSISTENT, LinkConsistency, check_link
from app.memory.errors import (
    ActorNotAllowed, InconsistentLink, InvalidTransition, InvariantViolation, NotFound,
    ProposalDecided,
)
from app.memory import proposals as proposal_rules
from app.memory.hypothesis_rules import Decision, LinkedEvidence, decide
from app.memory.ids import new_id
from app.memory.sanitize import Sanitizer, current_sanitizer
from app.memory.models import (
    TABLES,
    DiagnosticAction,
    Evidence,
    Hypothesis,
    Incident,
    IncidentMessage,
    IncidentObservation,
    Knowledge,
    LLMProposal,
    MemoryEvent,
    EVIDENTIAL_RELATIONS,
    MemoryRelation,
    StoredToolResult,
    dump_json,
    parse_utc,
    utc_now,
)
from app.memory.transitions import (
    HYPOTHESIS_FINAL,
    INCIDENT_CLOSED,
    check_actor,
    check_create,
    check_transition,
)
from app.tools.registry import get_tool_metadata


MEMORY_SCHEMA_VERSION = 4
# The journal reason of an incident closed as opened by mistake starts with this.
MISTAKE_PREFIX = "OPENED BY MISTAKE: "
# C13: payloads above this size (serialized JSON, UTF-8 bytes) are truncated.
PAYLOAD_LIMIT_BYTES = 64 * 1024
_PREVIEW_MARGIN_BYTES = 256

HYPOTHESIS_ORIGIN_BY_ACTOR = {"llm": "llm", "user": "user", "rule": "memory"}
ACTION_INITIATOR_BY_ACTOR = {"llm": "llm", "user": "user", "rule": "memory_reverification"}


@dataclass
class RuleOutcome:
    """What applying the hypothesis rules did: ``changes`` are (old, new, actor, reason)."""

    before: Hypothesis
    after: Hypothesis
    decision: Decision
    relation: MemoryRelation | None = None
    changes: list[tuple[str, str, str, str]] = field(default_factory=list)
    # The rules call for another status, but a final hypothesis moves back only
    # after a new link or by the user (C11).
    blocked: bool = False
    # M5: what the consistency guard found for the new link (``link_evidence``).
    consistency: LinkConsistency | None = None


# Data hygiene (layer 4): every free-text or JSON field of a memory record passes the
# sanitizer when it is written, in ``_insert`` / ``_update``, the only two writes, so no
# public method can skip it. Existing rows are never rewritten: ``_update`` cleans only
# the fields it changes. Fields left out are ids, statuses, labels and times
# (``NOT_FREE_TEXT``); a test checks that every field of every model is in one list.
SANITIZED_FIELDS: dict[str, tuple[str, ...]] = {
    "incidents": ("title", "symptom_text", "resolution_summary", "host_context"),
    "observations": ("statement", "resource", "metric", "unit"),
    "hypotheses": ("statement", "status_reason", "claim"),
    "diagnostic_actions": ("parameters",),
    "tool_results": ("parameters", "payload", "error"),
    "evidence": ("summary",),
    "memory_relations": (),
    "knowledge": ("statement", "symptom_signature", "verification_procedure", "scope"),
    "memory_events": ("reason",),
    # M5 (S3)
    "incident_messages": ("content", "usage"),
    "llm_proposals": ("payload", "rationale", "validation_errors", "consistency_reason",
                      "decision_reason"),
    "translations": ("text",),
}
NOT_FREE_TEXT: dict[str, tuple[str, ...]] = {
    "incidents": ("id", "status", "opened_by", "root_cause_hypothesis_id", "created_at",
                  "updated_at", "closed_at", "opened_by_mistake"),
    "observations": ("id", "incident_id", "kind", "observed_at", "freshness", "source_type",
                     "source_ref", "value"),
    "hypotheses": ("id", "incident_id", "origin", "origin_knowledge_id", "status", "created_at",
                   "updated_at"),
    "diagnostic_actions": ("id", "incident_id", "hypothesis_id", "kind", "tool_name", "initiator",
                           "risk_level", "approval", "status", "tool_result_id", "started_at",
                           "finished_at"),
    "tool_results": ("id", "tool_name", "status", "created_at"),
    "evidence": ("id", "incident_id", "source_type", "source_ref", "quality", "assessed_by",
                 "created_at"),
    "memory_relations": ("id", "src_type", "src_id", "relation", "relation_class", "dst_type",
                         "dst_id", "status", "basis_evidence_id", "created_by", "created_at"),
    "knowledge": ("id", "kind", "status", "source_incident_ids", "times_confirmed",
                  "times_refuted", "last_confirmed_at", "superseded_by", "created_at",
                  "updated_at"),
    "memory_events": ("id", "entity_type", "entity_id", "event", "actor", "at", "old_value",
                      "new_value"),
    "incident_messages": ("id", "incident_id", "role", "model", "parse_status", "created_at"),
    "llm_proposals": ("id", "incident_id", "message_id", "kind", "validation", "consistency",
                      "status", "decided_by", "result_type", "result_id", "model", "created_at",
                      "decided_at"),
    "translations": ("entity_type", "entity_id", "field", "lang", "source_hash", "model",
                     "created_at"),
}
# The host name identifies the machine (here it is also the login): never stored.
HOST_PLACEHOLDER = "<host>"


ID_PREFIXES = {"incident": "inc_", "hypothesis": "hyp_", "evidence": "ev_",
               "memory_relation": "rel_", "llm_proposal": "prop_"}


class MemoryRepository:
    """Contextual and long-term memory records in the JULI SQLite database."""

    def __init__(
        self,
        connect: Callable[[], sqlite3.Connection] = get_connection,
        clock: Callable[[], str] = utc_now,
        sanitizer: Sanitizer | None = None,
    ) -> None:
        self._connect = connect
        self._clock = clock
        # Applied to stored tool output: home paths and the user name (8.2).
        self.sanitizer = current_sanitizer() if sanitizer is None else sanitizer

    # --- incidents ----------------------------------------------------------------

    def open_incident(
        self,
        title: str,
        symptom_text: str,
        actor: str,
        host_context: dict[str, Any] | None = None,
        opened_by: str = "user",
        reason: str | None = None,
    ) -> Incident:
        """Open an incident. Only the user opens incidents (D1, C7)."""
        check_create("incident", actor)
        with self._write() as (connection, now):
            incident = Incident(
                id=new_id("incident"),
                title=title,
                symptom_text=symptom_text,
                status="open",
                opened_by=opened_by,
                host_context={} if host_context is None else host_context,
                created_at=now,
                updated_at=now,
            )
            incident = self._insert(connection, incident)
            self._event(connection, "incident", incident.id, "created", actor, now,
                        new=incident.status, reason=reason)
        return incident

    def change_incident_status(
        self,
        incident_id: str,
        new_status: str,
        actor: str,
        reason: str | None = None,
        resolution_summary: str | None = None,
        root_cause_hypothesis_id: str | None = None,
    ) -> Incident:
        """Move an incident: start (``open -> investigating``), close (``resolved`` /
        ``unresolved``, with a ``resolution_summary``; for ``resolved`` optionally a
        supported hypothesis as the root cause, C14) or reopen (with a ``reason``)."""
        with self._write() as (connection, now):
            incident = self._load(connection, "incident", incident_id)
            check_transition("incident", "status", incident.status, new_status, actor)
            changes: dict[str, Any] = {"status": new_status, "updated_at": now}
            event = "status_changed"
            if new_status in INCIDENT_CLOSED:
                # Closing says what was found; reopening says why (M5b buttons call this
                # directly, so the checks live here and not only in the CLI).
                changes["closed_at"] = now
                changes["resolution_summary"] = _required_text(resolution_summary,
                                                               "resolution_summary")
            elif incident.status in INCIDENT_CLOSED:
                reason = _required_text(reason, "reason")
                # Reopening: the incident is no longer closed and has no accepted root cause.
                event = "reopened"
                changes["closed_at"] = None
                changes["root_cause_hypothesis_id"] = None
                if incident.opened_by_mistake:  # it is a real incident after all
                    changes["opened_by_mistake"] = 0
                    changes["resolution_summary"] = None
            if root_cause_hypothesis_id is not None:
                if new_status != "resolved":
                    raise InvariantViolation("a root cause can only be set when resolving")
                hypothesis = self._load(connection, "hypothesis", root_cause_hypothesis_id)
                if hypothesis.incident_id != incident.id or hypothesis.status != "supported":
                    raise InvariantViolation(
                        "the root cause must be a supported hypothesis of this incident (C14)"
                    )
                changes["root_cause_hypothesis_id"] = hypothesis.id
            updated = self._update(connection, incident, changes)
            self._event(connection, "incident", incident.id, event, actor, now,
                        old=incident.status, new=new_status, reason=reason)
            if new_status in INCIDENT_CLOSED:
                self._expire_pending(connection, now, incident.id, new_status)
        return updated

    def close_as_mistake(self, incident_id: str, actor: str, reason: str) -> Incident:
        """The user closes an ``open`` or ``investigating`` incident that was opened by
        mistake: ``unresolved`` with the mark ``opened_by_mistake``, in one transaction with
        the journal entry and the expiry of its pending proposals. Nothing is deleted;
        reopening clears the mark.

        ``open -> unresolved`` is allowed only here: an ordinary close still needs an
        investigation (``change_incident_status``)."""
        if check_actor(actor) != "user":
            raise ActorNotAllowed("only the user marks an incident as opened by mistake")
        reason = _required_text(reason, "reason")
        with self._write() as (connection, now):
            incident = self._load(connection, "incident", incident_id)
            if incident.status in INCIDENT_CLOSED:
                raise InvalidTransition(f"incident {incident.id} is already closed "
                                        f"({incident.status})")
            updated = self._update(connection, incident, {
                "status": "unresolved", "opened_by_mistake": 1, "resolution_summary": reason,
                "closed_at": now, "updated_at": now})
            self._event(connection, "incident", incident.id, "status_changed", actor, now,
                        old=incident.status, new="unresolved", reason=MISTAKE_PREFIX + reason)
            self._expire_pending(connection, now, incident.id, "opened by mistake")
        return updated

    # --- observations -------------------------------------------------------------

    def add_observation(
        self,
        incident_id: str,
        kind: str,
        statement: str,
        observed_at: str,
        freshness: str,
        source_type: str,
        actor: str,
        source_ref: str | None = None,
        resource: str | None = None,
        metric: str | None = None,
        value: float | None = None,
        unit: str | None = None,
    ) -> IncidentObservation:
        check_create("observation", actor)
        with self._write() as (connection, now):
            self._load(connection, "incident", incident_id)
            observation = IncidentObservation(
                id=new_id("observation"),
                incident_id=incident_id,
                kind=kind,
                statement=statement,
                observed_at=observed_at,
                freshness=freshness,
                source_type=source_type,
                source_ref=source_ref,
                resource=resource,
                metric=metric,
                value=value,
                unit=unit,
            )
            if source_type == "snapshot":
                self._require_snapshot(connection, source_ref)
            elif source_type == "tool_result":
                self._load(connection, "tool_result", source_ref)
            observation = self._insert(connection, observation)
            self._event(connection, "observation", observation.id, "created", actor, now)
        return observation

    def add_observations(
        self, incident_id: str, observations: list[dict[str, Any]], actor: str, reason: str,
    ) -> list[IncidentObservation]:
        """Record several observations in one transaction (M4.1, imports from
        monitoring). The incident must be under investigation; each record gets
        a ``created`` event with ``reason``. Every item takes the keyword
        arguments of ``add_observation`` (without ``incident_id`` / ``actor``)."""
        check_create("observation", actor)
        created = []
        with self._write() as (connection, now):
            self._require_investigating(connection, incident_id)
            for item in observations:
                observation = IncidentObservation(
                    id=new_id("observation"), incident_id=incident_id, **item)
                if observation.source_type == "snapshot":
                    self._require_snapshot(connection, observation.source_ref)
                observation = self._insert(connection, observation)
                self._event(connection, "observation", observation.id, "created", actor, now,
                            reason=reason)
                created.append(observation)
        return created

    # --- snapshots (read only) ----------------------------------------------------

    def get_snapshot(self, reference: str | int) -> dict[str, Any]:
        """One stored snapshot by id, or the newest one for ``"latest"``."""
        with self._read() as connection:
            if reference == "latest":
                row = connection.execute(
                    "SELECT * FROM system_snapshots ORDER BY id DESC LIMIT 1").fetchone()
                if row is None:
                    raise NotFound("there are no snapshots yet")
            else:
                try:
                    snapshot_id = int(reference)
                except (TypeError, ValueError):
                    raise ValueError(f"snapshot must be 'latest' or a snapshot id; "
                                     f"got {reference!r}") from None
                row = connection.execute(
                    "SELECT * FROM system_snapshots WHERE id = ?", (snapshot_id,)).fetchone()
                if row is None:
                    raise NotFound(f"snapshot {reference!r} does not exist")
            return dict(row)

    def find_snapshot_id(self, timestamp: str) -> int | None:
        """The id of the snapshot with exactly this timestamp (the first one if
        several), or ``None``. Monitoring anomalies carry timestamps, not ids."""
        with self._read() as connection:
            row = connection.execute(
                "SELECT id FROM system_snapshots WHERE timestamp = ? ORDER BY id LIMIT 1",
                (timestamp,)).fetchone()
        return None if row is None else row["id"]

    # --- hypotheses ---------------------------------------------------------------

    def propose_hypothesis(
        self,
        incident_id: str,
        statement: str,
        actor: str,
        origin_knowledge_id: str | None = None,
        reason: str | None = None,
        claim: dict[str, Any] | None = None,
    ) -> Hypothesis:
        """Record a new hypothesis as ``proposed``.

        The origin follows the actor (C7): ``llm`` and ``user`` propose their
        own hypotheses; ``rule`` stands for retrieval and creates
        ``origin = memory`` hypotheses, which need ``origin_knowledge_id``.
        The incident must be under investigation (K5). ``claim`` is the
        structured statement the consistency guard checks (``app.memory.claims``).
        """
        check_create("hypothesis", actor)
        with self._write() as (connection, now):
            return self._propose(connection, now, incident_id, statement, actor,
                                 origin_knowledge_id, reason, claim)

    def _propose(
        self, connection: sqlite3.Connection, now: str, incident_id: str, statement: str,
        actor: str, origin_knowledge_id: str | None, reason: str | None,
        claim: dict[str, Any] | None,
    ) -> Hypothesis:
        self._require_investigating(connection, incident_id)
        if origin_knowledge_id is not None:
            self._load(connection, "knowledge", origin_knowledge_id)
        hypothesis = Hypothesis(
            id=new_id("hypothesis"),
            incident_id=incident_id,
            statement=statement,
            origin=HYPOTHESIS_ORIGIN_BY_ACTOR[actor],
            origin_knowledge_id=origin_knowledge_id,
            status="proposed",
            created_at=now,
            updated_at=now,
            claim=check_claim(claim),
        )
        hypothesis = self._insert(connection, hypothesis)
        self._event(connection, "hypothesis", hypothesis.id, "created", actor, now,
                    new="proposed", reason=reason)
        return hypothesis

    def change_hypothesis_status(
        self,
        hypothesis_id: str,
        new_status: str,
        actor: str,
        reason: str | None = None,
    ) -> Hypothesis:
        with self._write() as (connection, now):
            hypothesis = self._load(connection, "hypothesis", hypothesis_id)
            return self._set_hypothesis_status(connection, now, hypothesis, new_status, actor,
                                               reason)

    def _set_hypothesis_status(
        self, connection: sqlite3.Connection, now: str, hypothesis: Hypothesis,
        new_status: str, actor: str, reason: str | None,
    ) -> Hypothesis:
        """One guarded status change with its journal entry, inside a transaction."""
        check_transition("hypothesis", "status", hypothesis.status, new_status, actor)
        if new_status == "supported":
            self._check_can_support(connection, hypothesis, actor, reason)
        if hypothesis.status in HYPOTHESIS_FINAL and new_status == "testing":
            self._check_can_retest(connection, hypothesis, actor)
        if hypothesis.status == "supported":
            self._check_not_root_cause(connection, hypothesis)
        updated = self._update(connection, hypothesis, {
            "status": new_status, "status_reason": reason, "updated_at": now,
        })
        self._event(connection, "hypothesis", hypothesis.id, "status_changed", actor, now,
                    old=hypothesis.status, new=new_status, reason=reason)
        return updated

    # --- hypothesis rules (M4) ----------------------------------------------------

    def assess_hypothesis(self, hypothesis_id: str) -> Decision:
        """What the rules decide from the current live evidence links (read only)."""
        with self._read() as connection:
            hypothesis = self._load(connection, "hypothesis", hypothesis_id)
            return decide(hypothesis.origin, self._linked_evidence(connection, hypothesis))

    def link_evidence(
        self, evidence_id: str, relation: str, hypothesis_id: str, actor: str,
        reason: str | None = None, override: bool = False,
    ) -> "RuleOutcome":
        """Link evidence to a hypothesis (``supports`` / ``contradicts``, always
        evidential) and apply the hypothesis rules in the same transaction.

        Only the user (or a rule) links evidence here: an LLM-asserted link must
        not drive a status through the rules (invariant 3). A new link is the
        new evidence that lets a rule move a final hypothesis back (C11).

        The consistency guard (M5, ``app.memory.consistency``) compares the link with
        the stored tool result. An ``inconsistent`` link raises ``InconsistentLink``;
        only the user may still make it, with ``override=True`` and a reason, and the
        ``linked`` event then records ``OVERRIDE: <reason> [<what the guard found>]``
        (K1, C16). The outcome carries what the guard found.
        """
        check_create("memory_relation", actor)
        if actor == "llm":
            raise ActorNotAllowed("the LLM may not link evidence that drives hypothesis rules")
        if relation not in EVIDENTIAL_RELATIONS:
            raise ValueError(f"relation must be one of {', '.join(EVIDENTIAL_RELATIONS)}; "
                             f"got {relation!r}")
        with self._write() as (connection, now):
            return self._link_evidence(connection, now, evidence_id, relation, hypothesis_id,
                                       actor, reason, override)

    def _link_evidence(
        self, connection: sqlite3.Connection, now: str, evidence_id: str, relation: str,
        hypothesis_id: str, actor: str, reason: str | None, override: bool,
    ) -> "RuleOutcome":
        evidence = self._load(connection, "evidence", evidence_id)
        hypothesis = self._load(connection, "hypothesis", hypothesis_id)
        if evidence.incident_id != hypothesis.incident_id:
            raise InvariantViolation("the evidence and the hypothesis belong to different "
                                     "incidents")
        self._require_investigating(connection, hypothesis.incident_id)
        existing = connection.execute(
            "SELECT id, relation FROM memory_relations WHERE src_type = 'evidence' "
            "AND src_id = ? AND dst_type = 'hypothesis' AND dst_id = ? "
            "AND relation IN ('supports', 'contradicts') AND status != 'refuted'",
            (evidence.id, hypothesis.id),
        ).fetchone()
        if existing is not None:
            raise InvariantViolation(
                f"{evidence.id} already {existing['relation']} {hypothesis.id} "
                f"({existing['id']}); refute that link first to change it"
            )
        consistency = self._link_consistency(connection, evidence, relation, hypothesis)
        overridden = override and consistency.result == INCONSISTENT
        if overridden:
            if actor != "user":
                raise ActorNotAllowed("only the user may override the consistency guard")
            reason = f"OVERRIDE: {_required_text(reason, 'reason')} [{consistency.reason}]"
        link = self._insert_relation(connection, now, "evidence", evidence.id, relation,
                                     "evidential", "hypothesis", hypothesis.id, actor,
                                     "asserted", None, reason, override=overridden)
        outcome = self._apply_rules(
            connection, now, hypothesis,
            trigger=f"new evidence {evidence.id} linked as {relation} ({link.id})",
            allow_retest=True, relation=link,
        )
        outcome.consistency = consistency
        return outcome

    def assess_link(self, evidence_id: str, relation: str, hypothesis_id: str) -> LinkConsistency:
        """What the consistency guard says about a link, without writing (read only)."""
        with self._read() as connection:
            evidence = self._load(connection, "evidence", evidence_id)
            hypothesis = self._load(connection, "hypothesis", hypothesis_id)
            return self._link_consistency(connection, evidence, relation, hypothesis)

    def _link_consistency(
        self, connection: sqlite3.Connection, evidence: Evidence, relation: str,
        hypothesis: Hypothesis,
    ) -> LinkConsistency:
        if evidence.source_type != "tool_result":
            return check_link(hypothesis.claim, relation, None, None)
        result = self._load(connection, "tool_result", evidence.source_ref)
        return check_link(hypothesis.claim, relation, result.tool_name, result.payload,
                          tool_status=result.status, evidence_quality=evidence.quality)

    def refute_evidence_link(self, relation_id: str, actor: str, reason: str) -> "RuleOutcome":
        """Withdraw a supports / contradicts link: it stays, with ``status = refuted``.

        The rules are applied again, but a final hypothesis is not moved back:
        that needs a new link (C11) or the user's ``retest_hypothesis``.
        """
        if actor != "user":
            raise ActorNotAllowed("only the user refutes an evidence link")
        reason = _required_text(reason, "reason")
        with self._write() as (connection, now):
            link = self._load(connection, "memory_relation", relation_id)
            if link.relation not in EVIDENTIAL_RELATIONS or link.dst_type != "hypothesis":
                raise ValueError(f"{link.id} is not a supports / contradicts link to a hypothesis")
            hypothesis = self._load(connection, "hypothesis", link.dst_id)
            self._require_investigating(connection, hypothesis.incident_id)
            refuted = self._set_relation_status(connection, now, link, "refuted", actor, reason)
            return self._apply_rules(
                connection, now, hypothesis, trigger=f"link {link.id} refuted",
                allow_retest=False, relation=refuted,
            )

    def retest_hypothesis(self, hypothesis_id: str, actor: str, reason: str) -> "RuleOutcome":
        """The user returns a final hypothesis to ``testing`` (C11(b)); the rules then
        apply to the current evidence. Refused when the rules would only restore
        the same status (nothing changed since it was set)."""
        if actor != "user":
            raise ActorNotAllowed("only the user returns a hypothesis to testing")
        reason = _required_text(reason, "reason")
        with self._write() as (connection, now):
            hypothesis = self._load(connection, "hypothesis", hypothesis_id)
            self._require_investigating(connection, hypothesis.incident_id)
            if hypothesis.status not in HYPOTHESIS_FINAL:
                raise InvalidTransition(f"{hypothesis.id} is {hypothesis.status}; only a supported, "
                                        "refuted or inconclusive hypothesis can be retested")
            decision = decide(hypothesis.origin, self._linked_evidence(connection, hypothesis))
            if decision.target == hypothesis.status:
                raise InvalidTransition(
                    f"the current evidence gives {hypothesis.status} again ({decision.reason}); "
                    "refute a link or add evidence first"
                )
            testing = self._set_hypothesis_status(connection, now, hypothesis, "testing", actor,
                                                  reason)
            outcome = self._apply_rules(connection, now, testing,
                                        trigger="retested by the user", allow_retest=False)
            outcome.before = hypothesis
            outcome.changes.insert(0, (hypothesis.status, "testing", actor, reason))
            return outcome

    def conclude_hypothesis(self, hypothesis_id: str, actor: str, reason: str) -> Hypothesis:
        """The user ends testing without a verdict: ``testing -> inconclusive``."""
        if actor != "user":
            raise ActorNotAllowed("only the user concludes a hypothesis as inconclusive")
        reason = _required_text(reason, "reason")
        with self._write() as (connection, now):
            hypothesis = self._load(connection, "hypothesis", hypothesis_id)
            self._require_investigating(connection, hypothesis.incident_id)
            if hypothesis.status != "testing":
                hint = (" run a check with --hypothesis or link evidence first"
                        if hypothesis.status == "proposed" else "")
                raise InvalidTransition(f"{hypothesis.id} is {hypothesis.status}; only a hypothesis "
                                        f"in testing can be concluded as inconclusive;{hint}"
                                        .rstrip(";"))
            return self._set_hypothesis_status(connection, now, hypothesis, "inconclusive",
                                               actor, reason)

    def _linked_evidence(
        self, connection: sqlite3.Connection, hypothesis: Hypothesis
    ) -> list[LinkedEvidence]:
        linked = []
        for link in self._live_links_to(connection, hypothesis.id):
            if link.src_type != "evidence":
                continue
            evidence = self._load(connection, "evidence", link.src_id)
            if evidence.incident_id != hypothesis.incident_id:
                continue
            from_tool = evidence.source_type == "tool_result"
            linked.append(LinkedEvidence(
                relation=link.relation, relation_id=link.id, evidence_id=evidence.id,
                from_tool=from_tool,
                new_check=from_tool and self._is_new_check(connection, hypothesis, evidence),
            ))
        return linked

    def _apply_rules(
        self, connection: sqlite3.Connection, now: str, hypothesis: Hypothesis, trigger: str,
        allow_retest: bool, relation: "MemoryRelation | None" = None,
    ) -> "RuleOutcome":
        """Move the hypothesis to what the rules decide (actor ``rule``), through
        ``testing`` where the transitions require it."""
        decision = decide(hypothesis.origin, self._linked_evidence(connection, hypothesis))
        outcome = RuleOutcome(relation=relation, before=hypothesis, after=hypothesis,
                              decision=decision)
        current = hypothesis
        if decision.target == current.status:
            return outcome
        if current.status in HYPOTHESIS_FINAL and not allow_retest:
            outcome.blocked = True  # C11: only a new link or the user moves it back
            return outcome
        if current.status != "testing":
            reason = trigger if decision.target != "testing" else f"{trigger}; {decision.reason}"
            current = self._set_hypothesis_status(connection, now, current, "testing", "rule",
                                                  reason)
            outcome.changes.append((outcome.before.status, "testing", "rule", reason))
        if decision.target != "testing":
            current = self._set_hypothesis_status(connection, now, current, decision.target,
                                                  "rule", decision.reason)
            outcome.changes.append(("testing", decision.target, "rule", decision.reason))
        outcome.after = current
        return outcome

    def _require_investigating(self, connection: sqlite3.Connection, incident_id: str) -> None:
        incident = self._load(connection, "incident", incident_id)
        if incident.status != "investigating":
            raise InvalidTransition(
                f"incident {incident.id} is {incident.status}; observations, hypotheses and "
                "evidence links change only while it is investigating"
            )

    def _check_can_support(
        self, connection: sqlite3.Connection, hypothesis: Hypothesis, actor: str,
        reason: str | None,
    ) -> None:
        """Invariants 4 and 5 (with C9, C10) for ``-> supported``."""
        links = self._live_links_to(connection, hypothesis.id)
        if any(link.relation == "contradicts" for link in links):
            raise InvariantViolation(
                "the hypothesis has a contradicting relation that is not refuted (invariant 4)"
            )
        tool_evidence = [
            evidence
            for evidence in self._supporting_evidence(connection, hypothesis, links)
            if evidence.source_type == "tool_result"
        ]
        if actor == "user" and not (isinstance(reason, str) and reason.strip()):
            raise InvariantViolation("a user confirmation needs a reason (C9)")
        if hypothesis.origin == "memory":
            if not any(self._is_new_check(connection, hypothesis, ev) for ev in tool_evidence):
                raise InvariantViolation(
                    "a hypothesis from memory needs a new check in this incident: supporting "
                    "evidence from a tool result of this incident's action, obtained after the "
                    "hypothesis was created (invariant 5, C10)"
                )
            return
        if not tool_evidence and actor != "user":
            raise InvariantViolation(
                "a supported hypothesis needs supporting evidence from a tool result or a user "
                "confirmation (invariant 4)"
            )

    def _supporting_evidence(
        self, connection: sqlite3.Connection, hypothesis: Hypothesis,
        links: list[MemoryRelation],
    ) -> list[Evidence]:
        evidence = []
        for link in links:
            if link.relation != "supports" or link.src_type != "evidence":
                continue  # similar_to and other relations never support (invariant 2)
            item = self._load(connection, "evidence", link.src_id)
            if item.incident_id == hypothesis.incident_id:
                evidence.append(item)
        return evidence

    def _is_new_check(
        self, connection: sqlite3.Connection, hypothesis: Hypothesis, evidence: Evidence
    ) -> bool:
        """C10: the tool result came from an action of this incident after the hypothesis."""
        result = self._load(connection, "tool_result", evidence.source_ref)
        action = connection.execute(
            "SELECT 1 FROM diagnostic_actions WHERE tool_result_id = ? AND incident_id = ?",
            (result.id, hypothesis.incident_id),
        ).fetchone()
        return action is not None and _later(result.created_at, hypothesis.created_at)

    def _check_can_retest(
        self, connection: sqlite3.Connection, hypothesis: Hypothesis, actor: str
    ) -> None:
        """C11: back to ``testing`` only by the user or by a rule with new evidence."""
        if actor == "user":
            return
        new_links = [
            link for link in self._live_links_to(connection, hypothesis.id)
            if _later(link.created_at, hypothesis.updated_at)
        ]
        if not new_links:
            raise InvariantViolation(
                "a rule may return a hypothesis to testing only after new evidence "
                "(a supports/contradicts relation created after its last status change, C11)"
            )

    def _check_not_root_cause(self, connection: sqlite3.Connection, hypothesis: Hypothesis) -> None:
        row = connection.execute(
            "SELECT id FROM incidents WHERE root_cause_hypothesis_id = ?", (hypothesis.id,)
        ).fetchone()
        if row is not None:
            raise InvariantViolation(
                f"the hypothesis is the root cause of {row['id']}; reopen the incident first (C14)"
            )

    def _live_links_to(self, connection: sqlite3.Connection, hypothesis_id: str) -> list[MemoryRelation]:
        rows = connection.execute(
            "SELECT * FROM memory_relations WHERE dst_type = 'hypothesis' AND dst_id = ? "
            "AND relation IN ('supports', 'contradicts') AND status != 'refuted'",
            (hypothesis_id,),
        ).fetchall()
        return [MemoryRelation.from_row(row) for row in rows]

    # --- diagnostic actions and tool results --------------------------------------

    def plan_action(
        self,
        incident_id: str,
        kind: str,
        tool_name: str,
        actor: str,
        parameters: dict[str, Any] | None = None,
        hypothesis_id: str | None = None,
        reason: str | None = None,
    ) -> DiagnosticAction:
        """Plan a check. ``tool_name`` must be in the Tool Registry; ``read_check``
        needs a read tool and ``action`` a non-read tool (none exist in v1)."""
        check_create("diagnostic_action", actor)
        metadata = get_tool_metadata(tool_name) if isinstance(tool_name, str) else None
        if metadata is None:
            raise ValueError(f"tool {tool_name!r} is not in the Tool Registry")
        if (kind == "read_check") != (metadata.get("operation") == "read"):
            raise ValueError(f"tool {tool_name!r} does not match action kind {kind!r}")
        with self._write() as (connection, now):
            self._load(connection, "incident", incident_id)
            if hypothesis_id is not None:
                hypothesis = self._load(connection, "hypothesis", hypothesis_id)
                if hypothesis.incident_id != incident_id:
                    raise InvariantViolation("the hypothesis belongs to another incident")
            action = DiagnosticAction(
                id=new_id("diagnostic_action"),
                incident_id=incident_id,
                hypothesis_id=hypothesis_id,
                kind=kind,
                tool_name=tool_name,
                parameters=self.sanitizer({} if parameters is None else parameters),
                initiator=ACTION_INITIATOR_BY_ACTOR[actor],
                approval="not_required" if kind == "read_check" else "pending",
                status="planned",
            )
            action = self._insert(connection, action)
            self._event(connection, "diagnostic_action", action.id, "created", actor, now,
                        new="planned", reason=reason)
        return action

    def change_action_status(
        self,
        action_id: str,
        new_status: str,
        actor: str,
        reason: str | None = None,
        tool_result_id: str | None = None,
    ) -> DiagnosticAction:
        """Move an action through ``planned -> running -> succeeded | failed``.

        ``succeeded`` means the tool ran, not that the problem is solved; it
        needs the stored tool result of this run.
        """
        with self._write() as (connection, now):
            action = self._load(connection, "diagnostic_action", action_id)
            check_transition("diagnostic_action", "status", action.status, new_status, actor)
            changes: dict[str, Any] = {"status": new_status}
            if new_status == "running":
                if action.approval not in ("not_required", "approved"):
                    raise InvariantViolation(
                        f"the action cannot run with approval {action.approval!r}"
                    )
                changes["started_at"] = now
            else:
                changes["finished_at"] = now
            if new_status == "succeeded" and tool_result_id is None:
                raise InvariantViolation("a succeeded action needs its tool result")
            if tool_result_id is not None:
                if new_status not in ("succeeded", "failed"):
                    raise InvariantViolation("a tool result is attached when the run finishes")
                result = self._load(connection, "tool_result", tool_result_id)
                if result.tool_name != action.tool_name:
                    raise InvariantViolation("the tool result comes from another tool")
                used = connection.execute(
                    "SELECT id FROM diagnostic_actions WHERE tool_result_id = ?", (result.id,)
                ).fetchone()
                if used is not None:
                    raise InvariantViolation(f"the tool result already belongs to {used['id']}")
                changes["tool_result_id"] = result.id
            updated = self._update(connection, action, changes)
            self._event(connection, "diagnostic_action", action.id, "status_changed", actor, now,
                        old=action.status, new=new_status, reason=reason)
        return updated

    def change_action_approval(
        self, action_id: str, new_approval: str, actor: str, reason: str | None = None
    ) -> DiagnosticAction:
        """Approve or reject a pending action; only the user may do this (C8)."""
        with self._write() as (connection, now):
            action = self._load(connection, "diagnostic_action", action_id)
            check_transition("diagnostic_action", "approval", action.approval, new_approval, actor)
            updated = self._update(connection, action, {"approval": new_approval})
            self._event(connection, "diagnostic_action", action.id, "status_changed", actor, now,
                        old=f"approval:{action.approval}", new=f"approval:{new_approval}",
                        reason=reason)
        return updated

    def record_tool_result(
        self,
        tool_result: dict[str, Any],
        actor: str,
        parameters: dict[str, Any] | None = None,
    ) -> StoredToolResult:
        """Store a ToolResult (D4). Only the deterministic Tool Layer (``rule``) records
        tool output: neither the LLM nor the user may supply it.

        ``data``, ``error`` and ``parameters`` are sanitized first; the size limit
        (C13) applies to the sanitized payload."""
        check_create("tool_result", actor)
        if not isinstance(tool_result, dict):
            raise ValueError("tool_result must be a ToolResult mapping")
        missing = {"tool", "status", "data", "error"} - set(tool_result)
        if missing:
            raise ValueError(f"tool_result is missing keys: {', '.join(sorted(missing))}")
        with self._write() as (connection, now):
            stored = StoredToolResult(
                id=new_id("tool_result"),
                tool_name=tool_result["tool"],
                status=tool_result["status"],
                parameters=self.sanitizer({} if parameters is None else parameters),
                payload=_limit_payload(self.sanitizer(tool_result["data"])),
                error=self.sanitizer(tool_result["error"]),
                created_at=now,
            )
            stored = self._insert(connection, stored)
            self._event(connection, "tool_result", stored.id, "created", actor, now,
                        new=stored.status)
        return stored

    # --- evidence and relations ---------------------------------------------------

    def add_evidence(
        self,
        incident_id: str,
        summary: str,
        source_type: str,
        quality: str,
        actor: str,
        source_ref: str | None = None,
    ) -> Evidence:
        """Record evidence; ``assessed_by`` is the actor that assessed it.

        Evidence from a tool result needs that result to be attached to a
        diagnostic action of the same incident (provenance; C10 relies on it)."""
        check_create("evidence", actor)
        with self._write() as (connection, now):
            self._load(connection, "incident", incident_id)
            evidence = Evidence(
                id=new_id("evidence"),
                incident_id=incident_id,
                summary=summary,
                source_type=source_type,
                source_ref=source_ref,
                quality=quality,
                assessed_by=actor,
                created_at=now,
            )
            if source_type == "tool_result":
                self._load(connection, "tool_result", source_ref)
                action = connection.execute(
                    "SELECT 1 FROM diagnostic_actions WHERE tool_result_id = ? AND incident_id = ?",
                    (source_ref, incident_id),
                ).fetchone()
                if action is None:
                    raise InvariantViolation(
                        "the tool result does not come from a diagnostic action of this incident"
                    )
            elif source_type == "observation":
                observation = self._load(connection, "observation", source_ref)
                if observation.incident_id != incident_id:
                    raise InvariantViolation("the observation belongs to another incident")
            evidence = self._insert(connection, evidence)
            self._event(connection, "evidence", evidence.id, "created", actor, now)
        return evidence

    def link(
        self,
        src_type: str,
        src_id: str,
        relation: str,
        relation_class: str,
        dst_type: str,
        dst_id: str,
        actor: str,
        status: str = "asserted",
        basis_evidence_id: str | None = None,
        reason: str | None = None,
    ) -> MemoryRelation:
        """Create a relation. The LLM may only assert; ``verified`` at creation needs a
        rule or the user and, for causal relations, a basis evidence (invariant 1)."""
        check_create("memory_relation", actor)
        if status not in ("asserted", "verified"):
            raise InvalidTransition("a new relation is asserted or verified")
        if status != "asserted" and actor == "llm":
            raise ActorNotAllowed("the LLM may only assert relations (invariant 3)")
        if relation == "similar_to" and relation_class != "associative":
            raise InvariantViolation("similar_to is always associative (invariant 2)")
        if relation in EVIDENTIAL_RELATIONS and relation_class != "evidential":
            raise InvariantViolation(f"{relation} is always an evidential relation (C15)")
        with self._write() as (connection, now):
            return self._insert_relation(connection, now, src_type, src_id, relation,
                                         relation_class, dst_type, dst_id, actor, status,
                                         basis_evidence_id, reason)

    def _insert_relation(
        self, connection: sqlite3.Connection, now: str, src_type: str, src_id: str,
        relation: str, relation_class: str, dst_type: str, dst_id: str, actor: str,
        status: str, basis_evidence_id: str | None, reason: str | None,
        override: bool = False,
    ) -> MemoryRelation:
        """Write a relation with its ``linked`` event. Every evidence -> hypothesis
        supports / contradicts link, from ``link_evidence`` or ``link``, passes the
        consistency guard here; only ``override`` (set by ``link_evidence`` for the
        user) lets an inconsistent one through."""
        relation_record = MemoryRelation(
            id=new_id("memory_relation"),
            src_type=src_type,
            src_id=src_id,
            relation=relation,
            relation_class=relation_class,
            dst_type=dst_type,
            dst_id=dst_id,
            status=status,
            basis_evidence_id=basis_evidence_id,
            created_by=actor,
            created_at=now,
        )
        if (src_type, src_id) == (dst_type, dst_id):
            raise InvariantViolation("a relation needs two different records")
        source = self._load(connection, src_type, src_id)
        target = self._load(connection, dst_type, dst_id)
        if (relation in EVIDENTIAL_RELATIONS and (src_type, dst_type) == ("evidence", "hypothesis")
                and not override):
            consistency = self._link_consistency(connection, source, relation, target)
            if consistency.result == INCONSISTENT:
                raise InconsistentLink(
                    f"{src_id} {relation} {dst_id} contradicts the stored evidence: "
                    f"{consistency.reason}. Only the user can make this link, with an "
                    "override and a reason"
                )
        if basis_evidence_id is not None:
            self._load(connection, "evidence", basis_evidence_id)
        _check_causal_basis(relation_record)
        relation_record = self._insert(connection, relation_record)
        self._event(connection, "memory_relation", relation_record.id, "linked", actor, now,
                    new=status, reason=reason)
        return relation_record

    def change_relation_status(
        self,
        relation_id: str,
        new_status: str,
        actor: str,
        reason: str | None = None,
        basis_evidence_id: str | None = None,
    ) -> MemoryRelation:
        with self._write() as (connection, now):
            relation = self._load(connection, "memory_relation", relation_id)
            return self._set_relation_status(connection, now, relation, new_status, actor,
                                             reason, basis_evidence_id)

    def _set_relation_status(
        self, connection: sqlite3.Connection, now: str, relation: MemoryRelation,
        new_status: str, actor: str, reason: str | None,
        basis_evidence_id: str | None = None,
    ) -> MemoryRelation:
        check_transition("memory_relation", "status", relation.status, new_status, actor)
        changes: dict[str, Any] = {"status": new_status}
        if basis_evidence_id is not None:
            self._load(connection, "evidence", basis_evidence_id)
            changes["basis_evidence_id"] = basis_evidence_id
        candidate = MemoryRelation(**{**relation.__dict__, **changes})
        _check_causal_basis(candidate)
        updated = self._update(connection, relation, changes)
        self._event(connection, "memory_relation", relation.id, "status_changed", actor, now,
                    old=relation.status, new=new_status, reason=reason)
        return updated

    # --- knowledge (long-term memory) ---------------------------------------------

    def create_knowledge(
        self,
        kind: str,
        statement: str,
        actor: str,
        status: str = "unverified",
        symptom_signature: dict[str, Any] | None = None,
        verification_procedure: list[Any] | None = None,
        scope: dict[str, Any] | None = None,
        source_incident_ids: list[str] | None = None,
        reason: str | None = None,
    ) -> Knowledge:
        check_create("knowledge", actor)
        if status == "deprecated":
            raise InvalidTransition("new knowledge cannot be deprecated")
        with self._write() as (connection, now):
            knowledge = Knowledge(
                id=new_id("knowledge"),
                kind=kind,
                statement=statement,
                status=status,
                symptom_signature={} if symptom_signature is None else symptom_signature,
                verification_procedure=[] if verification_procedure is None else verification_procedure,
                scope={} if scope is None else scope,
                source_incident_ids=[] if source_incident_ids is None else source_incident_ids,
                created_at=now,
                updated_at=now,
            )
            for incident_id in knowledge.source_incident_ids:
                self._load(connection, "incident", incident_id)
            knowledge = self._insert(connection, knowledge)
            self._event(connection, "knowledge", knowledge.id, "created", actor, now,
                        new=status, reason=reason)
        return knowledge

    def change_knowledge_status(
        self,
        knowledge_id: str,
        new_status: str,
        actor: str,
        reason: str | None = None,
        superseded_by: str | None = None,
    ) -> Knowledge:
        with self._write() as (connection, now):
            knowledge = self._load(connection, "knowledge", knowledge_id)
            check_transition("knowledge", "status", knowledge.status, new_status, actor)
            changes: dict[str, Any] = {"status": new_status, "updated_at": now}
            if superseded_by is not None:
                if new_status != "deprecated":
                    raise InvariantViolation("superseded_by is set only when deprecating")
                if superseded_by == knowledge.id:
                    raise InvariantViolation("knowledge cannot supersede itself")
                self._load(connection, "knowledge", superseded_by)
                changes["superseded_by"] = superseded_by
            updated = self._update(connection, knowledge, changes)
            self._event(connection, "knowledge", knowledge.id, "status_changed", actor, now,
                        old=knowledge.status, new=new_status, reason=reason)
        return updated

    def list_recommendable_knowledge(self) -> list[Knowledge]:
        """Knowledge that retrieval may offer as a candidate: ``verified`` and
        ``unverified`` (invariant 6, C4). ``failed`` is only a warning and
        ``deprecated`` is skipped entirely. Candidates still become hypotheses
        that must be re-verified."""
        return self._query(
            Knowledge, "SELECT * FROM knowledge WHERE status IN ('verified', 'unverified')"
        )

    def list_knowledge_warnings(self) -> list[Knowledge]:
        """``failed`` knowledge, offered only as a warning that it did not work
        (invariant 6). ``deprecated`` knowledge is not returned here either (C4)."""
        return self._query(Knowledge, "SELECT * FROM knowledge WHERE status = 'failed'")

    # --- reading ------------------------------------------------------------------

    def get(self, entity_type: str, record_id: str):
        """Return one record by type and id, or raise ``NotFound``."""
        with self._read() as connection:
            return self._load(connection, entity_type, record_id)

    def list_incidents(self, status: str | None = None) -> list[Incident]:
        if status is None:
            return self._query(Incident, "SELECT * FROM incidents")
        return self._query(Incident, "SELECT * FROM incidents WHERE status = ?", (status,))

    def list_for_incident(self, entity_type: str, incident_id: str) -> list:
        if entity_type not in ("observation", "hypothesis", "diagnostic_action", "evidence"):
            raise ValueError(f"{entity_type!r} records are not stored per incident")
        table, model = TABLES[entity_type]
        return self._query(model, f"SELECT * FROM {table} WHERE incident_id = ?", (incident_id,))

    def list_relations(self, entity_type: str, entity_id: str) -> list[MemoryRelation]:
        """Relations in which the record is the source or the destination."""
        return self._query(
            MemoryRelation,
            "SELECT * FROM memory_relations WHERE (src_type = ? AND src_id = ?) "
            "OR (dst_type = ? AND dst_id = ?)",
            (entity_type, entity_id, entity_type, entity_id),
        )

    def relation_reasons(self, relation_ids: list[str]) -> dict[str, dict[str, str | None]]:
        """Why each relation was made and, if it was refuted, why (M4.1, L3).

        The reasons live in ``memory_events`` (``linked`` / ``status_changed ->
        refuted``), not in the relation row: the journal keeps both, so no schema
        change is needed (decision Q3). Returns ``{id: {"why": ..., "refuted": ...}}``.
        """
        reasons: dict[str, dict[str, str | None]] = {
            relation_id: {"why": None, "refuted": None} for relation_id in relation_ids}
        if not relation_ids:
            return reasons
        marks = ", ".join("?" for _ in relation_ids)
        with self._read() as connection:
            rows = connection.execute(
                "SELECT entity_id, event, new_value, reason FROM memory_events "
                f"WHERE entity_type = 'memory_relation' AND entity_id IN ({marks}) "
                "ORDER BY rowid", tuple(relation_ids)).fetchall()
        for row in rows:
            if row["event"] == "linked":
                reasons[row["entity_id"]]["why"] = row["reason"]
            elif row["event"] == "status_changed" and row["new_value"] == "refuted":
                reasons[row["entity_id"]]["refuted"] = row["reason"]
        return reasons

    def list_events(
        self, entity_type: str | None = None, entity_id: str | None = None
    ) -> list[MemoryEvent]:
        """Journal entries in the order they were written."""
        sql, params = "SELECT * FROM memory_events", []
        conditions = []
        if entity_type is not None:
            conditions.append("entity_type = ?")
            params.append(entity_type)
        if entity_id is not None:
            conditions.append("entity_id = ?")
            params.append(entity_id)
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        return self._query(MemoryEvent, sql, tuple(params))

    def list_incident_events(self, incident_id: str) -> list[MemoryEvent]:
        """The incident's journal together with the events of every record linked to it.

        Linked records: its observations, hypotheses, diagnostic actions,
        evidence, the tool results of its actions, and the relations touching
        any of these. Events come in chronological order (time, then write order).
        """
        with self._read() as connection:
            incident = self._load(connection, "incident", incident_id)
            ids = {incident.id}
            for table in ("observations", "hypotheses", "diagnostic_actions", "evidence"):
                ids.update(row[0] for row in connection.execute(
                    f"SELECT id FROM {table} WHERE incident_id = ?", (incident.id,)))
            ids.update(row[0] for row in connection.execute(
                "SELECT tool_result_id FROM diagnostic_actions "
                "WHERE incident_id = ? AND tool_result_id IS NOT NULL", (incident.id,)))
            relations = connection.execute(
                "SELECT id, src_id, dst_id FROM memory_relations").fetchall()
            ids.update(row["id"] for row in relations
                       if row["src_id"] in ids or row["dst_id"] in ids)
            rows = connection.execute(
                "SELECT rowid AS position, * FROM memory_events ORDER BY rowid").fetchall()
        events = [
            (parse_utc(row["at"]), row["position"], MemoryEvent.from_row(row))
            for row in rows if row["entity_id"] in ids
        ]
        events.sort(key=lambda item: (item[0], item[1]))
        return [event for _, _, event in events]

    def resolve_incident_id(self, reference: str, min_prefix: int = 8) -> str:
        """Return the full incident id for a full id or a unique prefix (see ``resolve_id``)."""
        return self.resolve_id("incident", reference, min_prefix)

    def resolve_id(self, entity_type: str, reference: str, min_prefix: int = 8) -> str:
        """Return the full id for a full id or a unique prefix.

        The prefix is the hex part after the type prefix (``inc_``, ``hyp_``,
        ``ev_``, ``rel_``; the type prefix itself is optional) and needs at
        least ``min_prefix`` characters. An ambiguous prefix raises
        ``ValueError`` listing the matches.
        """
        if entity_type not in ID_PREFIXES:
            raise ValueError(f"ids of {entity_type!r} records cannot be resolved by prefix")
        label = entity_type.replace("memory_", "")
        type_prefix = ID_PREFIXES[entity_type]
        if not isinstance(reference, str) or not reference.strip():
            raise ValueError(f"an {label} id or prefix is required" if label[0] in "aeiou"
                             else f"a {label} id or prefix is required")
        reference = reference.strip()
        prefix = reference if reference.startswith(type_prefix) else type_prefix + reference
        if len(prefix) - len(type_prefix) < min_prefix:
            raise ValueError(
                f"{label} id prefix {reference!r} is too short; use at least {min_prefix} "
                f"characters after {type_prefix!r}"
            )
        table = TABLES[entity_type][0]
        with self._read() as connection:
            matches = [row[0] for row in connection.execute(
                f"SELECT id FROM {table} WHERE substr(id, 1, ?) = ? ORDER BY rowid",
                (len(prefix), prefix),
            )]
        if not matches:
            raise NotFound(f"no {label} matches {reference!r}")
        if len(matches) > 1:
            raise ValueError(
                f"{label} id prefix {reference!r} is ambiguous; it matches: " + ", ".join(matches)
            )
        return matches[0]

    # --- incident chat and LLM proposals (M5) -------------------------------------

    def add_message(self, incident_id: str, content: str, actor: str = "user") -> IncidentMessage:
        """Store what the user wrote in an incident chat (before the model is asked)."""
        if actor != "user":
            raise ActorNotAllowed("only the user writes user messages")
        check_create("incident_message", actor)
        with self._write() as (connection, now):
            self._load(connection, "incident", incident_id)
            return self._insert(connection, IncidentMessage(
                id=new_id("incident_message"), incident_id=incident_id, role="user",
                content=_required_text(content, "message"), created_at=now))

    def record_turn(
        self, incident_id: str, content: str, model: str, parse_status: str,
        usage: dict[str, Any] | None, drafts: list["proposal_rules.ProposalDraft"],
    ) -> tuple[IncidentMessage, list[LLMProposal]]:
        """Store JULI's answer and its proposals in one transaction (section 8, R-Streamlit).

        Valid proposals are ``pending``; the others are ``rejected`` by a rule at
        once, with their error codes. A link proposal also gets what the consistency
        guard says about it now."""
        check_create("incident_message", "llm")
        check_create("llm_proposal", "llm")
        with self._write() as (connection, now):
            self._load(connection, "incident", incident_id)
            message = self._insert(connection, IncidentMessage(
                id=new_id("incident_message"), incident_id=incident_id, role="assistant",
                content=content, created_at=now, model=model, parse_status=parse_status,
                usage=usage))
            stored = []
            for draft in drafts:
                consistency = None
                if draft.kind == "link" and draft.validation == "valid":
                    consistency = self._proposal_consistency(connection, draft.payload)
                valid = draft.validation == "valid"
                stored.append(self._insert(connection, LLMProposal(
                    id=new_id("llm_proposal"), incident_id=incident_id, message_id=message.id,
                    kind=draft.kind, payload=draft.payload, rationale=draft.rationale,
                    validation=draft.validation,
                    validation_errors=(draft.errors + draft.warnings) or None,
                    consistency=consistency.result if consistency else None,
                    consistency_reason=consistency.reason if consistency else None,
                    status="pending" if valid else "rejected",
                    decided_by=None if valid else "rule",
                    decision_reason=None if valid else _errors_text(draft.errors),
                    decided_at=None if valid else now,
                    model=model, created_at=now)))
        return message, stored

    def accept_proposal(
        self, proposal_id: str, actor: str, reason: str | None = None,
    ) -> "ProposalOutcome":
        """The user accepts a pending proposal (section 6); the record is made now.

        Validation and the consistency guard run again first: if the incident
        changed so that the proposal no longer fits, a rule rejects it as
        ``stale: ...`` and nothing else is written. An ``inconsistent`` link cannot
        be accepted; a ``not_checkable`` one needs the user's ``reason``. A check
        runs its read tool only now (P2); the action's reason names the proposal,
        so accepting again after a failure does not run the tool twice (K7)."""
        if actor != "user":
            raise ActorNotAllowed("only the user accepts a proposal")
        with self._write() as (connection, now):
            proposal = self._pending_proposal(connection, proposal_id)
            stale = self._stale(connection, proposal)
            if stale is not None:
                return ProposalOutcome(self._decide(connection, now, proposal, "rejected",
                                                    "rule", f"stale: {stale}"))
            note = reason.strip() if isinstance(reason, str) and reason.strip() else None
            if proposal.kind == "hypothesis":
                check_create("hypothesis", "llm")
                hypothesis = self._propose(
                    connection, now, proposal.incident_id, proposal.payload["statement"], "llm",
                    None, f"proposal {proposal.id} accepted by user",
                    proposal.payload.get("claim"))
                decided = self._decide(connection, now, proposal, "accepted", "user",
                                       note or "accepted by user", "hypothesis", hypothesis.id)
                return ProposalOutcome(decided, record=hypothesis)
            if proposal.kind == "link":
                payload = proposal.payload
                consistency = self._proposal_consistency(connection, payload)
                if consistency.result == INCONSISTENT:
                    raise InconsistentLink(f"the proposed link contradicts the stored evidence: "
                                           f"{consistency.reason}; it can only be rejected")
                if consistency.result != "consistent" and note is None:
                    raise ValueError("this link cannot be checked against the evidence "
                                     f"({consistency.reason}); say why you agree")
                why = consistency.reason if consistency.result == "consistent" else note
                outcome = self._link_evidence(
                    connection, now, payload["evidence_id"], payload["relation"],
                    payload["hypothesis_id"], "user",
                    f"accepted LLM proposal {proposal.id}: {why}", override=False)
                decided = self._decide(connection, now, proposal, "accepted", "user",
                                       note or consistency.reason, "memory_relation",
                                       outcome.relation.id)
                return ProposalOutcome(decided, record=outcome.relation, rules=outcome)
        # a check: the tool runs outside a transaction (run_read_check writes step by step)
        return self._accept_check(proposal, reason)

    def _accept_check(self, proposal: LLMProposal, reason: str | None) -> "ProposalOutcome":
        from app.memory.diagnostics import run_read_check

        marker = f"proposal {proposal.id}"
        with self._read() as connection:
            row = connection.execute(
                "SELECT entity_id FROM memory_events WHERE entity_type = 'diagnostic_action' "
                "AND event = 'created' AND reason = ? ORDER BY rowid LIMIT 1", (marker,)
            ).fetchone()
        check = None
        if row is not None:
            action = self.get("diagnostic_action", row["entity_id"])
        else:
            payload = proposal.payload
            check = run_read_check(self, proposal.incident_id, payload["tool"],
                                   payload.get("parameters") or {},
                                   hypothesis_id=payload.get("hypothesis_id"),
                                   initiator="llm", reason=marker)
            action = check.action
        note = reason.strip() if isinstance(reason, str) and reason.strip() else None
        with self._write() as (connection, now):
            current = self._load(connection, "llm_proposal", proposal.id)
            if current.status != "pending":  # e.g. the incident was closed meanwhile
                return ProposalOutcome(current, record=action, check=check)
            decided = self._decide(connection, now, current, "accepted", "user",
                                   note or "accepted by user", "diagnostic_action", action.id)
        return ProposalOutcome(decided, record=action, check=check)

    def reject_proposal(self, proposal_id: str, actor: str, reason: str) -> LLMProposal:
        """The user rejects a pending proposal, saying why."""
        if actor != "user":
            raise ActorNotAllowed("only the user rejects a proposal (rules reject on their own)")
        reason = _required_text(reason, "reason")
        with self._write() as (connection, now):
            proposal = self._pending_proposal(connection, proposal_id)
            return self._decide(connection, now, proposal, "rejected", "user", reason)

    def list_messages(self, incident_id: str, last: int | None = None) -> list[IncidentMessage]:
        """The chat of an incident, oldest first; ``last`` keeps only the newest ones."""
        messages = self._query(IncidentMessage, "SELECT * FROM incident_messages "
                               "WHERE incident_id = ?", (incident_id,))
        return messages[-last:] if last else messages

    def list_proposals(self, incident_id: str | None = None, status: str | None = None,
                       message_id: str | None = None) -> list[LLMProposal]:
        conditions, params = [], []
        for column, value in (("incident_id", incident_id), ("status", status),
                              ("message_id", message_id)):
            if value is not None:
                conditions.append(f"{column} = ?")
                params.append(value)
        where = " WHERE " + " AND ".join(conditions) if conditions else ""
        return self._query(LLMProposal, "SELECT * FROM llm_proposals" + where, tuple(params))

    def proposal_stats(self, incident_id: str | None = None) -> dict[str, Any]:
        """Counts for the thesis (section 7.1): turns, parse results, proposals by
        kind / validation / status / consistency, shares and the median latency.

        Over all incidents, those opened by mistake are left out and only counted
        (``excluded_mistakes``). Asked about one such incident, its own numbers are given
        with ``opened_by_mistake``."""
        mistaken = {item.id for item in self.list_incidents() if item.opened_by_mistake}
        left_out = set() if incident_id else mistaken
        messages = [m for m in (self.list_messages(incident_id) if incident_id else
                                self._query(IncidentMessage, "SELECT * FROM incident_messages"))
                    if m.role == "assistant" and m.incident_id not in left_out]
        proposals = [p for p in self.list_proposals(incident_id)
                     if p.incident_id not in left_out]
        latencies = sorted(m.usage["latency_ms"] for m in messages
                           if m.usage and isinstance(m.usage.get("latency_ms"), (int, float)))
        valid = [p for p in proposals if p.validation == "valid"]
        return {
            "turns": len(messages),
            "parse_status": _count(m.parse_status for m in messages),
            "proposals": len(proposals),
            "by_kind": _count(p.kind for p in proposals),
            "validation": _count(p.validation for p in proposals),
            "status": _count(p.status for p in proposals),
            "consistency": _count(p.consistency for p in proposals if p.consistency),
            "valid_share": _share(len(valid), len(proposals)),
            "accepted_share_of_valid": _share(
                sum(p.status == "accepted" for p in valid), len(valid)),
            "inconsistent": sum(p.consistency == INCONSISTENT for p in proposals),
            "median_latency_ms": _median(latencies),
            "excluded_mistakes": len(left_out),
            "opened_by_mistake": incident_id in mistaken,
        }

    def _pending_proposal(self, connection: sqlite3.Connection, proposal_id: str) -> LLMProposal:
        proposal = self._load(connection, "llm_proposal", proposal_id)
        if proposal.status != "pending":
            raise ProposalDecided(f"proposal {proposal.id} is already decided: {proposal.status}"
                                  f" by {proposal.decided_by}")
        return proposal

    def _stale(self, connection: sqlite3.Connection, proposal: LLMProposal) -> str | None:
        """Why the proposal no longer fits the incident, or ``None``."""
        incident = self._load(connection, "incident", proposal.incident_id)
        hypotheses = self._query_in(connection, Hypothesis, "SELECT * FROM hypotheses "
                                    "WHERE incident_id = ?", (incident.id,))
        if proposal.kind == "link":
            evidence_id = proposal.payload.get("evidence_id")
            try:
                self._load(connection, "evidence", evidence_id)
            except NotFound:
                return f"evidence {evidence_id} is gone"
        links = [(row["src_id"], row["dst_id"]) for row in connection.execute(
            "SELECT r.src_id, r.dst_id FROM memory_relations r JOIN hypotheses h "
            "ON h.id = r.dst_id WHERE r.src_type = 'evidence' AND r.dst_type = 'hypothesis' "
            "AND r.relation IN ('supports', 'contradicts') AND r.status != 'refuted' "
            "AND h.incident_id = ?", (incident.id,))]
        aliases = proposal_rules.AliasMap()
        for item in hypotheses:
            aliases.add("H", item.id)
        state = proposal_rules.incident_state(incident.status, hypotheses, links, aliases)
        errors = proposal_rules.validate_payload(proposal.kind, dict(proposal.payload), state,
                                                 aliases)
        return _errors_text(errors) if errors else None

    def _proposal_consistency(self, connection: sqlite3.Connection,
                              payload: dict[str, Any]) -> LinkConsistency:
        evidence = self._load(connection, "evidence", payload["evidence_id"])
        hypothesis = self._load(connection, "hypothesis", payload["hypothesis_id"])
        return self._link_consistency(connection, evidence, payload["relation"], hypothesis)

    def _decide(
        self, connection: sqlite3.Connection, now: str, proposal: LLMProposal, status: str,
        actor: str, reason: str, result_type: str | None = None, result_id: str | None = None,
    ) -> LLMProposal:
        """The proposal's one status change; its row is its journal (C16, K1)."""
        check_transition("llm_proposal", "status", proposal.status, status, actor)
        return self._update(connection, proposal, {
            "status": status, "decided_by": actor, "decision_reason": reason,
            "decided_at": now, "result_type": result_type, "result_id": result_id})

    def _expire_pending(self, connection: sqlite3.Connection, now: str, incident_id: str,
                        new_status: str) -> int:
        """When an incident closes, its pending proposals expire in the same transaction."""
        rows = connection.execute("SELECT * FROM llm_proposals WHERE incident_id = ? "
                                  "AND status = 'pending' ORDER BY rowid",
                                  (incident_id,)).fetchall()
        for row in rows:
            self._decide(connection, now, LLMProposal.from_row(row), "expired", "rule",
                         f"incident closed ({new_status})")
        return len(rows)

    def _query_in(self, connection: sqlite3.Connection, model, sql: str,
                  params: tuple = ()) -> list:
        return [model.from_row(row) for row in
                connection.execute(sql + " ORDER BY rowid", params).fetchall()]

    # --- internals ----------------------------------------------------------------

    @contextmanager
    def _write(self) -> Iterator[tuple[sqlite3.Connection, str]]:
        connection = self._open()
        try:
            connection.execute("BEGIN IMMEDIATE")
            try:
                yield connection, self._clock()
                connection.execute("COMMIT")
            except BaseException:
                connection.execute("ROLLBACK")
                raise
        finally:
            connection.close()

    @contextmanager
    def _read(self) -> Iterator[sqlite3.Connection]:
        connection = self._open()
        try:
            yield connection
        finally:
            connection.close()

    def _open(self) -> sqlite3.Connection:
        connection = self._connect()
        try:
            connection.row_factory = db_driver.row_factory(connection)
            connection.isolation_level = None
            if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
                raise RuntimeError("memory connections must enforce foreign keys")
            version = connection.execute("PRAGMA user_version").fetchone()[0]
            if version < MEMORY_SCHEMA_VERSION:
                raise RuntimeError(
                    f"memory tables need schema version {MEMORY_SCHEMA_VERSION}, found {version}; "
                    "run ensure_schema() first"
                )
        except BaseException:
            connection.close()
            raise
        return connection

    def _query(self, model, sql: str, params: tuple = ()) -> list:
        with self._read() as connection:
            rows = connection.execute(sql + " ORDER BY rowid", params).fetchall()
        return [model.from_row(row) for row in rows]

    def _load(self, connection: sqlite3.Connection, entity_type: str, record_id: object):
        if entity_type not in TABLES:
            raise ValueError(f"unknown entity type: {entity_type!r}")
        table, model = TABLES[entity_type]
        row = connection.execute(f"SELECT * FROM {table} WHERE id = ?", (record_id,)).fetchone()
        if row is None:
            raise NotFound(f"{entity_type} {record_id!r} does not exist")
        return model.from_row(row)

    def _require_snapshot(self, connection: sqlite3.Connection, source_ref: str | None) -> None:
        try:
            snapshot_id = int(source_ref)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            raise ValueError(f"snapshot source_ref must be a snapshot id; got {source_ref!r}") from None
        row = connection.execute(
            "SELECT 1 FROM system_snapshots WHERE id = ?", (snapshot_id,)
        ).fetchone()
        if row is None:
            raise NotFound(f"snapshot {source_ref!r} does not exist")

    def _insert(self, connection: sqlite3.Connection, record):
        """Write a new record, sanitized; return what was written."""
        table = _table_of(record)
        record = replace(record, **self._clean(table, {
            name: getattr(record, name) for name in SANITIZED_FIELDS[table]}))
        values = record.to_row()
        columns = ", ".join(values)
        marks = ", ".join("?" for _ in values)
        connection.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", tuple(values.values()))
        return record

    def _update(self, connection: sqlite3.Connection, record, changes: dict[str, Any]):
        changes = {**changes, **self._clean(_table_of(record), {
            name: value for name, value in changes.items()
            if name in SANITIZED_FIELDS[_table_of(record)]})}  # only the changed fields
        updated = type(record)(**{**record.__dict__, **changes})  # re-validates every field
        values = {name: updated.to_row()[name] for name in changes}
        assignments = ", ".join(f"{name} = ?" for name in values)
        connection.execute(
            f"UPDATE {_table_of(record)} SET {assignments} WHERE id = ?",
            (*values.values(), record.id),
        )
        return updated

    def _clean(self, table: str, values: dict[str, Any]) -> dict[str, Any]:
        """Sanitize free-text / JSON values; ``None`` stays ``None``."""
        cleaned = {name: (None if value is None else self.sanitizer(value))
                   for name, value in values.items()}
        context = cleaned.get("host_context") if table == "incidents" else None
        if isinstance(context, dict) and context.get("hostname") is not None:
            cleaned["host_context"] = {**context, "hostname": HOST_PLACEHOLDER}
        return cleaned

    def _event(
        self,
        connection: sqlite3.Connection,
        entity_type: str,
        entity_id: str,
        event: str,
        actor: str,
        at: str,
        old: str | None = None,
        new: str | None = None,
        reason: str | None = None,
    ) -> None:
        check_actor(actor)
        self._insert(connection, MemoryEvent(
            id=new_id("memory_event"),
            entity_type=entity_type,
            entity_id=entity_id,
            event=event,
            actor=actor,
            at=at,
            old_value=old,
            new_value=new,
            reason=reason,
        ))


@dataclass
class ProposalOutcome:
    """What accepting a proposal did: the decided proposal and the record made
    (``None`` when a rule rejected it as stale)."""

    proposal: LLMProposal
    record: Any = None
    rules: RuleOutcome | None = None  # a link: what the hypothesis rules did
    check: Any = None  # a check: the CheckOutcome when the tool ran now


def _errors_text(errors: list[dict[str, str]]) -> str:
    return "; ".join(f"{item['code']}: {item['message']}" for item in errors)


def _count(values) -> dict[str, int]:
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    return counts


def _share(part: int, whole: int) -> float | None:
    return round(part / whole, 3) if whole else None


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    middle = len(values) // 2
    return float(values[middle]) if len(values) % 2 else (values[middle - 1] + values[middle]) / 2


def _table_of(record) -> str:
    for table, model in TABLES.values():
        if type(record) is model:
            return table
    raise TypeError(f"not a memory record: {type(record).__name__}")


def _check_causal_basis(relation: MemoryRelation) -> None:
    if (
        relation.relation_class == "causal"
        and relation.status == "verified"
        and relation.basis_evidence_id is None
    ):
        raise InvariantViolation("a verified causal relation needs basis_evidence_id (invariant 1)")


def _required_text(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"a non-empty {name} is required")
    return value.strip()


def _later(value: str, reference: str) -> bool:
    moment, base = parse_utc(value), parse_utc(reference)
    return moment is not None and base is not None and moment > base


def _limit_payload(data: Any) -> dict[str, Any] | None:
    """C13: keep payloads up to the limit; replace larger ones with a marked preview."""
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("ToolResult data must be a mapping or None")
    text = dump_json(data)
    size = len(text.encode("utf-8"))
    if size <= PAYLOAD_LIMIT_BYTES:
        return json.loads(text)
    budget = PAYLOAD_LIMIT_BYTES - _PREVIEW_MARGIN_BYTES
    preview = text.encode("utf-8")[:budget].decode("utf-8", errors="ignore")
    return {"truncated": True, "original_size_bytes": size, "preview": preview}
