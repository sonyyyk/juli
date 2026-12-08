"""Observations from monitoring data (memory step M4.1, gap L2)."""

from datetime import datetime, timezone

import pytest

from app.core.database import get_connection
from app.memory import monitoring_import
from app.memory.errors import InvalidTransition, NotFound

from conftest import investigating_incident

NOW = datetime(2026, 12, 8, 12, 0, 30, tzinfo=timezone.utc)
T1 = "2026-12-08T11:50:00.000000+00:00"
T2 = "2026-12-08T12:00:00.000000+00:00"
T3 = "2026-12-08T12:00:10.000000+00:00"


@pytest.fixture
def snapshots(memory_db):
    connection = get_connection()
    rows = [(T1, 91.0, 40.0, 55.0), (T2, 97.2, 41.0, 55.0), (T3, 99.1, 41.5, 55.1)]
    connection.executemany("INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, "
                           "disk_usage) VALUES (?, ?, ?, ?)", rows)
    connection.commit()
    connection.close()
    return {T1: 1, T2: 2, T3: 3}


def monitoring(state="fresh", series=None, anomalies=None):
    return lambda: {
        "freshness": {"state": state},
        "recent": {"persistent_anomalies": series or [], "threshold_anomalies": anomalies or []},
    }


SERIES = {"metric": "cpu_usage", "threshold": 85.0, "start": T1, "end": T3, "samples": 3,
          "max_value": 99.1, "observed_span_seconds": 610.0}


def anomaly(timestamp, value, metric="cpu_usage"):
    return {"timestamp": timestamp, "metric": metric, "value": value, "threshold": 85.0,
            "unit": "%", "source": "snapshot"}


def events_for(repo, observations):
    ids = {item.id for item in observations}
    return [(e.event, e.actor, e.reason) for e in repo.list_events() if e.entity_id in ids]


# --- snapshot -----------------------------------------------------------------------------


def test_latest_snapshot_becomes_three_metric_observations(repo, snapshots):
    incident = investigating_incident(repo)

    outcome = monitoring_import.from_snapshot(repo, incident.id, "latest", now=NOW)

    stored = repo.list_for_incident("observation", incident.id)
    assert [item.statement for item in stored] == [
        "cpu usage 99.1% (snapshot 3)", "memory usage 41.5% (snapshot 3)",
        "disk usage 55.1% (snapshot 3)"]
    cpu = stored[0]
    assert (cpu.kind, cpu.resource, cpu.metric, cpu.value, cpu.unit) == (
        "metric", "cpu", "usage_percent", 99.1, "%")
    assert (cpu.observed_at, cpu.freshness, cpu.source_type, cpu.source_ref) == (
        T3, "fresh", "snapshot", "3")
    assert outcome.created == stored
    assert set(events_for(repo, stored)) == {
        ("created", "rule", "imported by the user from snapshot 3")}


def test_an_old_snapshot_is_stale_and_a_snapshot_id_works(repo, snapshots):
    incident = investigating_incident(repo)

    outcome = monitoring_import.from_snapshot(repo, incident.id, "1", now=NOW)

    assert {item.freshness for item in outcome.created} == {"stale"}
    assert {item.source_ref for item in outcome.created} == {"1"}


@pytest.mark.parametrize("reference, error", [("99", NotFound), ("abc", ValueError)])
def test_bad_snapshot_references_write_nothing(repo, snapshots, reference, error):
    incident = investigating_incident(repo)

    with pytest.raises(error):
        monitoring_import.from_snapshot(repo, incident.id, reference, now=NOW)
    assert repo.list_for_incident("observation", incident.id) == []


def test_snapshot_import_twice_skips_duplicates_and_dry_run_writes_nothing(repo, snapshots):
    incident = investigating_incident(repo)

    dry = monitoring_import.from_snapshot(repo, incident.id, "latest", dry_run=True, now=NOW)
    assert (len(dry.planned), dry.created) == (3, [])
    assert repo.list_for_incident("observation", incident.id) == []

    monitoring_import.from_snapshot(repo, incident.id, "latest", now=NOW)
    again = monitoring_import.from_snapshot(repo, incident.id, "latest", now=NOW)
    assert (again.created, len(again.skipped_duplicates)) == ([], 3)
    assert len(repo.list_for_incident("observation", incident.id)) == 3


def test_import_needs_an_investigating_incident(repo, snapshots):
    incident = repo.open_incident("CPU overloaded", "CPU is at 100%", actor="user")

    with pytest.raises(InvalidTransition, match="only while it is investigating"):
        monitoring_import.from_snapshot(repo, incident.id, "latest", now=NOW)
    with pytest.raises(InvalidTransition):
        monitoring_import.from_anomalies(repo, incident.id, monitoring=monitoring(), now=NOW)


# --- anomalies ----------------------------------------------------------------------------


def test_series_and_latest_anomaly_per_metric_are_imported(repo, snapshots):
    incident = investigating_incident(repo)
    source = monitoring(series=[SERIES], anomalies=[
        anomaly(T1, 91.0), anomaly(T3, 99.1), anomaly(T2, 97.2),
        anomaly(T2, 41.0, metric="memory_usage")])

    outcome = monitoring_import.from_anomalies(repo, incident.id, monitoring=source, now=NOW)

    statements = [item.statement for item in outcome.created]
    assert statements == [
        f"cpu usage above 85.0% for 3 snapshots from {T1} to {T3} (max 99.1%)",
        "cpu usage 99.1% exceeded threshold 85.0%",
        "memory usage 41.0% exceeded threshold 85.0%",
    ]
    series, latest_cpu, memory = outcome.created
    assert (series.source_ref, series.value, series.observed_at) == ("3", 99.1, T3)
    assert (latest_cpu.source_ref, memory.source_ref) == ("3", "2")
    assert set(events_for(repo, outcome.created)) == {
        ("created", "rule", "imported by the user from monitoring (recent window)")}


def test_anomaly_import_is_deduplicated(repo, snapshots):
    incident = investigating_incident(repo)
    source = monitoring(series=[SERIES], anomalies=[anomaly(T3, 99.1)])
    monitoring_import.from_anomalies(repo, incident.id, monitoring=source, now=NOW)

    again = monitoring_import.from_anomalies(repo, incident.id, monitoring=source, now=NOW)

    assert (again.created, len(again.skipped_duplicates)) == ([], 2)


def test_anomaly_without_a_stored_snapshot_is_skipped_with_a_warning(repo, snapshots):
    incident = investigating_incident(repo)
    source = monitoring(anomalies=[anomaly("2026-12-08T09:00:00.000000+00:00", 90.0)])

    outcome = monitoring_import.from_anomalies(repo, incident.id, monitoring=source, now=NOW)

    assert outcome.created == []
    assert "no stored snapshot for cpu_usage" in outcome.warnings[0]


def test_no_monitoring_data_is_an_error_and_writes_nothing(repo, snapshots):
    incident = investigating_incident(repo)

    with pytest.raises(ValueError, match="no snapshot data"):
        monitoring_import.from_anomalies(repo, incident.id, monitoring=monitoring("no_data"),
                                         now=NOW)
    assert repo.list_for_incident("observation", incident.id) == []


def test_no_anomalies_means_no_observations(repo, snapshots):
    incident = investigating_incident(repo)

    outcome = monitoring_import.from_anomalies(repo, incident.id, monitoring=monitoring(),
                                               now=NOW)

    assert (outcome.planned, outcome.created, outcome.warnings) == ([], [], [])


def test_observations_do_not_change_hypotheses(repo, snapshots):
    incident = investigating_incident(repo)
    hypothesis = repo.propose_hypothesis(incident.id, "CPU load comes from yes", actor="user")

    monitoring_import.from_snapshot(repo, incident.id, "latest", now=NOW)

    assert repo.get("hypothesis", hypothesis.id).status == "proposed"
    assert repo.list_for_incident("evidence", incident.id) == []


def test_the_module_does_not_import_the_llm():
    source = open(monitoring_import.__file__, encoding="utf-8").read()
    assert "app.llm" not in source and "app.agent" not in source
