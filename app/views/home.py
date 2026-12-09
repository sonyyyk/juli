"""Home v3: «Розмова + граф пам'яті».

Left, a panel with a switch «Розмова | Інциденти N»:
- Розмова: the ordinary JULI chat (General Chat, D6: it never writes to memory);
- Інциденти: the open incidents and «+ Відкрити новий інцидент» (the user opens a case: the only
  write of this page, through ``MemoryRepository.open_incident``, as ``incident open``);
- a case: its chronology from memory, read-only (LLM suggestions come with M5).
Right, the memory graph (``app.ui.home_graph``: one component, mounted once) with the strip
of values; it refreshes every 10 s from the same reading as the monitoring page. That is the
page's only refresh: the graph's JS asks for it while the page is seen (none while hidden or
minimized, one at once on return), and the same data update the header logo and the status
line.
"""

from html import escape

import streamlit as st

from app.agent.core import AgentCore
from app.config import get_reduce_motion
from app.core.database import ensure_schema, get_schema_version
from app.memory import home_view
from app.memory.host_context import collect_host_context
from app.memory.map.reader import MemoryMapError, MemoryReader
from app.memory.repository import MemoryRepository
from app.tools.registry import get_tool
from app.ui import headline as headline_module
from app.ui import frame, home_graph, home_style, live
from app.ui import vitals as vitals_module
from app.ui.home_graph import scene as graph_scene
from app.ui.iso import horizon

HINTS = ("Що зараз найбільше навантажує систему?", "Чи вистачає пам'яті?",
         "Чому система могла сповільнитися?")
CLOSED_NOTE = "Закриті інциденти — на сторінці «Пам'ять»"

ensure_schema()
st.markdown(horizon.css(), unsafe_allow_html=True)
st.markdown(home_style.CSS, unsafe_allow_html=True)
st.session_state.setdefault("home_panel", "chat")   # chat / cases / case
st.session_state.setdefault("home_case", None)
st.session_state.setdefault("juli_chat_messages", [])


def memory() -> tuple[list, list, list]:
    """Incident summaries, hypotheses with their decisions, knowledge (read-only)."""
    reader = MemoryReader()
    try:
        return reader.incident_summaries(), reader.hypothesis_decisions(), \
            reader.knowledge_items()
    except MemoryMapError:
        return [], [], []


def show_panel(name: str, case: str | None = None) -> None:
    st.session_state.home_panel = name
    if case is not None:
        st.session_state.home_case = case


# --- the switch -------------------------------------------------------------------------------

def tabs(count: int) -> None:
    panel = st.session_state.home_panel
    with st.container(key="home-tabs", horizontal=True):
        chat_key = "tab-active-chat" if panel == "chat" else "tab-chat"
        cases_key = "tab-active-cases" if panel in ("cases", "case") else "tab-cases"
        st.button("Розмова", key=chat_key, on_click=show_panel, args=("chat",))
        st.button(f"Інциденти **{count}**", key=cases_key, on_click=show_panel,
                  args=("cases",), help=f"Відкриті інциденти: {count}")


# --- Розмова ----------------------------------------------------------------------------------

def watch() -> None:
    """The status line; between full runs the graph's refresh updates its text (no own
    timer: the page has one refresh)."""
    text, fresh = headline_module.watch_line(live.monitoring_result())
    dot = "home-dot" if fresh else "home-dot off"
    st.html(f'<div class="home-watch"><span class="{dot}"></span>'
            f'<span class="home-watch-text">{escape(text)}</span></div>')


def ask(text: str) -> None:
    st.session_state.home_pending = text


def clear_chat() -> None:
    st.session_state.juli_chat_messages = []
    if "juli_agent" in st.session_state:
        st.session_state.juli_agent.clear_conversation()


def show(message: dict) -> None:
    with st.chat_message(message["role"]):
        if message.get("error"):
            st.html(f'<div class="home-note">{escape(message["content"])}</div>')
        else:
            st.markdown(message["content"])


def chat_panel() -> None:
    watch()
    messages = st.container(key="home-scroll")
    with messages:
        if not st.session_state.juli_chat_messages:
            st.html('<div class="home-note">Відповідаю за даними моніторингу. Нічого не змінюю '
                    "в системі й не записую в пам'ять.</div>")
            with st.container(key="home-hints"):
                for index, hint in enumerate(HINTS):
                    st.button(hint, key=f"hint-{index}", on_click=ask, args=(hint,))
        for message in st.session_state.juli_chat_messages:
            show(message)
    prompt = st.chat_input("Запитайте JULI про систему", key="juli_input")
    prompt = prompt or st.session_state.pop("home_pending", None)
    with st.container(key="home-tools", horizontal=True):
        think = st.toggle("думання", key="juli_think",
                          help="Модель міркує перед відповіддю: точніше, але повільніше.")
        st.button("очистити", key="juli_clear", on_click=clear_chat, type="tertiary")
    if prompt:
        user = {"role": "user", "content": prompt}
        st.session_state.juli_chat_messages.append(user)
        with messages:
            show(user)
            with st.spinner("JULI думає…"):
                if "juli_agent" not in st.session_state:
                    st.session_state.juli_agent = AgentCore()
                result = st.session_state.juli_agent.handle_message(prompt, think=think)
            answer = _answer(result)
            st.session_state.juli_chat_messages.append(answer)
            show(answer)


def _answer(result: dict) -> dict:
    if result.get("status") == "success":
        text = str(result["response"])
        if result.get("monitoring_issues"):
            text += "\n\n*Частина даних моніторингу неповна; JULI знала про це.*"
        return {"role": "assistant", "content": text}
    error = result.get("error") or {}
    if error.get("code") == "THINKING_NOT_SUPPORTED":
        text = "Ця модель не вміє думати перед відповіддю. Вимкніть «думання» й спитайте ще раз."
    else:
        text = f"Не вдалося отримати відповідь ({error.get('code', 'UNKNOWN')}): " \
               f"{error.get('message', 'відповіді немає.')}"
    return {"role": "assistant", "content": text, "error": True}


# --- Інциденти -----------------------------------------------------------------------------------

def cases_panel(cases: list[home_view.Case]) -> None:
    with st.container(key="home-scroll"):
        if not cases:
            st.html('<div class="home-note">Відкритих інцидентів немає.</div>')
        for case in cases:
            frame = "testing" if case.testing else "plain"
            st.button(f"**{case.title}**  \n{case.status_text}"
                      + (" · гіпотеза перевіряється" if case.testing else ""),
                      key=f"case-{frame}-{case.id}", on_click=show_panel, args=("case", case.id))
        if st.session_state.get("home_new_case"):
            new_case_form()
        else:
            with st.container(key="home-new"):
                st.button("+ Відкрити новий інцидент", key="new_case",
                          on_click=lambda: st.session_state.update(home_new_case=True))
        st.html(f'<div class="home-note">{CLOSED_NOTE}</div>')


def new_case_form() -> None:
    with st.form("home_new_case_form", border=False):
        title = st.text_input("Назва інциденту", max_chars=200,
                              placeholder="Наприклад: система гальмує після оновлення")
        symptom = st.text_area("Що відбувається (симптом)", max_chars=2000, height=90)
        left, right = st.columns(2)
        opened = left.form_submit_button("Відкрити інцидент", type="primary")
        cancelled = right.form_submit_button("Скасувати", type="tertiary")
    if cancelled:
        st.session_state.home_new_case = False
        st.rerun()
    if opened:
        if not title.strip() or not symptom.strip():
            st.html('<div class="home-note">Потрібні і назва, і симптом.</div>')
            return
        incident = MemoryRepository().open_incident(
            title=title.strip(), symptom_text=symptom.strip(), actor="user", opened_by="user",
            host_context=collect_host_context(schema_version=get_schema_version()))
        st.session_state.home_new_case = False
        show_panel("case", incident.id)
        st.rerun()


# --- a case -----------------------------------------------------------------------------------

def case_panel(case_id: str | None) -> None:
    with st.container(key="home-back"):
        st.button("← усі інциденти", key="back_to_cases", on_click=show_panel, args=("cases",))
    try:
        records = MemoryReader().incident_records(case_id) if case_id else None
    except MemoryMapError:
        records = None
    if records is None:
        st.html('<div class="home-note">Цього інциденту немає в пам\'яті.</div>')
        return
    incident = records.incident
    status = home_view.INCIDENT_STATUS_TEXT.get(incident.status, incident.status)
    st.html(f'<div class="home-case-title">{escape(incident.title)}</div>'
            f'<span class="home-badge">{escape(status)}</span>')
    with st.container(key="home-scroll"):
        st.html(timeline_html(home_view.case_timeline(records), incident.symptom_text))
    st.html(f'<div class="home-note">{home_view.CASE_CHAT_LATER}</div>')


def timeline_html(entries: list[home_view.Entry], symptom: str) -> str:
    items = [f'<li class="observation"><span class="what">симптом</span>{escape(symptom)}</li>']
    for entry in entries:
        if entry.kind == "evidence":
            text = home_view.evidence_line(entry)
            items.append(f'<li class="evidence">{escape(text)}</li>')
        else:
            items.append(f'<li class="{entry.kind}"><span class="what">{escape(entry.label)} · '
                         f'{escape(home_view.human_date(entry.at))}</span>'
                         f'{escape(entry.text)}</li>')
    return '<ul class="home-timeline">' + "".join(items) + "</ul>"


# --- the graph and the strip ------------------------------------------------------------------

@st.fragment  # no run_every: the graph's JS asks for a refresh every 10 s while seen
def memory_graph() -> None:
    result = live.monitoring_result()   # the same reading as the monitoring page
    meter = st.session_state.setdefault("juli_network_meter", vitals_module.NetworkMeter())
    network = meter.update(get_tool("get_network_io")())
    vitals = vitals_module.from_monitoring(result, network, meter.measuring)
    strip = graph_scene.strip_items(vitals, (result or {}).get("thresholds"))
    _, decisions, knowledge = memory()
    open_case = st.session_state.home_case if st.session_state.home_panel == "case" else None
    cards = home_view.graph_cards(decisions, knowledge, open_case=open_case)
    alert = headline_module.active_anomaly(result)
    text, fresh = headline_module.watch_line(result)
    logo = {"src": frame.logo_uri(alert), "title": frame.logo_title(alert)}
    picked = home_graph.graph(graph_scene.state(
        cards, alert, strip, get_reduce_motion(), logo=logo, watch={"text": text, "fresh": fresh}))
    if getattr(picked, "open_case", None):
        show_panel("case", picked.open_case)
        st.rerun(scope="app")
    if getattr(picked, "go", None) == "monitoring":
        st.switch_page("views/monitoring.py")


def page() -> None:
    summaries, decisions, _ = memory()
    cases = home_view.open_cases(summaries, decisions)
    left, right = st.columns([PANEL_WEIGHT, 1 - PANEL_WEIGHT], gap="large")
    with left, st.container(key="home-panel"):
        tabs(len(cases))
        panel = st.session_state.home_panel
        if panel == "case":
            case_panel(st.session_state.home_case)
        elif panel == "cases":
            cases_panel(cases)
        else:
            chat_panel()
    with right:
        memory_graph()


PANEL_WEIGHT = 0.32
page()
