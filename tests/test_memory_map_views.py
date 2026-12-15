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

    names = views.table_names(records, views.short_names(graph))
    hypotheses = views.hypothesis_rows(records, graph, names)
    assert [row["статус"] for row in hypotheses] == ["supported", "refuted"]
    assert "чому: All top-5 CPU processes are 'yes'" in hypotheses[0]["зв'язки"]
    assert hypotheses[0]["id"] == "H1" and "supports E1 [" in hypotheses[0]["зв'язки"]
    assert views.action_rows(records, names)[0]["результат"] == "результат A1"
    assert views.action_rows(records, names)[0]["параметри"] == '{"limit": 5}'
    assert views.evidence_rows(records, names)[0]["хто оцінив"] == "rule"
    assert [row["id"] for row in views.observation_rows(records, names)] == [
        "O1", "O2", "O3", "O4", "O5", "O6"]
    journal = views.journal_rows(records, names)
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
    assert (row["статус"], row["−"], row["інцидент"]) == ("refuted", 1,
                                                          "CPU overloaded (run 2)")


# --- Memory page v2 panels --------------------------------------------------------------------

def test_count_chips_and_plural(demo):
    _, _, records, _ = demo
    assert views.count_chips(records) == [("6 спостережень", False), ("2 гіпотези", False),
                                          ("1 перевірка", False), ("1 доказ", True),
                                          ("22 події", False)]
    assert [views.plural(n, "a", "b", "c") for n in (1, 2, 5, 11, 21, 22, 112)] == [
        "a", "b", "c", "c", "a", "b", "c"]


def test_short_names_badge_and_journal(demo):
    data, _, records, graph = demo
    names = views.short_names(graph)
    assert names[data["yes"]] == "H1" and names[data["ollama"]] == "H2"
    assert names[data["action"]] == "A1" and names[data["evidence"]] == "E1"
    assert names[data["result"]] == "результат A1"
    assert names[data["supports"]] == "E1 supports H1"
    assert views.incident_badge(records, names) == "resolved"

    entries = views.journal_entries(records, names, len(records.events))
    assert entries[0] == {"what": "інцидент → RESOLVED", "who": "користувач",
                          "why": entries[0]["why"], "accent": False}
    early = views.journal_entries(records, names, 2)
    assert [entry["what"] for entry in early] == ["інцидент → INVESTIGATING", "інцидент · створено"]


def test_node_details_follow_the_replay_step(demo):
    data, _, records, graph = demo
    names = views.short_names(graph)
    final = views.node_details(graph, records, data["yes"], names)
    assert final["head"] == "H1 · SUPPORTED · origin user"
    assert final["icon"] == "check"
    assert ("статус ставить", "правило") in final["rows"]
    assert any(link["accent"] and "E1 підтримує H1" in link["text"] for link in final["links"])

    step = next(index for index, event in enumerate(records.events, start=1)
                if event.entity_id == data["yes"] and event.new_value == "testing")
    early = views.node_details(build_graph(records, step), records, data["yes"], names)
    assert early["head"].startswith("H1 · TESTING") and early["icon"] is None
    assert all("supported" not in value for _, value in early["rows"])


def test_replay_marks_and_totals(demo):
    _, reader, records, _ = demo
    marks = views.replay_marks(records)
    assert len(marks) == 22 and marks[-1][0] == 1.0
    totals = views.memory_totals(reader.incident_summaries(), 0)
    assert totals == {"cases": 1, "resolved": 1, "open": 0, "supported": 1, "refuted": 1,
                      "knowledge": 0}


def test_shorten_replaces_record_ids(demo):
    data, _, records, graph = demo
    names = views.short_names(graph)
    text = f"supported by tool evidence {data['evidence']} ({data['supports']}); no live contradicts"
    assert views.shorten(text, names) == (
        "supported by tool evidence E1 (E1 supports H1); no live contradicts")
    other = "inc_" + "0a" * 16
    assert views.shorten(f"as in {other}", names) == "as in інцидент"
    assert views.shorten("rev_2 of get_disk_usage", names) == "rev_2 of get_disk_usage"
    assert views.shorten(None, names) == ""
