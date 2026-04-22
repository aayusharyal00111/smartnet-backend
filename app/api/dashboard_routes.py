"""
Dashboard API — single endpoint that returns everything a frontend
dashboard needs in one structured response.

GET /api/dashboard          – full dashboard payload
GET /api/dashboard/health   – lightweight liveness check (no DB-heavy queries)
"""

import json
from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from sqlalchemy import func
from app.extensions import db
from app.models import NetworkMetric, Device, DeviceHistory, AnomalyEvent, Alert
from app.utils.auth import supabase_protected
from app.websocket_manager import socketio

dashboard_bp = Blueprint("dashboard", __name__, url_prefix="/api/dashboard")


# ── Helpers ───────────────────────────────────────────────────────────────────

def _safe_avg(values):
    return round(sum(values) / len(values), 2) if values else None

def _safe_min(values):
    return round(min(values), 2) if values else None

def _safe_max(values):
    return round(max(values), 2) if values else None

def _severity_order(s):
    return {"critical": 0, "high": 1, "medium": 2, "low": 3}.get(s, 4)


# ── Section builders ──────────────────────────────────────────────────────────

def _build_network_section(hours: int) -> dict:
    """
    Current router status + aggregated stats for the requested window.
    """
    since = datetime.utcnow() - timedelta(hours=hours)

    latest = (NetworkMetric.query
            .order_by(NetworkMetric.timestamp.desc())
            .first())

    window_rows = (NetworkMetric.query
                .filter(NetworkMetric.timestamp >= since)
                .all())

    latest_speed = (NetworkMetric.query
                    .filter(NetworkMetric.download_mbps.isnot(None))
                    .order_by(NetworkMetric.timestamp.desc())
                    .first())

    # Uptime calculation
    total = len(window_rows)
    online_count = sum(1 for r in window_rows if r.is_online)
    uptime_pct = round(online_count / total * 100, 1) if total else None

    latencies  = [r.latency_ms            for r in window_rows if r.latency_ms]
    bandwidths = [r.bandwidth_usage_mbps  for r in window_rows if r.bandwidth_usage_mbps]

    # Hourly bandwidth trend (last `hours` hours)
    trend_buckets: dict = {}
    for r in window_rows:
        if r.bandwidth_usage_mbps is not None:
            key = r.timestamp.strftime("%Y-%m-%dT%H:00")
            if key not in trend_buckets:
                trend_buckets[key] = []
            trend_buckets[key].append(r.bandwidth_usage_mbps)
    bandwidth_trend = [
        {"timestamp": k, "avg_mbps": round(sum(v) / len(v), 3)}
        for k, v in sorted(trend_buckets.items())
    ]

    is_router_online  =  True if latest and (latest.download_mbps is not None or latest.latency_ms is not None) else False


    return {
        "status": {
            # "is_online":           latest.is_online       if latest else None,
            "is_online":          is_router_online,
            "latency_ms":          latest.latency_ms      if latest else None,
            "bandwidth_usage_mbps":latest.bandwidth_usage_mbps if latest else None,
            "last_checked":        latest.timestamp.isoformat() if latest else None,
        },
        "speed_test": {
            "download_mbps": latest_speed.download_mbps if latest_speed else None,
            "upload_mbps":   latest_speed.upload_mbps   if latest_speed else None,
            "tested_at":     latest_speed.timestamp.isoformat() if latest_speed else None,
        },
        "stats": {
            "window_hours":  hours,
            "total_readings": total,
            "uptime_pct":     uptime_pct,
            "latency_ms": {
                "avg": _safe_avg(latencies),
                "min": _safe_min(latencies),
                "max": _safe_max(latencies),
            },
            "bandwidth_mbps": {
                "avg": _safe_avg(bandwidths),
                "max": _safe_max(bandwidths),
            },
        },
        "bandwidth_trend": bandwidth_trend,
    }


def _build_devices_section() -> dict:
    """
    Counts, unknown device list, and recently seen active devices.
    """
    total        = Device.query.count()
    active       = Device.query.filter_by(is_active=True).count()
    unknown      = Device.query.filter_by(is_known=False).count()
    unknown_active = Device.query.filter_by(is_known=False, is_active=True).count()

    # Type breakdown  {phone/tablet: 3, laptop: 2, ...}
    type_rows = (db.session.query(Device.device_type, func.count(Device.id))
                .group_by(Device.device_type)
                .all())
    by_type = {t or "unknown": c for t, c in type_rows}

    # Recently active (last 10)
    recent_active = (Device.query
                    .filter_by(is_active=True)
                     .order_by(Device.last_seen.desc())
                     .limit(10)
                     .all())

    # Unknown devices that are currently online (need attention)
    flagged = (Device.query
               .filter_by(is_known=False, is_active=True)
               .order_by(Device.first_seen.desc())
               .limit(5)
               .all())

    return {
        "counts": {
            "total":          total,
            "active":         active,
            "inactive":       total - active,
            "unknown":        unknown,
            "unknown_active": unknown_active,
        },
        "by_type":        by_type,
        "recent_active":  [d.to_dict() for d in recent_active],
        "flagged_unknown": [d.to_dict() for d in flagged],
    }


def _build_alerts_section(hours: int) -> dict:
    """
    Unread alert count, severity breakdown, and recent alert list.
    """
    since = datetime.utcnow() - timedelta(hours=hours)

    unread_total  = Alert.query.filter_by(is_read=False).count()
    recent_alerts = (Alert.query
                    .filter(Alert.timestamp >= since)
                    .order_by(Alert.timestamp.desc())
                    .limit(10)
                    .all())

    # Severity breakdown for the window
    sev_rows = (db.session.query(Alert.severity, func.count(Alert.id))
                .filter(Alert.timestamp >= since)
                .group_by(Alert.severity)
                .all())
    by_severity = {s: c for s, c in sev_rows}

    # Ensure all severity levels are present even if zero
    for level in ("critical", "high", "medium", "low"):
        by_severity.setdefault(level, 0)

    return {
        "unread_count":  unread_total,
        "by_severity":   by_severity,
        "recent":        [a.to_dict() for a in recent_alerts],
    }


def _build_anomalies_section(hours: int) -> dict:
    """
    Open anomaly counts, breakdown by type, and the most critical open ones.
    """
    since = datetime.utcnow() - timedelta(hours=hours)

    open_total    = AnomalyEvent.query.filter_by(is_resolved=False).count()
    resolved_total = AnomalyEvent.query.filter_by(is_resolved=True).count()

    # Count by type in window
    type_rows = (db.session.query(AnomalyEvent.event_type, func.count(AnomalyEvent.id))
                 .filter(AnomalyEvent.timestamp >= since)
                 .group_by(AnomalyEvent.event_type)
                 .all())
    by_type = {t: c for t, c in type_rows}

    # Top open anomalies sorted by severity
    open_anomalies = (AnomalyEvent.query
                      .filter_by(is_resolved=False)
                      .order_by(AnomalyEvent.timestamp.desc())
                      .limit(20)
                      .all())
    open_anomalies.sort(key=lambda a: _severity_order(a.severity))

    return {
        "open_count":     open_total,
        "resolved_count": resolved_total,
        "by_type":        by_type,
        "open_anomalies": [a.to_dict() for a in open_anomalies[:5]],
    }


def _build_meta(hours: int) -> dict:
    return {
        "generated_at":  datetime.utcnow().isoformat() + "Z",
        "window_hours":  hours,
        "window_start":  (datetime.utcnow() - timedelta(hours=hours)).isoformat() + "Z",
        "window_end":    datetime.utcnow().isoformat() + "Z",
    }


# ── Routes ────────────────────────────────────────────────────────────────────

@dashboard_bp.get("/")
# @supabase_protected
def full_dashboard():
    """
    Single endpoint returning the complete dashboard payload.

    Query params:
    hours  (int, default 24) — analytics window in hours

    Response shape:
    {
    "meta":      { generated_at, window_hours, window_start, window_end },
    "network":   { status, speed_test, stats, bandwidth_trend },
    "devices":   { counts, by_type, recent_active, flagged_unknown },
    "alerts":    { unread_count, by_severity, recent },
    "anomalies": { open_count, resolved_count, by_type, open_anomalies }
    }
    """
    hours = request.args.get("hours", 24, type=int)
    hours = max(1, min(hours, 168))   # clamp: 1 hour → 7 days

    payload = {
        "meta":      _build_meta(hours),
        "network":   _build_network_section(hours),
        "devices":   _build_devices_section(),
        "alerts":    _build_alerts_section(hours),
        "anomalies": _build_anomalies_section(hours),
    }
    return jsonify(payload)


@dashboard_bp.get("/websocket-info")
# @supabase_protected
def websocket_info():
    """Return WebSocket connection info for frontend"""
    return jsonify({
        # "websocket_url": current_app.config.get('SOCKETIO_URL', '/socket.io'),
        "status": "available",
        "room": "dashboard"
    })

@dashboard_bp.post("/broadcast-update")
# @supabase_protected
def broadcast_update():
    """Admin endpoint to manually trigger broadcast"""
    data = request.json or {}
    event_type = data.get('event_type', 'manual_update')
    payload = data.get('payload', {})
    
    socketio.emit(event_type, payload, room='dashboard')
    
    return jsonify({
        "success": True,
        "message": f"Broadcasted {event_type} to dashboard room"
    })

@dashboard_bp.get("/health")
# @supabase_protected
def health_check():
    """
    Lightweight health check — returns current online status and
    unread alert count only. Designed for polling every few seconds.
    """
    latest = (NetworkMetric.query
            .order_by(NetworkMetric.timestamp.desc())
            .first())
    unread = Alert.query.filter_by(is_read=False).count()
    unknown_online = Device.query.filter_by(is_known=False, is_active=True).count()
    open_critical = (AnomalyEvent.query
                    .filter_by(is_resolved=False, severity="critical")
                    .count())

    return jsonify({
        "timestamp":       datetime.utcnow().isoformat() + "Z",
        "network_online":  latest.is_online if latest else None,
        "latency_ms":      latest.latency_ms if latest else None,
        "unread_alerts":   unread,
        "unknown_devices": unknown_online,
        "critical_anomalies": open_critical,
    })