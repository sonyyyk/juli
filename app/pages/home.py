"""Home: the living bloom with the sentence about the system, and the ordinary JULI chat.

The bloom, the sentence and the status line are one fragment that reruns every
10 s on its own, so the chat column (history, input) is not redrawn. The chat
is the General Chat of D6: it never writes to memory.
"""

from html import escape

import streamlit as st

from app.agent.core import AgentCore
from app.core.database import ensure_schema
from app.monitoring.analysis_service import run_monitoring_cycle
from app.tools.registry import get_tool
from app.ui import headline as headline_module
from app.ui import vitals as vitals_module
from app.ui.bloom_svg import bloom_svg, geometry

REFRESH = "10s"

ensure_schema()


@st.fragment(run_every=REFRESH)
def living_bloom() -> None:
    try:
        result = run_monitoring_cycle()
    except Exception:  # keep the page alive; the sentence then says the state is unknown
        result = None
    meter = st.session_state.setdefault("juli_network_meter", vitals_module.NetworkMeter())
    network = meter.update(get_tool("get_network_io")())
    vitals = vitals_module.from_monitoring(result, network, meter.measuring)
    line = headline_module.headline(result)

    st.session_state["juli_bloom_n"] = st.session_state.get("juli_bloom_n", 0) + 1
    svg = bloom_svg(vitals, st.session_state.get("juli_bloom_geometry"),
                    uid=f"b{st.session_state['juli_bloom_n']}")
    st.session_state["juli_bloom_geometry"] = geometry(vitals)

    text, flower = st.columns([0.62, 1.38], vertical_alignment="center")
    with text:
        dot = "juli-dot" if line.live else "juli-dot off"
        st.html(f'<div class="juli-status"><span class="{dot}"></span>{escape(line.status)}</div>'
                f'<div class="juli-headline">{escape(line.title)}</div>'
                f'<div class="juli-subtitle">{escape(line.subtitle)}</div>')
    with flower:
        st.markdown(f'<div class="juli-bloom-wrap">{svg}</div>', unsafe_allow_html=True)


def clear_chat() -> None:
    st.session_state.juli_chat_messages = []
    if "juli_agent" in st.session_state:
        st.session_state.juli_agent.clear_conversation()


def show(message: dict) -> None:
    with st.chat_message(message["role"]):
        if message.get("error"):
            st.html(f'<div class="juli-note">{escape(message["content"])}</div>')
        else:
            st.markdown(message["content"])


def juli_column() -> None:
    st.session_state.setdefault("juli_chat_messages", [])
    with st.container(key="juli-column"):
        st.html('<div class="juli-name">JULI</div>'
                '<div class="juli-note">Відповідаю за даними моніторингу. Нічого не змінюю '
                'в системі й не записую в пам\'ять.</div>')
        messages = st.container(key="juli-messages")
        with messages:
            if not st.session_state.juli_chat_messages:
                st.html('<div class="juli-note juli-empty">Спитайте, що зараз відбувається '
                        'з системою, чому щось повільно працює або на що варто глянути.</div>')
            for message in st.session_state.juli_chat_messages:
                show(message)
        prompt = st.chat_input("Запитайте JULI про систему", key="juli_input")
        left, right = st.columns([1, 1], vertical_alignment="center")
        think = left.toggle("думання", key="juli_think",
                            help="Модель міркує перед відповіддю: точніше, але повільніше.")
        right.button("очистити", key="juli_clear", on_click=clear_chat, type="tertiary")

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


living_bloom()
juli_column()
