from datetime import datetime
from app.extensions import db
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timezone

from zoneinfo import ZoneInfo


# Nepal Time — UTC+05:45
NPT = ZoneInfo("Asia/Kathmandu")

def _to_npt(dt: datetime | None) -> str | None:
    """Convert a UTC datetime to NPT ISO string. Handles naive + aware datetimes."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(NPT).isoformat()



class NetworkMetric(db.Model):
    """Stores router status, latency and speed test results."""
    __tablename__ = "network_metrics"

    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    is_online = db.Column(db.Boolean, default=True)
    latency_ms = db.Column(db.Float, nullable=True)          # ping in ms
    download_mbps = db.Column(db.Float, nullable=True)       # from speed test
    upload_mbps = db.Column(db.Float, nullable=True)         # from speed test
    bandwidth_usage_mbps = db.Column(db.Float, nullable=True)  # current usage

    def to_dict(self):
        return {
            "id": self.id,
            "timestamp": _to_npt(self.timestamp),
            "timezone":    "Asia/Kathmandu",
            "is_online": self.is_online,
            "latency_ms": self.latency_ms,
            "download_mbps": self.download_mbps,
            "upload_mbps": self.upload_mbps,
            "bandwidth_usage_mbps": self.bandwidth_usage_mbps,
        }





class Device(db.Model):
    """Represents a device seen on the local network."""
    __tablename__ = "devices"
 
    id          = db.Column(db.Integer, primary_key=True)
    mac_address = db.Column(db.String(17), unique=True, nullable=False, index=True)
    ip_address  = db.Column(db.String(15),  nullable=True)
    hostname    = db.Column(db.String(128), nullable=True)
 
    # Identity
    name        = db.Column(db.String(128), nullable=True)   # e.g. "OnePlus 12", "Acer Laptop"
    device_type = db.Column(db.String(64),  nullable=True)   # phone, laptop, router, IoT …
    vendor      = db.Column(db.String(128), nullable=True)   # from MAC OUI lookup
    os_guess    = db.Column(db.String(64),  nullable=True)   # optional OS fingerprint
 
    # Trust
    is_known    = db.Column(db.Boolean, default=False)
    is_active   = db.Column(db.Boolean, default=False)
 
    # Timestamps (UTC in DB — converted to NPT on output)
    first_seen  = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    last_seen   = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
 
    # Lifetime bandwidth totals
    total_bytes_sent = db.Column(db.BigInteger, default=0)
    total_bytes_recv = db.Column(db.BigInteger, default=0)
 
    # Uptime cache (updated each time a history record is closed)
    total_online_seconds  = db.Column(db.Integer, default=0)
    total_offline_seconds = db.Column(db.Integer, default=0)
    times_seen_count      = db.Column(db.Integer, default=0)
 
    # Relationships
    history   = db.relationship("DeviceHistory",   backref="device", lazy="dynamic",
                                cascade="all, delete-orphan")
    bandwidth = db.relationship("DeviceBandwidth", backref="device", lazy="dynamic",
                                cascade="all, delete-orphan")
 
    # ------------------------------------------------------------------
    # Computed properties
    # ------------------------------------------------------------------
    @property
    def uptime_percent(self) -> float:
        total = self.total_online_seconds + self.total_offline_seconds
        if total == 0:
            return 0.0
        return round(self.total_online_seconds * 100.0 / total, 1)
 
    @property
    def total_sent_mb(self) -> float:
        return round(self.total_bytes_sent / 1_048_576, 2)
 
    @property
    def total_recv_mb(self) -> float:
        return round(self.total_bytes_recv / 1_048_576, 2)
 
    @property
    def display_name(self) -> str:
        """Best available human-readable name."""
        return self.name or self.hostname or self.vendor or self.mac_address
 
    def to_dict(self, include_latest_bandwidth: bool = False) -> dict:
        data = {
            "id":          self.id,
            "mac_address": self.mac_address,
            "ip_address":  self.ip_address,
            "hostname":    self.hostname,
 
            # Identity
            "name":        self.name,
            "display_name": self.display_name,
            "device_type": self.device_type,
            "vendor":      self.vendor,
            "os_guess":    self.os_guess,
 
            # Trust
            "is_known":    self.is_known,
            "is_active":   self.is_active,
 
            # Timestamps — all in NPT (Asia/Kathmandu, UTC+05:45)
            "first_seen":  _to_npt(self.first_seen),
            "last_seen":   _to_npt(self.last_seen),
            "timezone":    "Asia/Kathmandu",
 
            # Bandwidth totals
            "total_bytes_sent": self.total_bytes_sent,
            "total_bytes_recv": self.total_bytes_recv,
            "total_sent_mb":    self.total_sent_mb,
            "total_recv_mb":    self.total_recv_mb,
 
            # Uptime
            "uptime_percent":         self.uptime_percent,
            "total_online_seconds":   self.total_online_seconds,
            "total_offline_seconds":  self.total_offline_seconds,
            "times_seen_count":       self.times_seen_count,
        }
        return data
 
    def to_summary_dict(self) -> dict:
        """Lightweight version for list views (no heavy fields)."""
        return {
            "id":           self.id,
            "display_name": self.display_name,
            "ip_address":   self.ip_address,
            "mac_address":  self.mac_address,
            "device_type":  self.device_type,
            "vendor":       self.vendor,
            "is_known":     self.is_known,
            "is_active":    self.is_active,
            "last_seen":    _to_npt(self.last_seen),
            "uptime_percent": self.uptime_percent,
        }

class DeviceHistory(db.Model):
    """
    Records every online/offline transition for a device.
 
    duration_seconds: how long the device stayed in THIS status before
                the next event. Filled in when the NEXT event fires.
    """
    __tablename__ = "device_history"
 
    id         = db.Column(db.Integer, primary_key=True)
    device_id  = db.Column(db.Integer, db.ForeignKey("devices.id"), nullable=False)
 
    # Event data
    status     = db.Column(db.String(16))    # "online" | "offline"
    ip_address = db.Column(db.String(15),  nullable=True)
    timestamp  = db.Column(db.DateTime(timezone=True),
                        default=lambda: datetime.now(timezone.utc), index=True)
 
    # Filled on the NEXT status change — how long was device in THIS state
    duration_seconds = db.Column(db.Integer, nullable=True)
 
    # Groups the online→offline pair as one "session"
    session_id = db.Column(db.String(36), nullable=True)
 
    def to_dict(self) -> dict:
        return {
            "id":               self.id,
            "device_id":        self.device_id,
            "status":           self.status,
            "ip_address":       self.ip_address,
            "timestamp":        _to_npt(self.timestamp),
            "timezone":         "Asia/Kathmandu",
            "duration_seconds": self.duration_seconds,
            "duration_human":   _format_duration(self.duration_seconds),
            "session_id":       self.session_id,
        }

class DeviceBandwidth(db.Model):
    """
    Per-scan-cycle bandwidth snapshot.
 
    bytes_sent / bytes_recv = delta bytes in THIS interval (not cumulative).
    rate_up_kbps / rate_down_kbps = bytes / interval_seconds / 1024.
    """
    __tablename__ = "device_bandwidth"
 
    id        = db.Column(db.Integer, primary_key=True)
    device_id = db.Column(db.Integer, db.ForeignKey("devices.id"), nullable=False)
    timestamp = db.Column(db.DateTime(timezone=True),
                          default=lambda: datetime.now(timezone.utc), index=True)
 
    # Delta bytes for this interval
    bytes_sent = db.Column(db.BigInteger, default=0)
    bytes_recv = db.Column(db.BigInteger, default=0)
 
    # Rates
    rate_up_kbps   = db.Column(db.Numeric(10, 2), default=0)
    rate_down_kbps = db.Column(db.Numeric(10, 2), default=0)
 
    # Interval this snapshot covers
    interval_seconds = db.Column(db.Integer, default=30)
 
    def to_dict(self) -> dict:
        total_bytes = (self.bytes_sent or 0) + (self.bytes_recv or 0)
        return {
            "id":               self.id,
            "device_id":        self.device_id,
            "timestamp":        _to_npt(self.timestamp),
            "timezone":         "Asia/Kathmandu",
            "bytes_sent":       self.bytes_sent,
            "bytes_recv":       self.bytes_recv,
            "total_bytes":      total_bytes,
            "total_mb":         round(total_bytes / 1_048_576, 3),
            "rate_up_kbps":     float(self.rate_up_kbps or 0),
            "rate_down_kbps":   float(self.rate_down_kbps or 0),
            "interval_seconds": self.interval_seconds,
        }

# ── Helpers ──────────────────────────────────────────────────────────────────
 
def _format_duration(seconds: int | None) -> str | None:
    """Turn raw seconds into a human string like '2h 15m' or '45s'."""
    if seconds is None:
        return None
    if seconds < 60:
        return f"{seconds}s"
    minutes, sec = divmod(seconds, 60)
    hours, mins  = divmod(minutes, 60)
    if hours:
        return f"{hours}h {mins}m"
    return f"{mins}m {sec}s"


class AnomalyEvent(db.Model):
    """A detected anomaly (rule violation)."""
    __tablename__ = "anomaly_events"

    id = db.Column(db.Integer, primary_key=True)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    event_type = db.Column(db.String(64))   # e.g. "unknown_device", "high_bandwidth"
    severity = db.Column(db.String(16))     # "low" | "medium" | "high" | "critical"
    description = db.Column(db.Text)
    detail = db.Column(db.Text, nullable=True)   # JSON extra info
    is_resolved = db.Column(db.Boolean, default=False)

    alerts = db.relationship("Alert", backref="anomaly", lazy="dynamic",
                              cascade="all, delete-orphan")

    def to_dict(self):
        return {
            "id": self.id,
            "timestamp": _to_npt(self.timestamp),
            "timezone":    "Asia/Kathmandu",
            "event_type": self.event_type,
            "severity": self.severity,
            "description": self.description,
            "detail": self.detail,
            "is_resolved": self.is_resolved,
        }


class Alert(db.Model):
    """Notification record generated from an anomaly."""
    __tablename__ = "alerts"

    id = db.Column(db.Integer, primary_key=True)
    anomaly_id = db.Column(db.Integer, db.ForeignKey("anomaly_events.id"), nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), index=True)
    alert_type = db.Column(db.String(64))   # mirrors anomaly event_type
    severity = db.Column(db.String(16))
    message = db.Column(db.Text)
    is_read = db.Column(db.Boolean, default=False)
    email_sent = db.Column(db.Boolean, default=False)

    def to_dict(self):
        return {
            "id": self.id,
            "anomaly_id": self.anomaly_id,
            "timestamp": _to_npt(self.timestamp),
            "timezone":    "Asia/Kathmandu",
            "alert_type": self.alert_type,
            "severity": self.severity,
            "message": self.message,
            "is_read": self.is_read,
            "email_sent": self.email_sent,
        }


class User(db.Model):
    """Admin user who can log in to the dashboard."""
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(32), default="admin")   # admin | viewer
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    last_login = db.Column(db.DateTime, nullable=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def to_dict(self):
        return {
            "id": self.id,
            "email": self.email,
            "role": self.role,
            "is_active": self.is_active,
            "created_at": _to_npt(self.created_at),
            "last_login":_to_npt(self.last_login) or None,
        }


class TokenBlocklist(db.Model):
    """Stores revoked refresh tokens (for logout)."""
    __tablename__ = "token_blocklist"

    id = db.Column(db.Integer, primary_key=True)
    jti = db.Column(db.String(64), unique=True, nullable=False, index=True)
    revoked_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))




class Setting(db.Model):
    __tablename__ = "settings"

    id = db.Column(db.Integer, primary_key=True)
    key = db.Column(db.String(100), unique=True, nullable=False)
    value = db.Column(db.String(255), nullable=False)

    def __repr__(self):
        return f"<Setting {self.key}={self.value}>"