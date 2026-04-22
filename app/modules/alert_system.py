"""
Alert System – generates Alert records and sends email notifications.
"""

from app.helper.unread_alert_count import emit_alert_update
import smtplib
import logging
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime
from app.utils.settings import get_setting, get_bool_setting

logger = logging.getLogger(__name__)


def send_email(subject: str, body: str, config: dict) -> bool:
    """Send an email alert via SMTP. Returns True on success."""
    host = config.get("SMTP_HOST", "")
    port = config.get("SMTP_PORT", 587)
    username = config.get("SMTP_USERNAME", "")
    password = config.get("SMTP_PASSWORD", "")
    # to_addr = config.get("ALERT_EMAIL_TO", "")
    to_addr = get_setting("email_address", "")

    if not all([host, username, password, to_addr]):
        logger.warning("Email config incomplete – skipping email send.")
        return False

    try:
        msg = MIMEMultipart("alternative")
        msg["Subject"] = subject
        msg["From"] = username
        msg["To"] = to_addr
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP(host, port, timeout=10) as server:
            server.ehlo()
            server.starttls()
            server.login(username, password)
            server.sendmail(username, to_addr, msg.as_string())

        logger.info(f"Email alert sent: {subject}")
        return True
    except Exception as e:
        logger.error(f"Failed to send email: {e}")
        return False


def create_alert(anomaly, config: dict) -> object:
    """
    Create an Alert record from an AnomalyEvent and send email.
    Returns the saved Alert.
    """
    from app.models import Alert
    from app.extensions import db

    message = f"[{anomaly.severity.upper()}] {anomaly.description}"

    if not get_bool_setting("alerts_enabled"):
        return None

    alert = Alert(
        anomaly_id=anomaly.id,
        alert_type=anomaly.event_type,
        severity=anomaly.severity,
        message=message,
    )

    sent = False
    # Try to send email
    if get_bool_setting("send_email", True):
        subject = f"Network Alert: {anomaly.event_type.replace('_', ' ').title()}"
        sent = send_email(subject, message, config)
    
    alert.email_sent = sent

    db.session.add(alert)
    db.session.commit()
    #alert
    emit_alert_update()
    logger.info(f"Alert created: {alert.alert_type} (email_sent={sent})")
    return alert
