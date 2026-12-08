"""What the Memory Map shows, without any UI toolkit (D7).

Plain Python: rows for tables (lists of dicts), labels and captions. The
Streamlit page only renders them; a future native Qt UI can use the same
functions together with ``reader``, ``graph`` and ``dot``. Column names are
the Ukrainian labels shown on the page.
"""

import json

from app.memory.map.graph import MemoryGraph, Node
from app.memory.map.reader import HypothesisHit, IncidentRecords, IncidentSummary
from app.memory.models import MemoryEvent, parse_utc

STATUS_MARK = {"supported": "✓", "refuted": "✗"}


def format_time(value: str | None) -> str:
    moment = parse_utc(value)
    return moment.strftime("%d.%m.%Y %H:%M") if moment else "?"


def incident_label(item: IncidentSummary) -> str:
    """``CPU overloaded (run 2) · 08.12.2026 · resolved · ✓1 ✗1 ?0``"""
    return (f"{item.title} · {format_time(item.created_at)[:10]} · {item.status} · "
            f"✓{item.supported} ✗{item.refuted} ?{item.open}")


def incident_caption(records: IncidentRecords) -> str:
    incident = records.incident
    return (f"{incident.id} · {incident.status} · відкрито {format_time(incident.created_at)} "
            f"· подій у журналі: {len(records.events)}")


def search_summary(query: str, hits: list[HypothesisHit]) -> str:
    """``**ollama**: 2 refuted, 0 supported, 0 open — у 2 інцидентах``"""
    supported = sum(hit.status == "supported" for hit in hits)
    refuted = sum(hit.status == "refuted" for hit in hits)
    return (f"**{query.strip()}**: {refuted} refuted, {supported} supported, "
            f"{len(hits) - supported - refuted} open — у "
            f"{len({hit.incident_id for hit in hits})} інцидентах")


def hypothesis_search_rows(hits: list[HypothesisHit]) -> list[dict]:
    return [{
        "гіпотеза": hit.statement,
        "статус": f"{STATUS_MARK.get(hit.status, '?')} {hit.status}",
        "інцидент": hit.incident_title, "статус інциденту": hit.incident_status,
        "дата": format_time(hit.incident_created_at), "+": hit.supports, "−": hit.contradicts,
        "чому такий статус": hit.status_reason or "",
    } for hit in hits]


def replay_caption(step: int, total: int, event: MemoryEvent | None) -> str:
    if event is None:
        return "**Крок 0** — до першої події."
    change = (f"{event.old_value} → {event.new_value}" if event.old_value
              else (event.new_value or ""))
    return (f"**Крок {step}/{total}** · {format_time(event.at)} · **{event.actor}** · "
            f"{event.entity_type} `{event.entity_id}` {event.event} {change}"
            + (f" · чому: {event.reason}" if event.reason else ""))


def node_label(node: Node) -> str:
    return f"{node.number}. {node.kind} · {node.id}"


def node_links(graph: MemoryGraph, node_id: str) -> list[dict]:
    return [edge.data for edge in graph.edges
            if node_id in (edge.src, edge.dst) and "id" in edge.data]


def node_event_rows(records: IncidentRecords, node: Node) -> list[dict]:
    """The journal of one node (for a group: of all its observations)."""
    members = set(node.data.get("members", []))
    return [_event_row(event) for event in records.events
            if event.entity_id == node.id or event.entity_id in members]


def hypothesis_rows(records: IncidentRecords, graph: MemoryGraph) -> list[dict]:
    links = {edge.data["id"]: edge.data for edge in graph.edges if "id" in edge.data}
    return [{
        "id": item.id, "гіпотеза": item.statement, "статус": item.status,
        "origin": item.origin, "чому такий статус": item.status_reason or "",
        "зв'язки": "; ".join(
            f"{link.relation} {link.src_id} [{link.status}] чому: "
            f"{links.get(link.id, {}).get('why') or 'не записано'}"
            for link in records.relations if link.dst_id == item.id),
    } for item in records.hypotheses]


def action_rows(records: IncidentRecords) -> list[dict]:
    return [{
        "id": item.id, "інструмент": item.tool_name,
        "параметри": json.dumps(item.parameters, ensure_ascii=False), "статус": item.status,
        "ініціатор": item.initiator, "гіпотеза": item.hypothesis_id or "",
        "результат": item.tool_result_id or "",
    } for item in records.actions]


def evidence_rows(records: IncidentRecords) -> list[dict]:
    return [{
        "id": item.id, "summary": item.summary, "якість": item.quality,
        "хто оцінив": item.assessed_by, "джерело": f"{item.source_type} {item.source_ref or ''}",
    } for item in records.evidence]


def observation_rows(records: IncidentRecords) -> list[dict]:
    return [{
        "id": item.id, "коли": format_time(item.observed_at), "statement": item.statement,
        "ресурс": item.resource or "", "значення": item.value, "свіжість": item.freshness,
        "джерело": f"{item.source_type} {item.source_ref or ''}",
    } for item in records.observations]


def journal_rows(records: IncidentRecords) -> list[dict]:
    return [{"#": index, **_event_row(event, full=True)}
            for index, event in enumerate(records.events, start=1)]


def _event_row(event: MemoryEvent, full: bool = False) -> dict:
    row = {"час": format_time(event.at), "хто": event.actor}
    if full:
        row.update({"що": event.entity_type, "id": event.entity_id})
    row.update({"подія": event.event,
                "зміна": f"{event.old_value or ''} → {event.new_value or ''}",
                "чому": event.reason or ""})
    return row
