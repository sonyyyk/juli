"""One monitoring reading shared by the pages, the logo and the home strip.

``run_monitoring_cycle()`` analyses the stored snapshots (the Collector timer writes them);
it collects nothing itself. The result is cached for a few seconds and per database, so
the monitoring page, the home page and the alert mark read the same values and one
refresh never runs the analysis twice.
"""

import streamlit as st

from app.config import get_db_path

TTL = 5  # seconds; the pages refresh every 10 s, the Collector writes every 10 s


def monitoring_result() -> dict | None:
    """The latest ``run_monitoring_cycle()`` result, or None when it cannot be read."""
    return _cached(str(get_db_path()))


@st.cache_data(ttl=TTL, show_spinner=False, max_entries=4)
def _cached(db_path: str) -> dict | None:  # the path keys the cache (tests use their own)
    from app.monitoring.analysis_service import run_monitoring_cycle
    try:
        return run_monitoring_cycle()
    except Exception:  # keep the pages alive; they show "no data"
        return None


def alert_now() -> bool:
    from app.ui.headline import active_anomaly
    return active_anomaly(monitoring_result())
