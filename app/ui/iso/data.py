"""What the monitoring page shows, gathered without any UI toolkit.

- CPU, memory, disk, PSI and network come through ``app.ui.vitals`` (the same rules as
  the home screen: an old or missing snapshot gives ``None``, never a made-up value).
- The JULI memory count is read through a read-only connection (``mode=ro``):
  verified knowledge + supported hypotheses.
- The 15-minute lines: CPU / RAM / Disk from stored snapshots; PSI is not stored in
  snapshots, so its line holds the live readings since the page was opened
  (``PressureLog``, program memory only).
"""

from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from app.core import db_driver

from app.monitoring.data_quality import parse_snapshot_timestamp
from app.ui import headline as headline_module
from app.ui import vitals as vitals_module
from app.ui.iso.geometry import SPARK_WINDOW

SNAPSHOT_LIMIT = 150          # 15 min at 10 s is 90 snapshots; some spare for a faster timer
NAMES = {"cpu_usage": "Процесор", "memory_usage": "Пам'ять", "disk_usage": "Диск"}
LOWER = {"cpu_usage": "процесор", "memory_usage": "пам'ять", "disk_usage": "диск"}


@dataclass(frozen=True)
class MonitorValues:
    """Everything the scene draws; ``None`` is "no data"."""
    cpu: float | None = None
    memory: float | None = None
    disk: float | None = None
    psi_cpu: float | None = None          # PSI cpu some avg10, %
    psi_memory: float | None = None       # PSI memory some avg10, %
    network: float | None = None          # percent of the link (or of the recent peak)
    texts: dict[str, str] = field(default_factory=dict)   # value texts as shown
    memory_count: int | None = None       # verified knowledge + supported hypotheses
    title: str = ""
    subtitle: str = ""
    status: str = ""
    live: bool = False
    anomalies: tuple[str, ...] = ()
    series: dict[str, list[tuple[float, float | None]]] = field(default_factory=dict)
    now: float = 0.0                      # unix seconds of this reading
    reduce_motion: bool = False


@dataclass
class PressureLog:
    """Live PSI readings while the page is open (15 minutes, program memory only)."""
    points: deque = field(default_factory=deque)   # (unix seconds, percent or None)

    def add(self, moment: float, value: float | None) -> list[tuple[float, float | None]]:
        if self.points and moment - self.points[-1][0] < 2.0:
            self.points[-1] = (moment, value)     # a quick rerun replaces, not adds
        else:
            self.points.append((moment, value))
        while self.points and moment - self.points[0][0] > SPARK_WINDOW:
            self.points.popleft()
        return list(self.points)


def psi_avg10(result: dict | None, resource: str) -> float | None:
    """PSI ``resource`` some avg10 from a monitoring result, or None."""
    wanted = f"psi_{resource}_some_avg10"
    for item in (result or {}).get("pressure_observations") or []:
        metric = getattr(item, "metric", None) or (item.get("metric") if isinstance(item, dict)
                                                    else None)
        if metric == wanted:
            value = getattr(item, "value", None)
            if value is None and isinstance(item, dict):
                value = item.get("value")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
                return None
            return float(value)
    return None


def memory_count(path: Path | None = None) -> int | None:
    """Verified knowledge + supported hypotheses (not of incidents opened by mistake),
    read-only; None when it cannot be read."""
    from app.memory.map.reader import connect_read_only  # the D7 read-only connection
    try:
        connection = connect_read_only(path)
    except Exception:
        return None
    try:
        row = connection.execute(
            "SELECT (SELECT COUNT(*) FROM knowledge WHERE status = 'verified')"
            " + (SELECT COUNT(*) FROM hypotheses WHERE status = 'supported' AND incident_id"
            "    NOT IN (SELECT id FROM incidents WHERE opened_by_mistake = 1))").fetchone()
        return int(row[0])
    except db_driver.ERRORS:
        return None
    finally:
        connection.close()


def snapshot_series(rows: list[dict]) -> dict[str, list[tuple[float, float | None]]]:
    """Rows of ``load_recent_snapshots`` (dicts) -> per-metric (unix seconds, value) points."""
    series: dict[str, list[tuple[float, float | None]]] = {m: [] for m in NAMES}
    for row in rows:
        moment = parse_snapshot_timestamp(row.get("timestamp"))
        if moment is None:
            continue
        for metric in NAMES:
            value = row.get(metric)
            number = value if isinstance(value, (int, float)) and not isinstance(value, bool) \
                else None
            series[metric].append((moment.timestamp(), number))
    return series


def anomaly_lines(result: dict | None, now: datetime | None = None) -> tuple[str, ...]:
    """Short sentences about the anomalies of the recent window (no cards, no badges)."""
    result = result if isinstance(result, dict) else {}
    state = (result.get("freshness") or {}).get("state", "no_data")
    if state == "no_data":
        return ("Аномалії не перевіряю: даних моніторингу ще немає.",)
    recent = result.get("recent") or {}
    minutes = recent.get("window_minutes") or 15
    latest = (result.get("freshness") or {}).get("latest_snapshot_timestamp")
    thresholds = result.get("thresholds") or {}
    lines: list[str] = []
    in_series: dict[str, int] = {}
    for series in recent.get("persistent_anomalies") or []:
        metric = series.get("metric")
        if metric not in NAMES:
            continue
        in_series[metric] = in_series.get(metric, 0) + int(series.get("samples") or 0)
        span = series.get("observed_span_seconds")
        span_text = headline_module.duration_text(span) if isinstance(span, (int, float)) \
            and span > 0 else None
        limit = _limit(thresholds.get(metric))
        end = parse_snapshot_timestamp(series.get("end"))
        if series.get("end") == latest:
            text = f"{NAMES[metric]} вище {limit} уже {span_text}, триває" if span_text \
                else f"{NAMES[metric]} вище {limit}, триває"
        else:
            until = f" (до {_clock(end)})" if end else ""
            text = (f"{NAMES[metric]} був вище {limit} {span_text}{until}" if span_text
                    else f"{NAMES[metric]} був вище {limit}{until}")
        lines.append(text + ".")
    counts: dict[str, int] = {}
    for anomaly in recent.get("threshold_anomalies") or []:
        metric = anomaly.get("metric")
        if metric in NAMES:
            counts[metric] = counts.get(metric, 0) + 1
    for metric in NAMES:
        alone = counts.get(metric, 0) - in_series.get(metric, 0)
        if alone > 0:
            times = headline_module.plural(alone, "раз", "рази", "разів")
            lines.append(f"{NAMES[metric]}: {alone} {times} понад "
                         f"{_limit(thresholds.get(metric))} без тривалої серії.")
    if not lines:
        lines.append(f"За {minutes:g} {headline_module.plural(int(minutes), 'хвилину', 'хвилини', 'хвилин')} "
                     "аномалій не було.")
    return tuple(lines)


def collect(result: dict | None, network: tuple[float | None, float | None],
            network_measuring: bool, count: int | None,
            snapshot_rows: list[dict], pressure_log: PressureLog,
            now: datetime | None = None, reduce_motion: bool = False) -> MonitorValues:
    """All values of one refresh. ``result`` is ``run_monitoring_cycle()`` or None."""
    now = now or datetime.now(timezone.utc)
    vitals = vitals_module.from_monitoring(result, network, network_measuring)
    line = headline_module.headline(result)
    psi_cpu = psi_avg10(result, "cpu")
    psi_memory = psi_avg10(result, "memory")
    texts = dict(vitals.texts)
    if vitals.units.get("network"):
        texts["network"] = f"{texts['network']} {vitals.units['network']}"
    texts["memory_count"] = "немає даних" if count is None else f"{count} підтверджено"
    texts["psi_cpu"] = _psi_text(psi_cpu)
    texts["psi_memory"] = _psi_text(psi_memory)
    series = snapshot_series(snapshot_rows)
    series["psi"] = pressure_log.add(now.timestamp(), psi_cpu)
    subtitle = line.subtitle
    if line.live:
        subtitle = (subtitle + ". " if subtitle else "") + \
            "Кожен об'єкт нижче — живий компонент вашого комп'ютера."
    return MonitorValues(
        cpu=vitals.values.get("cpu"), memory=vitals.values.get("memory"),
        disk=vitals.values.get("disk"), psi_cpu=psi_cpu, psi_memory=psi_memory,
        network=vitals.values.get("network"), texts=texts, memory_count=count,
        title=line.title, subtitle=subtitle, status=line.status, live=line.live,
        anomalies=anomaly_lines(result, now), series=series, now=now.timestamp(),
        reduce_motion=reduce_motion)


def window_start(now: datetime) -> datetime:
    return now - timedelta(seconds=SPARK_WINDOW)


def _psi_text(value: float | None) -> str:
    return "немає даних" if value is None else f"{value:.0f} %"


def _limit(value: object) -> str:
    return f"{value:g} %" if isinstance(value, (int, float)) else "порогу"


def _clock(moment: datetime) -> str:
    return moment.astimezone().strftime("%H:%M")
