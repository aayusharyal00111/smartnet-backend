# websocket_manager.py
from flask_socketio import SocketIO

# This will be imported by your main Flask app
socketio = SocketIO(
    cors_allowed_origins="*",
    async_mode="threading",   
    logger=True,             
    engineio_logger=True,
)
def broadcast(message: dict):
    """Send JSON message to all connected clients"""
    socketio.emit("device_update", message)