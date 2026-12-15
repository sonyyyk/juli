"""What the Memory Map shows, without any UI toolkit (D7).

Plain Python: rows for tables (lists of dicts), labels and captions. The
Streamlit page only renders them; a future native Qt UI can use the same
functions together with ``reader``, ``graph`` and ``dot``. Column names are
the Ukrainian labels shown on the page.
"""

import json
import re

from app.i18n import UK
from app.memory.ids import ID_PREFIXES
from app.memory.map import icons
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
        "статус": hit.status,
        "інцидент": hit.incident_title, "статус інциденту": hit.incident_status,
        "дата": format_time(hit.incident_created_at), "+": hit.supports, "−": hit.contradicts,
        "чому такий статус": shorten(hit.status_reason),
    } for hit in hits]


# What an id without a short name is called (a record of another incident, a proposal, ...).
ID_WORD = {"inc": "інцидент", "obs": "спостереження", "hyp": "гіпотеза", "act": "перевірка",
           "tr": "результат", "ev": "доказ", "rel": "зв'язок", "kn": "знання", "evt": "подія",
           "msg": "повідомлення", "prop": "пропозиція JULI"}
RECORD_ID = re.compile(rf"\b({'|'.join(ID_PREFIXES.values())})_[0-9a-f]{{6,32}}\b")


def shorten(text: str | None, names: dict[str, str] | None = None) -> str:
    """Record ids in a text as the short names of the page: ``ev_2f2c…`` -> ``E1``. The full
    ids are only under "full node data"."""
    return RECORD_ID.sub(lambda match: (names or {}).get(match[0]) or ID_WORD[match[1]],
                         text or "")


def replay_caption(step: int, total: int, event: MemoryEvent | None,
                   names: dict[str, str] | None = None) -> str:
    if event is None:
        return "**Крок 0** — до першої події."
    change = (f"{event.old_value} → {event.new_value}" if event.old_value
              else (event.new_value or ""))
    return (f"**Крок {step}/{total}** · {format_time(event.at)} · **{event.actor}** · "
            f"{event.entity_type} `{shorten(event.entity_id, names)}` {event.event} {change}"
            + (f" · чому: {shorten(event.reason, names)}" if event.reason else ""))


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


def table_names(records: IncidentRecords, names: dict[str, str]) -> dict[str, str]:
    """``short_names`` for the tables, where every observation has its own ``O1``."""
    return {**names, **{item.id: f"O{index}"
                        for index, item in enumerate(records.observations, start=1)}}


def hypothesis_rows(records: IncidentRecords, graph: MemoryGraph,
                    names: dict[str, str]) -> list[dict]:
    links = {edge.data["id"]: edge.data for edge in graph.edges if "id" in edge.data}
    return [{
        "id": shorten(item.id, names), "гіпотеза": item.statement, "статус": item.status,
        "origin": item.origin, "чому такий статус": shorten(item.status_reason, names),
        "зв'язки": "; ".join(
            f"{link.relation} {shorten(link.src_id, names)} [{link.status}] чому: "
            f"{shorten(links.get(link.id, {}).get('why'), names) or 'не записано'}"
            for link in records.relations if link.dst_id == item.id),
    } for item in records.hypotheses]


def action_rows(records: IncidentRecords, names: dict[str, str]) -> list[dict]:
    return [{
        "id": shorten(item.id, names), "інструмент": item.tool_name,
        "параметри": json.dumps(item.parameters, ensure_ascii=False), "статус": item.status,
        "ініціатор": item.initiator, "гіпотеза": shorten(item.hypothesis_id, names),
        "результат": shorten(item.tool_result_id, names),
    } for item in records.actions]


def evidence_rows(records: IncidentRecords, names: dict[str, str]) -> list[dict]:
    return [{
        "id": shorten(item.id, names), "summary": shorten(item.summary, names), "якість": item.quality,
        "хто оцінив": item.assessed_by,
        "джерело": f"{item.source_type} {shorten(item.source_ref, names)}",
    } for item in records.evidence]


def observation_rows(records: IncidentRecords, names: dict[str, str]) -> list[dict]:
    return [{
        "id": shorten(item.id, names), "коли": format_time(item.observed_at), "statement": item.statement,
        "ресурс": item.resource or "", "значення": item.value, "свіжість": item.freshness,
        "джерело": f"{item.source_type} {shorten(item.source_ref, names)}",
    } for item in records.observations]


def journal_rows(records: IncidentRecords, names: dict[str, str]) -> list[dict]:
    return [{"#": index, **{key: shorten(value, names)
                            for key, value in _event_row(event, full=True).items()}}
            for index, event in enumerate(records.events, start=1)]


def _event_row(event: MemoryEvent, full: bool = False) -> dict:
    row = {"час": format_time(event.at), "хто": event.actor}
    if full:
        row.update({"що": event.entity_type, "id": event.entity_id})
    row.update({"подія": event.event,
                "зміна": f"{event.old_value or ''} → {event.new_value or ''}",
                "чому": event.reason or ""})
    return row


# --- Memory page v2: the HUD panels -----------------------------------------------------------

ACTOR_WORD = {"user": "користувач", "rule": "правило", "llm": "LLM"}
KIND_WORD = {"incident": "інцидент", "observation": "спостереження",
             "observation_group": "спостереження", "hypothesis": "гіпотеза",
             "action": "перевірка", "tool_result": "результат інструмента",
             "evidence": "доказ"}


def plural(number: int, one: str, few: str, many: str) -> str:
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many


def count_chips(records: IncidentRecords) -> list[tuple[str, bool]]:
    """``8 спостережень · 2 гіпотези · 1 перевірка · 1 доказ · 23 події``; the evidence chip
    is the accent (it decides the statuses)."""
    items = (
        (len(records.observations), ("спостереження", "спостереження", "спостережень"), False),
        (len(records.hypotheses), ("гіпотеза", "гіпотези", "гіпотез"), False),
        (len(records.actions), ("перевірка", "перевірки", "перевірок"), False),
        (len(records.evidence), ("доказ", "докази", "доказів"), True),
        (len(records.events), ("подія", "події", "подій"), False),
    )
    return [(f"{count} {plural(count, *words)}", accent) for count, words, accent in items]


def short_names(graph: MemoryGraph) -> dict[str, str]:
    """``H1`` / ``A1`` / ``E1`` / ``R1`` (a tool result is named after its check) for every
    node of the graph, in order of creation."""
    names: dict[str, str] = {}
    counters = {"action": 0, "evidence": 0}
    for node in graph.nodes:
        if node.kind == "hypothesis":
            names[node.id] = node.data.get("label", "H?")
        elif node.kind in counters:
            counters[node.kind] += 1
            names[node.id] = f"{'A' if node.kind == 'action' else 'E'}{counters[node.kind]}"
        elif node.kind == "incident":
            names[node.id] = "інцидент"
        elif node.kind in ("observation", "observation_group"):
            names[node.id] = "спостереження"
            for member in node.data.get("members", []):
                names[member] = "спостереження"
    for edge in graph.edges:
        if edge.kind == "produced" and edge.src in names:
            names[edge.dst] = f"результат {names[edge.src]}"
        if "id" in edge.data and edge.src in names and edge.dst in names:
            names[edge.data["id"]] = f"{names[edge.src]} {edge.kind} {names[edge.dst]}"
    return names


def incident_badge(records: IncidentRecords, names: dict[str, str]) -> str:
    """``resolved · причина H1`` (the page draws the status icon before it)."""
    incident = records.incident
    text = (UK.word("incident_status", "mistake") if incident.opened_by_mistake
            else incident.status)
    cause = incident.root_cause_hypothesis_id
    if cause and cause in names:
        text += f" · причина {names[cause]}"
    return text


def journal_entries(records: IncidentRecords, names: dict[str, str], step: int,
                    limit: int = 3) -> list[dict]:
    """The last ``limit`` events up to the Replay step, newest first:
    ``{"what": "H1 → SUPPORTED", "who": "правило", "why": "...", "accent": bool}``."""
    entries = []
    for event in records.events[:step][::-1][:limit]:
        name = names.get(event.entity_id, event.entity_type)
        if event.event == "linked":
            what = name.upper() if " " in name else f"{name} · {event.event}"
        elif event.new_value and event.event in ("status_changed", "reopened"):
            what = f"{name} → {event.new_value.upper()}"
        elif event.event == "created":
            what = f"{name} · створено"
        else:
            what = f"{name} · {event.event}"
        entries.append({"what": what, "who": ACTOR_WORD.get(event.actor, event.actor),
                        "why": shorten(event.reason, names), "accent": event.new_value == "supported"})
    return entries


def node_details(graph: MemoryGraph, records: IncidentRecords, node_id: str,
                 names: dict[str, str]) -> dict:
    """The right panel for one node: a head line, the main text and ``(label, value)``
    rows: who set the status and why, the claim, the links with their reasons.

    ``graph`` may be a Replay step: the status and its reason are those of that step (the
    reason of the last status change in the journal up to it)."""
    node = next((item for item in graph.nodes if item.id == node_id), None)
    if node is None:
        return {"head": "", "text": "", "rows": [], "links": []}
    name = names.get(node.id, node.id)
    data = node.data
    rows: list[tuple[str, str]] = []
    icon = None
    if node.kind == "hypothesis":
        status = data.get("status", "proposed")
        icon = icons.OF_STATUS.get(status)
        head = f"{name} · {status.upper()} · origin {data.get('origin', '?')}"
        text = data.get("statement", "")
        record = next((item for item in records.hypotheses if item.id == node.id), None)
        rows.append(("статус ставить", ACTOR_WORD.get(data.get("status_by") or data.get("by"),
                                                      data.get("status_by") or "—")))
        rows.append(("чому", _status_reason(graph, records, node.id)
                     or ("—" if status == "proposed" else "не записано")))
        claim = record.claim if record else None
        rows.append(("claim", json.dumps(claim, ensure_ascii=False) if claim else "—"))
    elif node.kind == "incident":
        incident = records.incident
        status = (data.get("statuses") or [incident.status])[-1]   # of the Replay step
        icon = icons.OF_STATUS.get(status)
        if incident.opened_by_mistake and status == "unresolved":
            status = UK.word("incident_status", "mistake")
        head = f"інцидент · {status}"
        text = incident.symptom_text
        rows.append(("відкрито", format_time(incident.created_at)))
        if incident.resolution_summary:
            rows.append(("підсумок", incident.resolution_summary))
    elif node.kind == "action":
        head = f"{name} · {data.get('tool', '')} · {data.get('status', '')}"
        text = json.dumps(data.get("parameters") or {}, ensure_ascii=False)
        rows.append(("запланував", ACTOR_WORD.get(data.get("by"), data.get("by") or "—")))
        if data.get("run_by"):
            rows.append(("запустив", ACTOR_WORD.get(data["run_by"], data["run_by"])))
    elif node.kind == "evidence":
        head = f"{name} · доказ · якість {data.get('quality', '?')}"
        text = data.get("summary", "")
        rows.append(("записав", ACTOR_WORD.get(data.get("by"), data.get("by") or "—")))
    elif node.kind == "tool_result":
        head = f"{name} · {data.get('status', '')}"
        text = data.get("tool", "")
        if data.get("error"):
            rows.append(("помилка", data["error"]))
    elif node.kind == "observation_group":
        head = f"спостереження · {data.get('count', 0)}"
        text = "; ".join(f"{resource} {first:g}% → {last:g}% ({count})"
                         for resource, first, last, count in data.get("ranges", []))
    else:
        head = "спостереження"
        text = data.get("statement", "")
        rows.append(("свіжість", data.get("freshness", "")))
    links = []
    for edge in graph.edges:
        if node.id not in (edge.src, edge.dst) or edge.kind in ("has", "sets_status"):
            continue
        other = edge.dst if edge.src == node.id else edge.src
        word = {"supports": "підтримує", "contradicts": "суперечить", "tests": "перевіряє",
                "produced": "дав", "recorded": "записано в"}.get(edge.kind, edge.kind)
        phrase = (f"{names.get(edge.src, edge.src)} {word} {names.get(edge.dst, edge.dst)}")
        if edge.data.get("status") == "refuted":
            phrase += " (відкликано)"
        links.append({"text": shorten(phrase, names), "why": shorten(edge.data.get("why"), names),
                      "accent": edge.kind == "supports" and edge.data.get("status") != "refuted",
                      "other": other})
    rows = [(label, shorten(value, names)) for label, value in rows]
    return {"icon": icon, "head": head, "text": shorten(text, names), "rows": rows, "links": links,
            "kind": KIND_WORD.get(node.kind, node.kind)}


def _status_reason(graph: MemoryGraph, records: IncidentRecords, node_id: str) -> str | None:
    reason = None
    for event in records.events[:graph.step]:
        if event.entity_id == node_id and event.event in ("status_changed", "reopened"):
            reason = event.reason
    return reason


def replay_marks(records: IncidentRecords) -> list[tuple[float, str]]:
    """Every journal event on the Replay scale: (position 0..1, actor)."""
    total = len(records.events)
    if not total:
        return []
    return [((index + 1) / total, event.actor) for index, event in enumerate(records.events)]


def memory_totals(summaries: list[IncidentSummary], knowledge: int) -> dict:
    """The totals of the bottom tiles, without the incidents opened by mistake."""
    summaries = [item for item in summaries if not item.opened_by_mistake]
    return {
        "cases": len(summaries),
        "resolved": sum(item.status == "resolved" for item in summaries),
        "open": sum(item.status in ("open", "investigating") for item in summaries),
        "supported": sum(item.supported for item in summaries),
        "refuted": sum(item.refuted for item in summaries),
        "knowledge": knowledge,
    }
