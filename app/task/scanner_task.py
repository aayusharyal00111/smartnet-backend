"""
Background scanner task — SmartNet Monitor.

Runs every SCAN_INTERVAL seconds. On each cycle:
  1. Scans the network (ARP)
  2. Upserts device records
  3. Records online/offline transitions with duration tracking
  4. Records bandwidth snapshots
  5. Marks devices offline if not seen for OFFLINE_THRESHOLD seconds

Designed to work with Supabase (Postgres) — all writes via SQLAlchemy.
Supabase Realtime automatically broadcasts the DB changes to the frontend.
"""

import logging
import os
import threading
import time
from datetime import datetime, timezone

from app.extensions import db
from app.models import Device, DeviceBandwidth, DeviceHistory
from app.modules.device_scanner import get_bandwidth_snapshot, scan_network
from app.api.device_routes import record_status_change

logger = logging.getLogger(__name__)

# ── Config ────────────────────────────────────────────────────────────────────
SCAN_INTERVAL     = int(os.getenv("SCAN_INTERVAL_SECONDS", 30))    # scan every 30s
OFFLINE_THRESHOLD = int(os.getenv("OFFLINE_THRESHOLD_SECONDS", 90)) # mark offline after 90s
NETWORK_CIDR      = os.getenv("NETWORK_CIDR", "192.168.1.0/24")


# ── Main scan cycle ───────────────────────────────────────────────────────────

def run_scan_cycle(app):
    """Single scan cycle — call inside app context."""
    with app.app_context():
        try:
            _do_scan_cycle()
        except Exception as e:
            logger.error(f"[scan-cycle] unhandled error: {e}", exc_info=True)


def _do_scan_cycle():
    now = datetime.now(timezone.utc)

    # 1. Scan network
    scanned = scan_network(NETWORK_CIDR)
    scanned_macs = {d["mac"] for d in scanned}

    # 2. Get bandwidth snapshot (delta since last cycle)
    bandwidth_by_ip = get_bandwidth_snapshot()

    # 3. Upsert each discovered device
    for raw in scanned:
        mac = raw["mac"]
        device = Device.query.filter_by(mac_address=mac).first()

        was_active = device.is_active if device else False

        if device is None:
            # New device — create it
            device = Device(
                mac_address  = mac,
                ip_address   = raw["ip"],
                hostname     = raw.get("hostname"),
                name         = raw.get("suggested_name"),
                device_type  = raw.get("device_type"),
                vendor       = raw.get("vendor"),
                is_active    = True,
                is_known     = False,
                first_seen   = now,
                last_seen    = now,
            )
            db.session.add(device)
            db.session.flush()  # get device.id before commit

            # Record first "online" event
            record_status_change(device, "online")
            logger.info(f"[scan] NEW device: {device.name} ({mac})")

        else:
            # Existing device — update fields
            device.ip_address  = raw["ip"]
            device.last_seen   = now

            # Upgrade name if we now have a better suggestion
            if not device.name or device.name == "Unknown Device":
                device.name        = raw.get("suggested_name")
                device.device_type = raw.get("device_type")
                device.vendor      = raw.get("vendor")

            # Came back online?
            if not was_active:
                device.is_active = True
                record_status_change(device, "online")
                logger.info(f"[scan] ONLINE: {device.display_name} ({mac})")

        # 4. Record bandwidth snapshot if data available
        bw = bandwidth_by_ip.get(raw["ip"])
        if bw and (bw["bytes_sent"] > 0 or bw["bytes_recv"] > 0):
            snap = DeviceBandwidth(
                device_id        = device.id,
                bytes_sent       = bw["bytes_sent"],
                bytes_recv       = bw["bytes_recv"],
                rate_up_kbps     = bw["rate_up_kbps"],
                rate_down_kbps   = bw["rate_down_kbps"],
                interval_seconds = bw["interval_seconds"],
                timestamp        = now,
            )
            db.session.add(snap)

            # Update device totals
            device.total_bytes_sent = (device.total_bytes_sent or 0) + bw["bytes_sent"]
            device.total_bytes_recv = (device.total_bytes_recv or 0) + bw["bytes_recv"]

    db.session.commit()

    # 5. Mark devices offline if not seen recently
    cutoff = datetime.fromtimestamp(
        now.timestamp() - OFFLINE_THRESHOLD, tz=timezone.utc
    )
    stale_devices = (
        Device.query
        .filter_by(is_active=True)
        .filter(Device.last_seen < cutoff)
        .all()
    )
    for device in stale_devices:
        if device.mac_address not in scanned_macs:
            device.is_active = False
            record_status_change(device, "offline")
            logger.info(f"[scan] OFFLINE: {device.display_name} ({device.mac_address})")

    db.session.commit()

    online_count = Device.query.filter_by(is_active=True).count()
    logger.info(
        f"[scan] cycle complete — {len(scanned)} seen, "
        f"{online_count} online, {len(stale_devices)} marked offline"
    )


# ── Background thread ─────────────────────────────────────────────────────────

def start_scanner(app):
    """
    Start the background scanner thread.
    Call this once from your app factory or run.py.

    Example in create_app():
        from app.tasks.scanner_task import start_scanner
        start_scanner(app)
    """
    def loop():
        logger.info(f"[scanner] starting — network={NETWORK_CIDR}, interval={SCAN_INTERVAL}s")
        while True:
            run_scan_cycle(app)
            time.sleep(SCAN_INTERVAL)

    thread = threading.Thread(target=loop, daemon=True, name="device-scanner")
    thread.start()
    logger.info("[scanner] background thread started")
    return thread