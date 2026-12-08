"""Monitoring: the dark horizon and five live isometric components.

The scene is one ``st.components.v2`` component inside a fragment that reruns every
10 s: the component is mounted once and only gets new values, so its animations never
restart (``docs/monitoring_iso_plan.md``). Values come from ``run_monitoring_cycle()``
and the network meter; nothing is drawn for a value that is not known.
"""

from datetime import datetime, timezone

import streamlit as st

from app.config import get_reduce_motion
from app.core.database import ensure_schema
from app.monitoring.history_reader import load_recent_snapshots
from app.monitoring.analysis_service import run_monitoring_cycle
from app.tools.registry import get_tool
from app.ui import vitals as vitals_module
from app.ui.iso import component, horizon
from app.ui.iso import data as iso_data

REFRESH = "10s"

ensure_schema()
st.markdown(horizon.css(), unsafe_allow_html=True)


@st.fragment(run_every=REFRESH)
def live_components() -> None:
    try:
        result = run_monitoring_cycle()
    except Exception:  # keep the page alive; the scene then shows "no data"
        result = None
    meter = st.session_state.setdefault("juli_network_meter", vitals_module.NetworkMeter())
    network = meter.update(get_tool("get_network_io")())
    pressure = st.session_state.setdefault("juli_pressure_log", iso_data.PressureLog())
    try:
        rows = load_recent_snapshots(limit=iso_data.SNAPSHOT_LIMIT)
    except Exception:
        rows = []
    values = iso_data.collect(
        result, network, meter.measuring, iso_data.memory_count(), rows, pressure,
        now=datetime.now(timezone.utc), reduce_motion=get_reduce_motion())
    component.monitor(values)


live_components()
