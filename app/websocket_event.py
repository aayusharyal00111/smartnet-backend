# app/websocket_event.py
import threading
import time
import logging
from app.websocket_manager import socketio


logger = logging.getLogger(__name__)

def start_background_updater(app):
    """Start WebSocket updater in background with app context"""
    print("\n===>Started background scanner \n")
    def updater_loop():
        """Background thread that pushes full dashboard updates every 5s."""
        with app.app_context():
            print("===>Background updater started with app context")
            while True:
                try:
                    data = get_dashboard_data()
                    print(f"\n  ==>Socket emitting \n")
                    socketio.emit('dashboard_update', data)
                    time.sleep(5)  # Full dashboard refresh every 5 seconds
                except Exception as e:
                    logger.error(f"\n==[x]=> Background updater error: {e}\n")
                    time.sleep(5)

    # Start the updater thread
    thread = threading.Thread(target=updater_loop, daemon=True)
    thread.start()
    print("\n===>Background updater thread started\n")
    return thread



def get_dashboard_data():
    """Fetch current dashboard data with proper context"""
    from app.models import NetworkMetric, Device, Alert
    
    try:
        # Get latest network metrics
        latest = NetworkMetric.query.order_by(NetworkMetric.timestamp.desc()).first()

        # if upload and download value is null in above latest value then using the last not null values instead
        if latest and (latest.download_mbps is None or latest.upload_mbps is None):
            last_valid = NetworkMetric.query.filter(
                (NetworkMetric.download_mbps != None) & (NetworkMetric.upload_mbps != None)
            ).order_by(NetworkMetric.timestamp.desc()).first()
            if last_valid:
                latest.download_mbps = last_valid.download_mbps
                latest.upload_mbps = last_valid.upload_mbps

        
        # Get device counts
        total_devices = Device.query.count()
        active_devices = Device.query.filter_by(is_active=True).count()
        unknown_devices = Device.query.filter_by(is_known=False).count()
        
        # Get alerts
        unread_alerts = Alert.query.filter_by(is_read=False).count()
        critical_alerts = Alert.query.filter_by(severity='critical').count()
        recent_alerts = Alert.query.filter_by(is_read=False).order_by(Alert.timestamp.desc()).limit(5).all()
        
        # Get active devices list
        recent_devices = Device.query.filter_by(is_active=True).order_by(Device.last_seen.desc()).limit(10).all()
        
        from datetime import datetime

        is_router_online  =  True if latest and (latest.download_mbps is not None or latest.latency_ms is not None) else False
        
        return {
            'timestamp': datetime.utcnow().isoformat(),
            'network': {
                'is_online': is_router_online,
                'latency_ms': latest.latency_ms if latest else None,
                'bandwidth_usage_mbps': latest.bandwidth_usage_mbps if latest else None,
                'download_mbps': latest.download_mbps if latest else None,
                'upload_mbps': latest.upload_mbps if latest else None,
            },
            'devices': {
                'total': total_devices,
                'active': active_devices,
                'unknown': unknown_devices,
                'recent': [d.to_summary_dict() for d in recent_devices]
            },
            'alerts': {
                'unread': unread_alerts,
                'critical': critical_alerts,
                'recent': [{
                    'id': a.id,
                    'message': a.message,
                    'severity': a.severity,
                    'timestamp': a.timestamp.isoformat()
                } for a in recent_alerts]
            }
        }
    except Exception as e:
        logger.error(f"Error fetching dashboard data: {e}")
        
        return {}