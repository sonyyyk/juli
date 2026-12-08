"""Isometric geometry of the monitoring components, from values only (no UI, no I/O).

Projection and the shapes come from the prototype ``docs/design/monitoring/iso.py``.
Values are percentages 0..100 (clamped) or ``None`` when unknown; ``None`` is never
drawn as zero: the caller shows the "no data" state instead. Every object has its own
``VIEW`` box (320 x 300) and the scene scales it to the column width.
"""

from collections.abc import Iterable, Sequence
import math

COS30, SIN30 = math.cos(math.pi / 6), 0.5
VIEW = (320, 300)

Point = tuple[float, float]


def project(x: float, y: float, z: float, ox: float, oy: float, s: float = 1.0) -> Point:
    """Plane coordinates (x, y on the floor, z up) -> picture coordinates."""
    return ox + (x - y) * COS30 * s, oy + (x + y) * SIN30 * s - z * s


def flat(points: Iterable[tuple[float, float, float]], ox: float, oy: float,
         s: float = 1.0) -> list[float]:
    """Projected points as a flat list [x0, y0, x1, y1, ...] (rounded to 0.1)."""
    out: list[float] = []
    for x, y, z in points:
        px, py = project(x, y, z, ox, oy, s)
        out += [round(px, 1), round(py, 1)]
    return out


def clamp(value: float | None) -> float | None:
    if value is None:
        return None
    return min(100.0, max(0.0, float(value)))


def box_faces(x, y, z, w, d, h, ox, oy, s=1.0) -> dict[str, list[float]]:
    """The three visible faces of a box (left, right, top) as flat point lists."""
    top = [(x, y, z + h), (x + w, y, z + h), (x + w, y + d, z + h), (x, y + d, z + h)]
    left = [(x, y + d, z), (x + w, y + d, z), (x + w, y + d, z + h), (x, y + d, z + h)]
    right = [(x + w, y, z), (x + w, y + d, z), (x + w, y + d, z + h), (x + w, y, z + h)]
    return {"left": flat(left, ox, oy, s), "right": flat(right, ox, oy, s),
            "top": flat(top, ox, oy, s)}


def floor_lines(n: int, step: float, ox: float, oy: float, s: float = 1.0
                ) -> list[tuple[float, float, float, float]]:
    """The dashed floor grid: (x1, y1, x2, y2) of every line."""
    lines = []
    for i in range(n + 1):
        a, b = project(i * step, 0, 0, ox, oy, s), project(i * step, n * step, 0, ox, oy, s)
        c, d = project(0, i * step, 0, ox, oy, s), project(n * step, i * step, 0, ox, oy, s)
        lines += [(*a, *b), (*c, *d)]
    return [tuple(round(v, 1) for v in line) for line in lines]


# --- processor: a flat 4 x 4 chip ----------------------------------------------------------------
CPU_ORIGIN = (160, 90)
CPU_CELLS = 16
CPU_HOT = 90.0          # above this the chip glows (spec)
PSI_FULL = 25.0         # PSI some avg10 at or above 25 % gives the full glow (as the bloom)
FLICKER_DELAYS = (0.0, 0.3, 0.6, 0.9, 1.2, 1.5)  # the prototype's delays, seconds
FLICKER_PERIOD = 1.8


def cpu_cell_xy(i: int, j: int) -> tuple[float, float]:
    return 27 + i * 34, 27 + j * 34


def cpu_cell_order() -> list[tuple[int, int]]:
    """The fixed order cells light up in: a spiral out from the centre. More load adds
    cells and never reshuffles the ones already lit."""
    def key(cell):
        i, j = cell
        dx, dy = i - 1.5, j - 1.5
        return round(math.hypot(dx, dy), 3), round(math.atan2(dy, dx) % (2 * math.pi), 3)
    return sorted(((i, j) for i in range(4) for j in range(4)), key=key)


def cpu_lit(cpu: float | None) -> int:
    """How many cells are lit: round(CPU % / 100 x 16); unknown -> 0."""
    value = clamp(cpu)
    return 0 if value is None else int(math.floor(value / 100 * CPU_CELLS + 0.5))


def glow(value: float | None, psi: float | None, hot: float = CPU_HOT) -> float:
    """Halo strength 0..1: full above ``hot`` %, otherwise PSI some avg10 / 25 %."""
    strong = 1.0 if (clamp(value) or 0.0) > hot else 0.0
    pressure = 0.0 if psi is None else min(1.0, max(0.0, psi / PSI_FULL))
    return max(strong, pressure)


# --- memory: a stack of four plates --------------------------------------------------------------
RAM_ORIGIN = (170, 90)
RAM_PLATES = 4
RAM_PLATE = (20, 40, 150, 70, 8)   # x, y, width, depth, height
RAM_GAP = 26                       # vertical step between plates


def ram_fractions(ram: float | None) -> list[float]:
    """Fill of each plate from the bottom: every plate holds 25 % (41 % -> 1, .64, 0, 0)."""
    value = clamp(ram)
    if value is None:
        return [0.0] * RAM_PLATES
    share = 100 / RAM_PLATES
    return [round(min(1.0, max(0.0, (value - share * k) / share)), 4) for k in range(RAM_PLATES)]


def ram_plate_z(k: int) -> float:
    return 10 + k * RAM_GAP


def ram_fill(k: int, fraction: float) -> list[float]:
    """The gold part of plate ``k``'s top face (zero width when empty)."""
    x, y, w, d, h = RAM_PLATE
    z = ram_plate_z(k) + h
    width = w * fraction
    return flat([(x, y, z), (x + width, y, z), (x + width, y + d, z), (x, y + d, z)], *RAM_ORIGIN)


# --- disk: a cylinder with liquid ----------------------------------------------------------------
DISK_ORIGIN = (150, 240)    # centre of the bottom ellipse
DISK_RX, DISK_RY, DISK_H = 78, 40, 150
DISK_TAG_X = DISK_ORIGIN[0] + DISK_RX + 14
DISK_TAG_MIN_Y, DISK_TAG_MAX_Y = 20.0, DISK_ORIGIN[1] + 4.0


def disk_level(disk: float | None) -> dict[str, float]:
    """Liquid height ``h``, the level line ``y`` and where the percentage tag sits."""
    value = clamp(disk)
    height = 0.0 if value is None else round(DISK_H * value / 100, 1)
    y = round(DISK_ORIGIN[1] - height, 1)
    tag_y = min(DISK_TAG_MAX_Y, max(DISK_TAG_MIN_Y, y + 5))
    return {"height": height, "y": y, "tag_y": round(tag_y, 1),
            "surface": 0.0 if height == 0 else 1.0}


# --- network: two nodes and a dashed path with running dots --------------------------------------
NET_ORIGIN = (160, 60)
NET_NODE_A = (10, 124, 0, 40, 40, 26)    # left
NET_NODE_B = (130, 10, 0, 40, 40, 26)    # right
NET_PATH = ((50, 144, 0), (150, 144, 0), (150, 50, 0))  # an L along the floor axes
NET_MAX_DOTS = 5
NET_IDLE_DOTS = 3            # shown standing still when the rate is unknown
NET_SPEED = (20.0, 180.0)    # px/s along the path at 0 % and at 100 %


def network_path() -> list[float]:
    return flat(NET_PATH, *NET_ORIGIN)


def network_flow(percent: float | None) -> dict[str, float | int | bool]:
    """Dots and their speed: more traffic -> more and faster dots; unknown -> standing."""
    value = clamp(percent)
    if value is None:
        return {"dots": NET_IDLE_DOTS, "speed": 0.0, "moving": False}
    dots = 1 + int(math.floor(4 * value / 100 + 0.5))
    speed = NET_SPEED[0] + (NET_SPEED[1] - NET_SPEED[0]) * value / 100
    return {"dots": dots, "speed": round(speed, 1), "moving": True}


# --- JULI memory: a 3 x 3 x 3 cube of cubes ------------------------------------------------------
CUBE_ORIGIN = (160, 110)
CUBE_N, CUBE_SIZE, CUBE_GAP = 3, 36, 4
CUBE_SLOTS = CUBE_N ** 3


def cube_xyz(i: int, j: int, k: int) -> tuple[float, float, float]:
    step = CUBE_SIZE + CUBE_GAP
    return 30 + i * step, 30 + j * step, k * step


def cube_paint_order() -> list[tuple[int, int, int]]:
    """Back to front, bottom to top (painter's algorithm for the iso view)."""
    cells = [(i, j, k) for k in range(CUBE_N) for j in range(CUBE_N) for i in range(CUBE_N)]
    return sorted(cells, key=lambda c: (c[0] + c[1] + c[2], c[2], c[0]))


def cube_light_order() -> list[tuple[int, int, int]]:
    """The fixed order cubes light up in: bottom layer first, front (nearest) first."""
    cells = [(i, j, k) for k in range(CUBE_N) for j in range(CUBE_N) for i in range(CUBE_N)]
    return sorted(cells, key=lambda c: (c[2], -(c[0] + c[1]), c[0]))


def cubes_lit(count: int | None) -> int:
    """How many cubes are lit: the number of confirmed records, at most 27."""
    if count is None or count < 0:
        return 0
    return min(int(count), CUBE_SLOTS)


def recall_cube(count: int | None) -> tuple[int, int, int] | None:
    """The cube that "surfaces" from time to time: the last lit one (none when empty)."""
    lit = cubes_lit(count)
    return cube_light_order()[lit - 1] if lit else None


def cube_offset(cell: tuple[int, int, int] | None) -> tuple[float, float]:
    """Where the recall cube is moved to (from the slot (0, 0, 0))."""
    if cell is None:
        return 0.0, 0.0
    x0, y0 = project(*cube_xyz(0, 0, 0), *CUBE_ORIGIN)
    x1, y1 = project(*cube_xyz(*cell), *CUBE_ORIGIN)
    return round(x1 - x0, 1), round(y1 - y0, 1)


# --- 15-minute lines -----------------------------------------------------------------------------
SPARK = (240, 40)          # width, height of one small line
SPARK_WINDOW = 15 * 60     # seconds
SPARK_GAP = 30.0           # seconds without a value break the line


def spark_path(points: Sequence[tuple[float, float | None]], now: float,
               window: float = SPARK_WINDOW, gap: float = SPARK_GAP) -> str:
    """SVG path ``d`` of (unix seconds, percent or None) over the last ``window`` seconds.

    The line breaks on a None and on a gap longer than ``gap``: nothing is drawn where
    nothing was measured. A lone point is a short dash so it stays visible.
    """
    width, height = SPARK
    start = now - window
    parts: list[str] = []
    previous: float | None = None
    run: list[tuple[float, float]] = []

    def flush():
        if len(run) == 1:
            x, y = run[0]
            parts.append(f"M{max(0.0, x - 1):.1f} {y:.1f}H{min(width, x + 1):.1f}")
        elif run:
            parts.append("M" + "L".join(f"{x:.1f} {y:.1f}" for x, y in run))
        run.clear()

    for moment, value in sorted((p for p in points if p[0] >= start and p[0] <= now),
                                key=lambda p: p[0]):
        value = clamp(value)
        if value is None or (previous is not None and moment - previous > gap):
            flush()
        if value is not None:
            x = (moment - start) / window * width
            y = 1 + (height - 2) * (1 - value / 100)
            run.append((x, y))
        previous = moment
    flush()
    return "".join(parts)
