"""The home screen's sentence about the system, built from monitoring without an LLM.

``headline(result)`` returns the status line above the sentence, the sentence
and a subtitle. Rules go from the most serious down; thresholds come from the
monitoring result (``thresholds``), not from here.
"""

from dataclasses import dataclass

from app.ui.vitals import psi_cpu_avg10

PSI_WAITING = 10.0  # PSI cpu some avg10 (%) from which processes "wait for the CPU"
ORDER = ("cpu_usage", "memory_usage", "disk_usage")  # most serious first
NAMES = {"cpu_usage": "процесор", "memory_usage": "пам'ять", "disk_usage": "диск"}


@dataclass(frozen=True)
class Headline:
    status: str      # the line above: "Стежу за системою, дані оновлено 4 секунди тому"
    title: str       # the sentence
    subtitle: str
    live: bool       # the small light indicator glows only for fresh data


def headline(result: dict | None) -> Headline:
    result = result if isinstance(result, dict) else {}
    freshness = result.get("freshness") or {}
    state = freshness.get("state", "no_data")
    age = freshness.get("latest_snapshot_age_seconds")
    if state == "no_data":
        return Headline("Ще немає даних моніторингу", "Я ще нічого не бачу",
                        "Запустіть збір даних, і я почну стежити за системою.", False)
    if state != "fresh":
        ago = ago_text(age) if isinstance(age, (int, float)) else "давно"
        return Headline(f"Дані застаріли: останні отримано {ago}",
                        "Не знаю, що зараз із системою",
                        "Збір даних зупинився, тож поточний стан невідомий.", False)

    status = f"Стежу за системою, дані оновлено {ago_text(age)}"
    current = result.get("current") or {}
    thresholds = result.get("thresholds") or {}
    latest = freshness.get("latest_snapshot_timestamp")
    ongoing = {item.get("metric"): item for item in result.get("persistent_anomalies") or []
               if isinstance(item, dict) and item.get("end") == latest}
    found = []
    for metric in ORDER:
        value, limit = current.get(metric), thresholds.get(metric)
        if metric in ongoing:
            found.append(_lasting(metric, ongoing[metric].get("observed_span_seconds")))
        elif _number(value) and _number(limit) and value >= limit:
            found.append(_just_now(metric, value))
    psi = psi_cpu_avg10(result)
    if psi is not None and psi >= PSI_WAITING:
        found.append("Процеси чекають на процесор")

    numbers = ", ".join(f"{NAMES[m]} {current[m]:.0f}\u00a0%" for m in ORDER if _number(current.get(m)))
    subtitle = (numbers[:1].upper() + numbers[1:]) if numbers else ""
    if not found:
        return Headline(status, "Усе спокійно", subtitle, True)
    if len(found) > 1:
        rest = "; ".join(item[:1].lower() + item[1:] for item in found[1:])
        subtitle = f"І ще: {rest}. {subtitle}".strip()
    return Headline(status, found[0], subtitle, True)


def watch_line(result: dict | None) -> tuple[str, bool]:
    """The short status of the home chat panel: «Стежу за системою · 4 с тому» while the
    data are fresh (True), else the reason there is nothing current (False)."""
    result = result if isinstance(result, dict) else {}
    freshness = result.get("freshness") or {}
    age = freshness.get("latest_snapshot_age_seconds")
    if freshness.get("state") != "fresh":
        return headline(result).status, False
    if not _number(age) or age < 1.5:
        return "Стежу за системою · щойно", True
    if age < 120:
        return f"Стежу за системою · {int(round(age))} с тому", True
    return f"Стежу за системою · {int(age // 60)} хв тому", True


def active_anomaly(result: dict | None) -> bool:
    """True while monitoring has an active anomaly: the data are fresh and a metric is
    above its threshold now or a persistent anomaly lasts up to the newest snapshot
    (the same rules as the sentence; PSI alone is not an anomaly)."""
    result = result if isinstance(result, dict) else {}
    freshness = result.get("freshness") or {}
    if freshness.get("state") != "fresh":
        return False
    latest = freshness.get("latest_snapshot_timestamp")
    if any(isinstance(item, dict) and item.get("end") == latest and item.get("metric") in ORDER
           for item in result.get("persistent_anomalies") or []):
        return True
    current = result.get("current") or {}
    thresholds = result.get("thresholds") or {}
    return any(_number(current.get(m)) and _number(thresholds.get(m))
               and current[m] >= thresholds[m] for m in ORDER)


def _lasting(metric: str, seconds: object) -> str:
    span = duration_text(seconds) if _number(seconds) and seconds > 0 else None
    if metric == "cpu_usage":
        return f"Процесор під тиском уже {span}" if span else "Процесор під тиском"
    if metric == "memory_usage":
        return f"Пам'ять майже вичерпана вже {span}" if span else "Пам'ять майже вичерпана"
    return "Диск майже заповнений"


def _just_now(metric: str, value: float) -> str:
    if metric == "disk_usage":
        return "Диск майже заповнений"
    return f"{NAMES[metric].capitalize()} щойно сягнув {value:.0f}\u00a0%" if metric == "cpu_usage" \
        else f"Пам'ять щойно сягнула {value:.0f}\u00a0%"


def duration_text(seconds: float) -> str:
    """"40 секунд", "2 хвилини", "1 годину"."""
    seconds = int(round(seconds))
    if seconds < 120:
        return f"{seconds} {plural(seconds, 'секунду', 'секунди', 'секунд')}"
    minutes = seconds // 60
    if minutes < 120:
        return f"{minutes} {plural(minutes, 'хвилину', 'хвилини', 'хвилин')}"
    hours = minutes // 60
    return f"{hours} {plural(hours, 'годину', 'години', 'годин')}"


def ago_text(seconds: float | None) -> str:
    if seconds is None:
        return "давно"
    if seconds < 1.5:
        return "щойно"
    return f"{duration_text(seconds)} тому"


def plural(number: int, one: str, few: str, many: str) -> str:
    """Ukrainian plural forms: 1 секунду, 2 секунди, 5 секунд, 11 секунд, 21 секунду."""
    if number % 10 == 1 and number % 100 != 11:
        return one
    if 2 <= number % 10 <= 4 and not 12 <= number % 100 <= 14:
        return few
    return many


def _number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)
