"""
Alert API endpoints.

GET   /api/alerts/          – all alerts (paginated)
GET   /api/alerts/recent    – last N alerts
GET   /api/alerts/unread    – unread alerts
PATCH /api/alerts/<id>/read – mark alert as read
PATCH /api/alerts/read-all  – mark all alerts as read
"""

from app.helper.unread_alert_count import emit_alert_update
from flask import Blueprint, jsonify, request
from app.extensions import db
from app.models import Alert
from app.utils.auth import supabase_protected

alerts_bp = Blueprint("alerts", __name__, url_prefix="/api/alerts")


@alerts_bp.get("/")
# @supabase_protected
def list_alerts():
    """Paginated list of all alerts."""
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)
    severity = request.args.get("severity")

    query = Alert.query
    if severity:
        query = query.filter_by(severity=severity)

    pagination = query.order_by(Alert.timestamp.desc()).paginate(
        page=page, per_page=per_page, error_out=False
    )
    return jsonify({
        "total": pagination.total,
        "page": pagination.page,
        "per_page": pagination.per_page,
        "pages": pagination.pages,
        "data": [a.to_dict() for a in pagination.items],
    })


@alerts_bp.get("/recent")
@supabase_protected
def recent_alerts():
    """Return the most recent N alerts."""
    limit = request.args.get("limit", 20, type=int)
    alerts = Alert.query.order_by(Alert.timestamp.desc()).limit(limit).all()
    return jsonify([a.to_dict() for a in alerts])


@alerts_bp.get("/unread")
# @supabase_protected
def unread_alerts():
    """Return all unread alerts."""
    alerts = Alert.query.filter_by(is_read=False).order_by(Alert.timestamp.desc()).all()
    return jsonify([a.to_dict() for a in alerts])


@alerts_bp.patch("/<int:alert_id>/read")
# @supabase_protected
def mark_read(alert_id):
    """Mark a single alert as read."""
    alert = db.get_or_404(Alert, alert_id)
    alert.is_read = True
    db.session.commit()
    emit_alert_update()
    return jsonify({"message": "Alert marked as read", "alert": alert.to_dict()})


@alerts_bp.patch("/read-all")
# @supabase_protected
def mark_all_read():
    """Mark all unread alerts as read."""
    updated = Alert.query.filter_by(is_read=False).update({"is_read": True})
    db.session.commit()
    emit_alert_update()
    return jsonify({"message": f"{updated} alerts marked as read"})
