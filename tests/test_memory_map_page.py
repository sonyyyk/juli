"""The Streamlit page "memory" (Memory Map, D7) through ``streamlit.testing``."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from map_helpers import build_demo, memory_rows

PAGE = str(Path(__file__).resolve().parent.parent / "app" / "views" / "memory.py")


@pytest.fixture
def demo(memory_db, monkeypatch):
    return build_demo(monkeypatch)


def page() -> AppTest:
    return AppTest.from_file(PAGE, default_timeout=30).run()


def radio(app, label):
    return next(item for item in app.sidebar.radio if item.label == label)


def charts(app):
    return [element.proto.spec for element in app.get("graphviz_chart")]


def test_page_lists_opens_and_draws_the_incident(demo):
    app = page()

    assert not app.exception
    incidents = radio(app, "Інциденти")
    assert incidents.options == ["CPU overloaded (run 2) · 07.11.2026 · :blue-badge[resolved] · "
                                 ":green-badge[✓1] :red-badge[✗1] :yellow-badge[?0]"]
    assert incidents.value == demo["incident"]
    assert app.title[0].value == "CPU overloaded (run 2)"
    assert [tab.label for tab in app.tabs] == ["Граф", "Replay", "Деталі"]
    graph = charts(app)[0]
    assert "rankdir=TB" in graph and 'shape="hexagon"' in graph and 'shape="note"' in graph
    assert "Спостереження (6)" in graph
    assert any("хто зробив крок" in item.value for item in app.markdown)


def test_layout_and_language_switches(demo):
    app = page()
    radio(app, "Розкладка графа").set_value("горизонтальна")
    radio(app, "Мова графа").set_value("en")
    app.run()

    assert not app.exception
    assert "rankdir=LR" in charts(app)[0] and "Hypothesis H1" in charts(app)[0]


def test_filters_and_search(demo):
    app = page()
    app.sidebar.text_input[0].set_value("nothing like this").run()
    assert not app.exception
    assert any("Нічого не знайдено" in item.value for item in app.info)

    app.sidebar.text_input[0].set_value("yes processes").run()
    assert radio(app, "Інциденти").value == demo["incident"]
    app.sidebar.checkbox[1].check().run()  # "є конфлікт доказів"
    assert any("Нічого не знайдено" in item.value for item in app.info)


def test_replay_shows_a_step(demo):
    app = page()
    app.slider[0].set_value(4).run()

    assert not app.exception
    assert any(item.value.startswith("**Крок 4/22**") for item in app.markdown)
    assert "крок 4 з 22" in " ".join(item.value for item in app.markdown)
    replay_graph = charts(app)[1]
    # Steps 1-4: incident created, started, the first two observations.
    assert "Спостереження (2)" in replay_graph and "Гіпотеза" not in replay_graph


def test_details_list_every_observation_and_reason(demo):
    app = page()

    texts = " ".join(item.value for item in app.subheader)
    assert "Спостереження (6)" in texts and "Журнал (22)" in texts
    hypotheses = next(item.value for item in app.dataframe if "зв'язки" in item.value.columns)
    assert "All top-5 CPU processes are 'yes'" in " ".join(hypotheses["зв'язки"])
    observations = next(item.value for item in app.dataframe if "свіжість" in item.value.columns)
    assert len(observations) == 6


def test_hypothesis_search_mode(demo):
    app = page()
    radio(app, "Режим").set_value("Пошук гіпотез").run()
    app.text_input[0].set_value("ollama").run()

    assert not app.exception
    assert any("1 refuted, 0 supported, 0 open" in item.value for item in app.markdown)
    table = next(item.value for item in app.dataframe if "інцидент" in item.value.columns)
    assert table["інцидент"].tolist() == ["CPU overloaded (run 2)"]


def test_page_reads_only(demo):
    before = memory_rows()
    app = page()
    app.slider[0].set_value(10).run()
    radio(app, "Режим").set_value("Пошук гіпотез").run()
    assert memory_rows() == before


def test_page_without_a_database(tmp_path, monkeypatch):
    missing = tmp_path / "none.db"
    monkeypatch.setenv("JULI_DB_PATH", str(missing))

    app = page()

    assert any("does not exist" in item.value for item in app.error)
    assert not missing.exists()
