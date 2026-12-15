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


def test_the_stored_history_is_drawn():
    """The small lines come from the rows the history reader really returns."""
    from datetime import timedelta

    ensure_schema()
    now = datetime.now(timezone.utc)
    with sqlite3.connect(get_db_path()) as db:
        db.executemany("INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, "
                       "disk_usage) VALUES (?, ?, ?, ?)",
                       [((now - timedelta(seconds=10 * i)).isoformat(), 20.0 + i, 41.0, 56.0)
                        for i in range(30, -1, -1)])
    state = json.loads(component_elements(page())[0].proto.json)
    for key in ("cpu", "memory", "disk"):
        assert state["attrs"][f"s-{key}"]["d"].count("L") >= 25, key


def test_the_layout_stacks_by_the_width_of_the_scene():
    """The numbers of package 2; the widths themselves are measured in a browser (report)."""
    css = scene.css()
    assert "container-type: inline-size" in css
    assert scene.STACK_BELOW >= 870              # half of a 1920 px screen is stacked
    assert f"@container (max-width: {scene.STACK_BELOW}px)" in css
    assert "repeat(5, minmax(0, 1fr))" in css    # otherwise always five in a row, never 3 + 2
    assert "auto-fit" not in css


def test_the_floor_of_the_disk_stays_inside_its_drawing():
    import re

    from app.ui.iso import geometry
    cy, ry = re.search(r'class="floor" cx="[\d.]+" cy="([\d.]+)" rx="[\d.]+" ry="([\d.]+)"',
                       scene.skeleton()).groups()
    assert float(cy) + float(ry) <= geometry.VIEW[1]
