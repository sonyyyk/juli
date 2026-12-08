"""Graphviz DOT for a ``MemoryGraph`` in the reference style (D7).

The same text is rendered by Streamlit's built-in Graphviz (WebAssembly, in
the browser) and by the ``dot`` program for exported figures. All record text
is escaped for HTML-like labels.
"""

from contextvars import ContextVar
from html import escape
import textwrap

from app.memory.map.graph import MemoryGraph, Node
from app.memory.map.style import (
    ACTOR_COLOR, ACTOR_ITALIC, BACKGROUND, CONTRADICTS_LINE, CONTRADICTS_TEXT, DARK, FILL, FONT,
    HYPOTHESIS_STYLE, INK, LABELS, MUTED_LINE, MUTED_TEXT, OBSERVATION_BORDER, RULE_LINE,
    STATUS_TEXT, SUPPORTS_LINE, SUPPORTS_TEXT,
)
from app.palette import contrast
from app.memory.models import parse_utc

SEPARATOR = "&nbsp;·&nbsp;"
# Per rendering (and per thread: Streamlit serves sessions from several threads).
_INLINE_RUNS: ContextVar[bool] = ContextVar("inline_runs", default=True)


# target -> (font, graph size, node size, edge size, nodesep, ranksep, title inside)
TARGETS = {
    "export": (FONT, 13, 11, 10, 0.45, 0.9, True),
    # The board: the WebAssembly Graphviz in the browser knows exact metrics
    # only for a few fonts, so it lays out with Arial and the page renders
    # Arial-compatible Liberation Sans (BOARD_FONT_CSS): boxes fit the text.
    # Streamlit scales the drawing to the page width, hence tighter ranks;
    # title and legend are shown above the chart as HTML.
    "board": ("Arial", 14, 14, 12, 0.3, 0.45, False),
}
BOARD_FONT_CSS = "font-family: Arial, 'Liberation Sans', sans-serif"


def to_dot(graph: MemoryGraph, lang: str = "uk", highlight: str | None = None,
           target: str = "export", rankdir: str = "LR") -> str:
    """DOT text; ``highlight`` is the id of the record to frame (Replay step).

    ``target="export"`` is for the ``dot`` program (exported figures): it
    measures real fonts, so lines keep mixed styles as in the reference figure.
    ``target="board"`` is for Streamlit's WebAssembly Graphviz in the browser:
    it estimates text widths, so differently styled runs on one line would drift
    apart; there every line keeps one style, and the title is left out
    (``title_html`` gives it as HTML for the page). ``rankdir`` is ``LR``
    (left to right, as the reference figure) or ``TB`` (top to bottom: about
    half as wide, so the board can show it larger).
    """
    if target not in TARGETS:
        raise ValueError(f"target must be one of {', '.join(TARGETS)}")
    if rankdir not in ("LR", "TB"):
        raise ValueError("rankdir must be LR or TB")
    token = _INLINE_RUNS.set(target == "export")
    try:
        return _to_dot(graph, lang, highlight, TARGETS[target], rankdir, BACKGROUND[target])
    finally:
        _INLINE_RUNS.reset(token)


def title_html(graph: MemoryGraph, lang: str = "uk") -> str:
    """The graph title and the "who made the step" legend as HTML for the board."""
    labels = LABELS[lang]
    moment = parse_utc(graph.created_at)
    date = moment.strftime("%d.%m.%Y") if moment else "?"
    legend = " · ".join(
        f'<span style="color:{ACTOR_COLOR[actor]};font-weight:600'
        f'{";font-style:italic" if actor in ACTOR_ITALIC else ""}">'
        f'{_e(labels["actor"][actor])}</span>'
        for actor in ("user", "rule", "llm") if actor in graph.actors)
    step = (f' · {_e(labels["step"].format(step=graph.step, total=graph.total_steps))}'
            if graph.step < graph.total_steps else "")
    return (f'<b>{_e(labels["title"].format(title=graph.title, date=date))}</b>{step}<br/>'
            f'{_e(labels["who"])} {legend}')


def _to_dot(graph: MemoryGraph, lang: str, highlight: str | None, sizes: tuple,
            rankdir: str, background: str) -> str:
    labels = LABELS[lang]
    font, graph_font, node_font, edge_font, nodesep, ranksep, with_title = sizes
    title = f", labelloc=t, label=<{_title(graph, labels)}>" if with_title else ""
    lines = [
        "digraph JULI_memory {",
        f'  graph [rankdir={rankdir}, fontname="{font}", fontsize={graph_font}, nodesep={nodesep}, '
        f'ranksep={ranksep}, splines=true, pad=0.2, bgcolor="{background}"{title}];',
        f'  node [fontname="{font}", fontsize={node_font}, style="filled", penwidth=1.4, '
        f'margin="0.12,0.06", fontcolor="{INK}"];',
        f'  edge [fontname="{font}", fontsize={edge_font}, color="{DARK}", arrowsize=0.8];',
    ]
    for node in graph.nodes:
        lines.append(f'  "{node.id}" [{_node_attrs(node, labels, node.id == highlight)}];')

    actions = [node.id for node in graph.nodes if node.kind == "action"]
    for edge in graph.edges:
        lines.append(f'  "{edge.src}" -> "{edge.dst}" [{_edge_attrs(edge, labels, highlight)}];')
    if any(node.kind == "rules" for node in graph.nodes):
        if actions:
            lines.append("  {rank=same; " + "; ".join(f'"{item}"' for item in actions)
                         + '; "rules"}')
        else:
            first = next((node.id for node in graph.nodes if node.kind == "hypothesis"), None)
            if first:
                lines.append(f'  "{first}" -> "rules" [style=invis];')
    lines.append("}")
    return "\n".join(lines) + "\n"


# --- nodes -----------------------------------------------------------------------------------


def _node_attrs(node: Node, labels: dict, highlight: bool) -> str:
    data, kind = node.data, node.kind
    head = f"<b>{_e(node.number + '. ' if node.number else '')}{_e(labels[kind])}"
    if kind == "hypothesis":
        head += f" {_e(data['label'])}"
    head += "</b>"
    width = 3.2 if highlight else 1.4

    if kind == "incident":
        statuses = data["statuses"]
        if _INLINE_RUNS.get():
            path = [" → ".join(_e(item) for item in statuses[:-1])
                    + (" → " if len(statuses) > 1 else ""),
                    f"<b>{_e(statuses[-1])}</b>" if statuses else ""]
        else:
            path = " → ".join(_e(item) for item in statuses)
        if data["opened_by"] and data["opened_by"] == data["closed_by"] == "user":
            who = _who(labels, "incident_both", "user")
        else:
            who = _joined(_who(labels, "incident_open", data["opened_by"]),
                          _who(labels, "incident_close", data["closed_by"]))
        body = [f"«{_e(data['title'])}»", path, who]
        color = ACTOR_COLOR.get(data["opened_by"], DARK)
        return _attrs(shape="box", style="rounded,filled", fillcolor=FILL["incident"],
                      color=color, penwidth=max(width, 1.8), label=_html(head, body))

    if kind == "hypothesis":
        fill, line, text, mark = HYPOTHESIS_STYLE.get(data["status"],
                                                      HYPOTHESIS_STYLE["proposed"])
        status = f'<b>{_e(data["status"].upper())} {mark}</b>'.replace(" </b>", "</b>")
        body = _wrapped(f"«{data['statement']}»", 30, 4) + [
            status, _who(labels, "hypothesis", data["by"], on=fill, ink=text)]
        return _attrs(shape="hexagon", fillcolor=fill, color=line, fontcolor=text,
                      penwidth=max(width, 2.0), label=_html(head, body), margin="0.05,0.02")

    if kind == "observation":
        body = _wrapped(data["statement"], 34, 3) + [
            f"{_e(data['source'])} · {_e(data['freshness'])}", _who(labels, "created", data["by"])]
        return _attrs(shape="ellipse", fillcolor=FILL["observation"], color=OBSERVATION_BORDER,
                      penwidth=width,
                      label=_html(head, body))

    if kind == "observation_group":
        head = (f"<b>{_e(node.number + '. ' if node.number else '')}"
                f"{_e(labels['observation_group'])} ({data['count']})</b>")
        body = []
        for index, (resource, first, last, count) in enumerate(data["ranges"]):
            text = (f"{labels['resource'].get(resource, resource)} {_pct(first)}"
                    + (f" → {_pct(last)}" if count > 1 else ""))
            body.append(f"<b>{_e(text)}</b>" if index == 0 else _e(text))
        body.append(_joined(*(_who(labels, "created", actor) for actor in data["by"])))
        return _attrs(shape="ellipse", fillcolor=FILL["observation"], color=OBSERVATION_BORDER,
                      penwidth=width,
                      label=_html(head, body))

    if kind == "action":
        params = ", ".join(f"{key}={value}" for key, value in sorted(data["parameters"].items()))
        tool = f"{labels['tool']} {data['tool']}" + (f"({params})" if params else "")
        who = _joined(_who(labels, "action_start", data["by"]),
                      _who(labels, "action_run", data["run_by"]))
        body = [_e(tool)] + ([f"<i>{_e(data['status'])}</i>"]
                             if data["status"] not in ("succeeded",) else []) + [who]
        return _attrs(shape="box", fillcolor=FILL["action"], color=RULE_LINE, penwidth=width,
                      label=_html(head, body))

    if kind == "tool_result":
        status = _e(data["status"]) + (f" · {_e(data['error'])}" if data["error"] else "")
        body = [status, _who(labels, "created", data["by"])]
        return _attrs(shape="cylinder", fillcolor=FILL["tool_result"], color=RULE_LINE,
                      penwidth=width,
                      label=_html(head, body))

    if kind == "evidence":
        body = _wrapped(data["summary"], 36, 4) + [
            f"<i>{_e(data['quality'])}</i>", _who(labels, "evidence", data["by"])]
        return _attrs(shape="note", fillcolor=FILL["evidence"], color=RULE_LINE, penwidth=width,
                      label=_html(head, body))

    # rules
    body = []
    for text, status in labels["rules_lines"]:
        if not status:
            body.append(_e(text))
        elif _INLINE_RUNS.get():
            body.append([_e(text), f'<font color="{STATUS_TEXT[status]}"><b>{_e(status)}</b></font>'])
        else:  # the whole line in the status colour (text shade)
            body.append(f'<font color="{STATUS_TEXT[status]}">{_e(text + status)}</font>')
    return _attrs(shape="box", style="rounded,dashed,filled", fillcolor=FILL["rules"],
                  color=RULE_LINE,
                  penwidth=width, label=_html(head, body))


# --- edges -----------------------------------------------------------------------------------


def _edge_attrs(edge, labels: dict, highlight: str | None = None) -> str:
    kind, data = edge.kind, edge.data
    bold = highlight is not None and data.get("id") == highlight
    if kind == "has":
        return _attrs(color=MUTED_LINE, arrowsize=0.7)
    if kind == "tests":
        return _attrs(color=DARK, label=_e(labels["tests"]), fontcolor=DARK)
    if kind in ("produced", "recorded"):
        return _attrs(color=RULE_LINE)
    if kind == "sets_status":
        return _attrs(color=RULE_LINE, style="dashed", fontcolor=ACTOR_COLOR["rule"],
                      constraint="false",
                      label=_e(labels["sets_status"]))
    # supports / contradicts
    color, text_color = ((SUPPORTS_LINE, SUPPORTS_TEXT) if kind == "supports"
                         else (CONTRADICTS_LINE, CONTRADICTS_TEXT))
    head = f"{data.get('number', '')}. " if data.get("number") else ""
    lines = [f'<font color="{text_color}"><b>{_e(head + labels[kind])}</b></font>',
             _who(labels, "link", data["by"])]
    why = data.get("why")
    why_lines = _wrapped(f'{labels["why"]}: {_short(why, 80) if why else labels["why_none"]}',
                         42, 2)
    lines += [f'<font color="{DARK}"><i>{line}</i></font>' for line in why_lines]
    withdrawn = data.get("status") == "refuted"
    if withdrawn:
        reason = data.get("refuted_why")
        lines.append(f'<font color="{MUTED_TEXT}"><s>{_e(labels["withdrawn"])}</s>'
                     f'{": " + _e(_short(reason, 50)) if reason else ""}</font>')
    return _attrs(
        color=MUTED_LINE if withdrawn else color,
        penwidth=(6.0 if bold else 1.2 if withdrawn else 3.0),
        style="dashed" if withdrawn else "solid",
        arrowhead="tee" if kind == "contradicts" else "normal",
        constraint="false", label=_html(lines[0], lines[1:]),
        tooltip=f"{labels[kind]}: {why or labels['why_none']}",
    )


# --- helpers ---------------------------------------------------------------------------------


def _title(graph: MemoryGraph, labels: dict) -> str:
    moment = parse_utc(graph.created_at)
    date = moment.strftime("%d.%m.%Y") if moment else "?"
    title = f"<b>{_e(labels['title'].format(title=graph.title, date=date))}</b>"
    actors = [actor for actor in ("user", "rule", "llm") if actor in graph.actors]
    legend = [f'<font color="{ACTOR_COLOR[actor]}"><b>{_italic(actor, _e(labels["actor"][actor]))}'
              f'</b></font>' for actor in actors]
    if not legend:
        body = []
    elif _INLINE_RUNS.get():
        body = [[_e(labels["who"]) + "&nbsp;"] + [legend[0]]
                + [SEPARATOR + item for item in legend[1:]]]
    else:  # one style per line
        body = [_e(labels["who"])] + legend
    if graph.step < graph.total_steps:
        body.append(_e(labels["step"].format(step=graph.step, total=graph.total_steps)))
    return _html(title, body)[1:-1]


def _italic(actor: str | None, text: str) -> str:
    return f"<i>{text}</i>" if actor in ACTOR_ITALIC else text


def _who(labels: dict, role: str, actor: str | None, on: str | None = None,
         ink: str = INK) -> str:
    """Who made the step, in the actor's colour; on a fill where that colour is
    not readable (< 4.5:1, e.g. wine on a wine-red hypothesis) in ``ink``, the
    text colour of that fill."""
    if not actor:
        return ""
    text = labels["by"].get(role, {}).get(actor)
    if text is None:
        return ""
    color = ACTOR_COLOR.get(actor, DARK)
    if on is not None and contrast(color, on) < 4.5:
        color = ink
    return f'<font color="{color}">{_italic(actor, _e(text))}</font>'


def _joined(*runs: str) -> list[str] | str:
    runs = [run for run in runs if run]
    return [run if index == 0 else SEPARATOR + run for index, run in enumerate(runs)] \
        if len(runs) > 1 else (runs[0] if runs else "")


def _wrapped(text: str, width: int, max_lines: int) -> list[str]:
    lines = textwrap.wrap(" ".join(str(text).split()), width) or [""]
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1][: width - 1].rstrip() + "…"
    return [_e(line) for line in lines]


def _pct(value: float) -> str:
    return f"{value:g}%"


def _short(text: str, limit: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "…"


def _html(head: str, body: list) -> str:
    """An HTML-like label as a borderless table, one row per line.

    A line is a string (one style) or a list of runs with different styles.
    Runs go into separate cells: renderers that measure text with other font
    metrics (the WebAssembly Graphviz in the browser) then cannot open gaps
    inside a line, as they do with mixed runs in plain text.
    """
    rows = [_row(line) for line in [head] + list(body) if line]
    return ('<<table border="0" cellborder="0" cellspacing="0" cellpadding="1">'
            + "".join(rows) + "</table>>")


def _row(line) -> str:
    if isinstance(line, str):
        return f"<tr><td>{line}</td></tr>"
    runs = [run for run in line if run]
    if len(runs) == 1:
        return f"<tr><td>{runs[0]}</td></tr>"
    if not _INLINE_RUNS.get():  # one style per line: each run on its own line
        return "".join(f"<tr><td>{run.removeprefix(SEPARATOR)}</td></tr>" for run in runs)
    return f"<tr><td>{''.join(runs)}</td></tr>"  # dot measures mixed runs correctly


def _attrs(**values) -> str:
    parts = []
    for key, value in values.items():
        if isinstance(value, str) and value.startswith("<") and value.endswith(">"):
            parts.append(f"{key}={value}")
        else:
            text = str(value).replace("\\", "\\\\").replace('"', '\\"')
            parts.append(f'{key}="{text}"')
    return ", ".join(parts)


def _e(text: object) -> str:
    return escape(str(text), quote=True)
