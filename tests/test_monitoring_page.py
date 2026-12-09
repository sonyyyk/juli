"""The monitoring page through ``streamlit.testing``: it runs in every data state and
sends the scene to the component (the JS itself is checked in the report)."""

from datetime import datetime, timezone
from pathlib import Path
import json
import sqlite3

from streamlit.testing.v1 import AppTest

from app.core.database import ensure_schema, get_db_path
from app.ui.iso import scene

APP = Path(__file__).resolve().parent.parent / "app"


def component_elements(app):
    return [node for node in app.get("bidi_component")]


def save_snapshot(cpu: float, memory: float, disk: float) -> None:
    ensure_schema()
    with sqlite3.connect(get_db_path()) as db:
        db.execute("INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, disk_usage)"
                   " VALUES (?, ?, ?, ?)",
                   (datetime.now(timezone.utc).isoformat(), cpu, memory, disk))


def page() -> AppTest:
    return AppTest.from_file(str(APP / "views" / "monitoring.py"), default_timeout=30).run()


def test_without_snapshots_the_page_shows_the_scene_with_no_data():
    app = page()
    assert not app.exception
    [element] = component_elements(app)
    proto = element.proto
    state = json.loads(proto.json)
    assert state["texts"]["title"] == "Я ще нічого не бачу"
    assert state["texts"]["v-cpu"] == "немає даних"
    assert proto.html_content == scene.skeleton()


def test_a_fresh_snapshot_reaches_the_scene():
    save_snapshot(98.0, 41.0, 56.0)
    app = page()
    assert not app.exception
    state = json.loads(component_elements(app)[0].proto.json)
    assert state["texts"]["v-cpu"] == "98 %"
    assert sum(state["classes"][f"cpu-c{n}"]["lit"] for n in range(16)) == 16
    # a rerun (the 10 s refresh) sends the same skeleton: the scene is not mounted again
    again = app.run()
    assert component_elements(again)[0].proto.html_content == scene.skeleton()


def test_the_router_opens_the_monitoring_page():
    app = AppTest.from_file(str(APP / "dashboard.py"), default_timeout=30).run()
    app.switch_page("views/monitoring.py").run()
    assert not app.exception
    assert component_elements(app)
