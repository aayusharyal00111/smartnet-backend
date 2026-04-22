from app.models import Alert
from app.models import Device
from app.utils.auth import supabase_protected
from flask import Blueprint, request, jsonify
from app.models import Setting
from app.extensions import db
from app.utils.settings import set_setting, get_setting

settings_bp = Blueprint("settings", __name__, url_prefix="/api/settings")


@settings_bp.get("/")
# @supabase_protected
def get_all_settings():
    settings = Setting.query.all()

    result = {s.key: s.value for s in settings}

    return jsonify({
        "success": True,
        "data": result
    })


@settings_bp.post("/")
# @supabase_protected
def update_settings():
    data = request.json

    try:
        for key, value in data.items():
            set_setting(key, str(value))  # store everything as string

        return jsonify({
            "success": True,
            "message": "Settings updated successfully"
        })

    except Exception as e:
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500




@settings_bp.delete("/devices")
# @supabase_protected
def delete_all_devices():
    try:
        num_deleted = Device.query.delete()
        db.session.commit()

        return jsonify({
            "success": True,
            "message": f"Deleted {num_deleted} devices"
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500


@settings_bp.delete("/alerts")
# @supabase_protected
def delete_all_alerts():
    try:
        num_deleted = Alert.query.delete()
        db.session.commit()

        return jsonify({
            "success": True,
            "message": f"Deleted {num_deleted} alerts"
        })

    except Exception as e:
        db.session.rollback()
        return jsonify({
            "success": False,
            "error": str(e)
        }), 500