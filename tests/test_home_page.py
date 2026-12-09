"""The home page (v3) through ``streamlit.testing``: the panel «Розмова | Інциденти N» with the
ordinary JULI chat (General Chat, D6: it never writes to memory), the open cases, a case's
chronology, opening a case, and the memory graph. No Ollama: a fake provider. Every test
works on a temporary database (conftest)."""

from pathlib import Path
import sqlite3

from streamlit.testing.v1 import AppTest

from app.agent.core import AgentCore
from app.core.database import ensure_schema, get_db_path
from app.llm.interface import LLMError, LLMResult

from map_helpers import build_demo, memory_rows

APP = Path(__file__).resolve().parent.parent / "app"
MEMORY_TABLES = ("incidents", "observations", "hypotheses", "diagnostic_actions",
                 "tool_results", "evidence", "memory_relations", "knowledge", "memory_events")


class FakeProvider:
    def __init__(self, result=None):
        self.result = result or LLMResult(status="success", content="Усе спокійно, CPU 3 %.",
                                          model="fake")
        self.calls = []

    def generate(self, messages, think=None):
        self.calls.append((messages, think))
        return self.result


def home(provider=None) -> tuple[AppTest, FakeProvider]:
    provider = provider or FakeProvider()
    app = AppTest.from_file(str(APP / "views" / "home.py"), default_timeout=30)
    app.session_state["juli_agent"] = AgentCore(provider=provider,
                                                monitoring_provider=lambda: {"status": "success"})
    return app.run(), provider


def memory_counts() -> dict[str, int]:
    with sqlite3.connect(get_db_path()) as connection:
        return {table: connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                for table in MEMORY_TABLES}


def html(app) -> str:
    return "".join(element.proto.body for element in app.get("html")) + "".join(
        element.value for element in app.markdown)


def test_home_shows_the_chat_panel_and_the_graph():
    app, _ = home()
    assert not app.exception
    page = html(app)
    assert "Ще немає даних моніторингу" in page  # empty temporary database: no snapshots
    labels = [button.label for button in app.button]
    assert "Розмова" in labels and "Інциденти **0**" in labels
    assert [b.label for b in app.button if b.key.startswith("hint-")] == list(home_page_hints())
    assert app.chat_input(key="juli_input") is not None


def home_page_hints():
    return ("Що зараз найбільше навантажує систему?", "Чи вистачає пам'яті?",
            "Чому система могла сповільнитися?")


def test_a_hint_asks_the_question():
    app, provider = home()
    app.button(key="hint-1").click().run()
    assert not app.exception
    assert app.session_state["juli_chat_messages"][0]["content"] == "Чи вистачає пам'яті?"
    assert len(provider.calls) == 1


def test_chat_answers_with_think_and_clears():
    app, provider = home()
    app.toggle(key="juli_think").set_value(True)
    app.chat_input(key="juli_input").set_value("Що з системою?").run()
    assert not app.exception
    assert [message["role"] for message in app.session_state["juli_chat_messages"]] == [
        "user", "assistant"]
    assert provider.calls[-1][1] is True  # think for this request
    assert "Усе спокійно, CPU 3 %." in [m.value for m in app.markdown]
    app.button(key="juli_clear").click().run()
    assert app.session_state["juli_chat_messages"] == []
    assert app.session_state["juli_agent"].history == []


def test_errors_are_shown_quietly():
    error = LLMResult(status="error", content=None, model="fake",
                      error=LLMError(code="THINKING_NOT_SUPPORTED", message="no"))
    app, _ = home(FakeProvider(error))
    app.chat_input(key="juli_input").set_value("hi").run()
    answer = app.session_state["juli_chat_messages"][-1]
    assert answer["error"] and "Вимкніть «думання»" in answer["content"]


def test_the_ordinary_chat_never_writes_to_memory():
    ensure_schema()
    before = memory_counts()
    app, _ = home()
    app.chat_input(key="juli_input").set_value("Відкрий інцидент про диск").run()
    assert not app.exception
    assert memory_counts() == before


def test_the_router_opens_home_with_the_header():
    app = AppTest.from_file(str(APP / "dashboard.py"), default_timeout=30).run()
    assert not app.exception
    page = html(app)
    links = [element.proto.label for element in app.get("page_link")]
    assert links == ["Головна", "Моніторинг", "Пам'ять"]
    assert 'class="juli-logo"' in page and 'class="juli-word">JULI' in page
    assert 'class="juli-gear"' in page and "Налаштування" in page  # the gear stays


# --- cases -------------------------------------------------------------------------------------

def open_case(title="Disk is filling up", testing=False):
    from app.memory.repository import MemoryRepository
    repo = MemoryRepository()
    incident = repo.open_incident(title, "Disk at 95 %", actor="user")
    if testing:
        repo.change_incident_status(incident.id, "investigating", actor="user")
        hypothesis = repo.propose_hypothesis(incident.id, "Logs fill the disk", actor="user")
        repo.change_hypothesis_status(hypothesis.id, "testing", actor="user",
                                      reason="checking")
    return incident


def test_the_cases_panel_lists_open_cases_with_the_counter(monkeypatch):
    ensure_schema()
    build_demo(monkeypatch)                      # a resolved case: not listed
    tested = open_case("Logs grow", testing=True)
    plain = open_case("Fan is loud")
    app, _ = home()
    assert "Інциденти **2**" in [button.label for button in app.button]
    app.button(key="tab-cases").click().run()
    assert not app.exception
    keys = [button.key for button in app.button]
    assert f"case-testing-{tested.id}" in keys and f"case-plain-{plain.id}" in keys
    assert "Закриті інциденти — на сторінці «Пам'ять»" in html(app)
    assert "new_case" in keys


def test_a_case_shows_its_chronology_without_a_chat_field(monkeypatch):
    ensure_schema()
    ids = build_demo(monkeypatch)
    before = memory_rows()
    app, _ = home()
    app.session_state["home_panel"] = "case"
    app.session_state["home_case"] = ids["incident"]
    app.run()
    assert not app.exception
    page = html(app)
    assert "← усі інциденти" in [button.label for button in app.button]
    assert "доказ · list_top_processes:" in page and "підтримує гіпотезу" in page
    assert "Розмова в інциденті з&#x27;явиться в наступному етапі" in page or \
        "Розмова в інциденті з'явиться в наступному етапі" in page
    assert not app.chat_input  # no field until the case chat exists (M5)
    assert memory_rows() == before  # reading a case writes nothing


def test_the_user_opens_a_new_case_from_the_form():
    ensure_schema()
    app, _ = home()
    app.session_state["home_panel"] = "cases"
    app.run()
    app.button(key="new_case").click().run()
    app.text_input[0].input("Система гальмує")
    app.text_area[0].input("Вікна відкриваються повільно")
    next(b for b in app.button if b.label == "Відкрити інцидент").click().run()
    assert not app.exception
    with sqlite3.connect(get_db_path()) as connection:
        rows = connection.execute("SELECT id, title, status, opened_by FROM incidents").fetchall()
    assert [row[1:] for row in rows] == [("Система гальмує", "open", "user")]
    assert app.session_state["home_panel"] == "case"
    assert app.session_state["home_case"] == rows[0][0]


def test_an_empty_form_opens_nothing():
    ensure_schema()
    app, _ = home()
    app.session_state["home_panel"] = "cases"
    app.session_state["home_new_case"] = True
    app.run()
    next(b for b in app.button if b.label == "Відкрити інцидент").click().run()
    assert memory_counts()["incidents"] == 0
    assert "Потрібні і назва, і симптом." in html(app)


def test_the_logo_turns_to_the_alert_mark():
    import base64
    from app.ui import frame
    normal, alert = frame.logo_uri(False), frame.logo_uri(True)
    assert base64.b64decode(normal.split(",", 1)[1]) == frame.ICON.read_bytes()
    assert base64.b64decode(alert.split(",", 1)[1]) == frame.ALERT_ICON.read_bytes()
    assert normal != alert
    assert frame.LOGO_WIDTH >= frame.SMALL_BELOW  # the navigation logo is the full mark
    assert frame.logo_icon(False, 32) == frame.SMALL_ICON
    assert frame.logo_icon(False, 40) == frame.ICON
    assert frame.logo_icon(True, 32) == frame.ALERT_ICON  # no small alert mark


def test_the_favicon_is_the_small_mark():
    from app import streamlit_style as style
    assert style.FAVICON.name == "juli-small.svg"
    for page in ("dashboard.py", "views/memory.py"):
        assert "page_icon=str(style.FAVICON)" in (APP / page).read_text()


def test_no_pages_folder_next_to_the_router():
    """A ``pages/`` folder beside ``dashboard.py`` makes Streamlit serve its files directly
    on a cold direct URL (/monitoring, /memory), bypassing st.navigation and the header."""
    assert not (APP / "pages").exists()
    assert {path.name for path in (APP / "views").glob("*.py")} >= {
        "home.py", "monitoring.py", "memory.py"}
