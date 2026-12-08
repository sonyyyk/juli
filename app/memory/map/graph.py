"""An incident's memory as a graph, optionally as it was at a Replay step (D7).

Everything that the map says about *who* did a step and *when* comes from
``memory_events``: a record exists from its ``created`` / ``linked`` event, its
status is the ``new_value`` of its last ``status_changed`` event up to the step
(so Replay shows the statuses of that moment, not today's), and the actor of
each event is the one shown on the map.
"""

from dataclasses import dataclass, field
from typing import Any

from app.memory.map.reader import IncidentRecords
from app.memory.models import MemoryEvent

CREATION_EVENTS = ("created", "linked")
OBSERVATION_GROUP = "observations"
RESOURCE_ORDER = ("cpu", "memory", "disk")
HYPOTHESIS_FINAL = ("supported", "refuted", "inconclusive")
CLOSED = ("resolved", "unresolved")


@dataclass
class Node:
    id: str
    kind: str  # incident | observation | observation_group | hypothesis | action |
    #            tool_result | evidence | rules
    number: str = ""
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class Edge:
    src: str
    dst: str
    kind: str  # has | tests | produced | recorded | supports | contradicts | sets_status
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class MemoryGraph:
    incident_id: str
    title: str
    created_at: str
    nodes: list[Node]
    edges: list[Edge]
    step: int  # number of journal events included
    total_steps: int
    current_event: MemoryEvent | None = None  # the event of the step (Replay)
    actors: set[str] = field(default_factory=set)


def build_graph(records: IncidentRecords, step: int | None = None) -> MemoryGraph:
    """Nodes and edges after the first ``step`` journal events (all when ``None``)."""
    events = records.events
    step = len(events) if step is None else max(0, min(step, len(events)))
    seen = events[:step]
    state = _state(seen)
    incident = records.incident

    nodes: dict[str, Node] = {}
    edges: list[Edge] = []

    def visible(record_id: str) -> bool:
        return record_id in state["created"]

    # The incident is always shown: step 0 is "before anything happened".
    nodes[incident.id] = Node(incident.id, "incident", data={
        "title": incident.title,
        "statuses": state["path"].get(incident.id, []),
        "opened_by": state["created"].get(incident.id),
        "closed_by": next((actor for status, actor in state["changes"].get(incident.id, [])
                           if status in CLOSED), None),
    })

    observations = [item for item in records.observations if visible(item.id)]
    if len(observations) == 1:
        item = observations[0]
        nodes[item.id] = Node(item.id, "observation", data={
            "statement": item.statement, "freshness": item.freshness,
            "source": f"{item.source_type}{' ' + item.source_ref if item.source_ref else ''}",
            "by": state["created"][item.id]})
        edges.append(Edge(incident.id, item.id, "has"))
    elif observations:
        # Several observations: one group node; the full list is in the details.
        nodes[OBSERVATION_GROUP] = Node(OBSERVATION_GROUP, "observation_group", data={
            "count": len(observations), "ranges": observation_ranges(observations),
            "members": [item.id for item in observations],
            "by": sorted({state["created"][item.id] for item in observations}),
        })
        edges.append(Edge(incident.id, OBSERVATION_GROUP, "has"))

    for item in records.hypotheses:
        if visible(item.id):
            changes = state["changes"].get(item.id, [])
            nodes[item.id] = Node(item.id, "hypothesis", data={
                "statement": item.statement, "origin": item.origin,
                "status": state["status"].get(item.id, "proposed"),
                "by": state["created"][item.id],
                "status_by": changes[-1][1] if changes else None,
            })
            edges.append(Edge(incident.id, item.id, "has"))

    results = {item.id: item for item in records.tool_results}
    for item in records.actions:
        if not visible(item.id):
            continue
        status = state["status"].get(item.id, "planned")
        nodes[item.id] = Node(item.id, "action", data={
            "tool": item.tool_name, "parameters": item.parameters, "status": status,
            "by": state["created"][item.id],
            "run_by": next((actor for new, actor in state["changes"].get(item.id, [])
                            if new == "running"), None),
        })
        if item.hypothesis_id and item.hypothesis_id in nodes:
            edges.append(Edge(item.hypothesis_id, item.id, "tests"))
        result = results.get(item.tool_result_id) if item.tool_result_id else None
        if result is not None and visible(result.id):
            nodes[result.id] = Node(result.id, "tool_result", data={
                "status": result.status, "tool": result.tool_name,
                "error": (result.error or {}).get("code"), "by": state["created"][result.id]})
            edges.append(Edge(item.id, result.id, "produced"))

    for item in records.evidence:
        if not visible(item.id):
            continue
        nodes[item.id] = Node(item.id, "evidence", data={
            "summary": item.summary, "quality": item.quality, "by": state["created"][item.id]})
        if item.source_type == "tool_result" and item.source_ref in nodes:
            edges.append(Edge(item.source_ref, item.id, "recorded"))
        elif item.source_type == "observation" and item.source_ref in nodes:
            edges.append(Edge(item.source_ref, item.id, "recorded"))

    for item in records.relations:
        if not visible(item.id) or item.src_id not in nodes or item.dst_id not in nodes:
            continue
        if item.relation not in ("supports", "contradicts"):
            continue
        edges.append(Edge(item.src_id, item.dst_id, item.relation, data={
            "id": item.id,
            "status": state["status"].get(item.id, "asserted"),
            "by": state["created"][item.id],
            "why": state["reasons"].get(item.id),
            "refuted_why": state["refuted_reasons"].get(item.id),
        }))

    # The rules node: only when a rule has set a hypothesis status so far.
    ruled = [node.id for node in nodes.values() if node.kind == "hypothesis"
             and any(actor == "rule" and new in HYPOTHESIS_FINAL + ("testing",)
                     for new, actor in state["changes"].get(node.id, []))]
    if ruled:
        nodes["rules"] = Node("rules", "rules")
        for hypothesis_id in ruled:
            last = state["changes"][hypothesis_id][-1]
            if last[1] == "rule":
                edges.append(Edge("rules", hypothesis_id, "sets_status",
                                  data={"status": last[0]}))

    hypothesis_index = 0
    for node in nodes.values():
        if node.kind == "hypothesis":
            hypothesis_index += 1
            node.data["label"] = f"H{hypothesis_index}"
    _number(nodes, edges, seen)
    return MemoryGraph(
        incident_id=incident.id, title=incident.title, created_at=incident.created_at,
        nodes=list(nodes.values()), edges=edges, step=step, total_steps=len(events),
        current_event=seen[-1] if seen else None,
        actors={event.actor for event in seen},
    )


def observation_ranges(observations) -> list[tuple[str, float, float, int]]:
    """Per resource: (resource, first value, last value, count) in time order,
    e.g. ``("cpu", 100.0, 1.9, 4)`` for "CPU 100% → 1.9%"."""
    by_resource: dict[str, list] = {}
    for item in sorted(observations, key=lambda obs: obs.observed_at):
        if item.resource and isinstance(item.value, (int, float)):
            by_resource.setdefault(item.resource, []).append(item.value)
    order = [name for name in RESOURCE_ORDER if name in by_resource]
    order += sorted(name for name in by_resource if name not in RESOURCE_ORDER)
    return [(name, by_resource[name][0], by_resource[name][-1], len(by_resource[name]))
            for name in order]


def event_node_id(graph: "MemoryGraph", event: MemoryEvent | None) -> str | None:
    """The node (or link) to highlight for a Replay step."""
    if event is None:
        return None
    ids = {node.id for node in graph.nodes}
    if event.entity_id in ids:
        return event.entity_id
    group = next((node for node in graph.nodes if node.kind == "observation_group"), None)
    if group is not None and event.entity_id in group.data["members"]:
        return group.id
    return event.entity_id  # a link: dot highlights the edge with this id


def _state(events: list[MemoryEvent]) -> dict[str, dict]:
    created: dict[str, str] = {}
    status: dict[str, str] = {}
    path: dict[str, list[str]] = {}
    changes: dict[str, list[tuple[str, str]]] = {}
    reasons: dict[str, str | None] = {}
    refuted_reasons: dict[str, str | None] = {}
    for event in events:
        if event.event in CREATION_EVENTS:
            created.setdefault(event.entity_id, event.actor)
            if event.new_value:
                status[event.entity_id] = event.new_value
                path.setdefault(event.entity_id, []).append(event.new_value)
            if event.event == "linked":
                reasons[event.entity_id] = event.reason
        elif event.event in ("status_changed", "reopened"):
            if event.new_value is None or event.new_value.startswith("approval:"):
                continue
            status[event.entity_id] = event.new_value
            path.setdefault(event.entity_id, []).append(event.new_value)
            changes.setdefault(event.entity_id, []).append((event.new_value, event.actor))
            if event.entity_type == "memory_relation" and event.new_value == "refuted":
                refuted_reasons[event.entity_id] = event.reason
    return {"created": created, "status": status, "path": path, "changes": changes,
            "reasons": reasons, "refuted_reasons": refuted_reasons}


def _number(nodes: dict[str, Node], edges: list[Edge], events: list[MemoryEvent]) -> None:
    """Step numbers in order of first appearance; consecutive records of one kind
    share a number, nodes with letters (2a, 2b), as in the reference figure.
    Evidence links are numbered too (``6. supports``); the rules node comes last."""
    links = {edge.data["id"]: edge for edge in edges if "id" in edge.data}
    kinds = {node_id: node.kind for node_id, node in nodes.items() if node_id != "rules"}
    kinds.update({link_id: "link" for link_id in links})
    alias = {member: node_id for node_id, node in nodes.items()
             if node.kind == "observation_group" for member in node.data["members"]}
    order: list[str] = []
    for event in events:
        entity = alias.get(event.entity_id, event.entity_id)
        if entity in kinds and entity not in order:
            order.append(entity)
    order += [item for item in kinds if item not in order]
    groups: list[list[str]] = []
    for item in order:
        if groups and kinds[groups[-1][0]] == kinds[item]:
            groups[-1].append(item)
        else:
            groups.append([item])
    for index, group in enumerate(groups, start=1):
        for position, item in enumerate(group):
            if item in links:
                links[item].data["number"] = str(index)
            else:
                nodes[item].number = (f"{index}{'abcdefghijklmnopqrstuvwxyz'[position % 26]}"
                                      if len(group) > 1 else str(index))
    if "rules" in nodes:
        nodes["rules"].number = str(len(groups) + 1)
