
from app.websocket_manager import socketio
from app.models import Alert

def get_unread_alert_count():
    """Get the count of unread alerts"""
    unread_alerts = Alert.query.filter_by(is_read=False).count()

    if unread_alerts > 0:
        return unread_alerts
    else:
        return 0

    


def emit_alert_update():
    unread = get_unread_alert_count()

    socketio.emit("alert_update", {
        "unread": unread
    })
