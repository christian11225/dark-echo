"""
Dark Echo — e-mail sending (SMTP).
Settings are stored in the DB `settings` table (managed via the admin panel),
with environment variables as fallback. Never committed to git.
"""

import os
import smtplib
import logging
from email.message import EmailMessage

from . import database as db

log = logging.getLogger("dark-echo.emailer")


def smtp_config() -> dict:
    """SMTP settings from DB (admin panel); env vars as fallback."""
    return {
        "host": db.get_setting("smtp_host") or os.environ.get("SMTP_HOST", ""),
        "port": int(db.get_setting("smtp_port") or os.environ.get("SMTP_PORT", "587")),
        "user": db.get_setting("smtp_user") or os.environ.get("SMTP_USER", ""),
        "pass": db.get_setting("smtp_pass") or os.environ.get("SMTP_PASS", ""),
        "from": db.get_setting("smtp_from") or os.environ.get("SMTP_FROM", "dark-echo@localhost"),
    }


def is_configured() -> bool:
    cfg = smtp_config()
    return bool(cfg["host"])


def send_email(to: str, subject: str, body: str) -> tuple[bool, str]:
    """Send an email. Returns (ok, message)."""
    cfg = smtp_config()
    if not cfg["host"]:
        return False, "SMTP is not configured."
    if not to:
        return False, "No recipient address."
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = cfg["from"]
    msg["To"] = to
    msg.set_content(body)
    try:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=15) as s:
            s.starttls()
            if cfg["user"]:
                s.login(cfg["user"], cfg["pass"])
            s.send_message(msg)
        return True, f"Sent to {to}"
    except Exception as exc:
        log.error("SMTP send failed: %s", exc)
        return False, f"{type(exc).__name__}: {exc}"


def test_connection() -> tuple[bool, str]:
    """Try connect + login + send a test mail to the configured from address."""
    cfg = smtp_config()
    if not cfg["host"]:
        return False, "No SMTP host configured."
    try:
        with smtplib.SMTP(cfg["host"], cfg["port"], timeout=15) as s:
            s.starttls()
            if cfg["user"]:
                s.login(cfg["user"], cfg["pass"])
            msg = EmailMessage()
            msg["Subject"] = "[Dark Echo] SMTP test"
            msg["From"] = cfg["from"]
            msg["To"] = cfg["user"] or cfg["from"]
            msg.set_content("This is a test message from Dark Echo. SMTP works!")
            s.send_message(msg)
        return True, f"Connected to {cfg['host']}:{cfg['port']} and sent a test mail."
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
