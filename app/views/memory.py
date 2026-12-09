"""Memory Map (decision D7): the board of JULI's memory, read-only.

Opens the database with ``mode=ro`` through ``MemoryReader``; it never calls
``ensure_schema()`` and never writes. Run with the dashboard:
``.venv/bin/python -m streamlit run app/dashboard.py`` -> page "memory".
"""

from datetime import date

import pandas as pd
import streamlit as st

from app.memory.map import views
from app.memory.map.dot import BOARD_FONT_CSS, title_html, to_dot
from app.memory.map.graph import build_graph, event_node_id
from app.memory.map.reader import MemoryMapError, MemoryReader, filter_incidents
from app.memory.models import parse_utc
from app import palette
from app import streamlit_style as style

STATUS_ORDER = ["open", "investigating", "resolved", "unresolved"]
# The board is drawn for a light background (brief-2 colours): on the dark canvas it sits on
# a light "paper" field without a frame, the graph title on the same field.
GRAPH_CSS = """<style>
[data-testid='stGraphVizChart'] svg text{%s !important}
[data-testid='stGraphVizChart']{background:%s;border-radius:0 0 18px 18px;padding:6px 10px 12px}
.juli-title{font-size:1.05rem;line-height:1.5;margin:0;background:%s;color:%s;
  border-radius:18px 18px 0 0;padding:14px 18px 4px}
</style>""" % (BOARD_FONT_CSS, palette.PAPER_FIELD, palette.PAPER_FIELD, palette.INK)

st.set_page_config(page_title="JULI Memory", page_icon=str(style.FAVICON), layout="wide")
style.apply()
st.markdown(GRAPH_CSS, unsafe_allow_html=True)
reader = MemoryReader()


def open_incident(incident_id: str, switch_mode: bool = False) -> None:
    """Show an incident; ``switch_mode`` only from a button callback (before widgets)."""
    st.session_state["incident"] = incident_id
    if switch_mode:
        st.session_state["mode"] = "Інциденти"
    st.query_params["incident"] = incident_id


try:
    summaries = reader.incident_summaries()
except MemoryMapError as error:
    st.title("Пам'ять JULI")
    st.error(f"Memory Map не може прочитати базу: {error}")
    st.stop()

if "incident" not in st.session_state and st.query_params.get("incident"):
    st.session_state["incident"] = st.query_params["incident"]

# --- sidebar ----------------------------------------------------------------------------------

with st.sidebar:
    mode = st.radio("Режим", ["Інциденти", "Пошук гіпотез"], key="mode", horizontal=True)
    lang = st.radio("Мова графа", ["uk", "en"], key="lang", horizontal=True)
    layout = st.radio("Розкладка графа", ["вертикальна", "горизонтальна"], key="layout",
                      horizontal=True, help="вертикальна — крупніше на екрані; "
                      "горизонтальна — як рисунок у статті (експорт завжди горизонтальний)")
    rankdir = "TB" if layout == "вертикальна" else "LR"

    if mode == "Інциденти":
        query = st.text_input("Пошук", key="query",
                              placeholder="назва, симптом, гіпотези, докази")
        statuses = st.multiselect("Статус", STATUS_ORDER, key="statuses")
        days = [parse_utc(item.created_at).date() for item in summaries
                if parse_utc(item.created_at)]
        first = min(days) if days else date.today()
        last = max(days) if days else date.today()
        period = st.date_input("Період", value=(first, last), key="period")
        newest = st.radio("Сортування", ["найновіші", "найстаріші"], key="sort",
                          horizontal=True) == "найновіші"
        only_refuted = st.checkbox("є refuted", key="only_refuted")
        only_conflict = st.checkbox("є конфлікт доказів", key="only_conflict")
        all_tools = sorted({tool for item in summaries for tool in item.tools})
        tools = st.multiselect("Інструмент", all_tools, key="tools")

        date_from, date_to = (period if isinstance(period, (tuple, list)) and len(period) == 2
                              else (first, last))
        shown = filter_incidents(summaries, query, set(statuses), date_from, date_to,
                                 newest, only_refuted, only_conflict, set(tools))
        st.caption(f"Інцидентів: {len(shown)} з {len(summaries)}")
        labels = {item.id: style.incident_label_markdown(
            item.title, views.format_time(item.created_at)[:10], item.status, item.supported,
            item.refuted, item.open) for item in shown}
        if shown:
            ids = [item.id for item in shown]
            current = st.session_state.get("incident")
            choice = st.radio("Інциденти", ids, format_func=labels.get,
                              index=ids.index(current) if current in ids else 0,
                              label_visibility="collapsed")
            if choice != st.session_state.get("incident"):
                open_incident(choice)
        else:
            st.info("Нічого не знайдено.")

# --- cross-incident hypothesis search ---------------------------------------------------------

if mode == "Пошук гіпотез":
    st.title("Пошук гіпотез між інцидентами")
    text = st.text_input("Гіпотеза містить", key="hypothesis_query",
                         placeholder="наприклад: Ollama")
    hits = reader.search_hypotheses(text)
    if text.strip():
        st.markdown(views.search_summary(text, hits))
    if hits:
        st.dataframe(style.styled(views.hypothesis_search_rows(hits)), hide_index=True,
                     width="stretch")
        target = st.selectbox("Відкрити інцидент", [hit.incident_id for hit in hits],
                              format_func=lambda incident_id: next(
                                  f"{hit.incident_title} ({incident_id[:12]})" for hit in hits
                                  if hit.incident_id == incident_id),
                              key="hypothesis_target")
        st.button("Відкрити", on_click=open_incident, args=(target, True))
    elif text.strip():
        st.info("Гіпотез з таким текстом немає.")
    st.stop()

# --- one incident -----------------------------------------------------------------------------

incident_id = st.session_state.get("incident")
if not incident_id or incident_id not in {item.id for item in summaries}:
    st.title("Пам'ять JULI")
    st.info("Оберіть інцидент ліворуч." if summaries else "Інцидентів ще немає.")
    st.stop()

records = reader.incident_records(incident_id)
full = build_graph(records)
st.title(records.incident.title)
st.caption(views.incident_caption(records))

graph_tab, replay_tab, details_tab = st.tabs(["Граф", "Replay", "Деталі"])

with graph_tab:
    st.markdown(f'<div class="juli-title">{title_html(full, lang)}</div>',
                unsafe_allow_html=True)
    st.graphviz_chart(to_dot(full, lang, target="board", rankdir=rankdir), width="stretch")
    nodes = {node.id: node for node in full.nodes if node.id != "rules"}
    picked = st.selectbox("Вузол", list(nodes), key="node",
                          format_func=lambda node_id: views.node_label(nodes[node_id]))
    with st.expander("Повні дані вузла", expanded=False):
        node = nodes[picked]
        st.json(node.data, expanded=True)
        if node.kind == "tool_result":
            result = next(item for item in records.tool_results if item.id == picked)
            st.json({"payload": result.payload, "error": result.error}, expanded=False)
        links = views.node_links(full, picked)
        if links:
            st.json(links, expanded=True)
        st.dataframe(pd.DataFrame(views.node_event_rows(records, node)), hide_index=True,
                     width="stretch")
    st.download_button("Завантажити .dot (для статті)", to_dot(full, lang),
                       file_name=f"{incident_id}.dot", mime="text/vnd.graphviz")

with replay_tab:
    total = len(records.events)
    if "replay_step" not in st.session_state or st.session_state.get("replay_for") != incident_id:
        st.session_state["replay_step"] = total
        st.session_state["replay_for"] = incident_id

    def move(delta: int) -> None:
        st.session_state["replay_step"] = max(0, min(total,
                                                     st.session_state["replay_step"] + delta))

    back, forward, _ = st.columns([1, 1, 8])
    back.button("◀", on_click=move, args=(-1,), width="stretch")
    forward.button("▶", on_click=move, args=(1,), width="stretch")
    step = st.slider("Крок журналу", 0, max(total, 1), key="replay_step")
    snapshot = build_graph(records, step)
    event = snapshot.current_event
    st.markdown(views.replay_caption(step, total, event))
    st.markdown(f'<div class="juli-title">{title_html(snapshot, lang)}</div>',
                unsafe_allow_html=True)
    st.graphviz_chart(to_dot(snapshot, lang, highlight=event_node_id(snapshot, event),
                             target="board", rankdir=rankdir), width="stretch")

with details_tab:
    for heading, rows in (
        ("Гіпотези", views.hypothesis_rows(records, full)),
        ("Перевірки", views.action_rows(records)),
        ("Докази", views.evidence_rows(records)),
        (f"Спостереження ({len(records.observations)})", views.observation_rows(records)),
        (f"Журнал ({len(records.events)})", views.journal_rows(records)),
    ):
        st.subheader(heading)
        st.dataframe(style.styled(rows), hide_index=True, width="stretch")
