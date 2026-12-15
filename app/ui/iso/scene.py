"""The monitoring scene: a fixed skeleton (HTML + SVG) and a state computed from values.

``skeleton()`` draws the whole topology once: 16 cells, 4 plates, the cylinder, two
network nodes with 5 dots, 27 cubes, the small lines. It never depends on the values, so
the component mounts it once and its motion is never restarted. All motion runs from one
JS timer at ``MOTION_FPS`` (CSS animations would make the desktop window draw 60 frames a
second; see docs/monitoring_iso_report.md).
``state(values)`` is the JSON the component gets every 10 s: attributes to move to
(tweened by the browser in 0.8 s), classes, texts. ``css()`` holds every colour, all from
``app.palette``.
"""

from html import escape

from app import palette
from app.palette import rgba
from app.ui.iso import geometry as g
from app.ui.iso.data import MonitorValues

OBJECTS = (("cpu", "Процесор"), ("memory", "Пам'ять"), ("disk", "Диск"),
           ("network", "Мережа"), ("juli", "Пам'ять JULI"))
SPARKS = (("cpu", "Процесор"), ("memory", "Пам'ять"), ("disk", "Диск"),
          ("psi", "Тиск (PSI), з моменту відкриття"))
SERIES_KEY = {"cpu": "cpu_usage", "memory": "memory_usage", "disk": "disk_usage", "psi": "psi"}
DURATION = 0.8          # seconds of a change
BREATH_PERIOD, BREATH_SHIFT = 3.0, 0.15
RECALL_PERIOD = 8.0
MOTION_FPS = 4          # frames a second of all motion (measured: docs/monitoring_iso_report.md)
HERO_TOP = 120          # px from the top of the component to the headline: below the bright
                        # part of the glow (contrast tested), with the objects still in view
# The layout follows the width of the scene itself (a container query), not of the screen:
# up to STACK_BELOW px the five objects stand in one column, each with its name and value
# beside it. Half of a 1920 px screen is a scene of 870 px, so it is stacked.
STACK_BELOW = 900
NARROW_BELOW = 560      # px: the small lines in one column too

LINE, GOLD = palette.ISO_LINE, palette.ISO_ACCENT


def _pts(values: list[float]) -> str:
    return " ".join(f"{values[i]:.1f},{values[i + 1]:.1f}" for i in range(0, len(values), 2))


def _box(prefix: str, faces: dict[str, list[float]], cls: str = "outline") -> str:
    return "".join(f'<polygon class="{cls} {name}" points="{_pts(faces[name])}"'
                   + (f' id="{prefix}-{name}"' if prefix else "") + "/>"
                   for name in ("left", "right", "top"))


def _floor(n: int, step: float, ox: float, oy: float) -> str:
    return "".join(f'<line class="floor" x1="{a}" y1="{b}" x2="{c}" y2="{d}"/>'
                   for a, b, c, d in g.floor_lines(n, step, ox, oy))


def _svg(name: str, body: str) -> str:
    width, height = g.VIEW
    return (f'<svg class="obj" viewBox="0 0 {width} {height}" aria-hidden="true" '
            f'focusable="false">{body}</svg>')


def _cpu() -> str:
    ox, oy = g.CPU_ORIGIN
    out = _floor(6, 30, ox, oy)
    slab = g.box_faces(15, 15, 0, 150, 150, 14, ox, oy)
    out += f'<polygon id="cpu-halo" class="halo" points="{_pts(slab["top"])}" opacity="0"/>'
    out += _box("", slab)
    for number, (i, j) in enumerate(g.cpu_cell_order()):
        x, y = g.cpu_cell_xy(i, j)
        cell = g.flat([(x, y, 14), (x + 28, y, 14), (x + 28, y + 28, 14), (x, y + 28, 14)], ox, oy)
        delay = g.FLICKER_DELAYS[(i * 5 + j * 3) % len(g.FLICKER_DELAYS)]
        out += (f'<polygon id="cpu-c{number}" class="cell" points="{_pts(cell)}" '
                f'data-motion="flicker" data-period="{g.FLICKER_PERIOD}" data-offset="{delay}"/>')
    for k in range(5):
        x, y = g.project(15 + k * 33 + 10, 165, 0, ox, oy)
        out += f'<line class="pin" x1="{x:.1f}" y1="{y:.1f}" x2="{x - 8:.1f}" y2="{y + 5:.1f}"/>'
    return out


def _ram() -> str:
    ox, oy = g.RAM_ORIGIN
    out = _floor(6, 30, ox, oy)
    x, y, w, d, h = g.RAM_PLATE
    for k in range(g.RAM_PLATES):
        z = g.ram_plate_z(k)
        faces = g.box_faces(x, y, z, w, d, h, ox, oy)
        out += (f'<g class="plate" data-motion="breathe" data-period="{BREATH_PERIOD}" '
                f'data-offset="{k * BREATH_SHIFT}">'
                f'<polygon id="ram-h{k}" class="halo" points="{_pts(faces["top"])}" opacity="0"/>'
                + _box("", faces)
                + f'<polygon id="ram-f{k}" class="fill" points="{_pts(g.ram_fill(k, 0))}" opacity="0"/></g>')
    return out


def _disk() -> str:
    ox, oy = g.DISK_ORIGIN
    rx, ry, height = g.DISK_RX, g.DISK_RY, g.DISK_H
    top = oy - height
    return (
        f'<ellipse class="floor" cx="{ox}" cy="{oy + 6}" rx="{rx + 30}" ry="{ry + 12}"/>'
        f'<g class="level">'
        f'<rect id="disk-liquid" class="liquid" x="{ox - rx}" y="{oy}" width="{2 * rx}" height="0"/>'
        f'<ellipse id="disk-bottom" class="liquid" cx="{ox}" cy="{oy}" rx="{rx}" ry="{ry}" opacity="0"/>'
        f'<ellipse id="disk-surface" class="surface" cx="{ox}" cy="{oy}" rx="{rx}" ry="{ry}" opacity="0"/>'
        f'</g>'
        f'<ellipse class="outline" cx="{ox}" cy="{top}" rx="{rx}" ry="{ry}"/>'
        f'<path class="outline" d="M{ox - rx} {top} V{oy} A{rx} {ry} 0 0 0 {ox + rx} {oy} V{top}"/>'
        f'<path class="outline back" d="M{ox - rx} {oy} A{rx} {ry} 0 0 1 {ox + rx} {oy}"/>'
        f'<text id="disk-tag" class="tag" x="{g.DISK_TAG_X}" y="{oy}"></text>')


def _network() -> str:
    ox, oy = g.NET_ORIGIN
    out = _floor(6, 30, ox, oy)
    out += f'<path id="net-path" class="route" d="M{_pts(g.network_path()).replace(" ", " L")}"/>'
    out += _box("", g.box_faces(*g.NET_NODE_A, ox, oy))
    out += _box("", g.box_faces(*g.NET_NODE_B, ox, oy))
    for k in range(g.NET_MAX_DOTS):
        out += f'<circle id="net-d{k}" class="dot" r="4.5" cx="0" cy="0" opacity="0"/>'
    return out


def _cubes() -> str:
    ox, oy = g.CUBE_ORIGIN
    out = _floor(6, 30, ox, oy)
    size = g.CUBE_SIZE
    for i, j, k in g.cube_paint_order():
        faces = g.box_faces(*g.cube_xyz(i, j, k), size, size, size, ox, oy)
        out += f'<g id="cube-{i}{j}{k}" class="cube">' + _box("", faces, "face") + "</g>"
    faces = g.box_faces(*g.cube_xyz(0, 0, 0), size, size, size, ox, oy)
    out += (f'<g id="recall" transform="translate(0 0)" opacity="0">'
            f'<g class="float" data-motion="recall" data-period="{RECALL_PERIOD}" '
            f'data-offset="0" opacity="0">'
            + _box("", faces, "face") + "</g></g>")
    return out


DRAW = {"cpu": _cpu, "memory": _ram, "disk": _disk, "network": _network, "juli": _cubes}


def skeleton() -> str:
    """The component's HTML. Independent of the values (a test keeps it so)."""
    items = "".join(
        f'<figure class="item" id="item-{key}" role="img" aria-label="{escape(name)}">'
        f'{_svg(key, DRAW[key]())}<figcaption><span class="name">{escape(name)}</span>'
        f'<b class="value" id="v-{key}"></b></figcaption></figure>'
        for key, name in OBJECTS)
    sw, sh = g.SPARK
    sparks = "".join(
        f'<div class="spark" id="spark-{key}"><span class="name">{escape(name)}</span>'
        f'<svg viewBox="0 0 {sw} {sh}" preserveAspectRatio="none" aria-hidden="true">'
        f'<line class="base" x1="0" y1="{sh - 0.5}" x2="{sw}" y2="{sh - 0.5}"/>'
        f'<path id="s-{key}" class="line" d=""/></svg><b class="value" id="sv-{key}"></b></div>'
        for key, name in SPARKS)
    return (
        '<div class="iso-root" id="iso-root">'
        '<header class="hero"><h1 id="title"></h1><p id="subtitle"></p></header>'
        f'<section class="row">{items}</section>'
        '<section class="details">'
        '<p class="status" id="status"></p>'
        f'<div class="sparks">{sparks}</div>'
        '<ul class="anomalies" id="anomalies"></ul>'
        '</section></div>')


def state(values: MonitorValues) -> dict:
    """The JSON for one refresh: numbers / point lists are tweened, the rest is set."""
    attrs: dict[str, dict] = {}
    classes: dict[str, dict[str, bool]] = {}
    texts: dict[str, str] = {}
    labels: dict[str, str] = {}
    t = values.texts

    # processor
    lit = g.cpu_lit(values.cpu)
    for number in range(g.CPU_CELLS):
        classes[f"cpu-c{number}"] = {"lit": number < lit}
    attrs["cpu-halo"] = {"opacity": round(0.45 * g.glow(values.cpu, values.psi_cpu), 3)}
    texts["v-cpu"] = t.get("cpu", "немає даних")
    labels["item-cpu"] = f"Процесор {texts['v-cpu']}: засвічено {lit} з {g.CPU_CELLS} клітинок"

    # memory
    fractions = g.ram_fractions(values.memory)
    ram_glow = round(0.4 * g.glow(values.memory, values.psi_memory), 3)
    for k, fraction in enumerate(fractions):
        attrs[f"ram-f{k}"] = {"points": g.ram_fill(k, fraction), "opacity": 1 if fraction > 0 else 0}
        attrs[f"ram-h{k}"] = {"opacity": ram_glow}
    texts["v-memory"] = t.get("memory", "немає даних")
    labels["item-memory"] = f"Пам'ять {texts['v-memory']}"

    # disk
    level = g.disk_level(values.disk)
    attrs["disk-liquid"] = {"y": level["y"], "height": level["height"]}
    attrs["disk-bottom"] = {"opacity": level["surface"]}
    attrs["disk-surface"] = {"cy": level["y"], "opacity": level["surface"]}
    attrs["disk-tag"] = {"y": level["tag_y"]}
    texts["v-disk"] = t.get("disk", "немає даних")
    texts["disk-tag"] = "" if values.disk is None else texts["v-disk"]
    labels["item-disk"] = f"Диск {texts['v-disk']}"

    # network
    flow = g.network_flow(values.network)
    texts["v-network"] = t.get("network", "немає даних")
    labels["item-network"] = f"Мережа {texts['v-network']}"

    # JULI memory
    count = values.memory_count
    lit_cubes = set(g.cube_light_order()[:g.cubes_lit(count)])
    for i, j, k in g.cube_paint_order():
        classes[f"cube-{i}{j}{k}"] = {"lit": (i, j, k) in lit_cubes}
    recall = g.recall_cube(count)
    attrs["recall"] = {"translate": list(g.cube_offset(recall)),
                       "opacity": 0 if recall is None else 1}
    texts["v-juli"] = t.get("memory_count", "немає даних")
    labels["item-juli"] = f"Пам'ять JULI: {texts['v-juli']}"

    nodata = {"cpu": values.cpu is None, "memory": values.memory is None,
              "disk": values.disk is None, "network": values.network is None,
              "juli": count is None}
    for key, missing in nodata.items():
        classes[f"item-{key}"] = {"nodata": missing}
        classes[f"v-{key}"] = {"unknown": missing}

    # details
    texts["title"], texts["subtitle"], texts["status"] = values.title, values.subtitle, \
        values.status
    classes["status"] = {"live": values.live}
    for key, _ in SPARKS:
        attrs[f"s-{key}"] = {"d": g.spark_path(values.series.get(SERIES_KEY[key], []),
                                               values.now)}
    texts["sv-cpu"], texts["sv-memory"], texts["sv-disk"] = (
        t.get("cpu", "немає даних"), t.get("memory", "немає даних"), t.get("disk", "немає даних"))
    texts["sv-psi"] = (f"процесор {t.get('psi_cpu', 'немає даних')}, "
                       f"пам'ять {t.get('psi_memory', 'немає даних')}")

    return {"attrs": attrs, "classes": classes, "texts": texts, "labels": labels,
            "lists": {"anomalies": list(values.anomalies)},
            "flow": flow, "reduce": values.reduce_motion, "duration": DURATION, "fps": MOTION_FPS}


def css() -> str:
    """Styles of the scene (inside the component's shadow root)."""
    muted = rgba(palette.ISO_TEXT, palette.ISO_MUTED_OPACITY)
    return f"""
:host {{ display: block; container-type: inline-size; }}
.iso-root {{ color: {palette.ISO_TEXT}; font-family: 'IBM Plex Sans', sans-serif;
  padding-top: {HERO_TOP}px; }}
.hero h1 {{ font-family: Unbounded, sans-serif; font-weight: 500;
  font-size: clamp(30px, 5.6cqi, 52px); line-height: 1.12; letter-spacing: -0.01em; margin: 0;
  overflow-wrap: break-word; color: {palette.ISO_TEXT}; }}
.hero p {{ font-size: 19.5px; line-height: 1.5; color: {muted}; margin: 14px 0 0; max-width: 46ch; }}
.row {{ display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px;
  margin-top: 34px; }}
.item {{ margin: 0; text-align: center; min-width: 0; }}
.obj {{ width: 100%; height: auto; display: block; overflow: visible; }}
figcaption {{ margin-top: 2px; }}
.name {{ display: block; font-size: 16px; color: {muted}; }}
.value {{ display: block; font-family: Unbounded, sans-serif; font-weight: 500; font-size: 20.5px;
  margin-top: 6px; color: {palette.ISO_TEXT}; overflow-wrap: break-word; }}
.value.unknown {{ font-family: 'IBM Plex Sans', sans-serif; font-size: 17px; font-weight: 400; }}

.floor {{ stroke: {LINE}; stroke-opacity: .12; stroke-dasharray: 3 5; fill: none; }}
.outline {{ stroke: {LINE}; stroke-opacity: .55; stroke-width: 1.2; fill: none;
  transition: stroke-opacity {DURATION}s; }}
.outline.back {{ stroke-opacity: .2; stroke-dasharray: 3 4; }}
.pin {{ stroke: {LINE}; stroke-opacity: .4; }}
.halo {{ fill: none; stroke: {GOLD}; stroke-width: 9; stroke-linejoin: round; }}
.nodata .outline, .nodata .face {{ stroke-dasharray: 4 5; stroke-opacity: .45; }}

.cell {{ fill: {GOLD}; fill-opacity: .05; stroke: {LINE}; stroke-opacity: .35; }}
.cell.lit {{ fill-opacity: .6; }}

.fill {{ fill: {GOLD}; fill-opacity: .55; stroke: {GOLD}; stroke-width: 1.2; }}

.liquid {{ fill: {GOLD}; fill-opacity: .18; }}
.surface {{ fill: {GOLD}; fill-opacity: .55; stroke: {GOLD}; stroke-width: 1.5; }}
.tag {{ font-family: Unbounded, sans-serif; font-size: 17px; fill: {GOLD}; }}

.route {{ fill: none; stroke: {LINE}; stroke-opacity: .6; stroke-width: 1.3; stroke-dasharray: 4 5; }}
.dot {{ fill: {GOLD}; }}
.nodata .dot {{ fill: {LINE}; }}

.face {{ fill: {GOLD}; fill-opacity: 0; stroke: {LINE}; stroke-opacity: .4; stroke-width: 1.2;
  transition: fill-opacity {DURATION}s, stroke-opacity {DURATION}s, stroke {DURATION}s; }}
.cube.lit .face, #recall .face {{ stroke: {GOLD}; stroke-opacity: .9; }}
.cube.lit .face.left, #recall .face.left {{ fill-opacity: .06; }}
.cube.lit .face.right, #recall .face.right {{ fill-opacity: .1; }}


.details {{ margin-top: 36px; display: grid; gap: 14px; }}
.status {{ margin: 0; font-size: 16px; color: {muted}; display: flex; align-items: center;
  gap: 10px; }}
.status::before {{ content: ""; width: 8px; height: 8px; border-radius: 50%;
  border: 1.5px solid {LINE}; box-sizing: border-box; }}
.status.live::before {{ background: {GOLD}; border-color: {GOLD}; }}
.sparks {{ display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 14px 28px; }}
.spark .name {{ font-size: 14.5px; }}
.spark svg {{ width: 100%; height: 34px; display: block; margin: 6px 0 4px; }}
.spark .base {{ stroke: {LINE}; stroke-opacity: .12; }}
.spark .line {{ fill: none; stroke: {GOLD}; stroke-width: 1.4; vector-effect: non-scaling-stroke; }}
.spark .value {{ font-size: 16px; margin: 0; }}
.anomalies {{ margin: 0; padding: 0; list-style: none; font-size: 16px; color: {muted};
  display: grid; gap: 4px; }}

/* half a screen and narrower: one column, the object on the left, its words on the right */
@container (max-width: {STACK_BELOW}px) {{
  .row {{ grid-template-columns: minmax(0, 1fr); gap: 0; margin-top: 22px; }}
  .item {{ display: grid; grid-template-columns: clamp(120px, 22cqi, 170px) minmax(0, 1fr);
    gap: clamp(18px, 5cqi, 44px); align-items: center; text-align: left; padding: 8px 0;
    border-top: 1px solid {rgba(palette.ISO_LINE, 0.12)}; }}
  figcaption {{ margin: 0; }}
  .tag {{ display: none; }}   /* too small here, and the same value stands beside it */
  .sparks {{ grid-template-columns: repeat(2, minmax(0, 1fr)); }}
}}
@container (max-width: {NARROW_BELOW}px) {{
  .sparks {{ grid-template-columns: minmax(0, 1fr); }}
}}

/* reduced motion (CSS query or JULI_REDUCE_MOTION): the JS timer does not run; transitions off */
.still *, .still *::before {{ transition: none !important; }}
.still .cell.lit {{ fill-opacity: .7; }}
@media (prefers-reduced-motion: reduce) {{
  .iso-root *, .iso-root *::before {{ transition: none !important; }}
  .cell.lit {{ fill-opacity: .7 !important; }}
}}
"""
