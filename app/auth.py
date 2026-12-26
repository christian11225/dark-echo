"""
Dark Echo — authentication helpers.
Password verification is in database.py; here we add Cloudflare Turnstile
verification and request-auth dependencies for FastAPI.
"""

import os
import urllib.request
import urllib.parse
import json
import logging

log = logging.getLogger("dark-echo.auth")

TURNSTILE_SECRET = os.environ.get("TURNSTILE_SECRET", "")
TURNSTILE_SITEKEY = os.environ.get("TURNSTILE_SITEKEY", "")
TURNSTILE_VERIFY_URL = "https://challenges.cloudflare.com/turnstile/v0/siteverify"
TURNSTILE_ENABLED = bool(TURNSTILE_SECRET)


def verify_turnstile(token: str, remote_ip: str = "") -> bool:
    """Verify a Turnstile widget response with Cloudflare's siteverify API."""
    if not TURNSTILE_ENABLED:
        # No secret configured: don't block logins, but log it.
        log.warning("TURNSTILE_SECRET not set — skipping Turnstile verification.")
        return True
    if not token:
        return False
    data = urllib.parse.urlencode({
        "secret": TURNSTILE_SECRET,
        "response": token,
        "remoteip": remote_ip,
    }).encode()
    try:
        req = urllib.request.Request(TURNSTILE_VERIFY_URL, data=data, method="POST")
        with urllib.request.urlopen(req, timeout=10) as resp:
            result = json.loads(resp.read().decode())
        return bool(result.get("success"))
    except Exception as exc:  # network hiccup: fail closed
        log.error("Turnstile verification failed: %s", exc)
        return False
