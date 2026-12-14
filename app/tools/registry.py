
from typing import Any, Callable

from app.tools.network.get_network_io import get_network_io
from app.tools.processes.get_process_info import get_process_info
from app.tools.processes.list_processes import list_processes
from app.tools.processes.list_top_processes import list_top_processes
from app.tools.system.cpu import get_cpu_usage
from app.tools.system.disk import get_disk_usage
from app.tools.system.memory import get_memory_usage
from app.tools.system.pressure import get_system_pressure
from app.tools.system.state import get_system_state


TOOL_REGISTRY: dict[str, Callable[..., dict[str, Any]]] = {
    "get_cpu_usage": get_cpu_usage,
    "get_memory_usage": get_memory_usage,
    "get_disk_usage": get_disk_usage,
    "get_system_state": get_system_state,
    "get_system_pressure": get_system_pressure,
    "list_processes": list_processes,
    "list_top_processes": list_top_processes,
    "get_process_info": get_process_info,
    "get_network_io": get_network_io,
}


TOOL_METADATA: dict[str, dict[str, Any]] = {
    "get_cpu_usage": {
        "category": "system",
        "description": "Read current CPU usage.",
        "returns": "overall CPU usage in percent (all cores together)",
        "operation": "read",
        "parameters": {},
    },
    "get_memory_usage": {
        "category": "system",
        "description": "Read current memory usage.",
        "returns": "RAM total, used and available bytes and usage percent",
        "operation": "read",
        "parameters": {},
    },
    "get_disk_usage": {
        "category": "system",
        "description": "Read disk usage for the root filesystem.",
        "returns": "total, used and free bytes and usage percent of the root filesystem",
        "operation": "read",
        "parameters": {},
    },
    "get_system_state": {
        "category": "system",
        "description": "Collect CPU, memory, and disk usage.",
        "returns": "CPU, memory and disk usage percent together; nothing else",
        "operation": "read",
        "parameters": {},
    },
    "get_system_pressure": {
        "category": "system",
        "description": "Read Linux CPU, memory, and I/O pressure metrics.",
        "returns": "Linux PSI: the share of time tasks waited for CPU, memory or I/O "
                   "(avg10, avg60, avg300)",
        "operation": "read",
        "parameters": {},
    },
    "list_processes": {
        "category": "processes",
        "description": "List accessible system processes.",
        "returns": "pid, name, status and resident memory of every accessible process (no CPU)",
        "operation": "read",
        "parameters": {},
    },
    "list_top_processes": {
        "category": "processes",
        "description": "List the processes with the highest CPU (measured over 1 s) or memory use.",
        "returns": "the N processes with the highest CPU (over 1 s, 100% = one core) or "
                   "resident memory: pid, name, status, CPU percent, memory",
        "operation": "read",
        "parameters": {
            "sort_by": {
                "type": "string",
                "required": False,
                "choices": ["cpu", "memory"],
                "description": "Sort by CPU (default) or resident memory.",
            },
            "limit": {
                "type": "integer",
                "required": False,
                "minimum": 1,
                "maximum": 50,
                "description": "How many processes to return (default 10).",
            },
        },
    },
    "get_process_info": {
        "category": "processes",
        "description": "Read details about a process by PID (CPU measured over 1 s).",
        "returns": "one process: name, status, CPU percent (over 1 s), resident and "
                   "virtual memory, start time",
        "operation": "read",
        "parameters": {
            "pid": {
                "type": "integer",
                "required": True,
                "description": "Process ID.",
            },
        },
    },
    "get_network_io": {
        "category": "network",
        "description": "Read cumulative network I/O counters of non-loopback interfaces "
                       "and their link speed (a rate needs two readings).",
        "returns": "cumulative bytes, packets, errors and drops sent and received, "
                   "interfaces that are up and their link speed",
        "operation": "read",
        "parameters": {},
    },
}


def get_tool(name: str) -> Callable[..., dict[str, Any]] | None:
    """Return a registered tool by name."""
    return TOOL_REGISTRY.get(name)


def list_registered_tools() -> list[str]:
    """Return the names of all registered tools."""
    return sorted(TOOL_REGISTRY)


def get_tool_metadata(name: str) -> dict[str, Any] | None:
    """Return metadata for a registered tool."""
    if name not in TOOL_REGISTRY:
        return None

    return TOOL_METADATA.get(name)
