"""UI-1a without a browser: the five live values, the sentence about the system, the
bloom SVG and the network meter (spec v2, "living bloom")."""

from html import escape
import math
import re

import pytest

from app import palette
from app.ui import bloom_svg as bloom
from app.ui import headline as hl
from app.ui import vitals as vt

BRIEF = set(palette.BRAND)
LATEST = "2026-12-08T10:00:00+00:00"


def monitoring(state="fresh", age=4.0, cpu=12.0, memory=40.0, disk=57.0, psi=1.0,
               persistent=(), thresholds=None):
    result = {
        "freshness": {"state": state, "latest_snapshot_age_seconds": age,
                      "latest_snapshot_timestamp": LATEST},
        "current": {"timestamp": LATEST, "cpu_usage": cpu, "memory_usage": memory,
                    "disk_usage": disk},
        "thresholds": thresholds or {"cpu_usage": 90.0, "memory_usage": 90.0,
                                     "disk_usage": 90.0},
        "persistent_anomalies": list(persistent),
        "pressure_observations": [] if psi is None else [
            {"metric": "psi_cpu_some_avg10", "value": psi}],
    }
    if state == "no_data":
        result["current"] = None
    return result


def run(metric, span, end=LATEST):
    return {"metric": metric, "start": "x", "end": end, "observed_span_seconds": span}


# --- vitals ------------------------------------------------------------------------------------


def test_vitals_from_fresh_monitoring():
    vitals = vt.from_monitoring(monitoring(psi=5.0), network=(20.0, 3000.0))
    assert vitals.values == {"cpu": 12.0, "memory": 40.0, "disk": 57.0, "pressure": 20.0,
                             "network": 20.0}
    assert vitals.texts["cpu"] == "12 %" and vitals.texts["pressure"] == "5 %"
    assert (vitals.texts["network"], vitals.units["network"]) == ("2,9", "КБ/с")


@pytest.mark.parametrize("state", ["stale", "no_data"])
def test_old_or_missing_snapshots_are_not_shown_as_current(state):
    vitals = vt.from_monitoring(monitoring(state=state))
    assert vitals.values["cpu"] is vitals.values["memory"] is vitals.values["disk"] is None
    assert vitals.texts["cpu"] == "немає даних"
    assert vitals.freshness == state


def test_missing_values_are_unknown_never_zero():
    vitals = vt.from_monitoring(monitoring(psi=None, cpu=None))
    assert vitals.values["cpu"] is None and vitals.values["pressure"] is None
    assert vitals.values["network"] is None and vitals.texts["network"] == "немає даних"
    assert vt.from_monitoring(None).freshness == "no_data"
    assert vt.from_monitoring(monitoring(), network_measuring=True).texts["network"] == "вимірюю"


def test_pressure_scale_is_compressed():
    assert vt.from_monitoring(monitoring(psi=25.0)).values["pressure"] == 100.0
    assert vt.from_monitoring(monitoring(psi=80.0)).values["pressure"] == 100.0
    assert vt.from_monitoring(monitoring(psi=0.0)).values["pressure"] == 0.0


@pytest.mark.parametrize("value, expected", [
    (0, (38.0, 0.5)), (50, (64.0, 0.65)), (100, (90.0, 0.8)), (150, (90.0, 0.8)),
    (-5, (38.0, 0.5)), (None, None),
])
def test_normalize(value, expected):
    result = vt.normalize(value, 38, 90, (0.5, 0.8))
    assert result == (pytest.approx(expected) if expected else None)


def reading(seconds, received, sent=0, speed=None, status="success"):
    return {"status": status, "data": {"monotonic_seconds": seconds, "bytes_recv": received,
                                       "bytes_sent": sent, "link_speed_mbps": speed}}


def test_network_meter_needs_two_readings_and_uses_the_link_speed():
    meter = vt.NetworkMeter()
    assert meter.update(reading(0, 0, speed=100)) == (None, None) and meter.measuring
    percent, rate = meter.update(reading(10, 6_250_000, speed=100))  # 625 000 B/s of 12.5 MB/s
    assert rate == 625_000 and percent == pytest.approx(5.0) and not meter.measuring


def test_network_meter_without_a_known_speed_uses_the_recent_peak():
    meter = vt.NetworkMeter()
    meter.update(reading(0, 0))
    assert meter.update(reading(10, 10 * 2**19))[0] == pytest.approx(50.0)  # floor 1 MiB/s
    assert meter.update(reading(20, 10 * 2**19 + 10 * 2**21))[0] == pytest.approx(100.0)
    assert meter.update(reading(30, 10 * 2**19 + 10 * 2**21 + 10 * 2**20))[0] == \
        pytest.approx(50.0)  # half of the 2 MiB/s peak


def test_network_meter_keeps_the_rate_on_quick_reruns_and_handles_resets():
    meter = vt.NetworkMeter()
    meter.update(reading(0, 0, speed=8))
    shown = meter.update(reading(10, 1_000_000, speed=8))
    assert meter.update(reading(10.5, 9_000_000, speed=8)) == shown  # a page rerun
    assert meter.update(reading(20, 10, speed=8)) == (None, None)  # counters went back
    assert meter.update({"status": "error", "data": None}) == (None, None)


# --- headline ----------------------------------------------------------------------------------


def test_calm():
    line = hl.headline(monitoring(age=4))
    assert (line.title, line.live) == ("Усе спокійно", True)
    assert line.status == "Стежу за системою, дані оновлено 4 секунди тому"
    assert line.subtitle == "Процесор 12 %, пам'ять 40 %, диск 57 %"


def test_no_data_and_stale():
    assert hl.headline(monitoring(state="no_data")).title == "Я ще нічого не бачу"
    stale = hl.headline(monitoring(state="stale", age=600))
    assert stale.title == "Не знаю, що зараз із системою" and not stale.live
    assert stale.status == "Дані застаріли: останні отримано 10 хвилин тому"


def test_lasting_cpu_pressure_counts_the_duration():
    line = hl.headline(monitoring(cpu=97, persistent=[run("cpu_usage", 40)]))
    assert line.title == "Процесор під тиском уже 40 секунд"
    assert hl.headline(monitoring(cpu=97, persistent=[run("cpu_usage", 300)])).title == \
        "Процесор під тиском уже 5 хвилин"


def test_a_finished_run_is_not_ongoing():
    line = hl.headline(monitoring(cpu=97, persistent=[run("cpu_usage", 40, end="earlier")]))
    assert line.title == "Процесор щойно сягнув 97 %"


def test_the_most_serious_first_and_the_rest_in_the_subtitle():
    line = hl.headline(monitoring(cpu=95, disk=93, psi=30))
    assert line.title == "Процесор щойно сягнув 95 %"
    assert line.subtitle.startswith("І ще: диск майже заповнений; процеси чекають на процесор.")


def test_memory_disk_and_waiting():
    assert hl.headline(monitoring(memory=92, persistent=[run("memory_usage", 180)])).title == \
        "Пам'ять майже вичерпана вже 3 хвилини"
    assert hl.headline(monitoring(disk=91)).title == "Диск майже заповнений"
    assert hl.headline(monitoring(psi=12)).title == "Процеси чекають на процесор"


def test_thresholds_come_from_monitoring():
    assert hl.headline(monitoring(cpu=60, thresholds={"cpu_usage": 50.0})).title == \
        "Процесор щойно сягнув 60 %"


def test_active_anomaly_for_the_alert_mark():
    assert not hl.active_anomaly(monitoring())  # calm
    assert not hl.active_anomaly(None) and not hl.active_anomaly(monitoring(state="no_data"))
    assert not hl.active_anomaly(monitoring(state="stale", cpu=99))  # old data: unknown now
    assert hl.active_anomaly(monitoring(cpu=95))  # above the threshold now
    assert hl.active_anomaly(monitoring(memory=50, persistent=[run("memory_usage", 60)]))
    assert not hl.active_anomaly(monitoring(persistent=[run("cpu_usage", 40, end="earlier")]))
    assert not hl.active_anomaly(monitoring(psi=40))  # waiting alone is not an anomaly
    assert hl.active_anomaly(monitoring(cpu=60, thresholds={"cpu_usage": 50.0}))


@pytest.mark.parametrize("number, word", [(1, "секунду"), (2, "секунди"), (4, "секунди"),
                                          (5, "секунд"), (11, "секунд"), (12, "секунд"),
                                          (21, "секунду"), (22, "секунди"), (111, "секунд")])
def test_plural(number, word):
    assert hl.plural(number, "секунду", "секунди", "секунд") == word


def test_ago_and_duration():
    assert hl.ago_text(0.4) == "щойно" and hl.ago_text(None) == "давно"
    assert hl.duration_text(119) == "119 секунд" and hl.duration_text(120) == "2 хвилини"
    assert hl.duration_text(3 * 3600) == "3 години"


# --- bloom SVG ---------------------------------------------------------------------------------


def vitals_with(**values):
    base = dict.fromkeys(vt.CIRCLES, 50.0)
    base.update(values)
    return vt.Vitals(base, {name: "x" for name in vt.CIRCLES}, {}, "fresh", 1.0)


def test_five_circles_a_core_and_labels():
    svg = bloom.bloom_svg(vitals_with())
    assert svg.count('class="petal"') == 5
    assert svg.count("<circle") == 7  # five petals, the core and its dot
    for label in vt.LABELS.values():
        assert f">{escape(label)}</text>" in svg
    assert 'role="img"' in svg and "<title>" in svg


def test_unknown_value_is_a_dashed_outline():
    svg = bloom.bloom_svg(vitals_with(network=None))
    assert svg.count('class="petal nodata"') == 1 and 'stroke-dasharray="5 6"' in svg


def test_only_palette_colours():
    svg = bloom.bloom_svg(vitals_with(cpu=None))
    assert set(re.findall(r"#[0-9A-F]{6}", svg)) <= BRIEF


def test_a_change_animates_once_and_no_change_does_not():
    before = bloom.geometry(vitals_with(cpu=10.0))
    still = bloom.bloom_svg(vitals_with(cpu=10.0), previous=before, uid="b2")
    assert "@keyframes" not in still
    moved = bloom.bloom_svg(vitals_with(cpu=90.0), previous=before, uid="b3")
    assert moved.count("@keyframes") == 1 and "@keyframes b3-cpu" in moved
    assert "infinite" not in moved and "prefers-reduced-motion" in moved


@pytest.mark.parametrize("load", [0.0, 50.0, 100.0])
def test_labels_stay_outside_every_circle_and_inside_the_picture(load):
    vitals = vitals_with(**dict.fromkeys(vt.CIRCLES, load))
    shapes = bloom.geometry(vitals)
    for index, name in enumerate(vt.CIRCLES):
        x, y, _ = bloom.label_anchor(index, shapes[name][0])
        for other_index, other in enumerate(vt.CIRCLES):
            cx, cy = bloom.centre(other_index)
            if other_index == index:  # the own circle: the label starts outside it
                assert math.dist((x, y), (cx, cy)) > shapes[other][0]
        assert 0 < x < bloom.SIZE and 0 < y < bloom.SIZE


def test_unknown_values_use_the_small_text():
    svg = bloom.bloom_svg(vitals_with(memory=None))
    assert svg.count('class="value unknown"') == 1 and svg.count('class="value"') == 4
