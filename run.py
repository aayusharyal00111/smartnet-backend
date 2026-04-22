"""
Entry point – run with:  python run.py
Or via Flask CLI:        flask run
"""
from app.websocket_manager import socketio
from app import create_app

from run_scanner import start_background_scanner
from app.websocket_event import start_background_updater

app = create_app()


def seed_settings():
    from app.models import Setting
    from app.extensions import db

    print("\n adding default settings \n")
    

    defaults = {
        "bandwidth_threshold": "80",
        "latency_threshold": "200", 
        "update_interval": "5", #not using
        "alerts_enabled": "true",  
        "alert_type": "all", #not using
        "send_email": "true", 
        "email_address": "aayusharyal00111@gmail.com", 
    }

    for key, value in defaults.items():
        exists = Setting.query.filter_by(key=key).first()
        if not exists:
            db.session.add(Setting(key=key, value=value))

    db.session.commit()

    all_settings = Setting.query.all()
    print("\n--- SETTINGS IN DB ---")
    for s in all_settings:
        print(f"{s.key} = {s.value}")




with app.app_context():
    # seed_settings()

    start_background_scanner(app)  
    start_background_updater(app=app)

    print("All background services started successfully")





@app.get("/")
def root_data():
    return {
        'success': True, 
        "message": "SmartNet Monitor API working successfully.",
        "services": {
            "websocket": "running",
            "scanner": "running",
            "updater": "running"
        }
    }



if __name__ == "__main__":
    # app.run(host="0.0.0.0", port=5000, debug=False)
    socketio.run(
        app, 
        host="0.0.0.0", 
        port=5000, 
        debug=False,
        allow_unsafe_werkzeug=True  # Required for background threads
    )





