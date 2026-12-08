"""Observations from monitoring data (memory step M4.1, gap L2).

The user asks; a rule copies deterministic monitoring data into the incident
as ``observations`` with ``source_type = snapshot`` (specification 2.2):

* ``from_snapshot`` — CPU, memory and disk of one stored snapshot;
* ``from_anomalies`` — from the recent window of ``run_monitoring_cycle``:
  every persistent series, and the latest threshold anomaly of each metric.

Observations are context for the incident. They are not evidence, so they
never change hypothesis statuses (invariant 4: ``supported`` needs tool
evidence). PSI is not imported: it is read live and has no stored snapshot to
refer to. No LLM is involved.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable

from app.config import get_collector_interval_seconds
from app.memory.errors import InvalidTransition
from app.memory.models import IncidentObservation, parse_utc
from app.memory.repository import MemoryRepository
from app.monitoring.analysis_service import run_monitoring_cycle

IMPORTER = "rule"
METRICS = (("cpu_usage", "cpu", "cpu usage"), ("memory_usage", "memory", "memory usage"),
           ("disk_usage", "disk", "disk usage"))
RESOURCE_BY_METRIC = {metric: resource for metric, resource, _ in METRICS}
LABEL_BY_METRIC = {metric: label for metric, _, label in METRICS}


@dataclass
class ImportOutcome:
    planned: list[dict[str, Any]] = field(default_factory=list)
    created: list[IncidentObservation] = field(default_factory=list)
    skipped_duplicates: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def from_snapshot(
    repository: MemoryRepository, incident_id: str, reference: str, dry_run: bool = False,
    now: datetime | None = None,
) -> ImportOutcome:
    """CPU, memory and disk usage of one snapshot (``"latest"`` or an id)."""
    _require_investigating(repository, incident_id)
    snapshot = repository.get_snapshot(reference)
    freshness = _freshness(snapshot["timestamp"], now)
    items = []
    for metric, resource, label in METRICS:
        value = snapshot.get(metric)
        if value is None:  # the schema forbids it today; never record it as zero
            continue
        items.append(_item(
            statement=f"{label} {_num(value)}% (snapshot {snapshot['id']})",
            observed_at=snapshot["timestamp"], freshness=freshness,
            snapshot_id=snapshot["id"], resource=resource, value=value,
        ))
    return _record(repository, incident_id, items, dry_run,
                   reason=f"imported by the user from snapshot {snapshot['id']}")


def from_anomalies(
    repository: MemoryRepository, incident_id: str, dry_run: bool = False,
    monitoring: Callable[[], dict[str, Any]] | None = None,
    now: datetime | None = None,
) -> ImportOutcome:
    """Persistent series and the latest threshold anomaly per metric (recent window)."""
    _require_investigating(repository, incident_id)
    result = (monitoring or run_monitoring_cycle)()
    freshness_state = (result.get("freshness") or {}).get("state")
    if freshness_state == "no_data":
        raise ValueError("monitoring has no snapshot data; nothing to import "
                         "(is the Collector running?)")
    recent = result.get("recent") or {}
    warnings: list[str] = []
    candidates = []

    for series in recent.get("persistent_anomalies") or []:
        metric = series.get("metric")
        if metric not in RESOURCE_BY_METRIC:
            continue
        candidates.append((series.get("end"), metric, series.get("max_value"),
                           f"{LABEL_BY_METRIC[metric]} above {_num(series.get('threshold'))}% "
                           f"for {series.get('samples')} snapshots from {series.get('start')} "
                           f"to {series.get('end')} (max {_num(series.get('max_value'))}%)"))

    latest: dict[str, dict[str, Any]] = {}
    for anomaly in recent.get("threshold_anomalies") or []:
        metric = anomaly.get("metric")
        moment = parse_utc(anomaly.get("timestamp"))
        if metric not in RESOURCE_BY_METRIC or moment is None:
            continue
        if metric not in latest or moment > parse_utc(latest[metric]["timestamp"]):
            latest[metric] = anomaly
    for metric, anomaly in latest.items():
        candidates.append((anomaly["timestamp"], metric, anomaly.get("value"),
                           f"{LABEL_BY_METRIC[metric]} {_num(anomaly.get('value'))}% exceeded "
                           f"threshold {_num(anomaly.get('threshold'))}%"))

    items = []
    for timestamp, metric, value, statement in candidates:
        snapshot_id = repository.find_snapshot_id(timestamp) if timestamp else None
        if snapshot_id is None:
            warnings.append(f"no stored snapshot for {metric} at {timestamp}; skipped")
            continue
        items.append(_item(statement=statement, observed_at=timestamp,
                           freshness=_freshness(timestamp, now), snapshot_id=snapshot_id,
                           resource=RESOURCE_BY_METRIC[metric], value=value))
    outcome = _record(repository, incident_id, items, dry_run,
                      reason="imported by the user from monitoring (recent window)")
    outcome.warnings = warnings + outcome.warnings
    return outcome


def _record(repository, incident_id, items, dry_run, reason) -> ImportOutcome:
    existing = {(item.source_ref, item.statement)
                for item in repository.list_for_incident("observation", incident_id)}
    outcome = ImportOutcome()
    for item in items:
        key = (item["source_ref"], item["statement"])
        if key in existing:
            outcome.skipped_duplicates.append(item)
        else:
            existing.add(key)
            outcome.planned.append(item)
    if outcome.planned and not dry_run:
        outcome.created = repository.add_observations(incident_id, outcome.planned,
                                                      actor=IMPORTER, reason=reason)
    return outcome


def _item(statement, observed_at, freshness, snapshot_id, resource, value) -> dict[str, Any]:
    return {
        "kind": "metric", "statement": statement, "observed_at": observed_at,
        "freshness": freshness, "source_type": "snapshot", "source_ref": str(snapshot_id),
        "resource": resource, "metric": "usage_percent",
        "value": float(value) if isinstance(value, (int, float)) and not isinstance(value, bool)
        else None,
        "unit": "%",
    }


def _freshness(timestamp: str, now: datetime | None) -> str:
    """``fresh`` when measured within 3 x the Collector interval (as monitoring)."""
    moment = parse_utc(timestamp)
    if moment is None:
        return "unknown"
    now = now or datetime.now(timezone.utc)
    age = (now - moment).total_seconds()
    return "fresh" if 0 <= age <= 3 * get_collector_interval_seconds() else "stale"


def _num(value: object) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "unknown"
    return f"{value:g}" if float(value) != int(value) else f"{float(value):.1f}"


def _require_investigating(repository: MemoryRepository, incident_id: str) -> None:
    incident = repository.get("incident", incident_id)
    if incident.status != "investigating":
        raise InvalidTransition(
            f"incident {incident.id} is {incident.status}; observations, hypotheses and "
            "evidence links change only while it is investigating"
        )
