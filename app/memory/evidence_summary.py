"""Deterministic English summaries of tool results for evidence (memory step M3).

One formatter per read tool. Values come from the tool's data as returned;
a missing or malformed value is written as ``unknown``, never as zero. No LLM
is involved.
"""

from collections.abc import Callable
import math
from typing import Any

GIB = 1024 ** 3
MIB = 1024 ** 2
PSI_RESOURCES = ("cpu", "memory", "io")
SUMMARY_TOP = 5


def summarize_tool_result(tool_name: str, status: str, data: dict[str, Any] | None) -> str:
    """Return a one-line summary; ``partial`` results are marked as such."""
    formatter = _FORMATTERS.get(tool_name)
    data = data if isinstance(data, dict) else {}
    text = formatter(data) if formatter is not None else f"{tool_name} returned {status}"
    if status == "partial":
        text += " (partial result)"
    return text


def _cpu(data: dict[str, Any]) -> str:
    return f"CPU usage {_percent(data.get('usage_percent'))}"


def _memory(data: dict[str, Any]) -> str:
    return (
        f"Memory usage {_percent(data.get('usage_percent'))} "
        f"({_bytes(data.get('used_bytes'), GIB, 'GiB')} used of "
        f"{_bytes(data.get('total_bytes'), GIB, 'GiB')})"
    )


def _disk(data: dict[str, Any]) -> str:
    return (
        f"Disk usage {_percent(data.get('usage_percent'))} "
        f"({_bytes(data.get('free_bytes'), GIB, 'GiB')} free of "
        f"{_bytes(data.get('total_bytes'), GIB, 'GiB')})"
    )


def _state(data: dict[str, Any]) -> str:
    parts = []
    for resource, label in (("cpu", "CPU"), ("memory", "memory"), ("disk", "disk")):
        value = data.get(resource)
        usage = value.get("usage_percent") if isinstance(value, dict) else None
        parts.append(f"{label} {_percent(usage)}")
    return ", ".join(parts)


def _pressure(data: dict[str, Any]) -> str:
    resources = data.get("resources")
    resources = resources if isinstance(resources, dict) else {}
    parts = []
    for resource in PSI_RESOURCES:
        entry = resources.get(resource)
        some = entry.get("some") if isinstance(entry, dict) else None
        value = some.get("avg10") if isinstance(some, dict) else None
        parts.append(f"{resource} {_number(value)}")
    return "PSI some avg10: " + ", ".join(parts)


def _processes(data: dict[str, Any]) -> str:
    count = data.get("process_count")
    if not _is_int(count) and isinstance(data.get("processes"), list):
        count = len(data["processes"])
    text = f"{count if _is_int(count) else 'unknown'} processes listed"
    inaccessible = data.get("inaccessible_count")
    if _is_int(inaccessible) and inaccessible:
        text += f" ({inaccessible} inaccessible)"
    return text


def _top_processes(data: dict[str, Any]) -> str:
    """``Top 5 of 493 processes by CPU over 1.0 s (100% = one core): yes (pid 4242) 99.0%, ...``"""
    sort_by = data.get("sort_by")
    processes = data.get("processes")
    processes = [item for item in processes if isinstance(item, dict)] \
        if isinstance(processes, list) else []
    shown = processes[:SUMMARY_TOP]
    total = data.get("process_count")
    total_text = str(total) if _is_int(total) else "unknown"
    if sort_by == "memory":
        head = f"Top {len(shown)} of {total_text} processes by memory (RSS)"
        parts = [f"{_name(item)} (pid {_pid(item)}) "
                 f"{_bytes(item.get('memory_rss_bytes'), MIB, 'MiB')}" for item in shown]
    else:
        interval = data.get("interval_seconds")
        head = (f"Top {len(shown)} of {total_text} processes by CPU over "
                f"{_number(interval)} s (100% = one core)")
        parts = [f"{_name(item)} (pid {_pid(item)}) {_percent(item.get('cpu_percent'))}"
                 for item in shown]
    return head + (": " + ", ".join(parts) if parts else ": none")


def _name(item: dict[str, Any]) -> str:
    name = item.get("name")
    return name if isinstance(name, str) and name else "unknown"


def _pid(item: dict[str, Any]) -> str:
    pid = item.get("pid")
    return str(pid) if _is_int(pid) else "unknown"


def _network(data: dict[str, Any]) -> str:
    received, sent = data.get("bytes_recv"), data.get("bytes_sent")
    interfaces = data.get("interfaces")
    count = len(interfaces) if isinstance(interfaces, list) else None
    return (f"Network counters since boot over {count if count is not None else 'unknown'} "
            f"interfaces: received {_mib(received)}, sent {_mib(sent)}")


def _mib(value: Any) -> str:
    return f"{value / 2**20:.1f} MiB" if _is_int(value) else "unknown"


def _process(data: dict[str, Any]) -> str:
    pid = data.get("pid")
    name = data.get("name")
    status = data.get("status")
    return (
        f"Process {pid if _is_int(pid) else 'unknown'} "
        f"({name if isinstance(name, str) and name else 'unknown'}): "
        f"{status if isinstance(status, str) and status else 'unknown'}, "
        + (f"CPU {_percent(data.get('cpu_percent'))} over "
           f"{_number(data.get('cpu_percent_interval_seconds'))} s, "
           if "cpu_percent_interval_seconds" in data else "")
        + f"RSS {_bytes(data.get('memory_rss_bytes'), MIB, 'MiB')}"
    )


_FORMATTERS: dict[str, Callable[[dict[str, Any]], str]] = {
    "get_cpu_usage": _cpu,
    "get_memory_usage": _memory,
    "get_disk_usage": _disk,
    "get_network_io": _network,
    "get_system_state": _state,
    "get_system_pressure": _pressure,
    "list_processes": _processes,
    "list_top_processes": _top_processes,
    "get_process_info": _process,
}


def _finite(value: object) -> bool:
    return (
        isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)
    )


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _percent(value: object) -> str:
    return f"{value}%" if _finite(value) else "unknown"


def _number(value: object) -> str:
    return str(value) if _finite(value) else "unknown"


def _bytes(value: object, unit: int, label: str) -> str:
    return f"{value / unit:.2f} {label}" if _finite(value) else "unknown"
