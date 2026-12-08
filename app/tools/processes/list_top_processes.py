"""Top processes by CPU or memory (memory step M4.1, gap L1).

CPU is measured over ``CPU_SAMPLE_SECONDS``: every process is read once,
then again after the pause; psutil reports the percent of one CPU core
(100 = one full core, so values above 100 are possible). Processes that exit
during the pause are skipped; processes that cannot be read are counted in
``inaccessible_count`` and never given a made-up value.
"""

import math
import time

import psutil

from app.tools.result import make_tool_result

TOOL = "list_top_processes"
CPU_SAMPLE_SECONDS = 1.0
SORT_KEYS = ("cpu", "memory")
DEFAULT_LIMIT = 10
MAX_LIMIT = 50
CPU_SCALE = "percent of one CPU core (100 = one full core)"


def list_top_processes(sort_by: str = "cpu", limit: int = DEFAULT_LIMIT) -> dict:
    """Return the ``limit`` processes with the highest CPU or memory use."""
    if sort_by not in SORT_KEYS:
        return _invalid(f"sort_by must be one of {', '.join(SORT_KEYS)}.")
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_LIMIT:
        return _invalid(f"limit must be an integer from 1 to {MAX_LIMIT}.")

    try:
        candidates = []
        inaccessible = set()
        for process in psutil.process_iter():
            try:
                process.cpu_percent(interval=None)  # first reading: starts the interval
                candidates.append(process)
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                continue
            except psutil.AccessDenied:
                inaccessible.add(process.pid)

        time.sleep(CPU_SAMPLE_SECONDS)

        processes = []
        for process in candidates:
            try:
                with process.oneshot():
                    cpu = process.cpu_percent(interval=None)
                    memory_info = process.memory_info()
                    processes.append({
                        "pid": process.pid,
                        "name": process.name(),
                        "status": process.status(),
                        "cpu_percent": cpu if _finite(cpu) else None,
                        "memory_rss_bytes": memory_info.rss,
                    })
            except (psutil.NoSuchProcess, psutil.ZombieProcess):
                continue  # exited during the pause
            except psutil.AccessDenied:
                inaccessible.add(process.pid)
        cpu_count = psutil.cpu_count()
    except Exception as error:
        return make_tool_result(tool=TOOL, status="error", error={
            "code": "PROCESS_LIST_ERROR", "message": str(error)})

    key = "cpu_percent" if sort_by == "cpu" else "memory_rss_bytes"
    # Unknown values sort last; ties keep a stable order by pid.
    processes.sort(key=lambda item: (item[key] is None, -(item[key] or 0), item["pid"]))
    return make_tool_result(
        tool=TOOL,
        status="partial" if inaccessible else "success",
        data={
            "sort_by": sort_by,
            "limit": limit,
            "interval_seconds": CPU_SAMPLE_SECONDS,
            "cpu_count": cpu_count,
            "cpu_percent_scale": CPU_SCALE,
            "process_count": len(processes),
            "inaccessible_count": len(inaccessible),
            "processes": processes[:limit],
        },
        error=(
            {"code": "ACCESS_DENIED", "message": "Some processes could not be inspected."}
            if inaccessible else None
        ),
    )


def _invalid(message: str) -> dict:
    return make_tool_result(tool=TOOL, status="error",
                            error={"code": "INVALID_PARAMETER", "message": message})


def _finite(value: object) -> bool:
    return (isinstance(value, (int, float)) and not isinstance(value, bool)
            and math.isfinite(value))
