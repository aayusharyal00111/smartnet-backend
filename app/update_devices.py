"""
Scan network, update devices table, record history, bandwidth,
and broadcast real-time updates via WebSocket using Flask-SocketIO.
"""
import os
import uuid
from datetime import datetime, timezone
from dotenv import load_dotenv

from app.modules.device_scanner import scan_network, get_bandwidth_snapshot
from app.models import db, Device, DeviceHistory, DeviceBandwidth
from app.websocket_manager import broadcast  # Flask-SocketIO broadcast helper

load_dotenv()
NETWORK_CIDR = os.getenv("LOCAL_NETWORK") or "192.168.1.0/24"

print(f"\n==>Using network: {NETWORK_CIDR}\n")


def update_devices(network: str = NETWORK_CIDR):
    """
    Scan network, update Device table, record history/bandwidth,
    and broadcast real-time updates via WebSocket.
    """
    now = datetime.now(timezone.utc)
    devices = scan_network(network)
    bandwidth_snap = get_bandwidth_snapshot()  # snapshot for all devices
    seen_macs = set()

    for d in devices:
        mac = d["mac"]
        ip = d.get("ip")
        hostname = d.get("hostname")
        vendor = d.get("vendor")
        seen_macs.add(mac)

        existing = Device.query.filter_by(mac_address=mac).first()

        if existing:
            # Update existing device info
            existing.ip_address = ip
            existing.hostname = hostname
            existing.vendor = vendor
            existing.last_seen = now
            existing.times_seen_count += 1

            if not existing.name:
                existing.name = vendor

            if not existing.device_type:
                existing.device_type = hostname

            device_obj = existing 
        else:
            # Add new device
            device_obj = Device(
                mac_address=mac,
                ip_address=ip,
                hostname=hostname,
                vendor=vendor,
                name=vendor,
                device_type=hostname,
                first_seen=now,
                last_seen=now,
                times_seen_count=1,
            )
            db.session.add(device_obj)

        # --- Record online history ---
        _record_history(device_obj, is_online=True, now=now)

        # --- Record bandwidth snapshot ---
        _record_bandwidth(device_obj, bandwidth_snap)

        # --- Broadcast update via WebSocket ---
        try:
            broadcast({
                "type": "device_update",
                "device": device_obj.to_summary_dict()
            })
        except Exception as e:
            print(f"[update_devices] WebSocket broadcast failed: {e}")

    # --- Mark devices not seen as offline ---
    all_devices = Device.query.all()
    for device in all_devices:
        if device.mac_address not in seen_macs and device.is_active:
            _record_history(device, is_online=False, now=now)
            try:
                broadcast({
                    "type": "device_update",
                    "device": device.to_summary_dict()
                })
            except Exception as e:
                print(f"[update_devices] WebSocket broadcast failed: {e}")

    db.session.commit()
    print(f"[update_devices] {len(devices)} devices processed, offline devices updated.")


# ------------------- Helper functions -------------------

def _record_history(device: Device, is_online: bool, now: datetime):
    """Record online/offline transition for a device in DeviceHistory."""
    status = "online" if is_online else "offline"
    last_entry = device.history.order_by(DeviceHistory.timestamp.desc()).first()

    # Skip if status hasn't changed
    if last_entry and last_entry.status == status:
        return

    # Close previous entry
    if last_entry:
        last_entry.duration_seconds = int((now - last_entry.timestamp).total_seconds())
        if last_entry.session_id is None and last_entry.status == "online":
            last_entry.session_id = str(uuid.uuid4())

    # Add new history entry
    new_entry = DeviceHistory(
        device_id=device.id,
        status=status,
        ip_address=device.ip_address,
        timestamp=now,
        session_id=str(uuid.uuid4()) if status == "online" else None,
    )
    db.session.add(new_entry)

    # Update active flag
    device.is_active = is_online


def _record_bandwidth(device: Device, snapshot: dict):
    """Record a bandwidth snapshot for the device. Snapshot = output of get_bandwidth_snapshot()"""
    ip = device.ip_address
    if not ip or ip not in snapshot:
        return

    data = snapshot[ip]

    bw_entry = DeviceBandwidth(
        device_id=device.id,
        timestamp=datetime.now(timezone.utc),
        bytes_sent=data.get("bytes_sent", 0),
        bytes_recv=data.get("bytes_recv", 0),
        rate_up_kbps=data.get("rate_up_kbps", 0),
        rate_down_kbps=data.get("rate_down_kbps", 0),
        interval_seconds=data.get("interval_seconds", 30),
    )
    db.session.add(bw_entry)

    # Update cumulative totals
    device.total_bytes_sent += data.get("bytes_sent", 0)
    device.total_bytes_recv += data.get("bytes_recv", 0)

