from types import SimpleNamespace
from unittest.mock import MagicMock

import psutil
import pytest

from app.tools.processes import get_process_info as process_info_module
from app.tools.processes import list_processes as list_processes_module
from app.tools.processes import list_top_processes as top_module
from app.tools.result import make_tool_result
from app.tools.system import cpu, disk, memory
from app.tools.system import state as system_state


def ok(tool, value=10.0):
    return make_tool_result(tool, "success", data={"usage_percent": value})


def failed(tool, code):
    return make_tool_result(tool, "error", error={"code": code, "message": f"{code} msg"})


def patch_tools(monkeypatch, cpu_result, memory_result, disk_result):
    monkeypatch.setattr(system_state, "get_cpu_usage", lambda: cpu_result)
    monkeypatch.setattr(system_state, "get_memory_usage", lambda: memory_result)
    monkeypatch.setattr(system_state, "get_disk_usage", lambda: disk_result)


# --- make_tool_result -------------------------------------------------------


def test_make_tool_result_normalizes_error_data_to_none():
    result = make_tool_result(
        "t", "error", data={}, error={"code": "E", "message": "m"}
    )
    assert result["data"] is None
    assert result["error"]["code"] == "E"


def test_make_tool_result_keeps_data_for_success_and_partial():
    assert make_tool_result("t", "success", data={"a": 1})["data"] == {"a": 1}
    partial = make_tool_result(
        "t", "partial", data={"a": 1}, error={"code": "P", "message": "m"}
    )
    assert partial["data"] == {"a": 1}


@pytest.mark.parametrize("status", ["ok", "", None, "SUCCESS"])
def test_make_tool_result_rejects_unknown_status(status):
    with pytest.raises(ValueError, match="Unknown tool status"):
        make_tool_result("t", status)


def test_make_tool_result_rejects_success_with_error():
    with pytest.raises(ValueError, match="must not carry an error"):
        make_tool_result("t", "success", data={}, error={"code": "E", "message": "m"})


# --- get_system_state -------------------------------------------------------


def test_system_state_success(monkeypatch):
    patch_tools(
        monkeypatch,
        ok("get_cpu_usage", 1.0),
        ok("get_memory_usage", 2.0),
        ok("get_disk_usage", 3.0),
    )

    result = system_state.get_system_state()

    assert result["tool"] == "get_system_state"
    assert result["status"] == "success"
    assert result["error"] is None
    assert result["data"] == {
        "cpu": {"usage_percent": 1.0},
        "memory": {"usage_percent": 2.0},
        "disk": {"usage_percent": 3.0},
    }


def test_system_state_partial_reports_failed_resources(monkeypatch):
    patch_tools(
        monkeypatch,
        failed("get_cpu_usage", "CPU_READ_ERROR"),
        ok("get_memory_usage", 2.0),
        failed("get_disk_usage", "DISK_READ_ERROR"),
    )

    result = system_state.get_system_state()

    assert result["status"] == "partial"
    assert result["data"] == {
        "cpu": None,
        "memory": {"usage_percent": 2.0},
        "disk": None,
    }
    error = result["error"]
    assert error["code"] == "SYSTEM_STATE_PARTIAL"
    assert "cpu: CPU_READ_ERROR" in error["message"]
    assert "disk: DISK_READ_ERROR" in error["message"]
    assert "memory" not in error["details"]
    assert error["details"]["cpu"] == {
        "code": "CPU_READ_ERROR",
        "message": "CPU_READ_ERROR msg",
    }
    assert error["details"]["disk"]["code"] == "DISK_READ_ERROR"


def test_system_state_error_when_all_resources_fail(monkeypatch):
    patch_tools(
        monkeypatch,
        failed("get_cpu_usage", "CPU_READ_ERROR"),
        failed("get_memory_usage", "MEMORY_READ_ERROR"),
        failed("get_disk_usage", "DISK_READ_ERROR"),
    )

    result = system_state.get_system_state()

    assert result["status"] == "error"
    assert result["data"] is None
    error = result["error"]
    assert error["code"] == "SYSTEM_STATE_UNAVAILABLE"
    assert set(error["details"]) == {"cpu", "memory", "disk"}
    assert error["details"]["memory"]["code"] == "MEMORY_READ_ERROR"


def test_system_state_handles_invalid_child_results(monkeypatch):
    def raising():
        raise OSError("boom")

    patch_tools(monkeypatch, "not a mapping", ok("get_memory_usage"), ok("get_disk_usage"))
    monkeypatch.setattr(system_state, "get_disk_usage", raising)

    result = system_state.get_system_state()

    assert result["status"] == "partial"
    assert result["data"]["cpu"] is None
    assert result["data"]["disk"] is None
    assert result["error"]["details"]["cpu"]["code"] == "INVALID_TOOL_RESULT"
    assert result["error"]["details"]["disk"] == {
        "code": "TOOL_EXCEPTION",
        "message": "boom",
    }


# --- data is None on error for every tool -----------------------------------


@pytest.mark.parametrize(
    ("module", "function", "psutil_name", "code"),
    [
        (cpu, "get_cpu_usage", "cpu_percent", "CPU_READ_ERROR"),
        (memory, "get_memory_usage", "virtual_memory", "MEMORY_READ_ERROR"),
        (disk, "get_disk_usage", "disk_usage", "DISK_READ_ERROR"),
    ],
)
def test_resource_tool_error_has_no_data(
    monkeypatch, module, function, psutil_name, code
):
    def raising(*args, **kwargs):
        raise OSError("read failed")

    monkeypatch.setattr(module.psutil, psutil_name, raising)

    result = getattr(module, function)()

    assert result["status"] == "error"
    assert result["data"] is None
    assert result["error"]["code"] == code
    assert result["error"]["message"] == "read failed"


@pytest.mark.parametrize("pid", [0, -5, True, "1", 1.5, None])
def test_get_process_info_invalid_pid_has_no_data(pid):
    result = process_info_module.get_process_info(pid)

    assert result["tool"] == "get_process_info"
    assert result["status"] == "error"
    assert result["data"] is None
    assert result["error"]["code"] == "INVALID_PID"


@pytest.mark.parametrize(
    ("exception", "code"),
    [
        (psutil.NoSuchProcess(123), "PROCESS_NOT_FOUND"),
        (psutil.AccessDenied(123), "ACCESS_DENIED"),
    ],
)
def test_get_process_info_errors_have_no_data(monkeypatch, exception, code):
    def raising(pid):
        raise exception

    monkeypatch.setattr(process_info_module.psutil, "Process", raising)

    result = process_info_module.get_process_info(123)

    assert result["status"] == "error"
    assert result["data"] is None
    assert result["error"]["code"] == code


def test_get_process_info_zombie_is_partial(monkeypatch):
    def raising(pid):
        raise psutil.ZombieProcess(pid)

    monkeypatch.setattr(process_info_module.psutil, "Process", raising)

    result = process_info_module.get_process_info(123)

    assert result["status"] == "partial"
    assert result["data"] == {"pid": 123}
    assert result["error"]["code"] == "ZOMBIE_PROCESS"


def test_get_process_info_success_shape(monkeypatch):
    process = MagicMock()
    process.pid = 42
    process.name.return_value = "demo"
    process.status.return_value = "running"
    process.cpu_percent.return_value = 1.5
    process.memory_info.return_value = SimpleNamespace(rss=100, vms=200)
    process.create_time.return_value = 1700000000.0
    monkeypatch.setattr(process_info_module.psutil, "Process", lambda pid: process)
    monkeypatch.setattr(process_info_module.time, "sleep", lambda seconds: None)

    result = process_info_module.get_process_info(42)

    assert result["status"] == "success"
    assert result["error"] is None
    assert result["data"]["pid"] == 42
    assert result["data"]["memory_rss_bytes"] == 100


def fake_process(pid, memory_info="skip", raises=None):
    info = {"pid": pid, "name": f"p{pid}", "status": "running"}
    if memory_info != "skip":
        info["memory_info"] = memory_info
    process = MagicMock()
    if raises is None:
        process.info = info
    else:
        type(process).info = property(lambda self: (_ for _ in ()).throw(raises))
    return process


def test_list_processes_success_and_partial(monkeypatch):
    ok_process = fake_process(1, SimpleNamespace(rss=10))
    ok_process.info["memory_info"] = SimpleNamespace(rss=10)
    monkeypatch.setattr(
        list_processes_module.psutil,
        "process_iter",
        lambda **kwargs: iter([ok_process]),
    )

    result = list_processes_module.list_processes()
    assert result["status"] == "success"
    assert result["error"] is None
    assert result["data"]["process_count"] == 1
    assert result["data"]["inaccessible_count"] == 0

    denied = fake_process(2, raises=psutil.AccessDenied(2))
    gone = fake_process(3, raises=psutil.NoSuchProcess(3))
    monkeypatch.setattr(
        list_processes_module.psutil,
        "process_iter",
        lambda **kwargs: iter([ok_process, denied, gone]),
    )

    result = list_processes_module.list_processes()
    assert result["status"] == "partial"
    assert result["error"]["code"] == "ACCESS_DENIED"
    assert result["data"]["process_count"] == 1
    assert result["data"]["inaccessible_count"] == 1


# --- M4.1: CPU per process ------------------------------------------------------------


def test_get_process_info_measures_cpu_over_an_interval(monkeypatch):
    """A single psutil reading without an interval is always 0.0 (M4.1, Q2)."""
    events = []
    process = MagicMock()
    process.pid = 42
    process.name.return_value = "yes"
    process.status.return_value = "running"
    readings = iter([0.0, 99.5])
    process.cpu_percent.side_effect = lambda interval=None: (
        events.append(("cpu", interval)) or next(readings))
    process.memory_info.return_value = SimpleNamespace(rss=100, vms=200)
    process.create_time.return_value = 1700000000.0
    monkeypatch.setattr(process_info_module.psutil, "Process", lambda pid: process)
    monkeypatch.setattr(process_info_module.time, "sleep",
                        lambda seconds: events.append(("sleep", seconds)))

    data = process_info_module.get_process_info(42)["data"]

    assert events == [("cpu", None), ("sleep", 1.0), ("cpu", None)]
    assert (data["cpu_percent"], data["cpu_percent_interval_seconds"]) == (99.5, 1.0)
    assert "one CPU core" in data["cpu_percent_scale"]


def test_get_process_info_process_exits_during_the_interval(monkeypatch):
    process = MagicMock()
    process.cpu_percent.side_effect = [0.0, psutil.NoSuchProcess(42)]
    monkeypatch.setattr(process_info_module.psutil, "Process", lambda pid: process)
    monkeypatch.setattr(process_info_module.time, "sleep", lambda seconds: None)

    result = process_info_module.get_process_info(42)

    assert (result["status"], result["error"]["code"]) == ("error", "PROCESS_NOT_FOUND")


class FakeProcess:
    def __init__(self, pid, name, cpu, rss, first=None, later=None, status="running"):
        self.pid, self._name, self._cpu, self._rss = pid, name, cpu, rss
        self._first, self._later, self._status = first, later, status
        self.readings = 0

    def cpu_percent(self, interval=None):
        self.readings += 1
        if self.readings == 1:
            if self._first:
                raise self._first
            return 0.0
        if self._later:
            raise self._later
        return self._cpu

    def oneshot(self):
        from contextlib import nullcontext
        return nullcontext()

    def memory_info(self):
        return SimpleNamespace(rss=self._rss)

    def name(self):
        return self._name

    def status(self):
        return self._status


@pytest.fixture
def top(monkeypatch):
    sleeps = []

    def install(processes):
        monkeypatch.setattr(top_module.psutil, "process_iter", lambda: iter(processes))
        monkeypatch.setattr(top_module.psutil, "cpu_count", lambda: 20)
        monkeypatch.setattr(top_module.time, "sleep", sleeps.append)
        return top_module.list_top_processes
    install.sleeps = sleeps
    return install


def test_list_top_processes_sorts_by_cpu_after_one_interval(top):
    processes = [FakeProcess(1, "systemd", 0.0, 10), FakeProcess(4242, "yes", 99.0, 5),
                 FakeProcess(4243, "yes", 98.7, 5), FakeProcess(7, "ollama", 1.5, 900)]
    result = top(processes)(limit=2)

    assert top.sleeps == [1.0]
    assert all(process.readings == 2 for process in processes)
    data = result["data"]
    assert result["status"] == "success"
    assert [item["pid"] for item in data["processes"]] == [4242, 4243]
    assert (data["process_count"], data["cpu_count"], data["interval_seconds"]) == (4, 20, 1.0)
    assert data["processes"][0] == {"pid": 4242, "name": "yes", "status": "running",
                                    "cpu_percent": 99.0, "memory_rss_bytes": 5}


def test_list_top_processes_by_memory(top):
    result = top([FakeProcess(1, "a", 50.0, 10), FakeProcess(2, "b", 1.0, 900)])(
        sort_by="memory", limit=10)

    assert [item["name"] for item in result["data"]["processes"]] == ["b", "a"]


def test_list_top_processes_skips_exited_and_counts_inaccessible(top):
    processes = [
        FakeProcess(1, "gone-early", 0, 1, first=psutil.NoSuchProcess(1)),
        FakeProcess(2, "gone-later", 0, 1, later=psutil.NoSuchProcess(2)),
        FakeProcess(3, "secret", 0, 1, first=psutil.AccessDenied(3)),
        FakeProcess(4, "secret2", 0, 1, later=psutil.AccessDenied(4)),
        FakeProcess(5, "visible", 2.0, 1),
    ]
    result = top(processes)()

    assert result["status"] == "partial"
    assert result["error"]["code"] == "ACCESS_DENIED"
    assert result["data"]["inaccessible_count"] == 2
    assert [item["name"] for item in result["data"]["processes"]] == ["visible"]


def test_list_top_processes_never_turns_unknown_cpu_into_zero(top):
    result = top([FakeProcess(1, "odd", float("nan"), 1), FakeProcess(2, "busy", 3.0, 1)])()

    processes = result["data"]["processes"]
    assert [item["name"] for item in processes] == ["busy", "odd"]
    assert processes[1]["cpu_percent"] is None


@pytest.mark.parametrize("kwargs", [{"sort_by": "disk"}, {"limit": 0}, {"limit": 51},
                                    {"limit": True}, {"limit": "5"}])
def test_list_top_processes_rejects_invalid_parameters(top, kwargs):
    result = top([])(**kwargs)

    assert (result["status"], result["data"], result["error"]["code"]) == (
        "error", None, "INVALID_PARAMETER")
    assert top.sleeps == []


def test_list_top_processes_is_a_registered_read_tool():
    from app.tools.registry import get_tool, get_tool_metadata

    assert get_tool("list_top_processes") is top_module.list_top_processes
    metadata = get_tool_metadata("list_top_processes")
    assert metadata["operation"] == "read"
    assert metadata["parameters"]["sort_by"]["choices"] == ["cpu", "memory"]
    assert (metadata["parameters"]["limit"]["minimum"],
            metadata["parameters"]["limit"]["maximum"]) == (1, 50)


def test_list_top_processes_smoke_on_this_system():
    result = top_module.list_top_processes(limit=3)

    assert result["status"] in ("success", "partial")
    assert len(result["data"]["processes"]) <= 3


# --- get_network_io (Network category) ---------------------------------------------------------

from app.tools.network import get_network_io as network_module  # noqa: E402
from app.tools import registry  # noqa: E402


def test_network_io_sums_non_loopback_interfaces(monkeypatch):
    counters = {
        "lo": SimpleNamespace(**dict.fromkeys(network_module.COUNTERS, 1000)),
        "eth0": SimpleNamespace(**dict.fromkeys(network_module.COUNTERS, 10)),
        "wlan0": SimpleNamespace(**dict.fromkeys(network_module.COUNTERS, 5)),
    }
    stats = {"lo": SimpleNamespace(isup=True, speed=0, flags="up,loopback"),
             "eth0": SimpleNamespace(isup=True, speed=1000, flags="up,running"),
             "wlan0": SimpleNamespace(isup=False, speed=0, flags="")}
    monkeypatch.setattr(network_module.psutil, "net_io_counters", lambda pernic: counters)
    monkeypatch.setattr(network_module.psutil, "net_if_stats", lambda: stats)
    result = network_module.get_network_io()
    assert result["status"] == "success" and result["error"] is None
    data = result["data"]
    assert data["bytes_recv"] == 15 and data["bytes_sent"] == 15  # loopback left out
    assert data["interfaces"] == ["eth0", "wlan0"] and data["interfaces_up"] == ["eth0"]
    assert data["link_speed_mbps"] == 1000 and isinstance(data["monotonic_seconds"], float)


def test_network_io_unknown_speed_is_none_not_zero(monkeypatch):
    counters = {"wlan0": SimpleNamespace(**dict.fromkeys(network_module.COUNTERS, 5))}
    monkeypatch.setattr(network_module.psutil, "net_io_counters", lambda pernic: counters)
    monkeypatch.setattr(network_module.psutil, "net_if_stats",
                        lambda: {"wlan0": SimpleNamespace(isup=True, speed=0, flags="up")})
    assert network_module.get_network_io()["data"]["link_speed_mbps"] is None


def test_network_io_error_has_no_data(monkeypatch):
    def broken(pernic):
        raise OSError("no /proc/net/dev")
    monkeypatch.setattr(network_module.psutil, "net_io_counters", broken)
    result = network_module.get_network_io()
    assert result["status"] == "error" and result["data"] is None
    assert result["error"]["code"] == "NETWORK_READ_ERROR"


def test_network_io_is_a_registered_read_tool():
    assert registry.get_tool("get_network_io") is network_module.get_network_io
    metadata = registry.get_tool_metadata("get_network_io")
    assert metadata["operation"] == "read" and metadata["category"] == "network"
    from app.memory.evidence_summary import summarize_tool_result
    text = summarize_tool_result("get_network_io", "success",
                                 {"bytes_recv": 2**21, "bytes_sent": 2**20, "interfaces": ["a"]})
    assert text == "Network counters since boot over 1 interfaces: received 2.0 MiB, sent 1.0 MiB"
