"""Where the cards of the memory graph stand and how the branches reach them.

All in the stage's own units (``STAGE`` = 960 x 760; the page scales the stage).
The J mark sits in the centre; cards stand in two columns, up to three each. A branch
leaves the mark's side horizontally (branches of one side start a little apart, like the
parallel lines of the j), turns along a vertical "bus" in the free gap between the mark
and the column, and ends at the middle of the card's near edge with a dot. Corners are
rounded arcs. The bus lies outside every card, so a branch never crosses a card's text.
"""

from dataclasses import dataclass
import math
import zlib

STAGE = (960, 760)
CENTRE = (480, 380)
MARK_WIDTH = 170                         # px of the J mark (its viewBox is 256 x 236)
MARK_HEIGHT = MARK_WIDTH * 236 / 256
CARD_WIDTH = 270
CARD_MAX_HEIGHT = 236                    # the tallest card (6 lines of text) at 1400 px
COLUMN_X = {"left": 30, "right": 660}    # left edge of each column
START_X = {"left": 380, "right": 580}    # where branches leave the mark
BUS_X = {"left": 330, "right": 630}
RADIUS = 14
ROWS = {1: (380,), 2: (255, 505), 3: (130, 380, 630)}
STARTS = {1: (380,), 2: (368, 392), 3: (356, 380, 404)}
ANGLES = (-4, -3, -2, 2, 3, 4)          # degrees: a slight tilt, fixed per card


@dataclass(frozen=True)
class Placement:
    side: str
    x: float           # the card's centre
    y: float
    angle: float
    points: tuple[tuple[float, float], ...]  # the branch as a polyline (mark -> card)
    path: str          # SVG path with rounded corners
    end: tuple[float, float]                 # the dot at the card's edge


def angle_for(key: str) -> int:
    return ANGLES[zlib.crc32(key.encode()) % len(ANGLES)]


def sides(count: int) -> list[str]:
    """Card i goes right, left, right, ...: the first (most important) card on the right."""
    return ["right" if index % 2 == 0 else "left" for index in range(count)]


def place(keys: list[str]) -> list[Placement]:
    assignment = sides(len(keys))
    columns = {side: [index for index, item in enumerate(assignment) if item == side]
               for side in ("left", "right")}
    placements: dict[int, Placement] = {}
    for side, indexes in columns.items():
        rows, starts = ROWS.get(len(indexes), ()), STARTS.get(len(indexes), ())
        for index, row, start in zip(indexes, rows, starts):
            placements[index] = _placement(side, row, start, angle_for(keys[index]))
    return [placements[index] for index in range(len(keys))]


def _placement(side: str, row: float, start: float, angle: float) -> Placement:
    centre_x = COLUMN_X[side] + CARD_WIDTH / 2
    # the middle of the near edge, turned with the card around its centre
    direction = 1 if side == "left" else -1
    radians = math.radians(angle)
    edge_x = centre_x + direction * CARD_WIDTH / 2 * math.cos(radians)
    edge_y = row + direction * CARD_WIDTH / 2 * math.sin(radians)
    if abs(edge_y - start) < 2 * RADIUS:
        # nearly level (the middle card, tilted): a straight branch from the same height
        points = ((START_X[side], edge_y), (edge_x, edge_y))
    else:
        points = ((START_X[side], start), (BUS_X[side], start), (BUS_X[side], edge_y),
                  (edge_x, edge_y))
    return Placement(side, centre_x, row, angle, points, rounded_path(points),
                     (edge_x, edge_y))


def rounded_path(points, radius: float = RADIUS) -> str:
    """An orthogonal polyline with each corner replaced by an arc of ``radius`` (or less
    where a segment is short)."""
    out = [f"M{points[0][0]:.1f} {points[0][1]:.1f}"]
    for previous, corner, following in zip(points, points[1:], points[2:]):
        before = _len(previous, corner)
        after = _len(corner, following)
        r = min(radius, before / 2, after / 2)
        if r < 0.5:
            out.append(f"L{corner[0]:.1f} {corner[1]:.1f}")
            continue
        a = _toward(corner, previous, r)
        b = _toward(corner, following, r)
        cross = ((corner[0] - previous[0]) * (following[1] - corner[1])
                 - (corner[1] - previous[1]) * (following[0] - corner[0]))
        sweep = 1 if cross > 0 else 0
        out.append(f"L{a[0]:.1f} {a[1]:.1f}A{r:.1f} {r:.1f} 0 0 {sweep} {b[0]:.1f} {b[1]:.1f}")
    out.append(f"L{points[-1][0]:.1f} {points[-1][1]:.1f}")
    return "".join(out)


def card_corners(placement: Placement, height: float = CARD_MAX_HEIGHT):
    """The four corners of a card (turned), for the crossing test."""
    radians = math.radians(placement.angle)
    cos, sin = math.cos(radians), math.sin(radians)
    out = []
    for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        x, y = dx * CARD_WIDTH / 2, dy * height / 2
        out.append((placement.x + x * cos - y * sin, placement.y + x * sin + y * cos))
    return out


def mark_box() -> tuple[float, float, float, float]:
    x, y = CENTRE
    return (x - MARK_WIDTH / 2, y - MARK_HEIGHT / 2, x + MARK_WIDTH / 2, y + MARK_HEIGHT / 2)


def _len(a, b) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _toward(origin, target, distance):
    length = _len(origin, target)
    return (origin[0] + (target[0] - origin[0]) * distance / length,
            origin[1] + (target[1] - origin[1]) * distance / length)
