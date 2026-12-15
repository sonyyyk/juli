"""The ring layout of an incident's memory (Memory page v2, spec section 2)."""

import math

import pytest

from app.memory.map import rings
from app.memory.map.graph import Edge, MemoryGraph, Node, build_graph
from app.memory.map.reader import MemoryReader
from app.memory.map.rings import RADII, SCENE, CENTER, cause_chain, edge_id, layout

from conftest import BOTH_DB_MODES, disk_check, investigating_incident
from map_helpers import build_demo


# --- synthetic graphs -------------------------------------------------------------------------

def synthetic(hypotheses: int, checks: int = 1, observations: int = 1,
              supported: tuple[int, ...] = ()) -> MemoryGraph:
    """An incident with ``hypotheses`` hypotheses, ``checks`` checks (with a tool result and
    evidence each) per hypothesis and ``observations`` observations."""
    nodes = [Node("inc_x", "incident", data={"title": "x", "closed_by": None})]
    edges = []
    if observations == 1:
        nodes.append(Node("obs_1", "observation", data={"statement": "cpu 100"}))
        edges.append(Edge("inc_x", "obs_1", "has"))
    elif observations:
        nodes.append(Node("observations", "observation_group", data={
            "count": observations, "members": [f"obs_{i}" for i in range(observations)]}))
        edges.append(Edge("inc_x", "observations", "has"))
    for h in range(hypotheses):
        hid = f"hyp_{h}"
        status = "supported" if h in supported else "proposed"
        nodes.append(Node(hid, "hypothesis", data={"statement": f"hypothesis {h}",
                                                   "status": status, "label": f"H{h + 1}"}))
        edges.append(Edge("inc_x", hid, "has"))
        for c in range(checks):
            aid, rid, eid = f"act_{h}_{c}", f"tr_{h}_{c}", f"ev_{h}_{c}"
            nodes += [Node(aid, "action", data={"tool": "get_disk_usage"}),
                      Node(rid, "tool_result", data={"status": "success"}),
                      Node(eid, "evidence", data={"summary": "disk 89%"})]
            edges += [Edge(hid, aid, "tests"), Edge(aid, rid, "produced"),
                      Edge(rid, eid, "recorded"),
                      Edge(eid, hid, "supports", data={"id": f"rel_{h}_{c}",
                                                       "status": "asserted"})]
    return MemoryGraph("inc_x", "x", "2026-12-08T12:00:00+00:00", nodes, edges, 0, 0)


def overlaps(placed):
    cards = [item for item in placed.nodes.values() if item.kind != "tool_result"]
    pairs = []
    for i, a in enumerate(cards):
        for b in cards[i + 1:]:
            ax0, ay0, ax1, ay1 = a.box()
            bx0, by0, bx1, by1 = b.box()
            if ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1:
                pairs.append((a.id, b.id))
    return pairs


def inside(placed):
    width, height = SCENE
    return all(item.box()[0] >= 0 and item.box()[1] >= 0 and item.box()[2] <= width
               and item.box()[3] <= height for item in placed.nodes.values())


def on_ring(item) -> bool:
    if item.ring == 0:
        return (item.x, item.y) == CENTER
    rx, ry = RADII[item.ring]
    value = ((item.x - CENTER[0]) / rx) ** 2 + ((item.y - CENTER[1]) / ry) ** 2
    return abs(value - 1) < 0.01


def quadrants(placed) -> set[tuple[bool, bool]]:
    """Quadrants around the symptom that hold a card (a card on an axis is in none)."""
    return {(item.x > CENTER[0], item.y > CENTER[1]) for item in placed.nodes.values()
            if item.kind not in ("incident", "tool_result")
            and abs(item.x - CENTER[0]) > 20 and abs(item.y - CENTER[1]) > 20}


def label_boxes(placed):
    w, h = rings.LABEL
    return [(edge.mid[0] - w / 2, edge.mid[1] - h / 2, edge.mid[0] + w / 2, edge.mid[1] + h / 2)
            for edge in placed.edges if edge.kind in rings.EVIDENTIAL]


def covered_labels(placed):
    """Evidence link labels that cover a card."""
    return [(box, item.id) for box in label_boxes(placed) for item in placed.nodes.values()
            if item.kind != "tool_result" and box[0] < item.box()[2] and item.box()[0] < box[2]
            and box[1] < item.box()[3] and item.box()[1] < box[3]]


SHAPES = [(h, c, o) for h in range(0, 9) for c in (0, 1, 2) for o in (0, 1, 6)]


# --- layout -----------------------------------------------------------------------------------

def test_layout_is_deterministic():
    graph = synthetic(4, 2, 6)
    assert layout(graph) == layout(graph)


@pytest.mark.parametrize("shape", SHAPES, ids=[f"h{h}c{c}o{o}" for h, c, o in SHAPES])
def test_every_card_is_on_its_ring_inside_the_scene_without_overlaps(shape):
    placed = layout(synthetic(*shape))

    assert not overlaps(placed)
    assert inside(placed)
    for item in placed.nodes.values():
        if item.kind != "tool_result":
            assert on_ring(item), item
            expected = rings.RING_OF.get(item.kind, item.ring)
            assert item.ring == expected


def test_a_chain_turns_clockwise_from_its_hypothesis():
    placed = layout(synthetic(2, 1, 1))   # hypotheses opposite each other: nothing to slide
    for h in range(2):
        hypothesis, check = placed.nodes[f"hyp_{h}"], placed.nodes[f"act_{h}_0"]
        evidence = placed.nodes[f"ev_{h}_0"]
        assert rings._signed(check.angle, hypothesis.angle) == pytest.approx(45)
        assert rings._signed(evidence.angle, check.angle) == pytest.approx(45)


def test_checks_stay_near_their_hypothesis_when_slid():
    placed = layout(synthetic(4, 1, 1))
    for h in range(4):
        hypothesis, check = placed.nodes[f"hyp_{h}"], placed.nodes[f"act_{h}_0"]
        assert rings._diff(hypothesis.angle, check.angle) <= 45


def test_hypotheses_start_at_the_upper_left_in_order():
    placed = layout(synthetic(3, 0, 0))
    assert [round(placed.nodes[f"hyp_{h}"].angle) for h in range(3)] == [-135, -15, 105]


def test_observations_take_the_freest_sector():
    placed = layout(synthetic(2, 1, 6))   # two chains up and down: observations at the side
    group = placed.nodes["observations"]
    assert rings._diff(group.angle, 180) <= 10 or rings._diff(group.angle, 0) <= 10


@pytest.mark.parametrize("shape", [(3, 1, 1), (3, 2, 1), (4, 1, 6), (4, 2, 1), (5, 1, 1),
                                   (6, 1, 1)])
def test_usual_cases_fold_nothing(shape):
    placed = layout(synthetic(*shape))
    assert not [item for item in placed.nodes.values() if item.kind == "more"]


def test_too_many_cards_fold_into_plus_n():
    placed = layout(synthetic(14, 0, 0))
    more = placed.nodes["more:2"]
    hypotheses = [item for item in placed.nodes.values() if item.kind == "hypothesis"]
    assert more.kind == "more" and len(hypotheses) + len(more.members) == 14
    assert len(hypotheses) < rings.LIMIT
    assert all(placed.alias[member] == "more:2" for member in more.members)
    assert not overlaps(placed) and inside(placed)
    # Edges of folded hypotheses go to the "+N" card, once.
    has = [edge for edge in placed.edges if edge.dst == "more:2"]
    assert len(has) == len(more.members)


def test_tool_result_sits_on_the_line_from_check_to_evidence():
    placed = layout(synthetic(2, 1, 0))
    dot = placed.nodes["tr_0_0"]
    produced = next(edge for edge in placed.edges if edge.kind == "produced"
                    and edge.dst == "tr_0_0")
    recorded = next(edge for edge in placed.edges if edge.kind == "recorded"
                    and edge.src == "tr_0_0")
    end = produced.path.split()[-2:]
    start = recorded.path[1:].split()[:2]
    assert [float(value) for value in end] == pytest.approx([dot.x, dot.y], abs=0.1)
    assert [float(value) for value in start] == pytest.approx([dot.x, dot.y], abs=0.1)


def test_rules_node_and_status_edges_are_not_drawn():
    graph = synthetic(1, 1, 0)
    graph.nodes.append(Node("rules", "rules"))
    graph.edges.append(Edge("rules", "hyp_0", "sets_status", data={"status": "supported"}))
    placed = layout(graph)
    assert "rules" not in placed.nodes
    assert all(edge.kind != "sets_status" for edge in placed.edges)


# --- cause chain ------------------------------------------------------------------------------

def test_cause_chain_from_the_root_cause():
    graph = synthetic(2, 1, 0, supported=(0, 1))
    graph.nodes[0].data["closed_by"] = "user"
    chain = cause_chain(graph, "hyp_1")
    assert chain == {"has:inc_x>hyp_1", "tests:hyp_1>act_1_0", "produced:act_1_0>tr_1_0",
                     "recorded:tr_1_0>ev_1_0", "rel_1_0"}


def test_cause_chain_without_a_root_cause_uses_supported_hypotheses():
    graph = synthetic(2, 1, 0, supported=(0,))
    assert cause_chain(graph) == {"has:inc_x>hyp_0", "tests:hyp_0>act_0_0",
                                  "produced:act_0_0>tr_0_0", "recorded:tr_0_0>ev_0_0",
                                  "rel_0_0"}


def test_root_cause_counts_only_once_the_incident_is_closed():
    graph = synthetic(2, 1, 0, supported=(0,))
    assert "has:inc_x>hyp_1" not in cause_chain(graph, "hyp_1")


def test_no_supported_hypothesis_no_chain():
    assert cause_chain(synthetic(3, 1, 1)) == set()


def test_a_withdrawn_link_is_not_in_the_chain():
    graph = synthetic(1, 1, 0, supported=(0,))
    next(edge for edge in graph.edges if edge.kind == "supports").data["status"] = "refuted"
    assert cause_chain(graph) == {"has:inc_x>hyp_0"}


# --- the demo incidents (both database modes) --------------------------------------------------

@pytest.fixture
def demo(memory_db, monkeypatch):
    return build_demo(monkeypatch)


@BOTH_DB_MODES
def test_case_002_cpu_lays_out_without_overlaps(demo):
    records = MemoryReader().incident_records(demo["incident"])
    full = build_graph(records)
    placed = layout(full, root_cause_id=records.incident.root_cause_hypothesis_id)

    assert not overlaps(placed) and inside(placed)
    assert len(quadrants(placed)) >= 3 and not covered_labels(placed)
    assert {"observations", demo["yes"], demo["ollama"], demo["action"], demo["result"],
            demo["evidence"]} <= set(placed.nodes)
    # Closed without a root cause: the supported hypothesis is the cause.
    assert placed.chain == {f"has:{demo['incident']}>{demo['yes']}",
                            f"tests:{demo['yes']}>{demo['action']}",
                            f"produced:{demo['action']}>{demo['result']}",
                            f"recorded:{demo['result']}>{demo['evidence']}", demo["supports"]}
    assert demo["contradicts"] in {edge.id for edge in placed.edges}


@BOTH_DB_MODES
def test_case_001_disk_lays_out_without_overlaps(repo):
    incident = investigating_incident(repo)
    hypothesis = repo.propose_hypothesis(incident.id, "Journal logs fill the disk", actor="user")
    other = repo.propose_hypothesis(incident.id, "A download fills the disk", actor="user")
    _, _, evidence = disk_check(repo, incident.id, hypothesis_id=hypothesis.id)
    repo.link_evidence(evidence.id, "supports", hypothesis.id, actor="user",
                       reason="the disk is 89% full")
    repo.link_evidence(evidence.id, "contradicts", other.id, actor="user",
                       reason="nothing downloads")
    records = MemoryReader().incident_records(incident.id)
    placed = layout(build_graph(records))

    assert not overlaps(placed) and inside(placed)
    assert len(quadrants(placed)) >= 3 and not covered_labels(placed)
    assert placed.present == set(placed.nodes)


# --- Replay -----------------------------------------------------------------------------------

@BOTH_DB_MODES
def test_replay_keeps_positions_and_hides_the_future(demo):
    records = MemoryReader().incident_records(demo["incident"])
    full = build_graph(records)
    final = layout(full)
    for step in range(len(records.events) + 1):
        snapshot = build_graph(records, step)
        placed = layout(snapshot, full)
        assert placed.nodes == final.nodes
        shown = {node.id for node in snapshot.nodes if node.id != "rules"}
        assert {placed.alias.get(node_id, node_id) for node_id in shown} == placed.present
        assert placed.present_edges <= {edge.id for edge in placed.edges} | {
            edge_id(edge) for edge in snapshot.edges}


@BOTH_DB_MODES
def test_a_single_early_observation_is_shown_by_the_group_card(demo):
    records = MemoryReader().incident_records(demo["incident"])
    full = build_graph(records)
    early = build_graph(records, 3)     # incident created, started, one observation
    single = next(node for node in early.nodes if node.kind in ("observation",
                                                                 "observation_group"))
    placed = layout(early, full)
    assert placed.alias.get(single.id, single.id) == "observations"
    assert "observations" in placed.present
    assert demo["yes"] not in placed.present


def test_angles_are_normalized():
    for value in (-540, -180, 0, 180, 360, 725):
        assert -180 < rings._norm(value) <= 180
    assert rings._diff(170, -170) == pytest.approx(20)
    assert math.isclose(rings._signed(10, 350), 20)
