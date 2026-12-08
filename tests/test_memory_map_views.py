"""``app.memory.map.views``: what the Memory Map shows, without a UI toolkit."""

import pytest

from app.memory.map import views
from app.memory.map.graph import build_graph
from app.memory.map.reader import MemoryReader

from map_helpers import build_demo


@pytest.fixture
def demo(memory_db, monkeypatch):
    data = build_demo(monkeypatch)
    reader = MemoryReader(memory_db)
    records = reader.incident_records(data["incident"])
    return data, reader, records, build_graph(records)


def test_views_do_not_import_a_ui_toolkit():
    source = open(views.__file__, encoding="utf-8").read()
    for toolkit in ("streamlit", "qtpy", "PySide6", "webview", "pandas"):
        assert toolkit not in source


def test_labels_and_captions(demo):
    data, reader, records, graph = demo
    summary = reader.incident_summaries()[0]

    assert views.incident_label(summary) == (
        "CPU overloaded (run 2) · 07.11.2026 · resolved · ✓1 ✗1 ?0")
    assert views.incident_caption(records).endswith("подій у журналі: 22")
    assert views.replay_caption(0, 22, None) == "**Крок 0** — до першої події."
    caption = views.replay_caption(1, 22, records.events[0])
    assert caption.startswith("**Крок 1/22**") and "**user**" in caption
    assert views.format_time(None) == "?"


def test_detail_rows(demo):
    data, reader, records, graph = demo

    hypotheses = views.hypothesis_rows(records, graph)
    assert [row["статус"] for row in hypotheses] == ["supported", "refuted"]
    assert "чому: All top-5 CPU processes are 'yes'" in hypotheses[0]["зв'язки"]
    assert views.action_rows(records)[0]["параметри"] == '{"limit": 5}'
    assert views.evidence_rows(records)[0]["хто оцінив"] == "rule"
    assert len(views.observation_rows(records)) == 6
    journal = views.journal_rows(records)
    assert [row["#"] for row in journal] == list(range(1, 23))
    assert set(journal[0]) == {"#", "час", "хто", "що", "id", "подія", "зміна", "чому"}


def test_node_rows_include_group_members(demo):
    data, reader, records, graph = demo
    group = next(node for node in graph.nodes if node.kind == "observation_group")

    assert len(views.node_event_rows(records, group)) == 6
    assert views.node_label(group).startswith("2. observation_group")
    links = views.node_links(graph, data["evidence"])
    assert {link["id"] for link in links} == {data["supports"], data["contradicts"]}


def test_search_rows_and_summary(demo):
    data, reader, records, graph = demo
    hits = reader.search_hypotheses("ollama")

    assert views.search_summary(" ollama ", hits) == (
        "**ollama**: 1 refuted, 0 supported, 0 open — у 1 інцидентах")
    row = views.hypothesis_search_rows(hits)[0]
    assert (row["статус"], row["−"], row["інцидент"]) == ("✗ refuted", 1,
                                                          "CPU overloaded (run 2)")
