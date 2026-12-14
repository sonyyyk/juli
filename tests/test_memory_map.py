"""Memory Map (D7): read-only reader, search and filters, graph, Replay, DOT."""

from datetime import date
import shutil
import subprocess

import pytest

from app.core import db_driver

from app.memory.map.dot import title_html, to_dot
from app.memory.map.graph import OBSERVATION_GROUP, build_graph, event_node_id
from app.memory.map.reader import (
    MemoryMapError, MemoryReader, connect_read_only, filter_incidents,
)

from conftest import BOTH_DB_MODES, hypothesis_in_testing, investigating_incident, raw_connect
from map_helpers import build_demo, memory_rows

pytestmark = BOTH_DB_MODES


@pytest.fixture
def demo(memory_db, monkeypatch):
    return build_demo(monkeypatch)


def node(graph, kind):
    return next(item for item in graph.nodes if item.kind == kind)


# --- read-only ------------------------------------------------------------------------------


def test_the_reader_connection_cannot_write(demo, memory_db):
    connection = connect_read_only(memory_db)
    try:
        with pytest.raises(db_driver.OPERATIONAL_ERRORS, match="readonly|read-only"):
            connection.execute("DELETE FROM incidents")
    finally:
        connection.close()


def test_reading_everything_changes_nothing(demo, memory_db):
    before = memory_rows()
    reader = MemoryReader(memory_db)
    for summary in reader.incident_summaries():
        records = reader.incident_records(summary.id)
        for step in range(len(records.events) + 1):
            to_dot(build_graph(records, step), target="board", rankdir="TB")
    reader.search_hypotheses("ollama")
    assert memory_rows() == before


def test_missing_database_is_not_created(tmp_path):
    path = tmp_path / "none.db"
    with pytest.raises(MemoryMapError, match="does not exist"):
        MemoryReader(path).incident_summaries()
    assert not path.exists()


def test_old_schema_is_reported_not_migrated(tmp_path):
    path = tmp_path / "old.db"
    connection = raw_connect(path)
    connection.execute("PRAGMA user_version = 1")
    connection.close()
    with pytest.raises(MemoryMapError, match="schema version 3, found 1"):
        MemoryReader(path).incident_summaries()
    connection = raw_connect(path)
    assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
    connection.close()


# --- list, search, filters -------------------------------------------------------------------


def test_summaries_count_hypotheses_and_tools(demo, memory_db, repo):
    other = investigating_incident(repo)
    hypothesis_in_testing(repo, other.id)
    summaries = {item.id: item for item in MemoryReader(memory_db).incident_summaries()}

    main = summaries[demo["incident"]]
    assert (main.supported, main.refuted, main.open) == (1, 1, 0)
    assert main.has_refuted and not main.has_conflict
    assert main.tools == {"list_top_processes"}
    assert (summaries[other.id].supported, summaries[other.id].open) == (0, 1)


def test_conflict_flag_is_rule_r1a(demo, memory_db):
    repo = demo["repo"]
    repo.change_incident_status(demo["incident"], "investigating", actor="user",
                                reason="checking again")  # reopen
    hypothesis = repo.propose_hypothesis(demo["incident"], "Mixed evidence", actor="user").id
    repo.link_evidence(demo["evidence"], "supports", hypothesis, actor="user", reason="a")
    assert not MemoryReader(memory_db).incident_summaries()[0].has_conflict
    from conftest import disk_check
    _, _, second = disk_check(repo, demo["incident"])
    repo.link_evidence(second.id, "contradicts", hypothesis, actor="user", reason="b")

    assert MemoryReader(memory_db).incident_summaries()[0].has_conflict


def test_search_and_filters(demo, memory_db, repo):
    disk = repo.open_incident("Disk almost full", "Диск майже заповнений", actor="user")
    summaries = MemoryReader(memory_db).incident_summaries()

    def ids(**kwargs):
        return [item.id for item in filter_incidents(summaries, **kwargs)]

    assert ids(query="YES processes") == [demo["incident"]]  # hypothesis text
    assert ids(query="OF 496 processes") == [demo["incident"]]  # evidence summary
    assert ids(query="ДИСК") == [disk.id]  # symptom, Cyrillic without case
    assert ids(query="system slow") == [demo["incident"]]  # symptom
    assert ids(statuses={"open"}) == [disk.id]
    assert ids(only_refuted=True) == [demo["incident"]]
    assert ids(only_conflict=True) == []
    assert ids(tools={"list_top_processes"}) == [demo["incident"]]
    assert ids(tools={"get_disk_usage"}) == []
    assert ids(date_from=date(2026, 12, 9)) == []
    assert ids(date_to=date(2026, 1, 1)) == []
    newest, oldest = ids(newest_first=True), ids(newest_first=False)
    assert newest == list(reversed(oldest)) and len(newest) == 2


def test_hypothesis_search_across_incidents(demo, memory_db, monkeypatch):
    second = build_demo(monkeypatch, title="CPU overloaded (run 3)")

    hits = MemoryReader(memory_db).search_hypotheses("ollama")

    assert {hit.incident_id for hit in hits} == {second["incident"], demo["incident"]}
    assert len(hits) == 2
    assert {(hit.status, hit.supports, hit.contradicts) for hit in hits} == {("refuted", 0, 1)}
    assert "contradicted by tool evidence" in hits[0].status_reason
    assert MemoryReader(memory_db).search_hypotheses("  ") == []


# --- graph ----------------------------------------------------------------------------------


def test_graph_nodes_numbers_and_actors(demo, memory_db):
    graph = build_graph(MemoryReader(memory_db).incident_records(demo["incident"]))

    kinds = [(item.number, item.kind) for item in graph.nodes]
    assert kinds == [("1", "incident"), ("2", "observation_group"), ("3a", "hypothesis"),
                     ("3b", "hypothesis"), ("4", "action"), ("5", "tool_result"),
                     ("6", "evidence"), ("8", "rules")]
    incident = node(graph, "incident")
    assert incident.data["statuses"] == ["open", "investigating", "resolved"]
    assert (incident.data["opened_by"], incident.data["closed_by"]) == ("user", "user")
    action = node(graph, "action")
    assert (action.data["by"], action.data["run_by"]) == ("user", "rule")
    links = {edge.kind: edge.data for edge in graph.edges if edge.kind in ("supports",
                                                                         "contradicts")}
    assert links["supports"]["why"] == "All top-5 CPU processes are 'yes'"
    assert (links["supports"]["by"], links["supports"]["number"]) == ("user", "7")
    assert graph.actors == {"user", "rule"}


def test_observations_are_one_group_with_ranges(demo, memory_db):
    graph = build_graph(MemoryReader(memory_db).incident_records(demo["incident"]))

    group = node(graph, "observation_group")
    assert group.id == OBSERVATION_GROUP and group.data["count"] == 6
    assert group.data["ranges"][0] == ("cpu", 100.0, 1.9, 2)
    text = to_dot(graph)
    assert "Спостереження (6)" in text and "<b>CPU 100% → 1.9%</b>" in text
    assert "пам&#x27;ять 42.1% → 39%" in text


def test_a_single_observation_is_its_own_node(memory_db, repo):
    from map_helpers import add_snapshot
    from app.memory import monitoring_import
    incident = investigating_incident(repo)
    repo.add_observations(incident.id, [{
        "kind": "metric", "statement": "cpu usage 97% (snapshot 1)", "observed_at":
        "2026-12-08T12:00:00+00:00", "freshness": "fresh", "source_type": "snapshot",
        "source_ref": str(add_snapshot("2026-12-08T12:00:00+00:00", 97.0)),
        "resource": "cpu", "metric": "usage_percent", "value": 97.0, "unit": "%"}],
        actor="rule", reason="test")
    del monitoring_import

    graph = build_graph(MemoryReader(memory_db).incident_records(incident.id))

    assert [item.kind for item in graph.nodes].count("observation") == 1
    assert "observation_group" not in [item.kind for item in graph.nodes]


def test_refuted_link_is_withdrawn_with_its_reason(demo, memory_db):
    repo = demo["repo"]
    repo.change_incident_status(demo["incident"], "investigating", actor="user",
                                reason="checking again")
    repo.refute_evidence_link(demo["contradicts"], actor="user", reason="Wrong pid")

    graph = build_graph(MemoryReader(memory_db).incident_records(demo["incident"]))
    edge = next(item for item in graph.edges if item.kind == "contradicts")

    assert (edge.data["status"], edge.data["refuted_why"]) == ("refuted", "Wrong pid")
    text = to_dot(graph)
    assert "<s>відкликано</s>: Wrong pid" in text and 'style="dashed"' in text


# --- Replay ---------------------------------------------------------------------------------


def test_replay_shows_the_statuses_of_that_moment(demo, memory_db):
    records = MemoryReader(memory_db).incident_records(demo["incident"])
    events = records.events

    start = build_graph(records, 0)
    assert [item.kind for item in start.nodes] == ["incident"]
    assert start.current_event is None and start.step == 0

    # Just after the supports link: H1 testing (the rule has not run yet).
    linked = next(index for index, event in enumerate(events, start=1)
                  if event.entity_id == demo["supports"])
    before_rule = build_graph(records, linked)
    hypothesis = next(item for item in before_rule.nodes if item.id == demo["yes"])
    assert hypothesis.data["status"] == "testing"
    assert "contradicts" not in [edge.kind for edge in before_rule.edges]
    assert build_graph(records, linked + 1).nodes  # the rule's step
    after = next(item for item in build_graph(records, linked + 1).nodes
                 if item.id == demo["yes"])
    assert after.data["status"] == "supported"

    # Mid-incident the incident is still investigating.
    mid = build_graph(records, linked)
    assert node(mid, "incident").data["statuses"][-1] == "investigating"

    full = build_graph(records)
    assert build_graph(records, len(events)).nodes == full.nodes


def test_replay_highlight(demo, memory_db):
    records = MemoryReader(memory_db).incident_records(demo["incident"])
    linked = next(index for index, event in enumerate(records.events, start=1)
                  if event.entity_id == demo["supports"])
    graph = build_graph(records, linked)

    target = event_node_id(graph, graph.current_event)
    assert target == demo["supports"]
    text = to_dot(graph, highlight=target)
    assert 'penwidth="6.0"' in text
    first_observation = next(index for index, event in enumerate(records.events, start=1)
                             if event.entity_type == "observation")
    obs_graph = build_graph(records, first_observation + 1)
    assert event_node_id(obs_graph, obs_graph.current_event) in (OBSERVATION_GROUP,
                                                                 obs_graph.current_event.entity_id)


# --- DOT ------------------------------------------------------------------------------------


def test_dot_shapes_colours_and_targets(demo, memory_db):
    graph = build_graph(MemoryReader(memory_db).incident_records(demo["incident"]))

    export = to_dot(graph)
    assert 'shape="hexagon"' in export and 'shape="note"' in export
    assert 'shape="cylinder"' in export and 'fillcolor="#3B5443"' in export  # supported
    assert 'fillcolor="#2E2622"' in export and 'arrowhead="tee"' in export  # refuted
    assert 'color="#3B5443"' in export and 'color="#0E0909"' in export  # supports / contradicts
    assert 'bgcolor="#FFFFFF"' in export
    assert "rankdir=LR" in export and 'fontname="DejaVu Sans"' in export
    assert "labelloc=t" in export  # title inside the exported figure
    assert "<b>resolved</b>" in export  # mixed runs on one line (dot measures fonts)

    board = to_dot(graph, target="board", rankdir="TB")
    assert "rankdir=TB" in board and 'fontname="Arial"' in board
    assert 'bgcolor="#D0F0BD"' in board  # the page colour
    assert "labelloc" not in board  # title is HTML above the chart
    assert "<b>resolved</b>" not in board  # one style per line in the browser

    english = to_dot(graph, lang="en")
    assert "Hypothesis H1" in english and "said by you" in english
    assert "хто зробив крок" in title_html(graph) and "#0E0909" in title_html(graph)
    with pytest.raises(ValueError):
        to_dot(graph, target="pdf")
    with pytest.raises(ValueError):
        to_dot(graph, rankdir="RL")


def test_record_text_is_escaped(memory_db, repo):
    incident = repo.open_incident('<b>x</b> & "y"', "symptom", actor="user")

    text = to_dot(build_graph(MemoryReader(memory_db).incident_records(incident.id)))

    assert "&lt;b&gt;x&lt;/b&gt; &amp; &quot;y&quot;" in text
    assert "<b>x</b>" not in text


@pytest.mark.skipif(shutil.which("dot") is None, reason="Graphviz 'dot' is not installed")
@pytest.mark.parametrize("target, rankdir", [("export", "LR"), ("board", "TB"), ("board", "LR")])
def test_dot_is_valid_graphviz(demo, memory_db, target, rankdir):
    records = MemoryReader(memory_db).incident_records(demo["incident"])
    for step in (0, 5, None):
        text = to_dot(build_graph(records, step), target=target, rankdir=rankdir)
        completed = subprocess.run(["dot", "-Tsvg"], input=text.encode(), capture_output=True,
                                   timeout=30)
        assert completed.returncode == 0, completed.stderr.decode()
        assert completed.stderr == b""


def test_cases_to_check_lists_open_cases_with_testing_or_pending(repo):
    from app.memory.map.reader import MemoryReader

    waiting = investigating_incident(repo)
    hypothesis_in_testing(repo, waiting.id, actor="user")
    quiet = repo.open_incident("Quiet case", "nothing to test yet", actor="user")
    items = MemoryReader().cases_to_check()

    assert [item.incident_id for item in items] == [waiting.id]
    assert (items[0].testing, items[0].pending, items[0].status) == (1, 0, "investigating")
    assert quiet.id not in {item.incident_id for item in items}
