"""Home v3: «Розмова + граф пам'яті».

Left, a panel with a switch «Розмова | Інциденти N»:
- Розмова: the ordinary JULI chat (General Chat, D6: it never writes to memory);
- Інциденти: the open incidents, each with the action of its status in its row, «+ Відкрити
  новий інцидент» and, folded, the closed ones;
- a case: its chronology from memory and the same actions (M5b, T5): «Почати розслідування»,
  «Закрити…» (resolved / unresolved, a summary, a supported hypothesis as the cause),
  «Відкрити знову…» (with a reason) and «Відкритий помилково…» (closes and hides the incident,
  deletes nothing), all as the user through ``MemoryRepository``;
  and, while it is investigated, the case chat (M5b): JULI answers and proposes, the user
  accepts or rejects each proposal on its card. The chat and the cards are read from the
  database on every run (``incident_messages``, ``llm_proposals``): a turn is stored before
  anything is shown, so no rerun or refresh loses it (R-Streamlit).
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
from app.memory.errors import (
    InconsistentLink, InvalidTransition, InvariantViolation, MemoryModelError, ProposalDecided,
)
from app.memory.repository import MemoryRepository
from app.tools.registry import get_tool
from app.ui import headline as headline_module
from app.ui import frame, home_graph, home_style, lang, live
from app.ui import vitals as vitals_module
from app.ui.home_graph import scene as graph_scene
from app.ui.iso import horizon

HINTS = ("home.hint_load", "home.hint_memory", "home.hint_slow")

ensure_schema()
tr = lang.current()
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


def flash(text: str) -> None:
    """A message shown once, on the next run (after a button's callback)."""
    st.session_state.home_flash = text


def show_flash() -> None:
    text = st.session_state.pop("home_flash", None)
    if text:
        st.html(f'<div class="home-note home-flash">{escape(text)}</div>')


def note(text: str) -> None:
    st.html(f'<div class="home-note">{escape(text)}</div>')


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
        st.button(tr("home.tab_chat"), key=chat_key, on_click=show_panel, args=("chat",))
        st.button(f"{tr('home.tab_incidents')} **{count}**", key=cases_key, on_click=show_panel,
                  args=("cases",), help=tr("home.tab_incidents_help", n=count))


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
            note(tr("home.chat_note"))
            with st.container(key="home-hints"):
                for index, hint in enumerate(HINTS):
                    st.button(tr(hint), key=f"hint-{index}", on_click=ask, args=(tr(hint),))
        for message in st.session_state.juli_chat_messages:
            show(message)
    prompt = st.chat_input(tr("home.chat_input"), key="juli_input")
    prompt = prompt or st.session_state.pop("home_pending", None)
    with st.container(key="home-tools", horizontal=True):
        think = st.toggle(tr("home.think"), key="juli_think", help=tr("home.think_help"))
        st.button(tr("home.clear"), key="juli_clear", on_click=clear_chat, type="tertiary")
    if prompt:
        user = {"role": "user", "content": prompt}
        st.session_state.juli_chat_messages.append(user)
        with messages:
            show(user)
            with st.spinner(tr("home.thinking")):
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
            text += f"\n\n*{tr('home.partial_monitoring')}*"
        return {"role": "assistant", "content": text}
    error = result.get("error") or {}
    if error.get("code") == "THINKING_NOT_SUPPORTED":
        text = tr("home.no_thinking")
    else:
        text = tr("home.no_answer", code=error.get("code", "UNKNOWN"),
                  message=error.get("message", tr("home.no_answer_message")))
    return {"role": "assistant", "content": text, "error": True}


# --- Інциденти -----------------------------------------------------------------------------------

def cases_panel(cases: list[home_view.Case], closed: list[home_view.Case]) -> None:
    show_flash()
    with st.container(key="home-scroll"):
        if not cases:
            note(tr("incidents.none_open"))
        for case in cases:
            case_row(case)
        if st.session_state.get("home_new_case"):
            new_case_form()
        else:
            with st.container(key="home-new"):
                st.button(tr("incidents.new"), key="new_case", width="stretch",
                          on_click=lambda: st.session_state.update(home_new_case=True))
        if closed:
            with st.expander(tr("incidents.closed", n=len(closed)),
                             expanded=form_is_open(*(case.id for case in closed))):
                for case in closed[:home_view.MAX_CLOSED]:
                    case_row(case)
                if len(closed) > home_view.MAX_CLOSED:
                    note(tr("incidents.closed_more", n=home_view.MAX_CLOSED))


def case_row(case: home_view.Case) -> None:
    """One incident of the list: the card opens it, the buttons under it act on it."""
    frame_name = "testing" if case.testing else "plain"
    with st.container(key=f"home-row-{case.id}"):
        st.button(f"**{case.title}**  \n{case.status_text}"
                  + (f" · {tr('incidents.testing')}" if case.testing else ""),
                  key=f"case-{frame_name}-{case.id}", on_click=show_panel, args=("case", case.id),
                  width="stretch")
        action_buttons(case.id, case.title, case.actions, prefix=f"row-{case.id}-")


def new_case_form() -> None:
    with st.form("home_new_case_form", border=False):
        title = st.text_input(tr("incidents.new_title"), max_chars=200,
                              placeholder=tr("incidents.new_title_example"))
        symptom = st.text_area(tr("incidents.new_symptom"), max_chars=2000, height=90)
        left, right = st.columns(2)
        opened = left.form_submit_button(tr("incidents.new_open"), type="primary")
        cancelled = right.form_submit_button(tr("common.cancel"), type="tertiary")
    if cancelled:
        st.session_state.home_new_case = False
        st.rerun()
    if opened:
        if not title.strip() or not symptom.strip():
            note(tr("incidents.new_required"))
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
        st.button(tr("incidents.back"), key="back_to_cases", on_click=show_panel, args=("cases",))
    try:
        records = MemoryReader().incident_records(case_id) if case_id else None
    except MemoryMapError:
        records = None
    if records is None:
        note(tr("incidents.missing"))
        return
    incident = records.incident
    status = tr.word("incident_status",
                     "mistake" if incident.opened_by_mistake else incident.status)
    st.html(f'<div class="home-case-title">{escape(incident.title)}</div>'
            f'<span class="home-badge">{escape(status)}</span>')
    actions = case_actions_bar(incident, records.hypotheses)
    repository = MemoryRepository()
    scroll = st.container(key="home-scroll")
    with scroll:
        st.html(timeline_html(home_view.case_timeline(records, tr), incident.symptom_text))
        items = home_view.chat_items(repository.list_messages(incident.id),
                                     repository.list_proposals(incident.id),
                                     records.hypotheses, records.evidence,
                                     records.observations, tr)
        if items:
            st.html(f'<div class="home-section">{escape(tr("case.chat_title"))}</div>')
        for item in items:
            show_case_message(item)
    if not actions.chat:
        note(actions.chat_note)
        return
    prompt = st.chat_input(tr("case.chat_input"), key="case_input")
    if prompt:
        with scroll:
            show_case_message(home_view.ChatItem("user", prompt))
            with st.spinner(tr("home.thinking")):
                # No st.* inside: the message and the answer are stored before they are shown.
                try:
                    incident_chat().handle(incident.id, prompt)
                except (InvalidTransition, MemoryModelError, ValueError) as error:
                    flash(tr("common.failed", error=error))
        st.rerun()


# --- the case chat (M5b) ----------------------------------------------------------------------

def incident_chat():
    """The incident chat with the local model (tests put their own in the session)."""
    from app.agent.incident_chat import IncidentChat

    return st.session_state.get("juli_incident_chat") or IncidentChat()


def show_case_message(item: home_view.ChatItem) -> None:
    with st.chat_message(item.role):
        st.markdown(item.text)
        if item.note:
            note(item.note)
    for card in item.cards:
        proposal_card(card)


def proposal_card(card: home_view.ProposalCard) -> None:
    with st.container(key=f"prop-{card.id}"):
        st.html(card_html(card))
        if not (card.can_accept or card.can_reject):
            return
        rejecting = st.session_state.get("home_rejecting") == card.id
        if card.needs_reason and not rejecting:
            st.text_input(tr("proposal.why_agree"), key=f"why-{card.id}", max_chars=500)
        if rejecting:
            st.text_input(tr("proposal.why_reject"), key=f"reject-why-{card.id}", max_chars=500)
        with st.container(horizontal=True):
            if rejecting:
                st.button(tr("proposal.reject"), key=f"reject-confirm-{card.id}", type="primary",
                          on_click=reject_proposal, args=(card.id,))
                st.button(tr("common.cancel"), key=f"reject-cancel-{card.id}", type="tertiary",
                          on_click=st.session_state.pop, args=("home_rejecting", None))
                return
            if card.can_accept:
                reason = (st.session_state.get(f"why-{card.id}") or "").strip()
                label = tr("proposal.accept_check" if card.kind == "check" else "proposal.accept")
                st.button(label, key=f"accept-{card.id}", type="primary",
                          disabled=card.needs_reason and not reason,
                          on_click=accept_proposal, args=(card.id,))
            st.button(tr("proposal.reject"), key=f"reject-{card.id}", type="tertiary",
                      on_click=st.session_state.update, kwargs={"home_rejecting": card.id})


def card_html(card: home_view.ProposalCard) -> str:
    parts = [f'<div class="home-prop-head"><span>{escape(card.kind_text)}</span>'
             f'<span class="home-prop-state {card.status}">{escape(card.status_text)}</span></div>',
             f'<div class="home-prop-text">{escape(card.text)}</div>']
    if card.original:
        parts.append(f'<div class="home-prop-original">{escape(card.original)}</div>')
    parts += [f'<div class="home-prop-detail">{escape(line)}</div>' for line in card.details]
    if card.badge:
        style, mark, words = card.badge
        parts.append(f'<div class="home-prop-badge"><span class="home-mark {style}">'
                     f'{mark} {escape(words)}</span></div>')
        if card.badge_reason:
            parts.append(f'<div class="home-prop-original">{escape(card.badge_reason)}</div>')
    if card.why:
        parts.append(f'<div class="home-prop-detail">{escape(tr("proposal.why", reason=card.why))}</div>')
    if card.decision:
        parts.append(f'<div class="home-prop-decision">{escape(card.decision)}</div>')
    return f'<div class="home-prop {card.status}">' + "".join(parts) + "</div>"


def accept_proposal(proposal_id: str) -> None:
    reason = (st.session_state.get(f"why-{proposal_id}") or "").strip() or None
    try:
        outcome = MemoryRepository().accept_proposal(proposal_id, actor="user", reason=reason)
    except ProposalDecided:
        flash(tr("proposal.decided"))
        return
    except InconsistentLink:
        flash(tr("proposal.inconsistent"))
        return
    except (MemoryModelError, ValueError) as error:
        flash(tr("proposal.accept_failed", error=error))
        return
    if outcome.record is None:
        flash(tr("proposal.stale"))


def reject_proposal(proposal_id: str) -> None:
    reason = (st.session_state.get(f"reject-why-{proposal_id}") or "").strip()
    if not reason:
        flash(tr("proposal.reject_required"))
        return
    try:
        MemoryRepository().reject_proposal(proposal_id, actor="user", reason=reason)
    except ProposalDecided:
        flash(tr("proposal.decided"))
    except (MemoryModelError, ValueError) as error:
        flash(tr("proposal.reject_failed", error=error))
    st.session_state.pop("home_rejecting", None)


# --- the actions of a case (T5) ---------------------------------------------------------------

FORM_KEYS = ("close_outcome", "close_summary", "close_cause", "reopen_reason", "mistake_reason")


def open_form(name: str, case_id: str) -> None:
    """Show one form (close / reopen / mistake) of one incident; any other one closes."""
    cancel_forms()
    st.session_state.home_form = (name, case_id)


def cancel_forms() -> None:
    for key in ("home_form", *FORM_KEYS):
        st.session_state.pop(key, None)


def form_is_open(*case_ids: str) -> bool:
    return (st.session_state.get("home_form") or ("", ""))[1] in case_ids


def case_actions_bar(incident, hypotheses: list) -> home_view.CaseActions:
    actions = home_view.case_actions(incident.status, hypotheses, tr=tr)
    show_flash()
    action_buttons(incident.id, incident.title, actions, prefix="case_")
    return actions


def action_buttons(case_id: str, title: str, actions, prefix: str) -> None:
    """The buttons of an incident's status, or the form one of them opened. The same on the
    incident (``case_start``) and in its row of the list (``row-<id>-start``)."""
    with st.container(key="home-actions" if prefix == "case_" else f"{prefix}actions"):
        if form_is_open(case_id):
            form = st.session_state.home_form[0]
            if form == "close" and actions.close:
                return close_form(case_id)
            if form == "reopen" and actions.reopen:
                return reopen_form(case_id)
            if form == "mistake" and actions.mistake:
                return mistake_form(case_id, title)
        with st.container(key=f"{prefix}buttons", horizontal=True):
            if actions.start:
                st.button(tr("actions.start"), key=f"{prefix}start", type="primary",
                          on_click=start_case, args=(case_id,))
            if actions.close:
                st.button(tr("actions.close"), key=f"{prefix}close", on_click=open_form,
                          args=("close", case_id))
            if actions.reopen:
                st.button(tr("actions.reopen"), key=f"{prefix}reopen", on_click=open_form,
                          args=("reopen", case_id))
            if actions.mistake:
                st.button(tr("actions.mistake"), key=f"{prefix}mistake", type="tertiary",
                          on_click=open_form, args=("mistake", case_id))


def close_form(case_id: str) -> None:
    repository = MemoryRepository()
    actions = home_view.case_actions(
        "investigating", repository.list_for_incident("hypothesis", case_id),
        len(repository.list_proposals(case_id, status="pending")), tr)
    with st.container(key="home-close-form"):
        outcome = st.radio(tr("close.outcome"), ("resolved", "unresolved"), key="close_outcome",
                           horizontal=True,
                           format_func=lambda status: tr.word("incident_status", status))
        st.text_area(tr("close.summary"), key="close_summary", height=80, max_chars=2000,
                     placeholder=tr("close.summary_example"))
        cause = None
        if outcome == "resolved" and actions.root_causes:
            choices = [None] + [item_id for item_id, _ in actions.root_causes]
            texts = dict(actions.root_causes)
            if "close_cause" not in st.session_state:
                st.session_state.close_cause = actions.default_root_cause
            cause = st.selectbox(tr("close.cause"), choices, key="close_cause",
                                 format_func=lambda key: texts.get(key, tr("close.no_cause")))
        if outcome == "resolved" and cause is None:
            note(tr("close.no_cause_hint"))
        if actions.pending:
            note(tr.plural("close.pending", actions.pending))
        with st.container(horizontal=True):
            st.button(tr("close.confirm"), key="close_confirm", type="primary",
                      on_click=close_case, args=(case_id,))
            st.button(tr("common.cancel"), key="close_cancel", type="tertiary",
                      on_click=cancel_forms)


def reopen_form(case_id: str) -> None:
    with st.container(key="home-reopen-form"):
        st.text_input(tr("reopen.reason"), key="reopen_reason", max_chars=500)
        with st.container(horizontal=True):
            st.button(tr("reopen.confirm"), key="reopen_confirm", type="primary",
                      on_click=reopen_case, args=(case_id,))
            st.button(tr("common.cancel"), key="reopen_cancel", type="tertiary",
                      on_click=cancel_forms)


def mistake_form(case_id: str, title: str) -> None:
    with st.container(key="home-mistake-form"):
        st.text_input(tr("mistake.reason"), key="mistake_reason", max_chars=500,
                      placeholder=tr("mistake.reason_example"))
        note(tr("mistake.note"))
        pending = len(MemoryRepository().list_proposals(case_id, status="pending"))
        if pending:
            note(tr.plural("close.pending", pending))
        with st.container(horizontal=True):
            st.button(tr("mistake.confirm"), key="mistake_confirm", type="primary",
                      on_click=close_as_mistake, args=(case_id, title))
            st.button(tr("common.cancel"), key="mistake_cancel", type="tertiary",
                      on_click=cancel_forms)


def start_case(case_id: str) -> None:
    _change_case(case_id, "investigating")


def close_case(case_id: str) -> None:
    summary = (st.session_state.get("close_summary") or "").strip()
    if not summary:
        flash(tr("close.summary_required"))
        return
    outcome = st.session_state.get("close_outcome", "resolved")
    cause = st.session_state.get("close_cause") if outcome == "resolved" else None
    if _change_case(case_id, outcome, resolution_summary=summary,
                    root_cause_hypothesis_id=cause):
        cancel_forms()


def reopen_case(case_id: str) -> None:
    reason = (st.session_state.get("reopen_reason") or "").strip()
    if not reason:
        flash(tr("reopen.reason_required"))
        return
    if _change_case(case_id, "investigating", reason=reason):
        cancel_forms()


def close_as_mistake(case_id: str, title: str) -> None:
    reason = (st.session_state.get("mistake_reason") or "").strip()
    if not reason:
        flash(tr("mistake.reason_required"))
        return
    if _write(MemoryRepository().close_as_mistake, case_id, actor="user", reason=reason):
        cancel_forms()
        st.session_state.home_case = None  # it left the lists: back to them
        show_panel("cases")
        flash(tr("mistake.done", title=title))


def _change_case(case_id: str, status: str, **changes) -> bool:
    return _write(MemoryRepository().change_incident_status, case_id, status, actor="user",
                  **changes)


def _write(change, *args, **kwargs) -> bool:
    try:
        change(*args, **kwargs)
    except (InvalidTransition, InvariantViolation, MemoryModelError, ValueError) as error:
        flash(tr("common.failed", error=error))
        return False
    return True


def timeline_html(entries: list[home_view.Entry], symptom: str) -> str:
    items = [f'<li class="observation"><span class="what">{escape(tr("case.symptom"))}</span>{escape(symptom)}</li>']
    for entry in entries:
        if entry.kind == "evidence":
            text = home_view.evidence_line(entry)
            items.append(f'<li class="evidence">{escape(text)}</li>')
        else:
            items.append(f'<li class="{entry.kind}"><span class="what">{escape(entry.label)} · '
                         f'{escape(home_view.human_date(entry.at, tr))}</span>'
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
    cards = home_view.graph_cards(decisions, knowledge, open_case=open_case, tr=tr)
    alert = headline_module.active_anomaly(result)
    text, fresh = headline_module.watch_line(result)
    logo = {"src": frame.logo_uri(alert), "title": frame.logo_title(alert)}
    picked = home_graph.graph(graph_scene.state(
        cards, alert, strip, get_reduce_motion(), logo=logo, watch={"text": text, "fresh": fresh},
        tr=tr))
    if getattr(picked, "open_case", None):
        show_panel("case", picked.open_case)
        st.rerun(scope="app")
    if getattr(picked, "go", None) == "monitoring":
        st.switch_page("views/monitoring.py")


def page() -> None:
    summaries, decisions, _ = memory()
    cases = home_view.open_cases(summaries, decisions, tr)
    left, right = st.columns([PANEL_WEIGHT, 1 - PANEL_WEIGHT], gap="large")
    with left, st.container(key="home-panel"):
        tabs(len(cases))
        panel = st.session_state.home_panel
        if panel == "case":
            st.html('<span class="home-wide"></span>')  # the column is wider for a case
            case_panel(st.session_state.home_case)
        elif panel == "cases":
            cases_panel(cases, home_view.closed_cases(summaries, tr))
        else:
            chat_panel()
    with right:
        memory_graph()


PANEL_WEIGHT = 0.32
page()
