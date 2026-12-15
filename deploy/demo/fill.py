"""Fill an empty demo database with four incidents (one per status and one pending proposal).

Called by ``window.sh``; everything goes through ``MemoryRepository`` and the read tools, so
the records are what JULI itself would write. It refuses a database that already has incidents
and the project's own ``data/`` folder.
"""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.config import PROJECT_ROOT, get_db_path  # noqa: E402
from app.core.database import ensure_schema  # noqa: E402
from app.memory.diagnostics import run_read_check  # noqa: E402
from app.memory.proposals import ProposalDraft  # noqa: E402
from app.memory.repository import MemoryRepository  # noqa: E402


def fill() -> int:
    path = get_db_path()
    if path.parent.name == "data" or PROJECT_ROOT in path.parents:
        print(f"refusing {path}: the demo never uses a project's data folder", file=sys.stderr)
        return 1
    ensure_schema()
    repo = MemoryRepository()
    if repo.list_incidents():
        print(f"{path} already has incidents; it is used as it is")
        return 0

    def incident(title, symptom, start=True):
        item = repo.open_incident(title, symptom, actor="user", reason="demo")
        if start:
            repo.change_incident_status(item.id, "investigating", actor="user")
        return item

    disk = incident("Диск майже заповнений", "Закінчується місце на диску")
    claim = {"type": "resource_above", "resource": "disk", "threshold": 1}
    cause = repo.propose_hypothesis(disk.id, "The disk holds data", actor="user", claim=claim)
    check = run_read_check(repo, disk.id, "get_disk_usage", {}, hypothesis_id=cause.id)
    if check.evidence:
        repo.link_evidence(check.evidence.id, "supports", cause.id, actor="user",
                           reason="the measured use is above the claim")
    repo.change_incident_status(disk.id, "resolved", actor="user",
                                resolution_summary="Видалено старі журнали")

    slow = incident("Система гальмує після оновлення", "Програми відкриваються повільно")
    repo.propose_hypothesis(slow.id, "A process uses most of the CPU", actor="user")
    run_read_check(repo, slow.id, "list_top_processes", {})
    repo.add_message(slow.id, "Що перевірити спершу?")
    repo.record_turn(slow.id, "Перевірмо загальне навантаження CPU.", "demo", "ok",
                     {"latency_ms": 1000}, [ProposalDraft(
                         "check", {"tool": "get_cpu_usage", "parameters": {},
                                   "hypothesis_id": None}, "загальне навантаження", "valid", [])])

    incident("Вентилятор шумить", "Шумить навіть без програм", start=False)
    incident("Натиснуто випадково", "—", start=False)
    print(f"Demo incidents written to {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(fill())
