"""The five live values of the home screen ("living bloom"), without any UI toolkit.

Values are percentages (0..100) or ``None`` when unknown; an unknown value is
never shown as zero. CPU, memory and disk come from the newest snapshot (only
while the data are fresh), pressure from live Linux PSI, network from two
readings of ``get_network_io`` kept in the program's memory (nothing is stored).
"""

from collections import deque
from dataclasses import dataclass, field

CIRCLES = ("cpu", "memory", "disk", "pressure", "network")
LABELS = {"cpu": "процесор", "memory": "пам'ять", "disk": "диск", "pressure": "тиск",
          "network": "мережа"}
PSI_FULL = 25.0          # PSI cpu some avg10 at or above 25 % is drawn as a full circle
NETWORK_WINDOW_SECONDS = 15 * 60
NETWORK_FLOOR_BYTES = 2**20  # 1 MiB/s: below this an unknown-speed link is never "full"
NETWORK_MIN_INTERVAL = 2.0   # seconds; a shorter gap (a page rerun) keeps the last rate


@dataclass(frozen=True)
class Vitals:
    """What the bloom shows: a percentage per circle (or None) and the shown text."""
    values: dict[str, float | None]
    texts: dict[str, str]           # the value as shown ("35 %", "12,3")
    units: dict[str, str]           # a unit shown with the label instead ("КБ/с")
    freshness: str                  # fresh / stale / no_data
    age_seconds: float | None


@dataclass
class NetworkMeter:
    """Network rate from two readings of ``get_network_io`` (program memory only).

    The percentage is the rate against the link speed when the system knows it,
    otherwise against the highest rate of the last 15 minutes (at least 1 MiB/s).
    """
    _last: dict | None = None
    _peaks: deque = field(default_factory=deque)  # (monotonic seconds, bytes per second)
    _shown: tuple[float | None, float | None] = (None, None)

    @property
    def measuring(self) -> bool:
        """Only one reading so far: the rate is not known yet."""
        return self._last is not None and self._shown == (None, None)

    def update(self, result: dict | None) -> tuple[float | None, float | None]:
        """Take a new reading; return (percent, bytes per second) or (None, None)."""
        data = result.get("data") if isinstance(result, dict) else None
        if not isinstance(result, dict) or result.get("status") != "success" or not data:
            return None, None
        previous = self._last
        if previous is None:
            self._last = data
            return None, None  # one reading is not a rate
        elapsed = data["monotonic_seconds"] - previous["monotonic_seconds"]
        if 0 <= elapsed < NETWORK_MIN_INTERVAL:
            return self._shown  # too close to the last reading: keep what is shown
        self._last = data
        moved = ((data["bytes_recv"] - previous["bytes_recv"])
                 + (data["bytes_sent"] - previous["bytes_sent"]))
        if elapsed <= 0 or moved < 0:  # clock or counters went back (e.g. an interface reset)
            self._shown = (None, None)
            return self._shown
        rate = moved / elapsed
        now = data["monotonic_seconds"]
        self._peaks.append((now, rate))
        while self._peaks and now - self._peaks[0][0] > NETWORK_WINDOW_SECONDS:
            self._peaks.popleft()
        speed = data.get("link_speed_mbps")
        if speed:
            full = speed * 1_000_000 / 8
        else:
            full = max(NETWORK_FLOOR_BYTES, max(peak for _, peak in self._peaks))
        self._shown = (min(100.0, 100.0 * rate / full), rate)
        return self._shown


def from_monitoring(result: dict | None, network: tuple[float | None, float | None] = (None, None),
                    network_measuring: bool = False) -> Vitals:
    """Vitals from ``run_monitoring_cycle()`` and a network reading."""
    result = result if isinstance(result, dict) else {}
    freshness = result.get("freshness") or {}
    state = freshness.get("state", "no_data")
    age = freshness.get("latest_snapshot_age_seconds")
    current = result.get("current") or {}
    values: dict[str, float | None] = dict.fromkeys(CIRCLES)
    if state == "fresh":
        for name, key in (("cpu", "cpu_usage"), ("memory", "memory_usage"),
                          ("disk", "disk_usage")):
            values[name] = _percent(current.get(key))
    psi = psi_cpu_avg10(result)
    values["pressure"] = None if psi is None else min(100.0, 100.0 * psi / PSI_FULL)
    values["network"] = network[0]

    texts = {name: _text(values[name]) for name in ("cpu", "memory", "disk")}
    texts["pressure"] = "немає даних" if psi is None else f"{psi:.0f}\u00a0%"
    units = {}
    if network[1] is None:
        texts["network"] = "вимірюю" if network_measuring else "немає даних"
    else:
        texts["network"], units["network"] = rate_text(network[1])
    return Vitals(values, texts, units, state, age if isinstance(age, (int, float)) else None)


def psi_cpu_avg10(result: dict) -> float | None:
    """PSI cpu "some" avg10 (percent of time some task waited for CPU), or None."""
    for item in result.get("pressure_observations") or []:
        metric = getattr(item, "metric", None) or (item.get("metric") if isinstance(item, dict)
                                                    else None)
        if metric == "psi_cpu_some_avg10":
            value = getattr(item, "value", None)
            if value is None and isinstance(item, dict):
                value = item.get("value")
            return _percent(value)
    return None


def normalize(value: float | None, r_min: float, r_max: float,
              opacity: tuple[float, float]) -> tuple[float, float] | None:
    """(radius, opacity) for a percentage; None stays None (drawn as "no data")."""
    if value is None:
        return None
    share = min(1.0, max(0.0, value / 100.0))
    return r_min + (r_max - r_min) * share, opacity[0] + (opacity[1] - opacity[0]) * share


def rate_text(rate: float) -> tuple[str, str]:
    """("12,3", "КБ/с"): the number and its unit."""
    for unit, size in (("МБ/с", 2**20), ("КБ/с", 2**10)):
        if rate >= size:
            return f"{rate / size:.1f}".replace(".", ","), unit
    return f"{rate:.0f}", "Б/с"


def _percent(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value) if value == value else None  # NaN is unknown


def _text(value: float | None) -> str:
    return "немає даних" if value is None else f"{value:.0f}\u00a0%"
