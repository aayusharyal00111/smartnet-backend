"""
Router / Network monitoring module.

- Pings the router to check online/offline status and latency.
- Reads network interface stats to estimate bandwidth usage.
- Optionally runs a speed test (expensive – run infrequently).
"""

import time
import logging
import socket
import psutil
from datetime import datetime

logger = logging.getLogger(__name__)


def ping_host(host: str, timeout: float = 2.0) -> float | None:
    """
    Ping a host via a raw TCP connect to port 80.
    Returns round-trip latency in ms, or None if unreachable.
    Falls back to ICMP ping if ping3 is available.
    """
    try:
        from ping3 import ping
        result = ping(host, timeout=timeout, unit="ms")
        if result and result > 0:
            return round(result, 2)
    except Exception:
        pass

    # TCP fallback
    try:
        start = time.time()
        with socket.create_connection((host, 80), timeout=timeout):
            pass
        return round((time.time() - start) * 1000, 2)
    except Exception:
        return None




def get_bandwidth_usage() -> float | None:
    """
    Estimate current bandwidth usage in Mbps by sampling network I/O over 1 second.
    Returns total (send + receive) in Mbps.
    Used by the slower scheduled router-check job.
    """
    try:
        before = psutil.net_io_counters()
        time.sleep(1)
        after = psutil.net_io_counters()
        bytes_sent = after.bytes_sent - before.bytes_sent
        bytes_recv = after.bytes_recv - before.bytes_recv
        total_mbps = ((bytes_sent + bytes_recv) * 8) / 1_000_000
        return round(total_mbps, 3)
    except Exception as e:
        logger.warning(f"Bandwidth measurement failed: {e}")
        return None


def run_speed_test() -> dict:
    """
    Run a speedtest-cli test.
    Returns {"download_mbps": float, "upload_mbps": float} or empty dict on error.
    """
    try:
        import speedtest
        st = speedtest.Speedtest(secure=True)
        st.get_best_server()
        download = round(st.download() / 1_000_000, 2)
        upload = round(st.upload() / 1_000_000, 2)
        logger.info(f"Speed test: ↓{download} Mbps  ↑{upload} Mbps")
        return {"download_mbps": download, "upload_mbps": upload}
    except Exception as e:
        logger.warning(f"Speed test failed: {e}")
        return {}


def collect_router_metrics(router_ip: str) -> dict:
    """
    Collect all router/network metrics in one call.
    Returns a dict ready to be stored in NetworkMetric.
    """
    latency = ping_host(router_ip)
    bandwidth = get_bandwidth_usage()

    return {
        "timestamp": datetime.utcnow(),
        "is_online": latency is not None,
        "latency_ms": latency,
        "bandwidth_usage_mbps": bandwidth,
        "download_mbps": None,   # only filled during speed test runs
        "upload_mbps": None,
    }
