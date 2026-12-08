import time

import psutil

from app.tools.result import make_tool_result

# CPU is measured over this interval: a single psutil reading without an
# interval is always 0.0, which would claim an idle process (M4.1, Q2).
CPU_SAMPLE_SECONDS = 1.0


def get_process_info(pid: int) -> dict:
    """Return read-only information about a process by PID."""

    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return make_tool_result(
            tool="get_process_info",
            status="error",
            error={
                "code": "INVALID_PID",
                "message": "PID must be a positive integer.",
            },
        )

    try:
        process = psutil.Process(pid)
        # Measured outside oneshot(): its cache would make both readings equal.
        process.cpu_percent(interval=None)
        time.sleep(CPU_SAMPLE_SECONDS)
        cpu_percent = process.cpu_percent(interval=None)

        with process.oneshot():
            memory_info = process.memory_info()

            data = {
                "pid": process.pid,
                "name": process.name(),
                "status": process.status(),
                "cpu_percent": cpu_percent,
                "cpu_percent_interval_seconds": CPU_SAMPLE_SECONDS,
                "cpu_percent_scale": "percent of one CPU core (100 = one full core)",
                "memory_rss_bytes": memory_info.rss,
                "memory_vms_bytes": memory_info.vms,
                "create_time": process.create_time(),
            }

        return make_tool_result(
            tool="get_process_info",
            status="success",
            data=data,
        )

    except psutil.ZombieProcess:
        return make_tool_result(
            tool="get_process_info",
            status="partial",
            data={"pid": pid},
            error={
                "code": "ZOMBIE_PROCESS",
                "message": "The process is a zombie; detailed information may be unavailable.",
            },
        )

    except psutil.NoSuchProcess:
        return make_tool_result(
            tool="get_process_info",
            status="error",
            error={
                "code": "PROCESS_NOT_FOUND",
                "message": f"Process with PID {pid} does not exist.",
            },
        )

    except psutil.AccessDenied:
        return make_tool_result(
            tool="get_process_info",
            status="error",
            error={
                "code": "ACCESS_DENIED",
                "message": f"Access denied for process with PID {pid}.",
            },
        )
