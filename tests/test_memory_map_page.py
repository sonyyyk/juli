"""The Streamlit page "memory" (Memory page v2: the rings of a case) through
``streamlit.testing``."""

from pathlib import Path
import re

import pytest
from streamlit.testing.v1 import AppTest

from conftest import BOTH_DB_MODES, hypothesis_in_testing, investigating_incident
from map_helpers import build_demo, memory_rows

pytestmark = BOTH_DB_MODES

PAGE = str(Path(__file__).resolve().parent.parent / "app" / "views" / "memory.py")


@pytest.fixture
def demo(memory_db, monkeypatch):
    return build_demo(monkeypatch)


GLYPHS = re.compile("[✓✗◐●]")
RECORD_ID = re.compile(r"\b(inc|obs|hyp|act|tr|ev|rel|prop)_[0-9a-f]{6,}")


def page() -> AppTest:
    return AppTest.from_file(PAGE, default_timeout=30).run()


def html(app) -> str:
    return " ".join(item.proto.body for item in app.get("html"))


def button(app, key_part: str):
    return next(item for item in app.button if key_part in (item.key or ""))


def rings_tree(app) -> str:
    """The SVG tree sent to the ring component, as text."""
    return " ".join(str(item.proto) for item in app.get("bidi_component")) or " ".join(
        str(item.proto) for item in app if "juli_memory_rings" in str(getattr(item, "proto", "")))


def test_page_lists_opens_and_shows_the_case(demo):
    app = page()

    assert not app.exception
    case = button(app, demo["incident"])
    assert case.key.startswith("mr-case-on-resolved-")
    assert "CPU overloaded (run 2)" in case.label and re.search(r"\)1 !\[\]\(\S+\)1$", case.label)
    assert not GLYPHS.search(" ".join(item.label for item in app.button))
    text = html(app)
    assert "CPU overloaded (run 2)" in text and re.search(r'mr-badge resolved"><img [^>]+>resolved', text)
    assert not GLYPHS.search(text)
    for chip in ("6 спостережень", "2 гіпотези", "1 перевірка", "1 доказ", "22 події"):
        assert chip in text
    # The cause (the supported hypothesis) is chosen at first: its details are shown.
    assert "H1 · SUPPORTED · origin user" in text
    assert "статус ставить: <b>правило</b>" in text
    assert "E1 підтримує H1 · чому: All top-5 CPU processes are &#x27;yes&#x27;" in text
    assert "Replay · крок 22 / 22" in text


def test_modes_and_the_disabled_whole_memory(demo):
    app = page()
    whole = button(app, "mr-mode-off-all")
    assert whole.disabled and "M6" in whole.label
    button(app, "mr-mode-off-search").click().run()
    app.text_input(key="hypothesis_query").set_value("ollama").run()

    assert not app.exception
    assert any("1 refuted, 0 supported, 0 open" in item.value for item in app.markdown)
    table = next(item.value for item in app.dataframe if "інцидент" in item.value.columns)
    assert table["інцидент"].tolist() == ["CPU overloaded (run 2)"]
    next(item for item in app.button if item.label == "Відкрити").click().run()
    assert app.session_state["mr_mode"] == "incident"
    assert "CPU overloaded (run 2)" in html(app)


def test_filters_of_the_incident_list(demo):
    app = page()
    app.text_input(key="query").set_value("nothing like this").run()
    assert not app.exception and "Нічого не знайдено" in html(app)

    app.text_input(key="query").set_value("yes processes").run()
    assert button(app, demo["incident"])
    app.checkbox(key="only_conflict").check().run()
    assert "Нічого не знайдено" in html(app)
    app.checkbox(key="only_conflict").uncheck().run()
    app.selectbox(key="tool").set_value("list_top_processes").run()
    assert button(app, demo["incident"])


def test_choosing_a_node_shows_its_details(demo):
    app = page()
    app.session_state["mr_node"] = demo["ollama"]   # what the ring's "select" trigger sets
    app.run()

    assert not app.exception
    text = html(app)
    assert "H2 · REFUTED" in text and "CPU load is caused by Ollama inference" in text
    assert "E1 суперечить H2 · чому: Ollama is not among the top-5" in text


def test_replay_steps_back_and_forward(demo):
    app = page()
    assert button(app, "mr-step-forward").disabled  # at the last step
    for _ in range(8):
        button(app, "mr-step-back").click().run()

    assert not app.exception
    assert app.session_state["replay_step"] == 14
    assert "Replay · крок 14 / 22" in html(app)
    assert any(item.value.startswith("**Крок 14/22**") for item in app.caption)
    # No cause yet at that step: the incident is chosen, with the status of that step.
    assert "інцидент · investigating" in html(app)
    app.session_state["mr_node"] = demo["yes"]
    app.run()
    assert "H1 · TESTING" in html(app) and "SUPPORTED" not in html(app)
    button(app, "mr-step-forward").click().run()
    assert app.session_state["replay_step"] == 15


def test_journal_shows_the_last_events_and_opens_the_tables(demo):
    app = page()
    assert "інцидент → RESOLVED" in html(app)
    button(app, "mr-tables").click().run()

    assert not app.exception
    hypotheses = next(item.value for item in app.dataframe if "зв'язки" in item.value.columns)
    assert "All top-5 CPU processes are 'yes'" in " ".join(hypotheses["зв'язки"])
    observations = next(item.value for item in app.dataframe if "свіжість" in item.value.columns)
    assert len(observations) == 6
    assert "Журнал (22)" in html(app)


def test_totals_and_what_to_check_next(demo, monkeypatch):
    repo = demo["repo"]
    incident = investigating_incident(repo)
    hypothesis_in_testing(repo, incident.id, actor="user")
    switched = []
    monkeypatch.setattr("streamlit.switch_page", lambda target: switched.append(target))

    app = page()

    text = html(app)
    assert "Disk almost full" in text and "гіпотез у testing: 1" in text
    assert "1 розв&#x27;язано · 1 відкрито" in text or "1 розв'язано · 1 відкрито" in text
    assert "з&#x27;являться в M6" in text or "з'являться в M6" in text
    button(app, f"mr-go-{incident.id}").click().run()
    assert switched == ["views/home.py"]
    assert app.session_state["home_panel"] == "case"
    assert app.session_state["home_case"] == incident.id


def test_export_offers_dot_and_both_svg(demo):
    app = page()
    downloads = app.get("download_button")
    names = [item.proto.label for item in downloads]
    assert names == ["Граф .dot (Graphviz, як рисунок 2)", "Кільця .svg — темні",
                     "Кільця .svg — «папір» (для друку)"]


def test_language_and_filters_reach_the_graph(demo):
    app = page()
    app.segmented_control(key="lang").set_value("en").run()
    app.segmented_control(key="links").set_value("evidential").run()
    app.multiselect(key="kinds").set_value(["hypothesis", "evidence"]).run()

    assert not app.exception
    assert app.session_state["lang"] == "en"
    assert app.session_state["links"] == "evidential"


def test_page_reads_only(demo):
    before = memory_rows()
    app = page()
    button(app, "mr-step-back").click().run()
    app.session_state["mr_node"] = demo["evidence"]
    app.run()
    button(app, "mr-tables").click().run()
    button(app, "mr-mode-off-search").click().run()
    app.text_input(key="hypothesis_query").set_value("cpu").run()
    assert not app.exception
    assert memory_rows() == before


def test_page_without_a_database(tmp_path, monkeypatch):
    missing = tmp_path / "none.db"
    monkeypatch.setenv("JULI_DB_PATH", str(missing))

    app = page()

    assert any("does not exist" in item.value for item in app.error)
    assert not missing.exists()


def test_full_ids_only_in_the_full_node_data(demo):
    app = page()
    button(app, "mr-tables").click().run()
    for step in range(22, -1, -1):
        assert not app.exception
        assert not RECORD_ID.search(html(app)), step
        assert not RECORD_ID.search(" ".join(item.value for item in app.caption)), step
        if step:
            button(app, "mr-step-back").click().run()
    inside = app.expander[0].dataframe
    tables = [item.value for item in app.dataframe][len(inside):]
    assert len(tables) == 5
    for table in tables:
        assert not RECORD_ID.search(table.to_csv())
    # The full id is still there, under "full node data".
    assert demo["incident"] in app.expander[0].json[0].value


def test_mistaken_incidents_appear_only_with_the_filter(demo):
    from app.memory import MemoryRepository

    repo = MemoryRepository()
    wrong = repo.open_incident("Opened by accident", "нічого", actor="user")
    repo.close_as_mistake(wrong.id, actor="user", reason="випадковий клік")
    app = page()
    assert not app.exception and not [b for b in app.button if wrong.id in b.key]
    totals = html(app)[html(app).index("mr-tiles"):]
    app.checkbox(key="show_mistakes").check().run()
    [row] = [b for b in app.button if wrong.id in b.key]
    assert "відкритий помилково" in row.label
    assert html(app)[html(app).index("mr-tiles"):] == totals  # not counted
    row.click().run()
    assert not app.exception
    assert "Відкритий помилково: випадковий клік" in html(app)
    assert "mr-mistake-home" in [b.key for b in app.button]
