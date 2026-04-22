

"""
Device API endpoints — SmartNet Monitor (Supabase edition).

Endpoints:
  GET  /api/devices/                      – list all devices (summary)
  GET  /api/devices/active                – only currently online devices
  GET  /api/devices/unknown               – untrusted/unknown devices
  GET  /api/devices/<id>                  – full device detail
  POST /api/devices/<id>/mark-known       – mark device as trusted
  POST /api/devices/<id>/rename           – set friendly name
  GET  /api/devices/<id>/history          – online/offline history
  GET  /api/devices/<id>/bandwidth        – bandwidth snapshots
  GET  /api/devices/<id>/uptime           – uptime summary stats
  GET  /api/devices/stats/summary         – network-wide stats
"""

from datetime import datetime, timedelta, timezone

from flask import Blueprint, jsonify, request

from app.extensions import db
from app.models import Device, DeviceBandwidth, DeviceHistory
from app.utils.auth import supabase_protected

devices_bp = Blueprint("devices", __name__, url_prefix="/api/devices")


# ── List endpoints ────────────────────────────────────────────────────────────

@devices_bp.get("/")
# @supabase_protected
def list_devices():
    """
    Return all devices as lightweight summary objects.
    Query params:
      active=true   → only online devices
      known=true    → only trusted devices
      type=phone    → filter by device_type
    """
    query = Device.query

    active = request.args.get("active", "").lower()
    if active == "true":
        query = query.filter_by(is_active=True)
    elif active == "false":
        query = query.filter_by(is_active=False)

    known = request.args.get("known", "").lower()
    if known == "true":
        query = query.filter_by(is_known=True)
    elif known == "false":
        query = query.filter_by(is_known=False)

    device_type = request.args.get("type")
    if device_type:
        query = query.filter(Device.device_type.ilike(f"%{device_type}%"))

    devices = query.order_by(Device.is_active.desc(), Device.last_seen.desc()).all()
    return jsonify([d.to_summary_dict() for d in devices])


@devices_bp.get("/active")
# @supabase_protected
def active_devices():
    """Return all currently online devices."""
    devices = (
        Device.query
        .filter_by(is_active=True)
        .order_by(Device.last_seen.desc())
        .all()
    )
    return jsonify([d.to_summary_dict() for d in devices])


@devices_bp.get("/unknown")
# @supabase_protected
def unknown_devices():
    """Return devices not yet marked as trusted."""
    devices = (
        Device.query
        .filter_by(is_known=False)
        .order_by(Device.first_seen.desc())
        .all()
    )
    return jsonify([d.to_summary_dict() for d in devices])


# ── Device detail ─────────────────────────────────────────────────────────────

@devices_bp.get("/<int:device_id>")
# @supabase_protected
def device_detail(device_id):
    """
    Full device detail including:
    - Latest 10 history events
    - Latest bandwidth snapshot
    - Days since first seen
    - Times seen today (NPT)
    """
    device = db.get_or_404(Device, device_id)

    # Recent history (10 events)
    recent_history = (
        DeviceHistory.query
        .filter_by(device_id=device_id)
        .order_by(DeviceHistory.timestamp.desc())
        .limit(10)
        .all()
    )

    # Latest bandwidth snapshot
    latest_bw = (
        DeviceBandwidth.query
        .filter_by(device_id=device_id)
        .order_by(DeviceBandwidth.timestamp.desc())
        .first()
    )

    # Times seen online today (NPT day boundary)
    from zoneinfo import ZoneInfo
    NPT = ZoneInfo("Asia/Kathmandu")
    now_npt    = datetime.now(NPT)
    today_start_npt = now_npt.replace(hour=0, minute=0, second=0, microsecond=0)
    today_start_utc = today_start_npt.astimezone(timezone.utc)

    times_today = (
        DeviceHistory.query
        .filter_by(device_id=device_id, status="online")
        .filter(DeviceHistory.timestamp >= today_start_utc)
        .count()
    )

    # Days since first seen
    days_since = 0
    if device.first_seen:
        fs = device.first_seen
        if fs.tzinfo is None:
            fs = fs.replace(tzinfo=timezone.utc)
        days_since = (datetime.now(timezone.utc) - fs).days

    data = device.to_dict()
    data["recent_history"]    = [h.to_dict() for h in recent_history]
    data["latest_bandwidth"]  = latest_bw.to_dict() if latest_bw else None
    data["times_seen_today"]  = times_today
    data["days_since_first_seen"] = days_since

    return jsonify(data)


# ── Actions ───────────────────────────────────────────────────────────────────

@devices_bp.post("/<int:device_id>/mark-known")
# @supabase_protected
def mark_known(device_id):
    """Mark a device as trusted."""
    device = db.get_or_404(Device, device_id)
    device.is_known = True
    db.session.commit()
    return jsonify({
        "message": "Device marked as trusted",
        "device":  device.to_summary_dict(),
    })


@devices_bp.post("/<int:device_id>/rename")
# @supabase_protected
def rename_device(device_id):
    """
    Set a friendly name for a device.
    Body: { "name": "Dad's OnePlus 12" }
    """
    device = db.get_or_404(Device, device_id)
    body   = request.get_json(silent=True) or {}
    name   = (body.get("name") or "").strip()

    if not name:
        return jsonify({"error": "name is required"}), 400
    if len(name) > 128:
        return jsonify({"error": "name must be ≤ 128 characters"}), 400

    device.name = name
    db.session.commit()
    return jsonify({
        "message": f"Device renamed to '{name}'",
        "device":  device.to_summary_dict(),
    })


# ── History ───────────────────────────────────────────────────────────────────

@devices_bp.get("/<int:device_id>/history")
# @supabase_protected
def device_history(device_id):
    """
    Online/offline event history.
    Query params:
      limit=50        (default 50, max 200)
      status=online   (filter by status)
      days=7          (last N days only)
    """
    db.get_or_404(Device, device_id)

    limit  = min(request.args.get("limit", 50, type=int), 200)
    status = request.args.get("status")
    days   = request.args.get("days", type=int)

    query = DeviceHistory.query.filter_by(device_id=device_id)

    if status in ("online", "offline"):
        query = query.filter_by(status=status)

    if days:
        since = datetime.now(timezone.utc) - timedelta(days=days)
        query = query.filter(DeviceHistory.timestamp >= since)

    history = query.order_by(DeviceHistory.timestamp.desc()).limit(limit).all()
    return jsonify([h.to_dict() for h in history])


# ── Bandwidth ─────────────────────────────────────────────────────────────────

@devices_bp.get("/<int:device_id>/bandwidth")
# @supabase_protected
def device_bandwidth(device_id):
    """
    Bandwidth snapshots for a device.
    Query params:
      period=1h | 24h | 7d    (default: 24h)
      limit=100                (max snapshots returned)
    """
    db.get_or_404(Device, device_id)

    period = request.args.get("period", "24h")
    limit  = min(request.args.get("limit", 100, type=int), 500)

    period_map = {"1h": 1, "24h": 24, "7d": 168}
    hours = period_map.get(period, 24)
    since = datetime.now(timezone.utc) - timedelta(hours=hours)

    snapshots = (
        DeviceBandwidth.query
        .filter_by(device_id=device_id)
        .filter(DeviceBandwidth.timestamp >= since)
        .order_by(DeviceBandwidth.timestamp.asc())
        .limit(limit)
        .all()
    )

    # Aggregate totals for the period
    total_sent = sum(s.bytes_sent or 0 for s in snapshots)
    total_recv = sum(s.bytes_recv or 0 for s in snapshots)
    peak_up    = max((float(s.rate_up_kbps   or 0) for s in snapshots), default=0)
    peak_down  = max((float(s.rate_down_kbps or 0) for s in snapshots), default=0)

    return jsonify({
        "period":      period,
        "device_id":   device_id,
        "snapshots":   [s.to_dict() for s in snapshots],
        "summary": {
            "total_sent_mb":    round(total_sent / 1_048_576, 2),
            "total_recv_mb":    round(total_recv / 1_048_576, 2),
            "peak_up_kbps":     round(peak_up, 2),
            "peak_down_kbps":   round(peak_down, 2),
            "snapshot_count":   len(snapshots),
        },
    })


# ── Uptime ────────────────────────────────────────────────────────────────────

@devices_bp.get("/<int:device_id>/uptime")
@supabase_protected
def device_uptime(device_id):
    """
    Uptime breakdown — overall + per-day (NPT calendar day).
    """
    device = db.get_or_404(Device, device_id)

    # Overall uptime from cached counters on device
    total = device.total_online_seconds + device.total_offline_seconds
    overall = {
        "uptime_percent":        device.uptime_percent,
        "total_online_seconds":  device.total_online_seconds,
        "total_offline_seconds": device.total_offline_seconds,
        "total_online_human":    _format_duration(device.total_online_seconds),
        "total_offline_human":   _format_duration(device.total_offline_seconds),
        "times_seen_total":      device.times_seen_count,
    }

    # Per-day breakdown (last 7 days, using NPT day boundaries)
    records = (
        DeviceHistory.query
        .filter_by(device_id=device_id)
        .filter(DeviceHistory.timestamp >= datetime.now(timezone.utc) - timedelta(days=7))
        .order_by(DeviceHistory.timestamp.asc())
        .all()
    )

    from zoneinfo import ZoneInfo
    NPT = ZoneInfo("Asia/Kathmandu")
    daily: dict[str, dict] = {}

    for r in records:
        ts = r.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        day_key = ts.astimezone(NPT).strftime("%Y-%m-%d")

        if day_key not in daily:
            daily[day_key] = {"online_seconds": 0, "offline_seconds": 0, "events": 0}

        dur = r.duration_seconds or 0
        if r.status == "online":
            daily[day_key]["online_seconds"]  += dur
        else:
            daily[day_key]["offline_seconds"] += dur
        daily[day_key]["events"] += 1

    daily_list = [
        {
            "date":            day,
            "online_seconds":  v["online_seconds"],
            "offline_seconds": v["offline_seconds"],
            "online_human":    _format_duration(v["online_seconds"]),
            "events":          v["events"],
            "uptime_percent":  round(
                v["online_seconds"] * 100.0 / max(v["online_seconds"] + v["offline_seconds"], 1), 1
            ),
        }
        for day, v in sorted(daily.items())
    ]

    return jsonify({
        "device_id": device_id,
        "overall":   overall,
        "daily":     daily_list,
    })


# ── Network-wide stats ────────────────────────────────────────────────────────

@devices_bp.get("/stats/summary")
@supabase_protected
def stats_summary():
    """
    High-level network stats for the dashboard header.
    """
    total      = Device.query.count()
    online     = Device.query.filter_by(is_active=True).count()
    unknown    = Device.query.filter_by(is_known=False).count()
    new_today  = Device.query.filter(
        Device.first_seen >= datetime.now(timezone.utc) - timedelta(hours=24)
    ).count()

    # Device type breakdown
    from sqlalchemy import func
    type_counts = (
        db.session.query(Device.device_type, func.count(Device.id))
        .group_by(Device.device_type)
        .all()
    )

    # Latest bandwidth across all active devices
    total_up   = db.session.query(
        func.sum(DeviceBandwidth.rate_up_kbps)
    ).filter(
        DeviceBandwidth.timestamp >= datetime.now(timezone.utc) - timedelta(minutes=2)
    ).scalar() or 0

    total_down = db.session.query(
        func.sum(DeviceBandwidth.rate_down_kbps)
    ).filter(
        DeviceBandwidth.timestamp >= datetime.now(timezone.utc) - timedelta(minutes=2)
    ).scalar() or 0

    return jsonify({
        "total_devices":    total,
        "online_devices":   online,
        "offline_devices":  total - online,
        "unknown_devices":  unknown,
        "new_today":        new_today,
        "device_types":     {dtype: count for dtype, count in type_counts},
        "network_up_kbps":  round(float(total_up),   2),
        "network_down_kbps": round(float(total_down), 2),
        "timestamp":        _to_npt(datetime.now(timezone.utc)),
    })


# ── Internal helpers (also used by scanner task) ──────────────────────────────

def record_status_change(device: Device, new_status: str, session_id: str | None = None):
    """
    Record a status transition (online↔offline) for a device.

    - Closes the previous history record (fills duration_seconds)
    - Creates a new history record
    - Updates device uptime cache
    - Called by the background scanner task
    """
    now = datetime.now(timezone.utc)

    # Find the most recent open event (no duration yet)
    last = (
        DeviceHistory.query
        .filter_by(device_id=device.id)
        .order_by(DeviceHistory.timestamp.desc())
        .first()
    )

    # Close previous event with duration
    if last and last.duration_seconds is None:
        elapsed = (now - last.timestamp.replace(
            tzinfo=timezone.utc if last.timestamp.tzinfo is None else last.timestamp.tzinfo
        )).total_seconds()
        last.duration_seconds = int(elapsed)

        # Update device uptime cache
        if last.status == "online":
            device.total_online_seconds  = (device.total_online_seconds  or 0) + int(elapsed)
        else:
            device.total_offline_seconds = (device.total_offline_seconds or 0) + int(elapsed)

    # Create new history event
    event = DeviceHistory(
        device_id  = device.id,
        status     = new_status,
        ip_address = device.ip_address,
        timestamp  = now,
        session_id = session_id or str(uuid.uuid4()),
    )
    db.session.add(event)

    if new_status == "online":
        device.times_seen_count = (device.times_seen_count or 0) + 1

    db.session.commit()
    logger.info(f"[history] device {device.id} ({device.display_name}) → {new_status}")


def _to_npt(dt: datetime) -> str:
    from zoneinfo import ZoneInfo
    NPT = ZoneInfo("Asia/Kathmandu")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(NPT).isoformat()


def _format_duration(seconds: int | None) -> str | None:
    if seconds is None:
        return None
    if seconds < 60:
        return f"{seconds}s"
    minutes, sec = divmod(seconds, 60)
    hours, mins  = divmod(minutes, 60)
    if hours:
        return f"{hours}h {mins}m"
    return f"{mins}m {sec}s"


import uuid
import logging

logger = logging.getLogger(__name__)