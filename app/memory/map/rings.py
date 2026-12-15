"""The incident's memory as rings around the symptom (Memory page v2, spec section 2).

Pure geometry, no UI toolkit: the input is a ``MemoryGraph`` from ``build_graph``, the
output a ``RingLayout`` with every card's centre and size, every edge's path and the cause
chain. The page component and the SVG export draw the same layout.

Rings (scene units; the rings are ellipses, because the cards are wide):

    0  the incident (centre)      2  hypotheses      4  evidence
    1  observations               3  checks (actions)

A tool result is a small dot on the line from its check to its evidence; the rules node is
not drawn (a status set by a rule is a badge on the hypothesis). Everything is
deterministic: the same graph gives the same geometry.

Placement: hypotheses evenly from the upper left in order of creation; a check is turned clockwise
from the hypothesis it tests (less when there are many hypotheses; several checks spread
by ``SPREAD``) and evidence the same way from its check, so a chain winds around the
symptom instead of standing on one ray;
observations in the sector farthest from everything else. Cards that still overlap are
slid along their ring; if that cannot separate them, the last cards of the most crowded
ring fold into one "+N" card.
"""

from dataclasses import dataclass, field
import math

from app.memory.map.graph import MemoryGraph

SCENE = (760, 880)              # width, height of the graph area (the width is the page column)
CENTER = (380.0, 440.0)
RADII = {1: (150, 118), 2: (222, 208), 3: (272, 302), 4: (280, 392)}  # ring -> (rx, ry)
RING_OF = {"incident": 0, "observation": 1, "observation_group": 1, "hypothesis": 2,
           "action": 3, "evidence": 4}
SIZE = {"incident": (84, 84), "observation": (156, 36), "observation_group": (156, 36),
        "hypothesis": (184, 62), "action": (168, 48), "evidence": (196, 76),
        "more": (70, 32), "tool_result": (12, 12)}
LIMIT = 8                       # cards per ring before the rest fold into "+N"
# (angle of the first hypothesis, degrees from a hypothesis to its check and from the check
# to its evidence): the first variant without overlaps is used, else the least crowded is folded.
VARIANTS = tuple((start, turn) for turn in (45.0, 30.0, 20.0, 10.0, 0.0)
                 for start in (-135.0, -110.0, -155.0, -90.0))
SPREAD = 20.0                   # degrees between checks of one hypothesis (evidence of one check)
GAP = 6.0                       # the least free space between two cards
STEP = 1.5                      # degrees a card slides per relaxation round
ROUNDS = 160
CURVE = 0.22                    # how far a line's control point is pulled to the centre
# Sideways bends (share of the length) tried for an evidence link, the gentlest first: the
# first one whose curve and label clear the cards is taken.
BOWS = (0.10, -0.10, 0.25, -0.25, 0.45, -0.45, 0.7, -0.7, 1.0, -1.0, 1.4, -1.4)
LABEL = (100, 20)               # room for the word on an evidence link
STRUCTURE = ("has", "tests", "produced", "recorded")
EVIDENTIAL = ("supports", "contradicts")


@dataclass(frozen=True)
class Placed:
    id: str
    kind: str                   # a Node.kind, or "more" for a folded "+N" card
    ring: int
    x: float                    # centre
    y: float
    w: float
    h: float
    angle: float                # degrees, 0 = right, 90 = down (screen)
    members: tuple[str, ...] = ()   # "more": the folded node ids

    def box(self, gap: float = 0.0) -> tuple[float, float, float, float]:
        return (self.x - self.w / 2 - gap, self.y - self.h / 2 - gap,
                self.x + self.w / 2 + gap, self.y + self.h / 2 + gap)


@dataclass(frozen=True)
class PlacedEdge:
    id: str
    src: str                    # placed node ids
    dst: str
    kind: str
    path: str                   # SVG path (quadratic curve)
    mid: tuple[float, float]    # the point half-way along the curve (labels)
    data: dict = field(default_factory=dict, compare=False, hash=False)


@dataclass
class RingLayout:
    nodes: dict[str, Placed]
    edges: list[PlacedEdge]
    alias: dict[str, str]       # a node id of any step -> the placed node that shows it
    present: set[str]           # placed node ids that exist at the shown step
    present_edges: set[str]
    chain: set[str]             # edge ids of the cause chain (at the shown step)
    chain_nodes: set[str]
    size: tuple[int, int] = SCENE

    def placed(self, node_id: str) -> Placed | None:
        return self.nodes.get(self.alias.get(node_id, node_id))


def edge_id(edge) -> str:
    """A relation keeps its record id (Replay highlights it by that id); the others get a
    readable id from their ends."""
    return edge.data.get("id") or f"{edge.kind}:{edge.src}>{edge.dst}"


def layout(graph: MemoryGraph, full_graph: MemoryGraph | None = None,
           root_cause_id: str | None = None) -> RingLayout:
    """Place ``full_graph`` (the incident at its last step) and mark what exists in
    ``graph`` (a Replay step; the same graph when ``full_graph`` is omitted). Positions
    come from the full graph, so nothing jumps between steps."""
    full = full_graph or graph
    nodes, alias = _place(full)
    edges = _edges(full, nodes, alias)
    present = {alias.get(node.id, node.id) for node in graph.nodes
               if alias.get(node.id, node.id) in nodes}
    present_edges = {edge_id(edge) for edge in graph.edges}
    present_edges |= {placed.id for placed in edges
                      if placed.data.get("ends") and placed.data["ends"] <= present
                      and placed.data.get("structural")}
    chain = cause_chain(graph, root_cause_id)
    chain_nodes = {alias.get(end, end) for edge in graph.edges if edge_id(edge) in chain
                   for end in (edge.src, edge.dst)}
    return RingLayout(nodes=nodes, edges=edges, alias=alias, present=present & set(nodes),
                      present_edges=present_edges, chain=chain, chain_nodes=chain_nodes)


def cause_chain(graph: MemoryGraph, root_cause_id: str | None = None) -> set[str]:
    """Edge ids of the chain incident -> cause -> its checks -> the evidence that supports it.

    The cause is ``root_cause_id`` when that hypothesis is on the graph and the incident is
    closed at this step; otherwise every supported hypothesis. No cause: an empty set."""
    hypotheses = {node.id: node for node in graph.nodes if node.kind == "hypothesis"}
    incident = next((node for node in graph.nodes if node.kind == "incident"), None)
    closed = bool(incident and incident.data.get("closed_by"))
    if root_cause_id and root_cause_id in hypotheses and closed:
        causes = {root_cause_id}
    else:
        causes = {key for key, node in hypotheses.items()
                  if node.data.get("status") == "supported"}
    if not causes:
        return set()
    chain: set[str] = set()
    supporting: set[str] = set()
    for edge in graph.edges:
        if edge.kind == "has" and edge.dst in causes:
            chain.add(edge_id(edge))
        elif (edge.kind == "supports" and edge.dst in causes
              and edge.data.get("status") != "refuted"):
            chain.add(edge_id(edge))
            supporting.add(edge.src)
    # Walk back from the supporting evidence: tool result, check, and the check's test edge.
    into = {}
    for edge in graph.edges:
        if edge.kind in ("produced", "recorded", "tests"):
            into.setdefault(edge.dst, []).append(edge)
    frontier = list(supporting)
    seen = set(frontier)
    while frontier:
        current = frontier.pop()
        for edge in into.get(current, []):
            if edge.kind == "tests" and edge.src not in causes:
                continue
            chain.add(edge_id(edge))
            if edge.src not in seen and edge.src not in causes:
                seen.add(edge.src)
                frontier.append(edge.src)
    return chain


# --- placement --------------------------------------------------------------------------------

_PLACED: dict[tuple, tuple] = {}    # the last placements: a page rerun does not repeat the search


def _place(graph: MemoryGraph) -> tuple[dict[str, Placed], dict[str, str]]:
    """Placement depends only on the ids, kinds and edges of the graph."""
    key = (tuple((node.id, node.kind, tuple(node.data.get("members", ()))) for node in graph.nodes),
           tuple((edge.src, edge.dst, edge.kind) for edge in graph.edges))
    if key not in _PLACED:
        if len(_PLACED) >= 16:
            _PLACED.pop(next(iter(_PLACED)), None)
        _PLACED[key] = _search(graph)
    nodes, alias = _PLACED[key]
    return dict(nodes), dict(alias)


def _search(graph: MemoryGraph) -> tuple[dict[str, Placed], dict[str, str]]:
    by_ring: dict[int, list] = {}
    for node in graph.nodes:
        if node.kind in RING_OF:
            by_ring.setdefault(RING_OF[node.kind], []).append(node)
    limits = {ring: LIMIT for ring in (1, 2, 3, 4)}
    best, least = VARIANTS[-1], None
    for variant in VARIANTS:
        angles, alias, folded = _angles(graph, by_ring, limits, *variant)
        placed = _relax(_cards(by_ring, angles, folded))
        crowding = sum(_overlap_rings(placed).values())
        if least is None or crowding < least:
            best, least = variant, crowding
        if not crowding:
            break
    else:
        placed, alias = _fold_rings(graph, by_ring, limits, best)
    nodes = {item.id: item for item in placed}
    _place_tool_results(graph, nodes, alias)
    # Members of a folded observation group seen alone at an earlier Replay step.
    for node in graph.nodes:
        if node.kind == "observation_group":
            for member in node.data.get("members", []):
                alias.setdefault(member, alias.get(node.id, node.id))
    return nodes, alias


def _fold_rings(graph, by_ring, limits, variant) -> tuple[list[Placed], dict[str, str]]:
    """The cards of one variant, folded one by one until nothing overlaps."""
    limits = dict(limits)
    while True:
        angles, alias, folded = _angles(graph, by_ring, limits, *variant)
        placed = _relax(_cards(by_ring, angles, folded))
        crowded = _overlap_rings(placed)
        if not crowded:
            break
        # Fold one more card of the most crowded ring (the outermost on a tie).
        ring = max(crowded, key=lambda key: (crowded[key], key))
        count = len(by_ring.get(ring, []))
        limits[ring] = max(1, min(limits[ring], count) - 1)
        if all(limits[key] == 1 for key in crowded):
            break   # cannot happen with the sizes above (tested); never loop for ever
    return placed, alias


def _angles(graph, by_ring, limits, start, turn):
    """Ideal angle of every card, which nodes fold into "+N" (ring -> member ids)."""
    angles: dict[str, float] = {}
    alias: dict[str, str] = {}
    folded: dict[int, list[str]] = {}

    def fold(ring: int) -> list:
        items = by_ring.get(ring, [])
        if len(items) <= limits[ring]:
            return items
        keep = items[:limits[ring] - 1]
        folded[ring] = [item.id for item in items[limits[ring] - 1:]]
        for item_id in folded[ring]:
            alias[item_id] = f"more:{ring}"
        return keep

    hypotheses = fold(2)
    slots = len(hypotheses) + (1 if 2 in folded else 0)
    for index, node in enumerate(hypotheses):
        angles[node.id] = _norm(start + index * 360.0 / slots)
    if 2 in folded:
        angles["more:2"] = _norm(start + len(hypotheses) * 360.0 / slots)

    turn = min(turn, 360.0 / max(slots, 1) / 3)

    def angle_of(node_id: str) -> float | None:
        return angles.get(alias.get(node_id, node_id))

    def turned(node_id: str, turns: int = 1) -> float | None:
        base = angle_of(node_id)
        return None if base is None else _norm(base + turns * turn)

    # Checks: one turn from the hypothesis they test.
    tests = {edge.dst: edge.src for edge in graph.edges if edge.kind == "tests"}
    actions = fold(3)
    groups: dict[float | None, list[str]] = {}
    for node in actions:
        groups.setdefault(turned(tests.get(node.id, "")), []).append(node.id)
    _spread(groups, angles)
    if 3 in folded:
        angles["more:3"] = _free(angles)

    # Evidence: one turn from its check (through the tool result), else two turns from the
    # hypothesis it is linked to.
    result_of = {edge.dst: edge.src for edge in graph.edges if edge.kind == "produced"}
    source = {edge.dst: edge.src for edge in graph.edges if edge.kind == "recorded"}
    linked = {}
    for edge in graph.edges:
        if edge.kind in EVIDENTIAL:
            linked.setdefault(edge.src, edge.dst)
    evidence = fold(4)
    groups = {}
    for node in evidence:
        origin = source.get(node.id, "")
        check = result_of.get(origin)
        anchor = turned(check) if check else None
        if anchor is None:
            anchor = turned(linked.get(node.id, ""), 2)
        groups.setdefault(anchor, []).append(node.id)
    _spread(groups, angles)
    if 4 in folded:
        angles["more:4"] = _free(angles)

    # Observations: the sector farthest from everything placed so far.
    observations = fold(1)
    if observations:
        centre = _free(angles)
        for index, node in enumerate(observations):
            angles[node.id] = _norm(centre + (index - (len(observations) - 1) / 2) * SPREAD)
    if 1 in folded:
        angles["more:1"] = _free(angles)
    return angles, alias, folded


def _spread(groups: dict, angles: dict[str, float]) -> None:
    for anchor, members in groups.items():
        base = anchor if anchor is not None else _free(angles)
        for index, node_id in enumerate(members):
            angles[node_id] = _norm(base + (index - (len(members) - 1) / 2) * SPREAD)


def _free(angles: dict[str, float]) -> float:
    """The angle farthest from the cards placed so far (ties: the one nearest the left)."""
    taken = [value for value in angles.values() if value is not None]
    if not taken:
        return 180.0
    candidates = [_norm(180.0 + step * 5.0) for step in range(72)]
    return max(candidates, key=lambda angle: (round(min(_diff(angle, value) for value in taken), 6),
                                              -_diff(angle, 180.0)))


def _cards(by_ring, angles, folded) -> list[Placed]:
    cards = []
    for ring, items in sorted(by_ring.items()):
        for node in items:
            if ring == 0:
                cards.append(_card(node.id, node.kind, 0, 0.0))
            elif node.id in angles:
                cards.append(_card(node.id, node.kind, ring, angles[node.id]))
    for ring, members in sorted(folded.items()):
        cards.append(_card(f"more:{ring}", "more", ring, angles[f"more:{ring}"],
                           tuple(members)))
    return cards


def _card(node_id, kind, ring, angle, members=()) -> Placed:
    w, h = SIZE[kind]
    x, y = _point(ring, angle)
    return Placed(node_id, kind, ring, round(x, 2), round(y, 2), w, h, round(angle, 3),
                  members)


def _point(ring: int, angle: float) -> tuple[float, float]:
    if ring == 0:
        return CENTER
    rx, ry = RADII[ring]
    rad = math.radians(angle)
    return CENTER[0] + rx * math.cos(rad), CENTER[1] + ry * math.sin(rad)


def _relax(cards: list[Placed]) -> list[Placed]:
    """Slide overlapping cards apart along their rings: the outer card moves; two cards of
    one ring both move. Deterministic (fixed order, fixed step)."""
    cards = list(cards)
    for _ in range(ROUNDS):
        moved = False
        for i in range(len(cards)):
            for j in range(i + 1, len(cards)):
                a, b = cards[i], cards[j]
                if not _overlap(a, b):
                    continue
                moved = True
                if a.ring == b.ring:
                    sign = 1 if _signed(a.angle, b.angle) >= 0 else -1
                    cards[i] = _card(a.id, a.kind, a.ring, _norm(a.angle + sign * STEP), a.members)
                    cards[j] = _card(b.id, b.kind, b.ring, _norm(b.angle - sign * STEP), b.members)
                else:
                    inner, outer, index = (a, b, j) if a.ring < b.ring else (b, a, i)
                    # The outer card turns towards the nearer vertical, where the rings are
                    # far apart (the cards are wide, so the side has no room for two rings).
                    sign = 1 if math.sin(math.radians(outer.angle)) * math.cos(
                        math.radians(outer.angle)) >= 0 else -1
                    if abs(math.cos(math.radians(outer.angle))) < 0.2:
                        sign = 1 if _signed(outer.angle, inner.angle) >= 0 else -1
                    cards[index] = _card(outer.id, outer.kind, outer.ring,
                                         _norm(outer.angle + sign * STEP), outer.members)
        if not moved:
            break
    return cards


def _overlap(a: Placed, b: Placed) -> bool:
    ax0, ay0, ax1, ay1 = a.box(GAP / 2)
    bx0, by0, bx1, by1 = b.box(GAP / 2)
    return ax0 < bx1 and bx0 < ax1 and ay0 < by1 and by0 < ay1


def _overlap_rings(cards: list[Placed]) -> dict[int, int]:
    counts: dict[int, int] = {}
    for i, a in enumerate(cards):
        for b in cards[i + 1:]:
            if _overlap(a, b):
                for ring in {a.ring, b.ring} - {0}:
                    counts[ring] = counts.get(ring, 0) + 1
    return counts


def _place_tool_results(graph, nodes: dict[str, Placed], alias: dict[str, str]) -> None:
    """A tool result sits half-way along the curve from its check to its evidence."""
    check = {edge.dst: edge.src for edge in graph.edges if edge.kind == "produced"}
    recorded = {edge.src: edge.dst for edge in graph.edges if edge.kind == "recorded"}
    w, h = SIZE["tool_result"]
    for node in graph.nodes:
        if node.kind != "tool_result":
            continue
        start = nodes.get(alias.get(check.get(node.id, ""), check.get(node.id, "")))
        if start is None:
            continue
        end = nodes.get(alias.get(recorded.get(node.id, ""), recorded.get(node.id, "")))
        if end is not None:
            x, y = _curve_point((start.x, start.y), _control((start.x, start.y), (end.x, end.y)),
                                (end.x, end.y), 0.5)
        else:
            x, y = _point(4, start.angle)
            x, y = (start.x + x) / 2, (start.y + y) / 2
        nodes[node.id] = Placed(node.id, "tool_result", 3, round(x, 2), round(y, 2), w, h,
                                start.angle)


# --- edges ------------------------------------------------------------------------------------

def _edges(graph: MemoryGraph, nodes: dict[str, Placed], alias: dict[str, str]) -> list[PlacedEdge]:
    out: list[PlacedEdge] = []
    seen: set[str] = set()
    labels: list[tuple[float, float]] = []
    for edge in graph.edges:
        if edge.kind == "sets_status":
            continue
        src, dst = alias.get(edge.src, edge.src), alias.get(edge.dst, edge.dst)
        if src not in nodes or dst not in nodes or src == dst:
            continue
        key = edge_id(edge)
        if key in seen:
            continue
        seen.add(key)
        a, b = nodes[src], nodes[dst]
        if edge.kind == "produced" or edge.kind == "recorded" and a.kind == "tool_result":
            path, mid = _split_path(graph, edge, nodes, alias)
        else:
            control = (_clear_bow(a, b, nodes, labels) if edge.kind in EVIDENTIAL
                       else _control((a.x, a.y), (b.x, b.y)))
            path = _path((a.x, a.y), control, (b.x, b.y))
            mid = _curve_point((a.x, a.y), control, (b.x, b.y), 0.5)
            if edge.kind in EVIDENTIAL:
                labels.append(mid)
        out.append(PlacedEdge(
            key, src, dst, edge.kind, path, (round(mid[0], 2), round(mid[1], 2)),
            data={**edge.data, "ends": {src, dst}, "structural": edge.kind in STRUCTURE}))
    return out


def _split_path(graph, edge, nodes, alias):
    """Check -> result and result -> evidence: the two halves of one curve, so the line
    from the check to its evidence looks like one stroke with the result dot on it."""
    check = {e.dst: e.src for e in graph.edges if e.kind == "produced"}
    recorded = {e.src: e.dst for e in graph.edges if e.kind == "recorded"}
    result = edge.dst if edge.kind == "produced" else edge.src
    start = nodes[alias.get(check.get(result, ""), check.get(result, ""))]
    end_id = recorded.get(result)
    end = nodes.get(alias.get(end_id, end_id)) if end_id else None
    dot = nodes[result]
    if end is None:
        control = _control((start.x, start.y), (dot.x, dot.y))
        return (_path((start.x, start.y), control, (dot.x, dot.y)),
                _curve_point((start.x, start.y), control, (dot.x, dot.y), 0.5))
    p0, p2 = (start.x, start.y), (end.x, end.y)
    p1 = _control(p0, p2)
    # de Casteljau at t = 0.5
    q0 = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
    q1 = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
    m = ((q0[0] + q1[0]) / 2, (q0[1] + q1[1]) / 2)
    if edge.kind == "produced":
        return _path(p0, q0, m), _curve_point(p0, q0, m, 0.5)
    return _path(m, q1, p2), _curve_point(m, q1, p2, 0.5)


def _control(a, b) -> tuple[float, float]:
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    return (mid[0] + (CENTER[0] - mid[0]) * CURVE, mid[1] + (CENTER[1] - mid[1]) * CURVE)


def _clear_bow(a: Placed, b: Placed, nodes: dict[str, Placed],
               labels: list[tuple[float, float]]) -> tuple[float, float]:
    """The control point of an evidence link: the gentlest bend whose curve does not run
    under other cards and whose label covers neither a card nor another label."""
    cards = [item for item in nodes.values() if item.kind != "tool_result"]
    start, end = (a.x, a.y), (b.x, b.y)
    best, best_cost = None, None
    for share in BOWS:
        control = _bow(start, end, share)
        mid = _curve_point(start, control, end, 0.5)
        covered = sum(_meets(mid, LABEL, (item.x, item.y), (item.w, item.h)) for item in cards)
        covered += sum(_meets(mid, LABEL, other, LABEL) for other in labels)
        if not (LABEL[0] / 2 <= mid[0] <= SCENE[0] - LABEL[0] / 2
                and LABEL[1] / 2 <= mid[1] <= SCENE[1] - LABEL[1] / 2):
            covered += 1
        points = [_curve_point(start, control, end, step / 24) for step in range(1, 24)]
        under = sum(_meets(point, (0, 0), (item.x, item.y), (item.w, item.h))
                    for item in cards if item.id not in (a.id, b.id) for point in points)
        cost = (covered, under)
        if best_cost is None or cost < best_cost:
            best, best_cost = control, cost
        if cost == (0, 0):
            break
    return best


def _meets(a, a_size, b, b_size) -> bool:
    """Two boxes given by their centres and sizes overlap."""
    return (abs(a[0] - b[0]) < (a_size[0] + b_size[0]) / 2
            and abs(a[1] - b[1]) < (a_size[1] + b_size[1]) / 2)


def _bow(a, b, share: float) -> tuple[float, float]:
    """A control point beside the line a-b, ``share`` of its length away."""
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    dx, dy = b[0] - a[0], b[1] - a[1]
    return (mid[0] - dy * share, mid[1] + dx * share)


def _curve_point(a, c, b, t) -> tuple[float, float]:
    return ((1 - t) ** 2 * a[0] + 2 * (1 - t) * t * c[0] + t ** 2 * b[0],
            (1 - t) ** 2 * a[1] + 2 * (1 - t) * t * c[1] + t ** 2 * b[1])


def _path(a, c, b) -> str:
    return (f"M{a[0]:.1f} {a[1]:.1f} Q{c[0]:.1f} {c[1]:.1f} {b[0]:.1f} {b[1]:.1f}")


# --- angles -----------------------------------------------------------------------------------

def _norm(angle: float) -> float:
    """-180 < angle <= 180."""
    value = math.fmod(angle, 360.0)
    if value <= -180.0:
        value += 360.0
    elif value > 180.0:
        value -= 360.0
    return value


def _signed(a: float, b: float) -> float:
    """a - b in (-180, 180]."""
    return _norm(a - b)


def _diff(a: float, b: float) -> float:
    return abs(_signed(a, b))
