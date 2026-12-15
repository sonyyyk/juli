"""Monitoring page (live isometric components): value -> geometry, the scene, the data.

No browser here: the JS is checked by hand and in the report (docs/monitoring_iso_report.md).
"""

from datetime import datetime, timezone
import json
import re
import sqlite3

import pytest

from app import palette
from app.core.database import ensure_schema, get_db_path
from app.ui.iso import component, horizon, scene
from app.ui.iso import data as iso_data
from app.ui.iso import geometry as g

ALLOWED = set(palette.BRAND)
LATEST = "2026-12-08T10:00:00+00:00"
NOW = datetime(2026, 12, 8, 10, 0, 4, tzinfo=timezone.utc)


def monitoring(state="fresh", cpu=12.0, memory=40.0, disk=57.0, psi_cpu=1.0, psi_memory=0.0,
               recent=None):
    result = {
        "freshness": {"state": state, "latest_snapshot_age_seconds": 4.0,
                      "latest_snapshot_timestamp": LATEST},
        "current": {"timestamp": LATEST, "cpu_usage": cpu, "memory_usage": memory,
                    "disk_usage": disk},
        "thresholds": {"cpu_usage": 90.0, "memory_usage": 90.0, "disk_usage": 90.0},
        "persistent_anomalies": [],
        "pressure_observations": [{"metric": "psi_cpu_some_avg10", "value": psi_cpu},
                                  {"metric": "psi_memory_some_avg10", "value": psi_memory}],
        "recent": recent or {"window_minutes": 15, "threshold_anomalies": [],
                             "persistent_anomalies": []},
    }
    if state == "no_data":
        result["current"] = None
    return result


def values(result=None, network=(None, None), measuring=False, count=0, rows=(), **kw):
    return iso_data.collect(result if result is not None else monitoring(**kw), network,
                            measuring, count, list(rows), iso_data.PressureLog(), now=NOW)


# --- processor -----------------------------------------------------------------------------------

@pytest.mark.parametrize("cpu, lit", [(0, 0), (50, 8), (100, 16), (None, 0), (98, 16),
                                      (3, 0), (4, 1), (130, 16), (-5, 0)])
def test_cpu_cells(cpu, lit):
    assert g.cpu_lit(cpu) == lit


def test_cells_light_from_the_centre_in_a_fixed_order():
    order = g.cpu_cell_order()
    assert len(set(order)) == 16 and order == g.cpu_cell_order()
    assert set(order[:4]) == {(1, 1), (1, 2), (2, 1), (2, 2)}


@pytest.mark.parametrize("cpu, psi, strength", [(95, None, 1.0), (90, None, 0.0), (50, 0.0, 0.0),
                                                (50, 12.5, 0.5), (None, 40.0, 1.0),
                                                (None, None, 0.0)])
def test_chip_glow_from_load_and_pressure(cpu, psi, strength):
    assert g.glow(cpu, psi) == pytest.approx(strength)


# --- memory --------------------------------------------------------------------------------------

@pytest.mark.parametrize("ram, fractions", [(0, [0, 0, 0, 0]), (50, [1, 1, 0, 0]),
                                            (100, [1, 1, 1, 1]), (None, [0, 0, 0, 0]),
                                            (41, [1, 0.64, 0, 0]), (80, [1, 1, 1, 0.2])])
def test_plates_fill_one_after_another_from_the_bottom(ram, fractions):
    assert g.ram_fractions(ram) == pytest.approx(fractions)


def test_plate_fill_width():
    empty, full = g.ram_fill(0, 0), g.ram_fill(0, 1)
    assert empty[0:2] == empty[2:4]                 # zero width
    assert g.project(170, 40, 18, *g.RAM_ORIGIN) == pytest.approx(tuple(full[2:4]), abs=0.1)


# --- disk ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("disk, height", [(0, 0), (50, 75), (100, 150), (None, 0), (56, 84)])
def test_liquid_level(disk, height):
    level = g.disk_level(disk)
    assert level["height"] == pytest.approx(height)
    assert level["y"] == pytest.approx(g.DISK_ORIGIN[1] - height)
    assert level["surface"] == (0.0 if height == 0 else 1.0)
    assert g.DISK_TAG_MIN_Y <= level["tag_y"] <= g.DISK_TAG_MAX_Y   # the tag stays inside


# --- network -------------------------------------------------------------------------------------

def test_network_without_data_stands_still():
    assert g.network_flow(None) == {"dots": g.NET_IDLE_DOTS, "speed": 0.0, "moving": False}


def test_more_traffic_means_more_and_faster_dots():
    flows = [g.network_flow(p) for p in (0, 25, 50, 75, 100)]
    assert flows[0] == {"dots": 1, "speed": 20.0, "moving": True}
    assert flows[-1] == {"dots": 5, "speed": 180.0, "moving": True}
    assert all(a["dots"] <= b["dots"] and a["speed"] < b["speed"] for a, b in zip(flows, flows[1:]))


def test_network_no_data_and_measuring_texts():
    assert values(network=(None, None)).texts["network"] == "немає даних"
    measuring = values(network=(None, None), measuring=True)
    assert measuring.texts["network"] == "вимірюю" and measuring.network is None
    state = scene.state(measuring)
    assert state["flow"]["moving"] is False and state["texts"]["v-network"] == "вимірюю"
    assert values(network=(50.0, 12_595.2)).texts["network"] == "12,3 КБ/с"


# --- JULI memory ---------------------------------------------------------------------------------

@pytest.mark.parametrize("count, lit", [(0, 0), (2, 2), (27, 27), (40, 27), (None, 0)])
def test_lit_cubes_equal_confirmed_records(count, lit):
    assert g.cubes_lit(count) == lit
    state = scene.state(values(count=count))
    assert sum(flags["lit"] for key, flags in state["classes"].items()
               if key.startswith("cube-")) == lit
    assert (g.recall_cube(count) is None) == (lit == 0)
    assert state["attrs"]["recall"]["opacity"] == (0 if lit == 0 else 1)


def test_cubes_light_bottom_and_front_first():
    order = g.cube_light_order()
    assert order[0] == (2, 2, 0) and all(cell[2] == 0 for cell in order[:9])
    assert len(set(g.cube_paint_order())) == 27


def _add_memory_records(verified, supported, other):
    ensure_schema()
    with sqlite3.connect(get_db_path()) as db:
        db.execute("PRAGMA foreign_keys = OFF")
        stamp = "2026-12-08T10:00:00+00:00"
        for n in range(verified + other):
            db.execute("INSERT INTO knowledge (id, kind, statement, symptom_signature, "
                       "verification_procedure, status, scope, source_incident_ids, created_at, "
                       "updated_at) VALUES (?, 'procedure', 's', '{}', '{}', ?, '{}', '[]', ?, ?)",
                       (f"k{n}", "verified" if n < verified else "unverified", stamp, stamp))
        for n in range(supported + other):
            db.execute("INSERT INTO hypotheses (id, incident_id, statement, origin, status, "
                       "created_at, updated_at) VALUES (?, 'i1', 's', 'user', ?, ?, ?)",
                       (f"h{n}", "supported" if n < supported else "refuted", stamp, stamp))


def test_memory_count_reads_confirmed_knowledge_and_hypotheses_only():
    _add_memory_records(verified=2, supported=3, other=4)
    assert iso_data.memory_count() == 5
    assert values(count=iso_data.memory_count()).texts["memory_count"] == "5 підтверджено"


def test_memory_count_is_read_only(tmp_path):
    missing = tmp_path / "absent.db"
    assert iso_data.memory_count(missing) is None and not missing.exists()  # never created
    _add_memory_records(verified=1, supported=0, other=0)
    before = get_db_path().read_bytes()
    iso_data.memory_count()
    assert get_db_path().read_bytes() == before


def test_unknown_memory_count():
    state = scene.state(values(count=None))
    assert state["texts"]["v-juli"] == "немає даних" and state["classes"]["item-juli"]["nodata"]


# --- unknown is never zero -----------------------------------------------------------------------

@pytest.mark.parametrize("state_name", ["stale", "no_data"])
def test_old_or_missing_data_is_drawn_as_no_data(state_name):
    shown = values(monitoring(state=state_name, cpu=99, memory=99, disk=99))
    assert (shown.cpu, shown.memory, shown.disk) == (None, None, None)
    state = scene.state(shown)
    for key in ("cpu", "memory", "disk", "network"):
        assert state["classes"][f"item-{key}"]["nodata"]
        assert state["texts"][f"v-{key}"] == "немає даних"
    assert not any(flags["lit"] for key, flags in state["classes"].items()
                   if key.startswith("cpu-c"))
    assert state["attrs"]["disk-liquid"]["height"] == 0
    assert state["texts"]["disk-tag"] == ""


def test_fresh_values_reach_the_scene():
    state = scene.state(values(cpu=98, memory=41, disk=56))
    assert sum(state["classes"][f"cpu-c{n}"]["lit"] for n in range(16)) == 16
    assert state["attrs"]["cpu-halo"]["opacity"] > 0          # above 90 %: the chip glows
    assert state["attrs"]["ram-f0"]["opacity"] == 1 and state["attrs"]["ram-f2"]["opacity"] == 0
    assert state["attrs"]["disk-liquid"]["height"] == pytest.approx(84)
    assert state["texts"]["v-cpu"] == "98 %"
    json.dumps(state)                                          # the component gets JSON


# --- the skeleton never changes (else the animations would restart) -------------------------------

def test_every_element_the_state_moves_is_in_the_fixed_skeleton():
    html = scene.skeleton()
    assert html == scene.skeleton()
    ids = set(re.findall(r'id="([^"]+)"', html))
    for shown in (values(cpu=None, count=None), values(cpu=98, count=40, network=(80, 1e6))):
        state = scene.state(shown)
        for section in ("attrs", "classes", "texts", "labels", "lists"):
            assert set(state[section]) <= ids, section


def test_the_skeleton_draws_the_whole_topology():
    html = scene.skeleton()
    assert html.count('class="cell"') == 16
    assert html.count('class="plate"') == 4
    assert html.count('class="cube"') == 27
    assert html.count('class="dot"') == g.NET_MAX_DOTS


# --- the 15-minute lines -------------------------------------------------------------------------

def test_spark_breaks_on_gaps_and_missing_values():
    now = 10_000.0
    steady = [(now - 100 + 10 * i, 50.0) for i in range(10)]
    assert g.spark_path(steady, now).count("M") == 1
    gap = steady[:4] + steady[7:]                      # 40 s without a value
    assert g.spark_path(gap, now).count("M") == 2
    hole = steady[:4] + [(steady[4][0], None)] + steady[5:]
    assert g.spark_path(hole, now).count("M") == 2
    assert g.spark_path([], now) == "" and g.spark_path([(now - 2000, 50.0)], now) == ""


def test_pressure_line_is_kept_only_while_the_page_is_open():
    log = iso_data.PressureLog()
    assert log.add(1000.0, 3.0) == [(1000.0, 3.0)]
    assert log.add(1001.0, 4.0) == [(1001.0, 4.0)]                # a quick rerun replaces
    log.add(1011.0, None)
    assert log.add(1001.0 + 15 * 60 + 5, 2.0)[0] == (1011.0, None)  # older than 15 min dropped


def test_snapshot_series_and_anomaly_sentences():
    keys = ("timestamp", "cpu_usage", "memory_usage", "disk_usage")
    rows = [dict(zip(keys, row)) for row in (
            ("2026-12-08T09:59:50+00:00", 10.0, 40.0, 57.0), ("bad", 1, 1, 1),
            ("2026-12-08T10:00:00+00:00", None, 41.0, 57.0))]
    series = iso_data.snapshot_series(rows)
    assert [v for _, v in series["cpu_usage"]] == [10.0, None]
    recent = {"window_minutes": 15, "threshold_anomalies": [
        {"metric": "cpu_usage"}, {"metric": "cpu_usage"}, {"metric": "memory_usage"}],
        "persistent_anomalies": [{"metric": "cpu_usage", "end": LATEST, "samples": 2,
                                  "observed_span_seconds": 40}]}
    lines = iso_data.anomaly_lines(monitoring(recent=recent))
    assert lines[0] == "Процесор вище 90 % уже 40 секунд, триває."
    assert lines[1].startswith("Пам'ять: 1 раз понад 90 %")
    assert iso_data.anomaly_lines(monitoring()) == ("За 15 хвилин аномалій не було.",)
    assert "немає" in iso_data.anomaly_lines(monitoring(state="no_data"))[0]


# --- no internet, palette colours, contrast ------------------------------------------------------

EXTERNAL = re.compile(r"https?:|@import|url\(\s*['\"]?(?!data:)|(?<![:\w])//[\w-]+\.[\w.-]+/")


def test_nothing_is_loaded_from_the_internet():
    texts = {**component.sources(), "page": horizon.css()}
    for name, text in texts.items():
        assert not EXTERNAL.search(text), name
    assert not re.search(r"\bimport\s*\(|\bfetch\s*\(|XMLHttpRequest|WebSocket",
                         component.sources()["js"])


def test_only_palette_colours():
    for text in (scene.css(), scene.skeleton(), horizon.css()):
        assert set(re.findall(r"#[0-9A-Fa-f]{6}", text)) <= ALLOWED
        for red, green, blue in re.findall(r"rgba\((\d+),(\d+),(\d+),", text):
            assert f"#{int(red):02X}{int(green):02X}{int(blue):02X}" in ALLOWED


def test_text_contrast_on_the_dark_page():
    muted = palette.blend(palette.ISO_TEXT, palette.ISO_MUTED_OPACITY, palette.DEEP)
    for colour in (palette.ISO_TEXT, muted, palette.ISO_ACCENT):
        assert palette.contrast(colour, palette.DEEP) >= 4.5


def test_the_headline_starts_below_the_bright_glow():
    behind = horizon.colour_at(horizon.HEADLINE_Y)
    muted = palette.blend(palette.ISO_TEXT, palette.ISO_MUTED_OPACITY, behind)
    assert palette.contrast(palette.ISO_TEXT, behind) >= 4.5
    assert palette.contrast(muted, behind) >= 4.5
    # the brightest part really is too light for the text: that is why it stays above
    assert palette.contrast(palette.ISO_TEXT, horizon.colour_at(0)) < 4.5
    assert horizon.colour_at(-horizon.RADIUS_Y * 5) == palette.DEEP


def test_reduce_motion_switch(monkeypatch):
    from app.config import get_reduce_motion
    monkeypatch.delenv("JULI_REDUCE_MOTION", raising=False)
    assert get_reduce_motion() is False
    monkeypatch.setenv("JULI_REDUCE_MOTION", "1")
    assert get_reduce_motion() is True
    monkeypatch.setenv("JULI_REDUCE_MOTION", "maybe")
    with pytest.raises(ValueError):
        get_reduce_motion()
    shown = iso_data.collect(monitoring(), (None, None), False, 0, [], iso_data.PressureLog(),
                             now=NOW, reduce_motion=True)
    assert scene.state(shown)["reduce"] is True
    assert "prefers-reduced-motion: reduce" in scene.css() and ".still" in scene.css()


# --- CPU: no 60 fps CSS animations, a low frame rate, pauses -------------------------------------

def test_motion_runs_at_a_low_frame_rate_without_css_animations():
    css = scene.css()
    assert "@keyframes" not in css and not re.search(r"\banimation\s*:", css)
    assert scene.state(values())["fps"] == scene.MOTION_FPS <= 4
    js = component.sources()["js"]
    for signal in ('"visibilitychange"', '"juli-window"', '"blur"', '"focus"'):
        assert signal in js
    assert "requestAnimationFrame" not in js       # one low-rate timer, not 60 fps frames
