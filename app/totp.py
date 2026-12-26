"""
Dark Echo — TOTP (2FA) helpers.
Uses pyotp for code generation/verification and qrcode for QR provisioning.
Replay protection: the last used time-step is stored per user.
"""

import io
import base64
import logging

import pyotp
import qrcode
import qrcode.image.svg

from . import database as db

log = logging.getLogger("dark-echo.totp")

ISSUER = "Dark Echo"


def generate_secret() -> str:
    return pyotp.random_base32()


def provisioning_uri(username: str, secret: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=username, issuer_name=ISSUER)


def qr_code_data_uri(username: str, secret: str) -> str:
    """Return a data: URI with an SVG QR code for the provisioning URI."""
    uri = provisioning_uri(username, secret)
    img = qrcode.make(uri, image_factory=qrcode.image.svg.SvgPathImage)
    buf = io.BytesIO()
    img.save(buf)
    b64 = base64.b64encode(buf.getvalue()).decode()
    return f"data:image/svg+xml;base64,{b64}"


def verify_code(user: dict, code: str) -> bool:
    """Verify a TOTP code with replay protection (rejects reused time-steps)."""
    import time
    secret = user.get("totp_secret", "")
    if not secret or not user.get("totp_enabled"):
        return False
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit():
        return False
    totp = pyotp.TOTP(secret)
    if not totp.verify(code, valid_window=1):
        return False
    # Find which time-step matched (window is -1, 0, +1) for replay protection.
    current = int(time.time() // 30)
    matched_step = current
    for offset in (-1, 0, 1):
        s = current + offset
        if totp.at(s * 30) == code:
            matched_step = s
            break
    if matched_step <= user.get("last_totp_step", -1):
        log.warning("TOTP replay attempt for user %s", user.get("username"))
        return False
    db.update_totp_step(user["id"], matched_step)
    return True


def verify_fresh_secret(secret: str, code: str) -> bool:
    """Verify a code against a not-yet-enabled secret (during setup)."""
    code = (code or "").strip().replace(" ", "")
    if not code.isdigit():
        return False
    return pyotp.TOTP(secret).verify(code, valid_window=1)
