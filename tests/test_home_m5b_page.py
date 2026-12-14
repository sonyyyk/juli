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
    assert "1 пропозиція JULI, що чекає рішення, стануть застарілими." in page_text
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
