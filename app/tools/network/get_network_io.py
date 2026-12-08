"""Network I/O counters (read-only): the first tool of the Network category.

The tool reads cumulative counters once and does not wait. A rate needs two
readings; the caller computes it from two results (``app.ui.vitals``), so the
tool stays instantaneous and nothing is stored in the database.
"""

from datetime import datetime, timezone
import time

import psutil

from app.tools.result import make_tool_result

TOOL = "get_network_io"
COUNTERS = ("bytes_sent", "bytes_recv", "packets_sent", "packets_recv",
            "errin", "errout", "dropin", "dropout")


def get_network_io() -> dict:
    """Cumulative counters of all non-loopback interfaces and their link speed."""
    try:
        per_nic = psutil.net_io_counters(pernic=True)
        try:
            stats = psutil.net_if_stats()
        except Exception:  # speeds are optional; counters are the result
            stats = {}
        interfaces = sorted(name for name in per_nic if not _is_loopback(name, stats))
        totals = {key: sum(getattr(per_nic[name], key) for name in interfaces) for key in COUNTERS}
        up = [name for name in interfaces if getattr(stats.get(name), "isup", False)]
        speeds = [stats[name].speed for name in up if getattr(stats[name], "speed", 0) > 0]
        return make_tool_result(
            tool=TOOL,
            status="success",
            data={
                **totals,
                "interfaces": interfaces,
                "interfaces_up": up,
                # sum of the known speeds of the up interfaces; None if no speed is known
                # (Wi-Fi drivers often report 0 = unknown)
                "link_speed_mbps": sum(speeds) if speeds else None,
                "measured_at": datetime.now(timezone.utc).isoformat(),
                "monotonic_seconds": time.monotonic(),
            },
        )
    except Exception as error:
        return make_tool_result(
            tool=TOOL,
            status="error",
            error={"code": "NETWORK_READ_ERROR", "message": str(error)},
        )


def _is_loopback(name: str, stats: dict) -> bool:
    flags = getattr(stats.get(name), "flags", "") or ""
    return name == "lo" or "loopback" in flags.split(",")
