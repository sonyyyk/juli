"""The ring graph as an SVG element tree (Memory page v2, spec sections 3-5).

One tree serves both the page and the export: the page component builds DOM nodes from
it (``createElementNS`` and ``textContent`` only), ``to_svg`` writes it as a standalone
SVG file for the article. A tree node is ``{"tag", "attrs", "children", "text"}``.

Two themes: ``dark`` (as on the screen, with the green glow and the gold cause chain) and
``paper`` (white, for print, no glow, no gold lines: gold is hardly seen on white, so the chain is a thicker deep-green line there). Colours come from ``app.palette``.
Record text (statements, summaries) is never translated; only the service words are.
"""

from html import escape
import re

from app import palette
from app.memory.map import icons
from app.memory.map.graph import MemoryGraph, Node
from app.memory.map.rings import CENTER, RADII, SCENE, RingLayout
from app.memory.map.style import LABELS as MAP_LABELS

SANS = "'IBM Plex Sans', 'DejaVu Sans', sans-serif"
MONO = "'IBM Plex Mono', 'DejaVu Sans Mono', monospace"
TEXT_SIZE = 13                 # scene units; the scene is drawn at about 1 unit = 1 px
SANS_WIDTH = 0.56              # average advance of a letter, in em (Cyrillic a little wider)
MONO_WIDTH = 0.6
PAD = 8
LEGEND_BAND = 40
TITLE_BAND = 46
ICON = 13                      # the status icon in a hypothesis head (✓ ✗ are SVG shapes)
TEXT_MARK = {"testing": "? ", "inconclusive": "? "}    # an ordinary letter of the font
EVIDENCE_LINES = 3
KINDS = ("observation", "hypothesis", "action", "evidence")   # the node-type filter
LINK_CLASSES = ("all", "evidential", "structural")
EVIDENTIAL = ("supports", "contradicts")

LABELS = {
    "uk": {"lang": "uk", "symptom": "СИМПТОМ", "evidence": "ДОКАЗ", "check": "ПЕРЕВІРКА", "supports": "ПІДТРИМУЄ",
           "contradicts": "СУПЕРЕЧИТЬ", "rule": "правило", "more": "ще {n}",
           "observations": "{n} спостережень", "error": "помилка",
           "legend": ("1 спостереження", "2 гіпотези", "3 перевірки", "4 докази"),
           "chain": "ланцюжок причини", "against": "суперечить",
           "title": "Пам'ять JULI: «{title}» ({date})", "step": "крок {step} з {total}",
           "graph": "Кільця інциденту «{title}»"},
    "en": {"lang": "en", "symptom": "SYMPTOM", "evidence": "EVIDENCE", "check": "CHECK", "supports": "SUPPORTS",
           "contradicts": "CONTRADICTS", "rule": "rule", "more": "{n} more",
           "observations": "{n} observations", "error": "error",
           "legend": ("1 observations", "2 hypotheses", "3 checks", "4 evidence"),
           "chain": "cause chain", "against": "contradicts",
           "title": "JULI memory: “{title}” ({date})", "step": "step {step} of {total}",
           "graph": "Case rings “{title}”"},
}

THEMES = {
    "dark": {
        "background": palette.BG, "ring": (palette.GREEN_DEEP, palette.SAGE, palette.SAGE,
                                           palette.GREEN_LIGHT),
        "ring_opacity": (0.9, 0.7, 0.55, 0.5), "glow": True,
        "text": palette.TEXT, "muted": palette.SAGE, "accent": palette.GOLD,
        "line": palette.SAGE, "has": palette.SAGE, "supports": palette.GOLD,
        "contradicts": palette.GREEN_LIGHT, "withdrawn": palette.SAGE,
        "chain": palette.GOLD, "chain_width": 2.6,
        "incident": (palette.SURFACE2, palette.GOLD, palette.GOLD),          # fill, edge, text
        "observation": (palette.GREEN_DEEP, palette.GREEN_DEEP, palette.TEXT),
        "action": (palette.SURFACE, palette.SAGE, palette.GREEN_LIGHT),
        "evidence": (palette.SURFACE2, palette.SAGE, palette.TEXT),
        "more": (palette.SURFACE, palette.SAGE, palette.GREEN_LIGHT),
        "hypothesis": {
            "supported": (palette.SURFACE2, palette.SAGE, palette.TEXT, palette.GREEN_LIGHT),
            "testing": (palette.SURFACE2, palette.GOLD, palette.TEXT, palette.GOLD),
            "refuted": (palette.SURFACE, palette.GREEN_DEEP, palette.SAGE, palette.SAGE),
            "proposed": (palette.SURFACE2, palette.SAGE, palette.TEXT, palette.GREEN_LIGHT),
            "inconclusive": (palette.SURFACE2, palette.SAGE, palette.TEXT, palette.GREEN_LIGHT),
        },   # fill, edge, text, label
        "chain_card": (palette.GOLD, palette.GOLD),   # edge and label of a card in the chain
        "dot": palette.GREEN_LIGHT, "label_fill": palette.BG,
    },
    "paper": {
        "background": palette.PAPER, "ring": (palette.GREEN_DEEP,) * 4,
        "ring_opacity": (0.55, 0.5, 0.45, 0.4), "glow": False,
        "text": palette.INK, "muted": palette.INK_SECONDARY, "accent": palette.GREEN_DEEP,
        "line": palette.STRUCTURE_LINE, "has": palette.MUTED_LINE,
        "supports": palette.SUPPORTS_LINE, "contradicts": palette.CONTRADICTS_LINE,
        "withdrawn": palette.MUTED_LINE, "chain": palette.GREEN_DEEP, "chain_width": 3.4,
        "incident": (palette.GREEN_LIGHT, palette.GREEN_DEEP, palette.INK),
        "observation": (palette.PAPER, palette.GREEN_DEEP, palette.INK),
        "action": (palette.GREEN_LIGHT, palette.STRUCTURE_LINE, palette.INK),
        "evidence": (palette.GREEN_LIGHT, palette.STRUCTURE_LINE, palette.INK),
        "more": (palette.PAPER, palette.STRUCTURE_LINE, palette.INK),
        "hypothesis": {
            "supported": (palette.GREEN_DEEP, palette.GREEN_DEEP, palette.TEXT, palette.TEXT),
            "testing": (palette.GOLD, palette.BORDER, palette.INK, palette.INK),
            "refuted": (palette.BORDER, palette.BORDER, palette.TEXT, palette.TEXT),
            "proposed": (palette.PAPER, palette.GREEN_DEEP, palette.INK, palette.INK),
            "inconclusive": (palette.PAPER, palette.BORDER, palette.INK, palette.INK),
        },
        "chain_card": (palette.GREEN_DEEP, None),
        "dot": palette.GREEN_DEEP, "label_fill": palette.PAPER,
    },
}


def el(tag: str, attrs: dict | None = None, children: list | None = None,
       text: str | None = None) -> dict:
    node = {"tag": tag, "attrs": {key: str(value) for key, value in (attrs or {}).items()
                                  if value is not None}}
    if children:
        node["children"] = children
    if text is not None:
        node["text"] = text
    return node


def scene(graph: MemoryGraph, placed: RingLayout, *, theme: str = "dark", lang: str = "uk",
          selected: str | None = None, highlight: str | None = None,
          kinds: tuple[str, ...] = KINDS, links: str = "all", interactive: bool = True,
          title: bool = False) -> dict:
    """The SVG tree of ``graph`` (a Replay step or the whole incident) on ``placed``.

    ``kinds`` are the node types shown (the incident always is), ``links`` the edge class
    (all / evidential / structural); ``highlight`` is the node or link of the Replay step,
    ``selected`` the node chosen on the page. ``title`` adds the figure title (export)."""
    colours, words = THEMES[theme], LABELS[lang]
    numbers(graph)
    width, height = SCENE
    top = TITLE_BAND if title else 0
    total = top + height + LEGEND_BAND
    nodes = {node.id: node for node in graph.nodes}
    shown = _shown(placed, nodes, kinds)
    children = [el("rect", {"x": 0, "y": 0, "width": width, "height": total,
                            "fill": colours["background"]})]
    defs = []
    if colours["glow"]:
        defs.append(el("radialGradient", {"id": "rg-glow", "cx": "50%", "cy": "50%", "r": "50%"}, [
            el("stop", {"offset": "0%", "stop-color": palette.GREEN_LIGHT, "stop-opacity": 0.30}),
            el("stop", {"offset": "34%", "stop-color": palette.SAGE, "stop-opacity": 0.24}),
            el("stop", {"offset": "64%", "stop-color": palette.GREEN_DEEP, "stop-opacity": 0.22}),
            el("stop", {"offset": "100%", "stop-color": palette.BG, "stop-opacity": 0}),
        ]))
        defs.append(el("filter", {"id": "rg-shine", "x": "-20%", "y": "-20%", "width": "140%",
                                  "height": "140%"}, [
            el("feGaussianBlur", {"stdDeviation": 3.2, "result": "b"}),
            el("feMerge", {}, [el("feMergeNode", {"in": "b"}),
                               el("feMergeNode", {"in": "SourceGraphic"})]),
        ]))
    if defs:
        children.insert(0, el("defs", {}, defs))
    if title:
        children.append(_title(graph, words, colours))
    body = []
    if colours["glow"]:
        rx, ry = RADII[4]
        body.append(el("ellipse", {"cx": CENTER[0], "cy": CENTER[1], "rx": rx + 60,
                                   "ry": ry + 30, "fill": "url(#rg-glow)"}))
    for ring, (rx, ry) in sorted(RADII.items()):
        body.append(el("ellipse", {
            "cx": CENTER[0], "cy": CENTER[1], "rx": rx, "ry": ry, "fill": "none",
            "stroke": colours["ring"][ring - 1], "stroke-width": 1.1,
            "stroke-dasharray": "3 6", "opacity": colours["ring_opacity"][ring - 1]}))
    body += _edges(graph, placed, shown, links, colours, words, highlight)
    for item_id in _draw_order(placed, shown):
        body.append(_card(placed.nodes[item_id], nodes, placed, colours, words,
                          selected=item_id == selected,
                          current=highlight is not None
                          and placed.alias.get(highlight, highlight) == item_id,
                          interactive=interactive))
    children.append(el("g", {"transform": f"translate(0 {top})" if top else None}, body))
    children.append(_legend(words, colours, top + height))
    date = (graph.created_at or "")[:10]
    return el("svg", {
        "xmlns": "http://www.w3.org/2000/svg", "viewBox": f"0 0 {width} {total}",
        "width": width, "height": total, "role": "img", "font-family": SANS,
        "aria-label": words["graph"].format(title=graph.title, date=date),
        "class": f"rg rg-{theme}"}, children)


def to_svg(tree: dict) -> str:
    """A standalone SVG document (text escaped; no scripts, no external references)."""
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + _write(tree) + "\n"


def _write(node: dict) -> str:
    attrs = "".join(f' {key}="{escape(value, quote=True)}"'
                    for key, value in node["attrs"].items())
    inner = escape(node.get("text", ""), quote=False) + "".join(
        _write(child) for child in node.get("children", []))
    return f"<{node['tag']}{attrs}>{inner}</{node['tag']}>"


# --- what is drawn ----------------------------------------------------------------------------

def _shown(placed: RingLayout, nodes: dict[str, Node], kinds) -> set[str]:
    allowed = set(kinds) | {"incident", "tool_result", "more"}
    if "observation" in kinds:
        allowed.add("observation_group")
    shown = set()
    for item_id in placed.present:
        item = placed.nodes[item_id]
        kind = item.kind
        if kind == "more":
            member = next((nodes[m] for m in item.members if m in nodes), None)
            kind = member.kind if member else "more"
        if kind in allowed or (kind == "tool_result" and "action" in kinds):
            shown.add(item_id)
    if "action" not in kinds:
        shown -= {item_id for item_id in shown if placed.nodes[item_id].kind == "tool_result"}
    return shown


def _draw_order(placed: RingLayout, shown: set[str]) -> list[str]:
    """Inner rings first; the dots before the cards so a card is never under a dot."""
    order = {"tool_result": -1}
    return sorted(shown, key=lambda key: (order.get(placed.nodes[key].kind, 0),
                                          placed.nodes[key].ring, key))


def _edges(graph, placed, shown, links, colours, words, highlight) -> list[dict]:
    plain, chain, labels = [], [], []
    for edge in placed.edges:
        if edge.id not in placed.present_edges or edge.src not in shown or edge.dst not in shown:
            continue
        evidential = edge.kind in EVIDENTIAL
        if links == "evidential" and not evidential or links == "structural" and evidential:
            continue
        in_chain = edge.id in placed.chain
        withdrawn = edge.data.get("status") == "refuted"
        stroke, width, dash, opacity = colours["line"], 1.4, None, 0.85
        if edge.kind == "has":
            stroke, width, opacity = colours["has"], 1.0, 0.6
        if edge.kind == "supports":
            stroke, width, opacity = colours["supports"], 2.0, 0.95
        elif edge.kind == "contradicts":
            stroke, width, dash, opacity = colours["contradicts"], 1.6, "6 5", 0.9
        if withdrawn:
            stroke, width, dash, opacity = colours["withdrawn"], 1.2, "2 6", 0.6
        if in_chain:
            stroke, width, opacity = colours["chain"], colours["chain_width"], 1
        if highlight is not None and highlight == edge.id:
            width += 1.4
            opacity = 1
        attrs = {"d": edge.path, "fill": "none", "stroke": stroke, "stroke-width": width,
                 "stroke-dasharray": dash, "stroke-linecap": "round", "opacity": opacity,
                 "class": "re" + (" chain" if in_chain else "") + (
                     " current" if highlight == edge.id else ""),
                 "data-src": edge.src, "data-dst": edge.dst}
        (chain if in_chain else plain).append(el("path", attrs))
        if evidential and not withdrawn:
            labels.append(_edge_label(edge, words[edge.kind], colours,
                                      stroke if not in_chain else colours["chain"]))
    group = []
    if chain and colours["glow"]:
        group.append(el("g", {"filter": "url(#rg-shine)", "class": "rg-chain"}, chain))
    else:
        group += chain
    return plain + group + labels


def _edge_label(edge, word: str, colours, colour) -> dict:
    width = len(word) * TEXT_SIZE * MONO_WIDTH + 10
    x, y = edge.mid
    return el("g", {"class": "rl", "data-src": edge.src, "data-dst": edge.dst}, [
        el("rect", {"x": round(x - width / 2, 1), "y": round(y - 10, 1), "width": round(width, 1),
                    "height": 20, "fill": colours["label_fill"], "opacity": 0.92}),
        el("text", {"x": x, "y": round(y + 4.5, 1), "text-anchor": "middle",
                    "font-family": MONO, "font-size": TEXT_SIZE, "fill": colour}, text=word),
    ])


# --- cards ------------------------------------------------------------------------------------

def _card(item, nodes, placed, colours, words, selected, current, interactive) -> dict:
    node = nodes.get(item.id)
    in_chain = item.id in placed.chain_nodes
    x0, y0 = item.x - item.w / 2, item.y - item.h / 2
    kind = item.kind
    if kind == "tool_result":
        status = node.data.get("status") if node else None
        fill = colours["dot"] if status == "success" else colours["background"]
        parts = [el("circle", {"cx": item.x, "cy": item.y, "r": 5, "fill": fill,
                               "stroke": colours["dot"], "stroke-width": 1.6})]
        label = f"{node.data.get('tool', '')} · {status}" if node else ""
    elif kind == "incident":
        fill, edge, text = colours["incident"]
        parts = [el("circle", {"cx": item.x, "cy": item.y, "r": item.w / 2, "fill": fill,
                               "stroke": edge, "stroke-width": 2}),
                 el("text", {"x": item.x, "y": item.y + 4.5, "text-anchor": "middle",
                             "font-family": MONO, "font-size": TEXT_SIZE, "fill": text},
                    text=words["symptom"])]
        if colours["glow"]:
            parts.insert(0, el("circle", {"cx": item.x, "cy": item.y, "r": item.w / 2 + 14,
                                          "fill": palette.GOLD, "opacity": 0.12}))
        label = node.data.get("title", "") if node else ""
    else:
        parts, label = _box(item, node, kind, in_chain, colours, words, x0, y0)
    if selected or current:
        pad = 5
        shape = ("circle" if kind in ("incident", "tool_result") else "rect")
        if shape == "circle":
            outline = {"cx": item.x, "cy": item.y, "r": item.w / 2 + pad}
        else:
            outline = {"x": x0 - pad, "y": y0 - pad, "width": item.w + 2 * pad,
                       "height": item.h + 2 * pad}
        parts.insert(0, el(shape, {**outline, "fill": "none", "stroke": colours["accent"],
                                   "stroke-width": 2 if selected else 1.6,
                                   "stroke-dasharray": None if selected else "4 4",
                                   "class": "rg-selected" if selected else "rg-current"}))
    attrs = {"class": f"rn rn-{kind}" + (" selected" if selected else "")
             + (" current" if current else "") + (" chain" if in_chain else ""),
             "data-node": item.id}
    if interactive and kind != "more":
        attrs.update({"role": "button", "tabindex": 0, "aria-label": label,
                      "focusable": "true"})
    return el("g", attrs, [el("title", text=label)] + parts if label else parts)


def _box(item, node, kind, in_chain, colours, words, x0, y0):
    radius = 3
    icon = None
    lines: list[tuple[str, str, str, bool]] = []   # (text, font, colour, struck)
    dash = None
    if kind == "more":
        fill, edge, text = colours["more"]
        dash = "4 4"
        caption = words["more"].format(n=len(item.members))
        lines = [(caption, MONO, text, False)]
        label = caption
    elif kind == "hypothesis":
        status = node.data.get("status", "proposed")
        fill, edge, text, head = colours["hypothesis"].get(status, colours["hypothesis"]["proposed"])
        if in_chain:
            edge = colours["chain_card"][0]
            head = colours["chain_card"][1] or head
        icon = icons.OF_STATUS.get(status)
        title = f"{TEXT_MARK.get(status, '')}{node.data.get('label', '')} · {status.upper()}"
        statement = node.data.get("statement", "")
        lines = [(title, MONO, head, False)]
        lines += [(line, SANS, text, status == "refuted")
                  for line in _wrap(statement, item.w - 2 * PAD, SANS_WIDTH, 2)]
        label = f"{title}. {statement}"
    elif kind == "action":
        fill, edge, text = colours["action"]
        if in_chain:
            edge = colours["chain_card"][0]
        tool = node.data.get("tool", "")
        caption = f"{_short(node)} · {tool}"
        lines = [(f"{_short(node)} · {words['check']}", MONO, colours["muted"], False),
                 (_fit(tool, item.w - 2 * PAD, MONO_WIDTH), MONO, text, False)]
        label = f"{caption} · {node.data.get('status', '')}"
    elif kind == "evidence":
        fill, edge, text = colours["evidence"]
        head = colours["muted"] if not in_chain else (colours["chain_card"][1] or text)
        if in_chain:
            edge = colours["chain_card"][0]
        caption = f"{_short(node)} · {words['evidence']}"
        summary = node.data.get("summary", "")
        lines = [(caption, MONO, head, False)]
        lines += [(line, SANS, text, False)
                  for line in _wrap(gist(summary), item.w - 2 * PAD, SANS_WIDTH,
                                EVIDENCE_LINES)]
        label = f"{caption}. {summary}"
    else:   # observation, observation_group
        fill, edge, text = colours["observation"]
        caption = _observation(node, words)
        lines = [(_fit(caption, item.w - 2 * PAD, SANS_WIDTH), SANS, text, False)]
        label = caption
    parts = [el("rect", {"x": round(x0, 1), "y": round(y0, 1), "width": item.w, "height": item.h,
                         "rx": radius, "fill": fill, "stroke": edge,
                         "stroke-width": 2 if in_chain else 1.2, "stroke-dasharray": dash})]
    if in_chain and colours["glow"]:
        parts.insert(0, el("rect", {"x": round(x0 - 4, 1), "y": round(y0 - 4, 1),
                                    "width": item.w + 8, "height": item.h + 8, "rx": radius + 2,
                                    "fill": "none", "stroke": palette.GOLD, "stroke-width": 4,
                                    "opacity": 0.22}))
    line_height = 16
    first = item.y - (len(lines) - 1) * line_height / 2 + 4.5
    centred = kind in ("action", "observation", "observation_group", "more")
    for index, (value, font, colour, struck) in enumerate(lines):
        indent = 0
        if icon and index == 0:
            parts.append(icons.tree(icon, colour, x0 + PAD, first - ICON + 2, ICON))
            indent = ICON + 5
        parts.append(el("text", {
            "x": round(item.x if centred else x0 + PAD + indent, 1),
            "y": round(first + index * line_height, 1),
            "text-anchor": "middle" if centred else None, "font-family": font,
            "font-size": TEXT_SIZE, "fill": colour,
            "text-decoration": "line-through" if struck else None}, text=value))
    if kind == "hypothesis" and node.data.get("status_by") == "rule":
        tag = words["rule"]
        width = len(tag) * TEXT_SIZE * MONO_WIDTH + 12
        tx, ty = x0 + item.w - width - 6, y0 - 13
        parts.append(el("g", {"class": "rg-rule"}, [
            el("rect", {"x": round(tx, 1), "y": round(ty, 1), "width": round(width, 1),
                        "height": 18, "rx": 9, "fill": colours["background"],
                        "stroke": colours["accent"], "stroke-width": 1}),
            el("text", {"x": round(tx + width / 2, 1), "y": round(ty + 13, 1),
                        "text-anchor": "middle", "font-family": MONO, "font-size": TEXT_SIZE,
                        "fill": colours["accent"]}, text=tag)]))
    return parts, label


def _short(node: Node) -> str:
    """``A1`` / ``E1``: the letter of the kind and its place among its kind."""
    return node.data.get("short", "")


def _observation(node: Node, words: dict) -> str:
    if node is None:
        return ""
    if node.kind == "observation_group":
        names = MAP_LABELS[words["lang"]]["resource"]
        ranges = node.data.get("ranges", [])
        if ranges:
            name, first, last, _ = ranges[0]
            label = f"{names.get(name, name)} {first:g}% → {last:g}%"
            return f"{label} · {node.data.get('count', 0)}"
        return words["observations"].format(n=node.data.get("count", 0))
    return node.data.get("statement", "")


def gist(summary: str) -> str:
    """The evidence summary for a card: the measured values come first, the details of the
    measurement (number of processes, interval, scale, pids) stay in the node details."""
    text = re.sub(r"^(Top \d+) of \w+ processes by (\w+)[^:]*:", r"\1 \2:", summary or "")
    text = re.sub(r" \(pid \w+\)", "", text)
    text = re.sub(r"(CPU [\d.]+%) over [\d.]+ s", r"\1", text)
    return re.sub(r"^Network counters since boot over \w+ interfaces:", "Network since boot:", text)


def _fit(text: str, width: float, advance: float) -> str:
    limit = max(1, int(width / (TEXT_SIZE * advance)))
    return text if len(text) <= limit else text[:limit - 1].rstrip() + "…"


def _wrap(text: str, width: float, advance: float, lines: int) -> list[str]:
    """Words into at most ``lines`` lines; the last one ends with … when text is left."""
    limit = max(2, int(width / (TEXT_SIZE * advance)))
    out, current = [], ""
    for word in (text or "").split():
        candidate = f"{current} {word}".strip()
        if len(candidate) <= limit:
            current = candidate
        else:
            if current:
                out.append(current)
            current = word
    if current:
        out.append(current)
    if len(out) > lines:
        out = out[:lines]
        last = out[-1]
        out[-1] = last + " …" if len(last) + 2 <= limit else last[:limit - 1].rstrip() + "…"
    return [_fit(line, width, advance) for line in out]


# --- frame ------------------------------------------------------------------------------------

def _title(graph, words, colours) -> dict:
    date = (graph.created_at or "")[:10]
    day = ".".join(reversed(date.split("-"))) if date else "?"
    text = words["title"].format(title=graph.title, date=day)
    if graph.step < graph.total_steps:
        text += " · " + words["step"].format(step=graph.step, total=graph.total_steps)
    return el("text", {"x": 24, "y": 30, "font-family": SANS, "font-size": 17,
                       "font-weight": 500, "fill": colours["text"]}, text=text)


def _legend(words, colours, y) -> dict:
    items = []
    x = 24.0
    entries = [(f"◌ {item}", colours["muted"]) for item in words["legend"]]
    entries += [(f"━ {words['chain']}", colours["chain"]),
                (f"┅ {words['against']}", colours["contradicts"])]
    for text, colour in entries:
        items.append(el("text", {"x": round(x, 1), "y": y + 25, "font-family": MONO,
                                 "font-size": TEXT_SIZE, "fill": colour}, text=text))
        x += len(text) * TEXT_SIZE * MONO_WIDTH + 22
    scale = min(1.0, (SCENE[0] - 24) / x) if x > SCENE[0] else 1.0
    return el("g", {"class": "rg-legend", "transform": None if scale == 1.0
                    else f"translate(24 {y}) scale({scale:.3f}) translate(-24 {-y})"}, items)


def numbers(graph: MemoryGraph) -> None:
    """``A1``, ``E1``: short names of checks and evidence in order of creation (the
    hypotheses already carry ``H1``). Written into ``node.data["short"]``."""
    counters = {"action": ("A", 0), "evidence": ("E", 0)}
    for node in graph.nodes:
        if node.kind in counters:
            letter, count = counters[node.kind]
            counters[node.kind] = (letter, count + 1)
            node.data["short"] = f"{letter}{count + 1}"
