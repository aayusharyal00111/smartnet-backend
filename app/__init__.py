"""
Application factory for Network Monitor.
"""

import logging
from flask import Flask, jsonify
from config.config import Config
from app.extensions import db, scheduler, cors, jwt

from app.websocket_manager import socketio


def create_app(config_class=Config):
    app = Flask(__name__)
    app.config.from_object(config_class)

    # ── Extensions ────────────────────────────────────────────────────────────
    db.init_app(app)
    cors.init_app(app, resources={r"/api/*": {"origins": "*"}})
    jwt.init_app(app)  
    socketio.init_app(app, cors_allowed_origins="*")


    # ── Database ──────────────────────────────────────────────────────────────
    with app.app_context():
        from app import models   # noqa – register models with SQLAlchemy
        db.create_all()
        

    
    # ── Blueprints ────────────────────────────────────────────────────────────
    from app.api.auth_routes import auth_bp 
    from app.api.network_routes import network_bp
    from app.api.device_routes import devices_bp
    from app.api.alert_routes import alerts_bp
    from app.api.analytics_routes import analytics_bp
    from app.api.dashboard_routes import dashboard_bp
    from app.api.setting_routes import settings_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(network_bp)
    app.register_blueprint(devices_bp)
    app.register_blueprint(alerts_bp)
    app.register_blueprint(analytics_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(settings_bp)

    # ── Scheduler ─────────────────────────────────────────────────────────────
    if not scheduler.running:
        from app.modules.scheduler_jobs import register_jobs
        register_jobs(scheduler, app)
        scheduler.init_app(app)
        scheduler.start()

    # ── Health check ─────────────────────────────────────────────────────────
    @app.get("/health")
    def health():
        return jsonify({"status": "ok"})


    @app.get("/api")
    def api_index():
        return jsonify({
            "name": "Network Monitor API",
            "version": "1.0.0",
            "endpoints": {
                "dashboard":        "/api/dashboard/",
                "dashboard_health": "/api/dashboard/health",
                "network":          "/api/network/",
                "devices":          "/api/devices/",
                "alerts":           "/api/alerts/",
                "analytics":        "/api/analytics/",
            }
        })

    # ── Error handlers ────────────────────────────────────────────────────────
    @app.errorhandler(404)
    def not_found(e):
        return jsonify({"error": "Not found"}), 404

    @app.errorhandler(500)
    def server_error(e):
        return jsonify({"error": "Internal server error"}), 500

    # ── Logging ───────────────────────────────────────────────────────────────
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    return app


