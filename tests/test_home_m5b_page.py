"""Home (M5b) through ``streamlit.testing``: the actions of a case (T5) and the case chat
with proposal cards. A FakeProvider stands in for Ollama; every test has its own database
(conftest), in both database modes."""

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from conftest import BOTH_DB_MODES

from app.core.database import ensure_schema
from app.memory import MemoryRepository
from test_memory_consistency import CHROME, YES, YES_TOP, top_evidence

pytestmark = BOTH_DB_MODES
APP = Path(__file__).resolve().parent.parent / "app"


def page(case_id, **state):
    app = AppTest.from_file(str(APP / "views" / "home.py"), default_timeout=30)
    app.session_state["home_panel"] = "case"
    app.session_state["home_case"] = case_id
    for key, value in state.items():
        app.session_state[key] = value
    return app.run()


def html(app) -> str:
    return "".join(element.proto.body for element in app.get("html"))


def button(app, key):
    return next(b for b in app.button if b.key == key)


def keys(app):
    return {b.key for b in app.button}


@pytest.fixture
def repo():
    ensure_schema()
    return MemoryRepository()


@pytest.fixture
def cpu(repo):
    """An investigating case: E1 = top-5 'yes', H1 Chrome (claim), H2 yes (supported)."""
    incident = repo.open_incident("CPU overloaded", "Вентилятор шумить", actor="user")
    repo.change_incident_status(incident.id, "investigating", actor="user")
    evidence = top_evidence(repo, incident.id, YES_TOP)
    chrome = repo.propose_hypothesis(incident.id, "Chrome uses the most CPU", actor="user",
                                     claim=CHROME)
    yes = repo.propose_hypothesis(incident.id, "yes processes load the CPU", actor="user",
                                  claim=YES)
    repo.link_evidence(evidence.id, "supports", yes.id, actor="user", reason="top-5")
    return incident, evidence, chrome, yes


# --- actions of a case (T5) --------------------------------------------------------------------


def test_the_case_column_is_wider():
    from app.ui import home_style
    assert ":has(.home-wide)" in home_style.CSS
    assert home_style.CASE_PANEL_SHARE == 40 and home_style.PANEL_SHARE == 32


def test_start_an_open_case(repo):
    incident = repo.open_incident("Fan is loud", "Шумить", actor="user")
    app = page(incident.id)
    assert not app.exception and '<span class="home-wide">' in html(app)
    assert {"case_start"} <= keys(app) and not {"case_close", "case_reopen"} & keys(app)
    button(app, "case_start").click().run()
    assert repo.get("incident", incident.id).status == "investigating"
    assert "case_close" in keys(app) and "case_start" not in keys(app)


def test_close_needs_a_summary(cpu, repo):
    incident, *_ = cpu
    app = page(incident.id)
    button(app, "case_close").click().run()
    button(app, "close_confirm").click().run()
    assert not app.exception
    assert "Напишіть підсумок" in html(app)
    assert repo.get("incident", incident.id).status == "investigating"


def test_close_resolved_with_the_only_supported_hypothesis_and_expire(cpu, repo):
    from test_memory_proposal_repo import turn

    incident, evidence, chrome, yes = cpu
    _, [pending] = turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage"})
    app = page(incident.id)
    button(app, "case_close").click().run()
    page_text = html(app)
    assert "1 пропозиція JULI чекає рішення; вона стане застарілою." in page_text
    assert app.selectbox(key="close_cause").value == yes.id  # the only supported one
    app.text_area(key="close_summary").input("Stopped the yes processes")
    button(app, "close_confirm").click().run()
    assert not app.exception
    closed = repo.get("incident", incident.id)
    assert (closed.status, closed.root_cause_hypothesis_id, closed.resolution_summary) == (
        "resolved", yes.id, "Stopped the yes processes")
    assert repo.get("llm_proposal", pending.id).status == "expired"
    assert "case_reopen" in keys(app) and "case_close" not in keys(app)


def test_resolved_without_a_cause_shows_the_m6_hint(cpu, repo):
    incident, *_ = cpu
    app = page(incident.id)
    button(app, "case_close").click().run()
    app.selectbox(key="close_cause").select(None).run()
    assert "Без причини M6 не створить перевіреного знання" in html(app)
    app.text_area(key="close_summary").input("Load went away")
    button(app, "close_confirm").click().run()
    closed = repo.get("incident", incident.id)
    assert (closed.status, closed.root_cause_hypothesis_id) == ("resolved", None)


def test_close_unresolved_has_no_cause(cpu, repo):
    incident, *_ = cpu
    app = page(incident.id)
    button(app, "case_close").click().run()
    app.radio(key="close_outcome").set_value("unresolved").run()
    assert not [s for s in app.selectbox if s.key == "close_cause"]
    assert "Без причини M6" not in html(app)
    app.text_area(key="close_summary").input("Could not reproduce")
    button(app, "close_confirm").click().run()
    assert repo.get("incident", incident.id).status == "unresolved"


def test_reopen_needs_a_reason(cpu, repo):
    incident, *_ = cpu
    repo.change_incident_status(incident.id, "unresolved", actor="user",
                                resolution_summary="gone")
    app = page(incident.id)
    button(app, "case_reopen").click().run()
    button(app, "reopen_confirm").click().run()
    assert "Напишіть, чому відкриваєте" in html(app)
    assert repo.get("incident", incident.id).status == "unresolved"
    app.text_input(key="reopen_reason").input("Hot again")
    button(app, "reopen_confirm").click().run()
    assert repo.get("incident", incident.id).status == "investigating"
    assert repo.list_events("incident", incident.id)[-1].reason == "Hot again"


def test_cancel_closes_the_form(cpu, repo):
    incident, *_ = cpu
    app = page(incident.id)
    button(app, "case_close").click().run()
    button(app, "close_cancel").click().run()
    assert "close_confirm" not in keys(app) and "case_close" in keys(app)
    assert repo.get("incident", incident.id).status == "investigating"


# --- the case chat and proposal cards -------------------------------------------------------------

def chat_with(*answers):
    from app.agent.incident_chat import IncidentChat
    from test_incident_chat import Clock, FakeProvider

    provider = FakeProvider(*answers)
    return IncidentChat(provider=provider, repository=MemoryRepository(), clock=Clock(),
                        monitoring_provider=lambda: {}), provider


ANSWER = {"reply": "Зверху yes, Chrome у топі немає.", "proposals": [
    {"kind": "hypothesis", "statement": "Snap updates load the CPU",
     "statement_uk": "Оновлення snap навантажують CPU", "claim": None, "rationale": "буває"},
    {"kind": "link", "evidence": "E1", "relation": "supports", "hypothesis": "H1",
     "rationale": "приманка"},
    {"kind": "check", "tool": "get_cpu_usage", "parameters": {}, "hypothesis": None,
     "rationale": "загальне навантаження"},
]}


def chat_turn(incident_id, answer=ANSWER):
    chat, provider = chat_with(answer)
    app = page(incident_id, juli_incident_chat=chat)
    app.chat_input(key="case_input").set_value("Чи винен Chrome?").run()
    assert not app.exception
    return app, provider


def proposals(repo, incident_id):
    return {p.kind: p for p in repo.list_proposals(incident_id)}


def test_open_and_closed_cases_have_no_chat_field(repo, cpu):
    incident = repo.open_incident("Fan is loud", "Шумить", actor="user")
    app = page(incident.id)
    assert not app.chat_input and "Почніть розслідування" in html(app)
    investigating, *_ = cpu
    assert page(investigating.id).chat_input(key="case_input") is not None


def test_a_turn_is_stored_and_shown_with_cards(cpu, repo):
    incident, *_ = cpu
    app, provider = chat_turn(incident.id)
    assert len(provider.calls) == 1
    messages = repo.list_messages(incident.id)
    assert [(m.role, m.content) for m in messages] == [
        ("user", "Чи винен Chrome?"), ("assistant", "Зверху yes, Chrome у топі немає.")]
    shown = html(app)
    assert "Розмова з JULI" in shown
    assert "Оновлення snap навантажують CPU" in shown and "Snap updates load the CPU" in shown
    assert "✗ суперечить доказу" in shown and "home-mark refuted" in shown
    assert "Навантаження CPU" in shown and "get_cpu_usage()" in shown
    assert "Зверху yes, Chrome у топі немає." in [m.value for m in app.markdown]
    found = proposals(repo, incident.id)
    link = found["link"]
    assert f"accept-{link.id}" not in keys(app) and f"reject-{link.id}" in keys(app)
    assert f"accept-{found['hypothesis'].id}" in keys(app)


def test_history_comes_back_from_the_database(cpu, repo):
    incident, *_ = cpu
    chat_turn(incident.id)
    fresh = page(incident.id)  # a new session: nothing in session_state
    assert "Оновлення snap навантажують CPU" in html(fresh)
    assert "Зверху yes, Chrome у топі немає." in [m.value for m in fresh.markdown]


def test_accept_a_hypothesis(cpu, repo):
    incident, *_ = cpu
    app, _ = chat_turn(incident.id)
    hypothesis = proposals(repo, incident.id)["hypothesis"]
    button(app, f"accept-{hypothesis.id}").click().run()
    assert not app.exception
    created = [h for h in repo.list_for_incident("hypothesis", incident.id)
               if h.statement == "Snap updates load the CPU"]
    assert len(created) == 1 and created[0].origin == "llm"
    assert "прийнято · гіпотезу додано" in html(app)
    assert f"accept-{hypothesis.id}" not in keys(app)


def test_reject_needs_a_reason(cpu, repo):
    incident, *_ = cpu
    app, _ = chat_turn(incident.id)
    link = proposals(repo, incident.id)["link"]
    button(app, f"reject-{link.id}").click().run()
    button(app, f"reject-confirm-{link.id}").click().run()
    assert "Напишіть, чому відхиляєте" in html(app)
    assert repo.get("llm_proposal", link.id).status == "pending"
    assert f"reject-confirm-{link.id}" in keys(app)  # the form stays open
    app.text_input(key=f"reject-why-{link.id}").input("Chrome is not there")
    button(app, f"reject-confirm-{link.id}").click().run()
    decided = repo.get("llm_proposal", link.id)
    assert (decided.status, decided.decided_by, decided.decision_reason) == (
        "rejected", "user", "Chrome is not there")
    assert "відхилено: Chrome is not there" in html(app)


def test_a_check_runs_only_after_the_click(cpu, repo, monkeypatch):
    from app.tools import registry

    calls = []
    monkeypatch.setitem(registry.TOOL_REGISTRY, "get_cpu_usage", lambda: calls.append(1) or {
        "tool": "get_cpu_usage", "status": "success", "data": {"usage_percent": 97.0},
        "error": None})
    incident, *_ = cpu
    app, _ = chat_turn(incident.id)
    check = proposals(repo, incident.id)["check"]
    assert calls == []
    button(app, f"accept-{check.id}").click().run()
    assert calls == [1]
    assert repo.get("llm_proposal", check.id).result_type == "diagnostic_action"
    assert "прийнято · перевірку виконано" in html(app)


def test_a_link_that_cannot_be_checked_needs_the_users_reason(cpu, repo):
    incident, evidence, chrome, yes = cpu
    plain = repo.propose_hypothesis(incident.id, "Something loads the CPU", actor="user")
    app, _ = chat_turn(incident.id, {"reply": "Може бути.", "proposals": [
        {"kind": "link", "evidence": "E1", "relation": "supports", "hypothesis": "H3",
         "rationale": "навантаження видно"}]})
    [link] = repo.list_proposals(incident.id)
    assert "? потрібне ваше пояснення" in html(app) and "home-mark testing" in html(app)
    assert button(app, f"accept-{link.id}").disabled
    app.text_input(key=f"why-{link.id}").input("The load is visible in E1").run()
    assert not button(app, f"accept-{link.id}").disabled
    button(app, f"accept-{link.id}").click().run()
    assert repo.get("llm_proposal", link.id).status == "accepted"
    assert repo.get("hypothesis", plain.id).status == "supported"


def test_buttons_are_idempotent(cpu, repo):
    incident, *_ = cpu
    app, _ = chat_turn(incident.id)
    hypothesis = proposals(repo, incident.id)["hypothesis"]
    repo.reject_proposal(hypothesis.id, actor="user", reason="decided elsewhere")  # e.g. CLI
    events = repo.list_events()
    button(app, f"accept-{hypothesis.id}").click().run()
    assert not app.exception
    assert "Цю пропозицію вже вирішено." in html(app)
    assert repo.list_events() == events
    assert repo.get("llm_proposal", hypothesis.id).status == "rejected"


def test_a_failed_model_answer_is_kept_and_explained(cpu, repo):
    incident, *_ = cpu
    app, _ = chat_turn(incident.id, '{"reply": "обірвано')
    assert "Відповідь не вдалося перевірити" in html(app)
    assert repo.list_messages(incident.id)[-1].parse_status == "invalid_json"


# --- the incident list: the action of each status in its row ---------------------------------------

def cases(**state):
    app = AppTest.from_file(str(APP / "views" / "home.py"), default_timeout=30)
    app.session_state["home_panel"] = "cases"
    for key, value in state.items():
        app.session_state[key] = value
    return app.run()


def tab(app):
    return button(app, "tab-active-cases").label


def test_rows_offer_the_action_of_their_status(cpu, repo):
    running, *_ = cpu
    fresh = repo.open_incident("Fan is loud", "Шумить", actor="user")
    closed = repo.open_incident("Old", "Було", actor="user")
    repo.change_incident_status(closed.id, "investigating", actor="user")
    repo.change_incident_status(closed.id, "unresolved", actor="user", resolution_summary="gone")
    app = cases()
    assert not app.exception and tab(app) == "Інциденти **2**"
    assert {key for key in keys(app) if key.startswith("row-")} == {
        f"row-{fresh.id}-start", f"row-{fresh.id}-mistake",
        f"row-{running.id}-close", f"row-{running.id}-mistake", f"row-{closed.id}-reopen"}
    assert button(app, f"row-{fresh.id}-start").label == "Почати розслідування"
    assert "new_case" in keys(app)

    button(app, f"row-{fresh.id}-start").click().run()
    assert repo.get("incident", fresh.id).status == "investigating"
    assert f"row-{fresh.id}-close" in keys(app)


def test_close_and_reopen_in_the_row(cpu, repo):
    incident, _, _, yes = cpu
    app = cases()
    button(app, f"row-{incident.id}-close").click().run()
    assert app.selectbox(key="close_cause").value == yes.id
    app.text_area(key="close_summary").input("Stopped yes")
    button(app, "close_confirm").click().run()
    assert not app.exception and repo.get("incident", incident.id).status == "resolved"
    assert tab(app) == "Інциденти **0**" and "Відкритих інцидентів немає." in html(app)
    button(app, f"row-{incident.id}-reopen").click().run()
    app.text_input(key="reopen_reason").input("Hot again")
    button(app, "reopen_confirm").click().run()
    assert not app.exception and repo.get("incident", incident.id).status == "investigating"


def test_only_one_form_is_open_at_a_time(cpu, repo):
    incident, *_ = cpu
    other = repo.open_incident("Fan is loud", "Шумить", actor="user")
    app = cases()
    button(app, f"row-{incident.id}-close").click().run()
    app.text_area(key="close_summary").input("half a summary")
    button(app, f"row-{other.id}-mistake").click().run()
    assert not app.exception
    assert "mistake_confirm" in keys(app) and "close_confirm" not in keys(app)


@pytest.mark.parametrize("where", ["row", "case"])
def test_opened_by_mistake(cpu, repo, where):
    from test_memory_proposal_repo import turn

    incident, *_ = cpu
    _, [pending] = turn(repo, incident.id, {"kind": "check", "tool": "get_cpu_usage"})
    app = cases() if where == "row" else page(incident.id)
    button(app, f"row-{incident.id}-mistake" if where == "row" else "case_mistake").click().run()
    assert "Нічого не видаляється" in html(app)
    button(app, "mistake_confirm").click().run()
    assert "Напишіть, чому інцидент відкрито помилково." in html(app)
    assert repo.get("incident", incident.id).status == "investigating"
    app.text_input(key="mistake_reason").input("duplicate")
    button(app, "mistake_confirm").click().run()
    assert not app.exception
    closed = repo.get("incident", incident.id)
    assert (closed.status, closed.opened_by_mistake) == ("unresolved", 1)
    assert repo.get("llm_proposal", pending.id).status == "expired"
    # back on the list: gone from it, from the counter and from the closed ones
    assert tab(app) == "Інциденти **0**" and not app.expander
    assert "закрито як відкритий помилково" in html(app)
    assert not [key for key in keys(app) if incident.id in key]


def test_home_in_english(cpu, repo):
    """The dictionary already works both ways (the switch itself is package 5)."""
    import re

    incident, *_ = cpu
    app = cases(juli_lang="en")
    labels = [b.label for b in app.button]
    assert "Incidents **1**" in labels and "Close…" in labels
    app = page(incident.id, juli_lang="en")
    button(app, "case_close").click().run()
    texts = [b.label for b in app.button] + [a.label for a in app.text_area]
    assert not [text for text in texts if re.search("[А-Яа-яіїєґ]", text)]


def test_home_stacks_on_half_a_screen():
    from app.ui import home_style
    from app.ui.home_graph import scene

    assert home_style.STACK_BELOW >= 960         # half of a 1920 px screen
    assert f"@media (max-width: {home_style.STACK_BELOW}px)" in home_style.CSS
    assert "flex-wrap: wrap" in scene.css()
