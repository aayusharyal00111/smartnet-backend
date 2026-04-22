import os
from dotenv import load_dotenv

load_dotenv()


class Config:
    SECRET_KEY = os.getenv("SECRET_KEY", "dev-secret-key")
    SQLALCHEMY_DATABASE_URI = os.getenv("DATABASE_URL", "sqlite:///network_monitor.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Network settings
    ROUTER_IP = os.getenv("ROUTER_IP", "192.168.1.254")
    LOCAL_NETWORK = os.getenv("LOCAL_NETWORK", "192.168.1.0/24")

    # Scheduler intervals (seconds)
    ROUTER_CHECK_INTERVAL = int(os.getenv("ROUTER_CHECK_INTERVAL", 30))
    DEVICE_SCAN_INTERVAL = int(os.getenv("DEVICE_SCAN_INTERVAL", 60))
    SPEED_TEST_INTERVAL = int(os.getenv("SPEED_TEST_INTERVAL", 180))

    # Thresholds
    BANDWIDTH_THRESHOLD_MBPS = float(os.getenv("BANDWIDTH_THRESHOLD_MBPS", 80))
    LATENCY_THRESHOLD_MS = float(os.getenv("LATENCY_THRESHOLD_MS", 200))

    # Email (SMTP)
    SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
    SMTP_PORT = int(os.getenv("SMTP_PORT", 587))
    SMTP_USERNAME = os.getenv("SMTP_USERNAME", "")
    SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
    ALERT_EMAIL_TO = os.getenv("ALERT_EMAIL_TO", "")

    # APScheduler
    SCHEDULER_API_ENABLED = False
    SCHEDULER_TIMEZONE = "UTC"


    # Authentication
    JWT_SECRET_KEY = os.getenv("JWT_SECRET_KEY", "")
    JWT_REFRESH_TOKEN_EXPIRES = 604800    # 7 days in seconds



    # bandwidth track
    # Windows: "Ethernet" or "Wi-Fi"
    # Linux: "eth0", "wlan0", etc.
    NETWORK_INTERFACE = os.getenv("NETWORK_INTERFACE", None)