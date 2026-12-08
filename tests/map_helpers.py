"""A demo incident for the Memory Map tests, built like the live run
``inc_7b578f56`` (CPU load by 20 ``yes`` processes) on a temporary database."""

from datetime import datetime, timezone

from app.core.database import get_connection
from app.memory import monitoring_import
from app.memory.diagnostics import run_read_check
from app.memory.repository import MemoryRepository
from app.tools import registry

from conftest import StepClock

LOAD = "2026-12-08T12:56:30.000000+00:00"
CALM = "2026-12-08T13:02:55.000000+00:00"
TOP = {
    "tool": "list_top_processes", "status": "success", "error": None, "data": {
        "sort_by": "cpu", "limit": 5, "interval_seconds": 1.0, "cpu_count": 20,
        "cpu_percent_scale": "percent of one CPU core (100 = one full core)",
        "process_count": 496, "inaccessible_count": 0, "processes": [
            {"pid": 16572, "name": "yes", "status": "running", "cpu_percent": 100.9,
             "memory_rss_bytes": 1835008},
            {"pid": 16568, "name": "yes", "status": "running", "cpu_percent": 99.9,
             "memory_rss_bytes": 1835008}]}}


def add_snapshot(timestamp: str, cpu: float, memory: float = 42.1, disk: float = 55.6) -> int:
    connection = get_connection()
    try:
        cursor = connection.execute(
            "INSERT INTO system_snapshots (timestamp, cpu_usage, memory_usage, disk_usage) "
            "VALUES (?, ?, ?, ?)", (timestamp, cpu, memory, disk))
        connection.commit()
        return cursor.lastrowid
    finally:
        connection.close()


def build_demo(monkeypatch, title: str = "CPU overloaded (run 2)") -> dict:
    """Incident with 6 observations, two hypotheses, a top-process check, two
    links with reasons; closed as resolved. Returns the ids."""
    repo = MemoryRepository(clock=StepClock())
    load = add_snapshot(LOAD, 100.0)
    calm = add_snapshot(CALM, 1.9, memory=39.0)
    incident = repo.open_incident(title, "CPU at 100%, system slow", actor="user")
    repo.change_incident_status(incident.id, "investigating", actor="user")
    now = datetime(2026, 12, 8, 12, 56, 40, tzinfo=timezone.utc)
    monitoring_import.from_snapshot(repo, incident.id, str(load), now=now)
    yes = repo.propose_hypothesis(incident.id, "CPU load is caused by yes processes",
                                  actor="user")
    ollama = repo.propose_hypothesis(incident.id, "CPU load is caused by Ollama inference",
                                     actor="user")
    monkeypatch.setitem(registry.TOOL_REGISTRY, "list_top_processes",
                        lambda sort_by="cpu", limit=10: TOP)
    check = run_read_check(repo, incident.id, "list_top_processes", {"limit": "5"},
                           hypothesis_id=yes.id)
    supports = repo.link_evidence(check.evidence.id, "supports", yes.id, actor="user",
                                  reason="All top-5 CPU processes are 'yes'").relation
    contradicts = repo.link_evidence(check.evidence.id, "contradicts", ollama.id, actor="user",
                                     reason="Ollama is not among the top-5").relation
    monitoring_import.from_snapshot(repo, incident.id, str(calm), now=now)
    repo.change_incident_status(incident.id, "resolved", actor="user",
                                resolution_summary="Load stopped, CPU recovered")
    return {"incident": incident.id, "yes": yes.id, "ollama": ollama.id,
            "action": check.action.id, "result": check.tool_result.id,
            "evidence": check.evidence.id, "supports": supports.id,
            "contradicts": contradicts.id, "repo": repo}


def memory_rows() -> dict:
    """Every memory table's rows, to prove the Memory Map changed nothing."""
    connection = get_connection()
    try:
        return {table: connection.execute(f"SELECT * FROM {table} ORDER BY rowid").fetchall()
                for table in ("incidents", "observations", "hypotheses", "diagnostic_actions",
                              "tool_results", "evidence", "memory_relations", "knowledge",
                              "memory_events", "system_snapshots")}
    finally:
        connection.close()
