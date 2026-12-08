"""``main.py memory graph`` — export an incident's Memory Map (decision D7).

Read-only: the database is opened with ``mode=ro`` (``MemoryReader``); this
command never creates or migrates it. ``.dot`` is written by Python; ``.svg``
and ``.png`` are rendered by the Graphviz ``dot`` program in the same style as
the board and the reference figure.
"""

import argparse
from pathlib import Path
import shutil
import subprocess

from app.memory.map.dot import to_dot
from app.memory.map.graph import build_graph
from app.memory.map.reader import MemoryReader

FORMATS = (".dot", ".svg", ".png")
PNG_DPI = 150
RENDER_TIMEOUT_SECONDS = 60


def add_memory_parser(subparsers: argparse._SubParsersAction) -> None:
    memory = subparsers.add_parser("memory", help="read-only views of JULI's memory")
    commands = memory.add_subparsers(dest="memory_command", required=True, metavar="{graph}")
    graph = commands.add_parser("graph", help="export an incident's memory graph "
                                "(.dot, .svg or .png)")
    graph.add_argument("id", help="incident id or a unique prefix (8+ characters)")
    graph.add_argument("--out", required=True, help="output file: .dot, .svg or .png")
    graph.add_argument("--lang", choices=("uk", "en"), default="uk",
                       help="language of the service labels (default uk)")
    graph.add_argument("--step", type=int, metavar="N",
                       help="the graph as it was after N journal events (Replay)")
    graph.set_defaults(handler=_graph, graph_parser=graph)


def _graph(args: argparse.Namespace) -> int:
    out = Path(args.out)
    suffix = out.suffix.lower()
    if suffix not in FORMATS:
        args.graph_parser.error(f"--out must end with {', '.join(FORMATS)}")
    if args.step is not None and args.step < 0:
        args.graph_parser.error("--step must not be negative")
    reader = MemoryReader()
    incident_id = reader.resolve_incident_id(args.id)
    graph = build_graph(reader.incident_records(incident_id), args.step)
    text = to_dot(graph, args.lang, target="export")
    if suffix == ".dot":
        out.write_text(text, encoding="utf-8")
    else:
        render(text, out, suffix[1:])
    print(f"Wrote {out} ({incident_id}, step {graph.step} of {graph.total_steps}, "
          f"{len(graph.nodes)} nodes)")
    return 0


def render(dot_text: str, out: Path, fmt: str) -> None:
    """Render DOT with the Graphviz ``dot`` program (no shell, with a timeout)."""
    program = shutil.which("dot")
    if program is None:
        raise RuntimeError("Graphviz 'dot' is not installed; install it "
                           "(sudo apt install graphviz) or export .dot instead")
    command = [program, f"-T{fmt}", "-o", str(out)]
    if fmt == "png":
        command.insert(1, f"-Gdpi={PNG_DPI}")
    completed = subprocess.run(command, input=dot_text.encode("utf-8"), capture_output=True,
                               timeout=RENDER_TIMEOUT_SECONDS, check=False)
    if completed.returncode != 0:
        raise RuntimeError("Graphviz failed: "
                           + completed.stderr.decode("utf-8", "replace").strip()[:500])
