"""The Memory page v2 (decision D7, spec docs/memory_page_v2_spec.md): the rings of a case.

Three columns in the HUD style: the incident list and "what to check next" on the left,
the case's ring graph in the centre, the chosen node, Replay and the memory journal on
the right; the memory totals, graph filters, the graph language and the export below.

Read-only: the database is opened with ``mode=ro`` through ``MemoryReader``; the page
never calls ``ensure_schema()`` and never writes. Run with the dashboard:
``.venv/bin/python -m streamlit run app/dashboard.py`` -> page "memory".
"""

from datetime import date

import pandas as pd
import streamlit as st

from app import palette
from app.memory.map import icons, rings, rings_scene, views
from app.memory.map.dot import to_dot
from app.memory.map.graph import build_graph, event_node_id
from app.memory.map.reader import MemoryMapError, MemoryReader, filter_incidents
from app.memory.models import parse_utc
from app import streamlit_style as style
from app.ui import lang as ui_lang
from app.ui import memory_rings
from app.ui import memory_style as hud

STATUSES = ["усі", "open", "investigating", "resolved", "unresolved"]
# Labels of buttons and pills are Markdown: the icons are embedded SVG images there.
ICON = {name: icons.markdown(name, palette.GREEN_LIGHT) for name in icons.SHAPES}
STATUS_LABEL = {"усі": "УСІ", **{status: f"{ICON[icons.OF_STATUS[status]]} {status}"
                                 for status in STATUSES[1:]}}
MODES = (("incident", "ІНЦИДЕНТ"), ("search", "ПОШУК ГІПОТЕЗ"))
KIND_LABEL = {"observation": "спостереження", "hypothesis": "гіпотези",
              "action": "перевірки", "evidence": "докази"}
LINK_LABEL = {"all": "усі", "evidential": "доказові", "structural": "структурні"}
ALL_TOOLS = "усі"

st.set_page_config(page_title="JULI Memory", page_icon=str(style.FAVICON), layout="wide")
style.apply()
st.markdown(hud.CSS, unsafe_allow_html=True)
reader = MemoryReader()
tr = ui_lang.current()
st.session_state.setdefault("mr_mode", "incident")
st.session_state.setdefault("mr_tables", False)


def open_incident(incident_id: str) -> None:
    """Show an incident (a button callback: runs before the widgets)."""
    if st.session_state.get("incident") != incident_id:
        st.session_state.pop("mr_node", None)
    st.session_state["incident"] = incident_id
    st.session_state["mr_mode"] = "incident"
    st.query_params["incident"] = incident_id


def to_home(incident_id: str) -> None:
    """Open the incident on Home (its actions and chat)."""
    st.session_state["home_panel"] = "case"
    st.session_state["home_case"] = incident_id
    st.switch_page("views/home.py")


def set_mode(mode: str) -> None:
    st.session_state["mr_mode"] = mode


def move(delta: int, total: int) -> None:
    st.session_state["replay_step"] = max(0, min(total, st.session_state["replay_step"] + delta))


def toggle_tables() -> None:
    st.session_state["mr_tables"] = not st.session_state["mr_tables"]


try:
    # Incidents opened by mistake appear only with the filter, and never in the totals.
    with_mistakes = bool(st.session_state.get("show_mistakes"))
    everything = reader.incident_summaries(mistakes=True)
    summaries = [item for item in everything if with_mistakes or not item.opened_by_mistake]
    to_check = reader.cases_to_check()
    knowledge = len(reader.knowledge_items())
except MemoryMapError as error:
    st.title("Пам'ять JULI")
    st.error(f"Сторінка «Пам'ять» не може прочитати базу: {error}")
    st.stop()

if "incident" not in st.session_state and st.query_params.get("incident"):
    st.session_state["incident"] = st.query_params["incident"]

# The period sits in the bottom bar but filters the list on the left: read it first.
days = [parse_utc(item.created_at).date() for item in everything if parse_utc(item.created_at)]
first_day = min(days) if days else date.today()
last_day = max(days) if days else date.today()
period = st.session_state.get("period", (first_day, last_day))
date_from, date_to = (period if isinstance(period, (tuple, list)) and len(period) == 2
                      else (first_day, last_day))

left, centre, right = st.columns([290, 760, 300], gap="medium")

# --- left: incidents, what to check next ------------------------------------------------------

with left:
    st.html(hud.heading("Інциденти"))
    with st.container(key="mr-hud-incidents"):
        query = st.text_input("Пошук", key="query",
                              placeholder="назва, симптом, гіпотеза, доказ")
        status = st.pills("Статус", STATUSES, key="status", default="усі",
                          format_func=STATUS_LABEL.get, label_visibility="collapsed")
        only_refuted = st.checkbox("є refuted", key="only_refuted")
        only_conflict = st.checkbox("конфлікт доказів", key="only_conflict")
        st.checkbox(tr("memory.show_mistakes"), key="show_mistakes",
                    help=tr("memory.show_mistakes_help"))
        tools = [ALL_TOOLS] + sorted({tool for item in summaries for tool in item.tools})
        tool = st.selectbox("Інструмент", tools, key="tool")
        newest = st.selectbox("Порядок", ["найновіші", "найстаріші"], key="sort") == "найновіші"
        shown = filter_incidents(
            summaries, query, set() if status in (None, "усі") else {status}, date_from,
            date_to, newest, only_refuted, only_conflict,
            set() if tool == ALL_TOOLS else {tool})
        st.caption(f"Інцидентів: {len(shown)} з {len(summaries)}")
        current = st.session_state.get("incident")
        if shown and current not in {item.id for item in summaries}:
            open_incident(shown[0].id)
            current = shown[0].id
        for item in shown:
            state = "on" if item.id == current else "off"
            shown_status = (tr.word("incident_status", "mistake") if item.opened_by_mistake
                            else STATUS_LABEL.get(item.status, item.status))
            label = (f"{item.title}\n{shown_status} · "
                     f"{views.format_time(item.created_at)[:5]} · {ICON['check']}{item.supported} "
                     f"{ICON['cross']}{item.refuted}")
            st.button(label, key=f"mr-case-{state}-{item.status}-{item.id}",
                      on_click=open_incident, args=(item.id,), width="stretch")
        if not shown:
            st.html('<div class="mr-note">Нічого не знайдено.</div>')

    st.html(hud.heading("Що перевірити далі"))
    with st.container(key="mr-hud-next"):
        if not to_check:
            st.html(f'<div class="mr-note">{hud.escape(tr("memory.nothing_to_check"))}</div>')
        for item in to_check:
            parts = []
            if item.testing:
                parts.append(f"гіпотез у testing: {item.testing}")
            if item.pending:
                parts.append(f"пропозицій JULI: {item.pending}")
            st.html(f'<div class="mr-check">{hud.escape(item.title)}'
                    f'<small>{hud.escape(" · ".join(parts))}</small></div>')
            if st.button(tr("memory.go_to_incident"), key=f"mr-go-{item.incident_id}",
                         width="stretch"):
                to_home(item.incident_id)

# --- centre: mode switch, the case and its rings ----------------------------------------------

mode = st.session_state["mr_mode"]
with centre:
    with st.container(key="mr-modes", horizontal=True):
        for key, label in MODES:
            state = "on" if key == mode else "off"
            st.button(label, key=f"mr-mode-{state}-{key}", on_click=set_mode, args=(key,))
        st.button("УСЯ ПАМ'ЯТЬ · M6", key="mr-mode-off-all", disabled=True,
                  help="Уся пам'ять як один граф з'явиться після M6 (знання).")

if mode == "search":
    with centre:
        st.html(hud.heading("Пошук гіпотез між інцидентами"))
        text = st.text_input("Гіпотеза містить", key="hypothesis_query",
                             placeholder="наприклад: Ollama")
        hits = reader.search_hypotheses(text, mistakes=with_mistakes)
        if text.strip():
            st.markdown(views.search_summary(text, hits))
        if hits:
            st.dataframe(style.styled(views.hypothesis_search_rows(hits)), hide_index=True,
                         width="stretch")
            target = st.selectbox(
                "Відкрити інцидент", [hit.incident_id for hit in hits],
                format_func=lambda incident_id: next(
                    f"{hit.incident_title} · {views.format_time(hit.incident_created_at)}" for hit in hits
                    if hit.incident_id == incident_id),
                key="hypothesis_target")
            st.button("Відкрити", on_click=open_incident, args=(target,))
        elif text.strip():
            st.info("Гіпотез з таким текстом немає.")
    st.stop()

incident_id = st.session_state.get("incident")
if not incident_id or incident_id not in {item.id for item in summaries}:
    with centre:
        st.html(hud.title("Пам'ять JULI", "лише читання", "resolved"))
        st.info("Оберіть інцидент ліворуч." if summaries else "Інцидентів ще немає.")
    st.stop()

records = reader.incident_records(incident_id)
full = build_graph(records)
names = views.short_names(full)
total = len(records.events)
if st.session_state.get("replay_for") != incident_id or "replay_step" not in st.session_state:
    st.session_state["replay_step"] = total
    st.session_state["replay_for"] = incident_id
step = st.session_state["replay_step"]
snapshot = build_graph(records, step) if step < total else full
event = snapshot.current_event if step < total else None
placed = rings.layout(snapshot, full, root_cause_id=records.incident.root_cause_hypothesis_id)

# The chosen node: the cause (or the incident) until the user picks one.
selected = st.session_state.get("mr_node")
if selected not in placed.nodes:
    cause = sorted(placed.chain_nodes & {node.id for node in full.nodes
                                         if node.kind == "hypothesis"})
    selected = cause[0] if cause else incident_id
lang = st.session_state.get("lang", "uk")
kinds = tuple(st.session_state.get("kinds") or rings_scene.KINDS)
links = st.session_state.get("links") or "all"

with centre:
    st.html(hud.title(records.incident.title, views.incident_badge(records, names),
                      records.incident.status))
    if records.incident.opened_by_mistake:
        with st.container(key="mr-mistake", horizontal=True, vertical_alignment="center"):
            st.html('<div class="mr-note">' + hud.escape(tr(
                "memory.mistake_reason", reason=records.incident.resolution_summary or "—"))
                + "</div>")
            if st.button(tr("memory.open_on_home"), key="mr-mistake-home"):
                to_home(incident_id)
    st.html(hud.chips(views.count_chips(records)))
    tree = rings_scene.scene(snapshot, placed, lang=lang, selected=selected,
                             highlight=event_node_id(snapshot, event) if event else None,
                             kinds=kinds, links=links)
    picked = memory_rings.rings(tree)
    choice = getattr(picked, "select", None)
    if choice and choice != st.session_state.get("mr_node") and choice in placed.nodes:
        st.session_state["mr_node"] = choice
        st.rerun()

# --- right: node details, Replay, the memory journal ------------------------------------------

with right:
    st.html(hud.heading("Деталі вузла"))
    with st.container(key="mr-hud-node"):
        shown_graph = snapshot if selected in {node.id for node in snapshot.nodes} else full
        st.html(hud.details(views.node_details(shown_graph, records, selected, names)))
        node = next((item for item in full.nodes if item.id == selected), None)
        with st.expander("Повні дані вузла", expanded=False):
            if node is None:
                st.caption("Це згорнуті вузли «+N»: їхні дані — у таблицях нижче.")
            else:
                st.json({"id": node.id, **node.data}, expanded=True)
                if node.kind == "tool_result":
                    result = next(item for item in records.tool_results if item.id == selected)
                    st.json({"payload": result.payload, "error": result.error}, expanded=False)
                node_links = views.node_links(full, selected)
                if node_links:
                    st.json(node_links, expanded=False)
                st.dataframe(pd.DataFrame(views.node_event_rows(records, node)),
                             hide_index=True, width="stretch")

    st.html(hud.heading(f"Replay · крок {step} / {total}"))
    with st.container(key="mr-hud-replay"):
        st.slider("Крок журналу", 0, max(total, 1), key="replay_step",
                  label_visibility="collapsed")
        st.html(hud.scale(views.replay_marks(records), step))
        with st.container(horizontal=True, key="mr-steps"):
            st.button("◀", key="mr-step-back", on_click=move, args=(-1, total),
                      help="Крок назад", disabled=step == 0)
            st.button("▶", key="mr-step-forward", on_click=move, args=(1, total),
                      help="Крок уперед", disabled=step >= total)
        st.caption(views.replay_caption(step, total, snapshot.current_event, names))

    st.html(hud.heading("Журнал пам'яті"))
    st.html(hud.journal(views.journal_entries(records, names, step)))
    st.button(("сховати таблиці ↑" if st.session_state["mr_tables"]
               else f"усі {total} {views.plural(total, 'подія', 'події', 'подій')} →"),
              key="mr-tables", on_click=toggle_tables, width="stretch")

# --- the tables behind "all events" -----------------------------------------------------------

if st.session_state["mr_tables"]:
    labels = views.table_names(records, names)
    with st.container(key="mr-hud-tables"):
        for heading, rows in (
            ("Гіпотези", views.hypothesis_rows(records, full, labels)),
            ("Перевірки", views.action_rows(records, labels)),
            ("Докази", views.evidence_rows(records, labels)),
            (f"Спостереження ({len(records.observations)})", views.observation_rows(records, labels)),
            (f"Журнал ({len(records.events)})", views.journal_rows(records, labels)),
        ):
            st.html(hud.heading(heading))
            st.dataframe(style.styled(rows), hide_index=True, width="stretch")

# --- bottom: totals, filters, language, export ------------------------------------------------

with st.container(key="mr-bottom", horizontal=True, vertical_alignment="bottom", gap="large"):
    st.html(hud.tiles(views.memory_totals(summaries, knowledge)), width="content")
    with st.container(key="mr-bar", horizontal=True, vertical_alignment="bottom",
                      width="content"):
        st.date_input("Період", value=(first_day, last_day), key="period", width=240)
        st.multiselect("Тип вузла", list(rings_scene.KINDS), default=list(rings_scene.KINDS),
                       format_func=KIND_LABEL.get, key="kinds", width=340)
        st.segmented_control("Клас зв'язку", list(rings_scene.LINK_CLASSES), default="all",
                             format_func=LINK_LABEL.get, key="links")
        st.segmented_control("Мова графа", ["uk", "en"], default="uk",
                             format_func=str.upper, key="lang")
        with st.popover("↓ ЕКСПОРТ ДЛЯ СТАТТІ", key="mr-export"):
            export = rings.layout(full, root_cause_id=records.incident.root_cause_hypothesis_id)
            st.download_button("Граф .dot (Graphviz, як рисунок 2)", to_dot(full, lang),
                               file_name=f"{incident_id}.dot", mime="text/vnd.graphviz")
            for theme, caption in (("dark", "Кільця .svg — темні"),
                                   ("paper", "Кільця .svg — «папір» (для друку)")):
                svg = rings_scene.to_svg(rings_scene.scene(
                    full, export, theme=theme, lang=lang, interactive=False, title=True))
                st.download_button(caption, svg, file_name=f"{incident_id}-rings-{theme}.svg",
                                   mime="image/svg+xml", key=f"mr-svg-{theme}")
