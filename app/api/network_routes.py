"""
Network API endpoints.

GET /api/network/status          – current router status
GET /api/network/speed           – latest speed test result
GET /api/network/bandwidth       – bandwidth usage history
GET /api/network/history         – all metrics (paginated)
"""

from flask import Blueprint, jsonify, request
from app.extensions import db
from app.models import NetworkMetric
from app.utils.auth import supabase_protected

network_bp = Blueprint("network", __name__, url_prefix="/api/network")


@network_bp.get("/status")
# @supabase_protected
def current_status():
    """Return the most recent network metric."""
    metric = NetworkMetric.query.order_by(NetworkMetric.timestamp.desc()).first()
    if not metric:
        return jsonify({"online": None, "message": "No data yet"}), 200
    return jsonify(metric.to_dict())


@network_bp.get("/speed")
# @supabase_protected
def latest_speed():
    """Return the most recent row that has speed test data."""
    metric = (
        NetworkMetric.query
        .filter(NetworkMetric.download_mbps.isnot(None))
        .order_by(NetworkMetric.timestamp.desc())
        .first()
    )
    if not metric:
        return jsonify({"message": "No speed test data available"}), 200
    return jsonify(metric.to_dict())


@network_bp.get("/bandwidth")
# @supabase_protected
def bandwidth_history():
    """Return bandwidth usage over time (default last 100 readings)."""
    limit = request.args.get("limit", 100, type=int)
    rows = (
        NetworkMetric.query
        .filter(NetworkMetric.bandwidth_usage_mbps.isnot(None))
        .order_by(NetworkMetric.timestamp.desc())
        .limit(limit)
        .all()
    )
    return jsonify([r.to_dict() for r in rows])


@network_bp.get("/history")
# @supabase_protected
def metrics_history():
    """Return paginated network metrics."""
    page = request.args.get("page", 1, type=int)
    per_page = request.args.get("per_page", 50, type=int)
    pagination = (
        NetworkMetric.query
        .order_by(NetworkMetric.timestamp.desc())
        .paginate(page=page, per_page=per_page, error_out=False)
    )
    return jsonify({
        "total": pagination.total,
        "page": pagination.page,
        "per_page": pagination.per_page,
        "pages": pagination.pages,
        "data": [m.to_dict() for m in pagination.items],
    })
