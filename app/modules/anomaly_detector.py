"""
Anomaly Detection & Rules Engine.

Each rule is a function that receives current data and returns
an AnomalyEvent dict (or None if no anomaly).

Rules are registered in RULES list and executed by run_all_rules().
"""

import json
import logging
from datetime import datetime, timedelta, timezone
from app.utils.settings import get_setting, get_int_setting, get_bool_setting

logger = logging.getLogger(__name__)


# ── Rule definitions ─────────────────────────────────────────────────────────

def rule_network_outage(metric: dict, config: dict) -> dict | None:
    """Router is unreachable."""
    if not metric.get("is_online"):
        return {
            "event_type": "network_outage",
            "severity": "critical",
            "description": "Router is unreachable – network outage detected.",
            "detail": json.dumps({"router_ip": config.get("ROUTER_IP")}),
        }
    return None


def rule_high_latency(metric: dict, config: dict) -> dict | None:
    """Latency exceeds threshold."""
    # threshold = config.get("LATENCY_THRESHOLD_MS", 200)
    threshold = get_int_setting("latency_threshold", 200) #dynamic
    latency = metric.get("latency_ms")
    if latency and latency > threshold:
        return {
            "event_type": "high_latency",
            "severity": "medium",
            "description": f"Latency {latency} ms exceeds threshold of {threshold} ms.",
            "detail": json.dumps({"latency_ms": latency, "threshold_ms": threshold}),
        }
    return None


def rule_high_bandwidth(metric: dict, config: dict) -> dict | None:
    """Bandwidth usage exceeds threshold."""
    # threshold = config.get("BANDWIDTH_THRESHOLD_MBPS", 80)
    threshold = get_int_setting("bandwidth_threshold", 80) #dynamic
    usage = metric.get("bandwidth_usage_mbps")
    if usage and usage > threshold:
        return {
            "event_type": "high_bandwidth",
            "severity": "high",
            "description": f"Bandwidth usage {usage} Mbps exceeds threshold of {threshold} Mbps.",
            "detail": json.dumps({"usage_mbps": usage, "threshold_mbps": threshold}),
        }
    return None


def rule_unknown_device(device: dict) -> dict | None:
    """Device is not in the known list."""
    if not device.get("is_known"):
        return {
            "event_type": "unknown_device",
            "severity": "high",
            "description": f"Unknown device connected: {device.get('mac_address')} ({device.get('ip_address', 'N/A')})",
            "detail": json.dumps({
                "mac": device.get("mac_address"),
                "ip": device.get("ip_address"),
                "vendor": device.get("vendor"),
                "hostname": device.get("hostname"),
            }),
        }
    return None


def rule_device_offline(device: dict) -> dict | None:
    """A previously online known device has gone offline."""
    if device.get("is_known") and not device.get("is_active"):
        return {
            "event_type": "device_offline",
            "severity": "medium",
            "description": f"Known device went offline: {device.get('hostname') or device.get('mac_address')}",
            "detail": json.dumps({
                "mac": device.get("mac_address"),
                "ip": device.get("ip_address"),
                "hostname": device.get("hostname"),
            }),
        }
    return None


# ── Deduplication helper ──────────────────────────────────────────────────────

def is_duplicate(event_type: str, detail: str, window_minutes: int = 30) -> bool:
    """
    Return True if the same event_type + detail was already raised
    within the last `window_minutes` minutes.
    """
    from app.models import AnomalyEvent
    from app.extensions import db
    cutoff =datetime.now(timezone.utc) - timedelta(minutes=window_minutes)
    exists = db.session.query(AnomalyEvent).filter(
        AnomalyEvent.event_type == event_type,
        AnomalyEvent.detail == detail,
        AnomalyEvent.timestamp >= cutoff,
    ).first()
    return exists is not None


# ── Main entry point ──────────────────────────────────────────────────────────

def evaluate_metric_rules(metric: dict, config: dict) -> list[dict]:
    """Run all metric-based rules; return list of anomaly dicts."""
    anomalies = []
    rules = [rule_network_outage, rule_high_latency, rule_high_bandwidth]
    for rule_fn in rules:
        result = rule_fn(metric, config)
        if result:
            anomalies.append(result)
    return anomalies


def evaluate_device_rules(device: dict, event: str) -> dict | None:
    """
    Evaluate device-specific rules.
    event: "connected" | "disconnected"
    """
    if event == "connected":
        return rule_unknown_device(device)
    if event == "disconnected":
        return rule_device_offline(device)
    return None


def save_anomaly(anomaly_dict: dict) -> object | None:
    """
    Persist anomaly to DB (with deduplication).
    Returns the saved AnomalyEvent or None if duplicate.
    """
    from app.models import AnomalyEvent
    from app.extensions import db

    event_type = anomaly_dict["event_type"]
    detail = anomaly_dict.get("detail", "")

    #check if alerts are enabled
    if not get_bool_setting("alerts_enabled", True):
        return None

    if is_duplicate(event_type, detail):
        logger.debug(f"Duplicate anomaly skipped: {event_type}")
        return None

    anomaly = AnomalyEvent(
        event_type=event_type,
        severity=anomaly_dict.get("severity", "low"),
        description=anomaly_dict.get("description", ""),
        detail=detail,
    )
    db.session.add(anomaly)
    db.session.commit()
    logger.info(f"Anomaly saved: [{anomaly.severity.upper()}] {anomaly.event_type}")
    return anomaly
