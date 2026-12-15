"""Read-only access to the memory tables for the Memory Map (D7).

The connection is opened with ``mode=ro`` and ``PRAGMA query_only = ON``: the
Memory Map can never write, migrate or create the database.
"""

from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
import sqlite3

from app.config import get_db_path
from app.core import db_driver
from app.memory.models import (
    DiagnosticAction, Evidence, Hypothesis, Incident, IncidentObservation, Knowledge,
    MemoryEvent, MemoryRelation, StoredToolResult, parse_utc,
)

MEMORY_SCHEMA_VERSION = 4


class MemoryMapError(RuntimeError):
    """The database cannot be read by the Memory Map (missing, too old)."""


@dataclass
class IncidentRecords:
    incident: Incident
    observations: list[IncidentObservation] = field(default_factory=list)
    hypotheses: list[Hypothesis] = field(default_factory=list)
    actions: list[DiagnosticAction] = field(default_factory=list)
    tool_results: list[StoredToolResult] = field(default_factory=list)
    evidence: list[Evidence] = field(default_factory=list)
    relations: list[MemoryRelation] = field(default_factory=list)
    events: list[MemoryEvent] = field(default_factory=list)


def connect_read_only(path: Path | None = None) -> sqlite3.Connection:
    """Open the JULI database read-only; never creates or migrates it."""
    path = Path(path) if path is not None else get_db_path()
    if not path.exists():
        raise MemoryMapError(f"database {path} does not exist")
    try:
        connection = db_driver.connect(path, read_only=True)
    except db_driver.DatabaseAccessError as error:  # key, keyring or encryption mode
        raise MemoryMapError(str(error)) from None
    try:
        connection.row_factory = db_driver.row_factory(connection)
        connection.execute("PRAGMA query_only = ON")
        version = connection.execute("PRAGMA user_version").fetchone()[0]
        if version < MEMORY_SCHEMA_VERSION:
            raise MemoryMapError(f"the memory tables need schema version "
                                 f"{MEMORY_SCHEMA_VERSION}, found {version}")
    except BaseException:
        connection.close()
        raise
    return connection


@dataclass
class IncidentSummary:
    """One row of the incident list (D7)."""

    id: str
    title: str
    status: str
    created_at: str
    symptom: str
    supported: int = 0
    refuted: int = 0
    open: int = 0  # proposed, testing, inconclusive
    has_refuted: bool = False
    has_conflict: bool = False
    tools: set[str] = field(default_factory=set)
    opened_by_mistake: bool = False
    search_text: str = ""  # title, symptom, hypotheses, evidence (casefolded)


@dataclass
class HypothesisHit:
    """A hypothesis found across incidents (D7)."""

    hypothesis_id: str
    statement: str
    status: str
    origin: str
    status_reason: str | None
    incident_id: str
    incident_title: str
    incident_status: str
    incident_created_at: str
    supports: int
    contradicts: int


@dataclass
class HypothesisDecision:
    """A hypothesis with its incident and the last change of its status (home graph)."""

    hypothesis: Hypothesis
    incident_title: str
    incident_status: str
    decided_by: str          # actor of the last status change (or of the creation)
    decided_at: str


@dataclass
class CaseToCheck:
    """An open case that waits for the user: hypotheses in testing or JULI's pending
    proposals (Memory page v2, "what to check next")."""

    incident_id: str
    title: str
    status: str
    created_at: str
    testing: int
    pending: int


LIVE_TOOL_LINKS = """
    SELECT r.dst_id AS hypothesis_id, r.relation AS relation, COUNT(*) AS n
    FROM memory_relations r JOIN evidence e ON e.id = r.src_id
    WHERE r.src_type = 'evidence' AND r.dst_type = 'hypothesis'
      AND r.relation IN ('supports', 'contradicts') AND r.status != 'refuted'
      AND e.source_type = 'tool_result'
    GROUP BY r.dst_id, r.relation
"""
LIVE_LINKS = """
    SELECT dst_id AS hypothesis_id, relation, COUNT(*) AS n FROM memory_relations
    WHERE dst_type = 'hypothesis' AND relation IN ('supports', 'contradicts')
      AND status != 'refuted'
    GROUP BY dst_id, relation
"""


class MemoryReader:
    """Reads incidents with their records and journal; never writes."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path

    def incident_summaries(self, mistakes: bool = False) -> list[IncidentSummary]:
        """Every incident with counters, flags and searchable text, oldest first; those
        opened by mistake only with ``mistakes``."""
        connection = connect_read_only(self.path)
        try:
            summaries = {row["id"]: IncidentSummary(
                id=row["id"], title=row["title"], status=row["status"],
                created_at=row["created_at"], symptom=row["symptom_text"],
                opened_by_mistake=bool(row["opened_by_mistake"]),
                search_text=f"{row['title']}\n{row['symptom_text']}")
                for row in connection.execute("SELECT * FROM incidents ORDER BY rowid")
                if mistakes or not row["opened_by_mistake"]}
            tool_links = _link_counts(connection, LIVE_TOOL_LINKS)
            for row in connection.execute(
                    "SELECT id, incident_id, status, statement FROM hypotheses"):
                summary = summaries.get(row["incident_id"])
                if summary is None:
                    continue
                summary.search_text += "\n" + row["statement"]
                if row["status"] == "supported":
                    summary.supported += 1
                elif row["status"] == "refuted":
                    summary.refuted += 1
                    summary.has_refuted = True
                else:
                    summary.open += 1
                links = tool_links.get(row["id"], {})
                if links.get("supports") and links.get("contradicts"):
                    summary.has_conflict = True  # rule R1a
            for row in connection.execute("SELECT incident_id, summary FROM evidence"):
                if row["incident_id"] in summaries:
                    summaries[row["incident_id"]].search_text += "\n" + row["summary"]
            for row in connection.execute(
                    "SELECT DISTINCT incident_id, tool_name FROM diagnostic_actions"):
                if row["incident_id"] in summaries:
                    summaries[row["incident_id"]].tools.add(row["tool_name"])
        finally:
            connection.close()
        for summary in summaries.values():
            summary.search_text = summary.search_text.casefold()
        return list(summaries.values())

    def search_hypotheses(self, query: str, mistakes: bool = False) -> list[HypothesisHit]:
        """Hypotheses whose statement contains ``query`` (case-insensitive), with
        their incident, newest incident first; those of incidents opened by mistake only
        with ``mistakes``."""
        needle = (query or "").strip().casefold()
        if not needle:
            return []
        connection = connect_read_only(self.path)
        try:
            links = _link_counts(connection, LIVE_LINKS)
            rows = connection.execute(
                "SELECT h.*, i.title AS incident_title, i.status AS incident_status, "
                "i.created_at AS incident_created_at FROM hypotheses h "
                "JOIN incidents i ON i.id = h.incident_id WHERE ? OR i.opened_by_mistake = 0 "
                "ORDER BY h.rowid", (int(mistakes),)).fetchall()
        finally:
            connection.close()
        hits = [HypothesisHit(
            hypothesis_id=row["id"], statement=row["statement"], status=row["status"],
            origin=row["origin"], status_reason=row["status_reason"],
            incident_id=row["incident_id"], incident_title=row["incident_title"],
            incident_status=row["incident_status"],
            incident_created_at=row["incident_created_at"],
            supports=links.get(row["id"], {}).get("supports", 0),
            contradicts=links.get(row["id"], {}).get("contradicts", 0),
        ) for row in rows if needle in row["statement"].casefold()]
        hits.sort(key=lambda hit: hit.incident_created_at, reverse=True)
        return hits

    def incident_records(self, incident_id: str) -> IncidentRecords:
        connection = connect_read_only(self.path)
        try:
            row = connection.execute("SELECT * FROM incidents WHERE id = ?",
                                     (incident_id,)).fetchone()
            if row is None:
                raise MemoryMapError(f"incident {incident_id!r} does not exist")
            records = IncidentRecords(incident=Incident.from_row(row))
            for attribute, table, model in (
                ("observations", "observations", IncidentObservation),
                ("hypotheses", "hypotheses", Hypothesis),
                ("actions", "diagnostic_actions", DiagnosticAction),
                ("evidence", "evidence", Evidence),
            ):
                setattr(records, attribute, [model.from_row(item) for item in connection.execute(
                    f"SELECT * FROM {table} WHERE incident_id = ? ORDER BY rowid",
                    (incident_id,))])
            result_ids = [action.tool_result_id for action in records.actions
                          if action.tool_result_id]
            records.tool_results = _by_ids(connection, "tool_results", StoredToolResult,
                                           result_ids)
            hypothesis_ids = [item.id for item in records.hypotheses]
            records.relations = [
                MemoryRelation.from_row(item) for item in connection.execute(
                    "SELECT * FROM memory_relations WHERE dst_type = 'hypothesis' AND dst_id IN "
                    f"({_marks(hypothesis_ids)}) ORDER BY rowid", tuple(hypothesis_ids))
            ] if hypothesis_ids else []
            ids = ({incident_id} | {item.id for item in records.observations} | set(hypothesis_ids)
                   | {item.id for item in records.actions} | set(result_ids)
                   | {item.id for item in records.evidence}
                   | {item.id for item in records.relations})
            rows = connection.execute(
                "SELECT rowid AS position, * FROM memory_events WHERE entity_id IN "
                f"({_marks(ids)}) ORDER BY rowid", tuple(ids)).fetchall()
        finally:
            connection.close()
        # Chronological, then in write order (as repository.list_incident_events).
        rows.sort(key=lambda item: (parse_utc(item["at"]), item["position"]))
        records.events = [MemoryEvent.from_row(item) for item in rows]
        return records

    def hypothesis_decisions(self) -> list[HypothesisDecision]:
        """Every hypothesis with who and when last set its status (home graph); none of an
        incident opened by mistake."""
        connection = connect_read_only(self.path)
        try:
            rows = connection.execute(
                "SELECT h.*, i.title AS incident_title, i.status AS incident_status "
                "FROM hypotheses h JOIN incidents i ON i.id = h.incident_id "
                "WHERE i.opened_by_mistake = 0 ORDER BY h.rowid"
            ).fetchall()
            events = {}
            for event in connection.execute(
                    "SELECT entity_id, actor, at FROM memory_events WHERE entity_type = "
                    "'hypothesis' AND event IN ('created', 'status_changed', 'reopened') "
                    "ORDER BY rowid"):
                events[event["entity_id"]] = (event["actor"], event["at"])  # the last one wins
        finally:
            connection.close()
        items = []
        for row in rows:
            data = {key: row[key] for key in row.keys()
                    if key not in ("incident_title", "incident_status")}
            hypothesis = Hypothesis.from_row(data)
            actor, at = events.get(hypothesis.id, ("user", hypothesis.updated_at))
            items.append(HypothesisDecision(hypothesis, row["incident_title"],
                                            row["incident_status"], actor, at))
        return items

    def cases_to_check(self) -> list[CaseToCheck]:
        """Open and investigating incidents with hypotheses in ``testing`` or pending
        proposals of JULI, newest first (read-only: two counting SELECTs)."""
        connection = connect_read_only(self.path)
        try:
            rows = connection.execute(
                "SELECT i.id, i.title, i.status, i.created_at, "
                "(SELECT COUNT(*) FROM hypotheses h WHERE h.incident_id = i.id "
                " AND h.status = 'testing') AS testing, "
                "(SELECT COUNT(*) FROM llm_proposals p WHERE p.incident_id = i.id "
                " AND p.status = 'pending') AS pending "
                "FROM incidents i WHERE i.status IN ('open', 'investigating') "
                "ORDER BY i.created_at DESC, i.rowid DESC").fetchall()
        finally:
            connection.close()
        return [CaseToCheck(row["id"], row["title"], row["status"], row["created_at"],
                            row["testing"], row["pending"])
                for row in rows if row["testing"] or row["pending"]]

    def knowledge_items(self) -> list[Knowledge]:
        """Long-term knowledge (empty until M6)."""
        connection = connect_read_only(self.path)
        try:
            return [Knowledge.from_row(row) for row in connection.execute(
                "SELECT * FROM knowledge ORDER BY rowid")]
        finally:
            connection.close()

    def resolve_incident_id(self, reference: str, min_prefix: int = 8) -> str:
        reference = (reference or "").strip()
        prefix = reference if reference.startswith("inc_") else "inc_" + reference
        if len(prefix) - 4 < min_prefix:
            raise ValueError(f"incident id prefix {reference!r} is too short; use at least "
                             f"{min_prefix} characters after 'inc_'")
        connection = connect_read_only(self.path)
        try:
            matches = [row[0] for row in connection.execute(
                "SELECT id FROM incidents WHERE substr(id, 1, ?) = ? ORDER BY rowid",
                (len(prefix), prefix))]
        finally:
            connection.close()
        if not matches:
            raise MemoryMapError(f"no incident matches {reference!r}")
        if len(matches) > 1:
            raise ValueError(f"incident id prefix {reference!r} is ambiguous; it matches: "
                             + ", ".join(matches))
        return matches[0]


def _link_counts(connection, sql: str) -> dict[str, dict[str, int]]:
    counts: dict[str, dict[str, int]] = {}
    for row in connection.execute(sql):
        counts.setdefault(row["hypothesis_id"], {})[row["relation"]] = row["n"]
    return counts


def filter_incidents(
    summaries: list[IncidentSummary], query: str = "", statuses: set[str] | None = None,
    date_from: date | None = None, date_to: date | None = None, newest_first: bool = True,
    only_refuted: bool = False, only_conflict: bool = False, tools: set[str] | None = None,
) -> list[IncidentSummary]:
    """The incident list after search and filters (pure; dates are UTC days, inclusive)."""
    needle = (query or "").strip().casefold()
    result = []
    for item in summaries:
        created = parse_utc(item.created_at)
        day = created.date() if created else None
        if needle and needle not in item.search_text:
            continue
        if statuses and item.status not in statuses:
            continue
        if date_from and (day is None or day < date_from):
            continue
        if date_to and (day is None or day > date_to):
            continue
        if only_refuted and not item.has_refuted:
            continue
        if only_conflict and not item.has_conflict:
            continue
        if tools and not (item.tools & tools):
            continue
        result.append(item)
    # The id breaks ties, so the order is the same on every run.
    result.sort(key=lambda item: (item.created_at, item.id), reverse=newest_first)
    return result


def _marks(values) -> str:
    return ", ".join("?" for _ in values)


def _by_ids(connection, table, model, ids):
    if not ids:
        return []
    return [model.from_row(row) for row in connection.execute(
        f"SELECT * FROM {table} WHERE id IN ({_marks(ids)}) ORDER BY rowid", tuple(ids))]
