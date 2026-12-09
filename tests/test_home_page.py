"""The home page (UI-1a) through ``streamlit.testing``: the living bloom and the ordinary
JULI chat (General Chat, D6: it never writes to memory). No Ollama: a fake provider."""

from pathlib import Path
import sqlite3

from streamlit.testing.v1 import AppTest

from app.agent.core import AgentCore
from app.core.database import ensure_schema, get_db_path
from app.llm.interface import LLMError, LLMResult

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
    app = AppTest.from_file(str(APP / "pages" / "home.py"), default_timeout=30)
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


def test_home_shows_the_sentence_and_the_bloom():
    app, _ = home()
    assert not app.exception
    page = html(app)
    assert 'class="juli-headline">Я ще нічого не бачу' in page  # empty temporary database
    assert '<svg xmlns="http://www.w3.org/2000/svg"' in page and 'class="juli-bloom"' in page
    assert "немає даних" in page  # no snapshots: unknown, never zero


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


def test_the_router_opens_home_with_the_navigation():
    app = AppTest.from_file(str(APP / "dashboard.py"), default_timeout=30).run()
    assert not app.exception
    page = html(app)
    assert "juli-headline" in page and "juli-soon" in page  # the not-ready sections
    links = [element.proto.label for element in app.get("page_link")]
    assert links == ["Головна", "Пам'ять", "Моніторинг"]
    assert 'class="juli-logo"' in page  # the J mark in the navigation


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
    for page in ("dashboard.py", "pages/memory.py"):
        assert "page_icon=str(style.FAVICON)" in (APP / page).read_text()
