"""Monitoring: the latest values and the usage chart of the stored snapshots."""

import pandas as pd
import streamlit as st

from app import streamlit_style as style
from app.core.database import ensure_schema
from app.monitoring.history_reader import count_snapshots, load_recent_snapshots

SNAPSHOT_LIMIT = 2000
SNAPSHOT_COLUMNS = ["timestamp", "cpu_usage", "memory_usage", "disk_usage"]

ensure_schema()


def load_snapshots() -> pd.DataFrame:
    """Load the latest snapshots from SQLite in chronological order."""
    return pd.DataFrame(load_recent_snapshots(limit=SNAPSHOT_LIMIT), columns=SNAPSHOT_COLUMNS)


st.title("Моніторинг")


@st.fragment(run_every="10s")
def monitoring() -> None:
    data = load_snapshots()
    if data.empty:
        st.info("Знімків системи ще немає. Запустіть збір даних.")
        return
    latest = data.iloc[-1]
    cpu, ram, disk = st.columns(3)
    cpu.metric("Процесор", f"{latest['cpu_usage']:.1f} %")
    ram.metric("Пам'ять", f"{latest['memory_usage']:.1f} %")
    disk.metric("Диск", f"{latest['disk_usage']:.1f} %")

    chart = data.rename(columns={"cpu_usage": "CPU", "memory_usage": "RAM",
                                 "disk_usage": "Disk"})
    st.altair_chart(style.usage_chart(chart), width="stretch", theme=None)

    total = count_snapshots()
    st.caption(f"Знімків зібрано: {total}; на графіку останні {min(total, SNAPSHOT_LIMIT)}. "
               f"Останній: {latest['timestamp']}")


monitoring()
