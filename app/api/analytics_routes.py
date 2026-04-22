"""
Analytics API endpoints.

GET /api/analytics/network      – aggregated network stats for a time range
GET /api/analytics/devices      – device activity trend
GET /api/analytics/anomalies    – anomaly counts by type
GET /api/analytics/summary      – quick dashboard summary
"""

from datetime import datetime, timedelta
from flask import Blueprint, jsonify, request
from sqlalchemy import func
from app.extensions import db
from app.models import NetworkMetric, Device, AnomalyEvent, Alert, DeviceHistory
from app.utils.auth import supabase_protected

analytics_bp = Blueprint("analytics", __name__, url_prefix="/api/analytics")


def _parse_since(hours_default=24) -> datetime:
    """Parse ?since=<ISO> or ?hours=<int> query params."""
    since_str = request.args.get("since")
    if since_str:
        try:
            return datetime.fromisoformat(since_str)
        except ValueError:
            pass
    hours = request.args.get("hours", hours_default, type=int)
    return datetime.utcnow() - timedelta(hours=hours)


@analytics_bp.get("/network")
# @supabase_protected
def network_analytics():
    """Average/min/max network metrics over a time window."""
    since = _parse_since(24)
    rows = NetworkMetric.query.filter(NetworkMetric.timestamp >= since).all()

    if not rows:
        return jsonify({"message": "No data in range", "since": since.isoformat()})

    latencies = [r.latency_ms for r in rows if r.latency_ms]
    bandwidths = [r.bandwidth_usage_mbps for r in rows if r.bandwidth_usage_mbps]
    online_count = sum(1 for r in rows if r.is_online)

    return jsonify({
        "since": since.isoformat(),
        "total_readings": len(rows),
        "uptime_pct": round(online_count / len(rows) * 100, 1),
        "latency_ms": {
            "avg": round(sum(latencies) / len(latencies), 2) if latencies else None,
            "min": round(min(latencies), 2) if latencies else None,
            "max": round(max(latencies), 2) if latencies else None,
        },
        "bandwidth_mbps": {
            "avg": round(sum(bandwidths) / len(bandwidths), 3) if bandwidths else None,
            "max": round(max(bandwidths), 3) if bandwidths else None,
        },
    })


@analytics_bp.get("/devices")
# @supabase_protected
def device_trend():
    """
    Return hourly device connection counts over a window.
    """
    since = _parse_since(24)
    history = (
        DeviceHistory.query
        .filter(DeviceHistory.timestamp >= since)
        .order_by(DeviceHistory.timestamp)
        .all()
    )

    # Group by hour
    buckets: dict = {}
    for h in history:
        hour_key = h.timestamp.strftime("%Y-%m-%dT%H:00")
        if hour_key not in buckets:
            buckets[hour_key] = {"online": 0, "offline": 0}
        buckets[hour_key][h.status] = buckets[hour_key].get(h.status, 0) + 1

    return jsonify({
        "since": since.isoformat(),
        "trend": [{"timestamp": k, **v} for k, v in sorted(buckets.items())],
    })


@analytics_bp.get("/anomalies")
# @supabase_protected
def anomaly_stats():
    """Count anomalies by type over a time window."""
    since = _parse_since(24)
    rows = (
        db.session.query(AnomalyEvent.event_type, func.count(AnomalyEvent.id))
        .filter(AnomalyEvent.timestamp >= since)
        .group_by(AnomalyEvent.event_type)
        .all()
    )
    return jsonify({
        "since": since.isoformat(),
        "counts": {event_type: count for event_type, count in rows},
    })


@analytics_bp.get("/summary")
# @supabase_protected
def dashboard_summary():
    """Quick counts for a dashboard header."""
    latest_metric = NetworkMetric.query.order_by(NetworkMetric.timestamp.desc()).first()
    total_devices = Device.query.count()
    active_devices = Device.query.filter_by(is_active=True).count()
    unknown_devices = Device.query.filter_by(is_known=False).count()
    unread_alerts = Alert.query.filter_by(is_read=False).count()
    open_anomalies = AnomalyEvent.query.filter_by(is_resolved=False).count()

    return jsonify({
        "network": latest_metric.to_dict() if latest_metric else None,
        "devices": {
            "total": total_devices,
            "active": active_devices,
            "unknown": unknown_devices,
        },
        "alerts": {
            "unread": unread_alerts,
            "open_anomalies": open_anomalies,
        },
    })
