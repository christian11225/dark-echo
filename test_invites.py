#!/usr/bin/env python3
"""Dark Echo — invite (one-time registration link) tests."""
import sys, os
sys.path.insert(0, ".")
os.environ["DARKECHO_DB"] = "/tmp/test_invites.db"
os.environ["TURNSTILE_SECRET"] = ""
os.environ["COOKIE_SECURE"] = "0"
if os.path.exists("/tmp/test_invites.db"):
    os.remove("/tmp/test_invites.db")

from fastapi.testclient import TestClient
from app.main import app
from app import database as db
from app import totp as totp_mod
import pyotp

passed = failed = 0
def check(name, cond):
    global passed, failed
    if cond:
        passed += 1; print(f"  ✓ {name}")
    else:
        failed += 1; print(f"  ✗ FAIL: {name}")

with TestClient(app) as c:
    db.create_user("admin1", "adminpass123", is_admin=True)

    print("== admin login ==")
    r = c.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    check("admin login", r.status_code == 200)

    print("== create invite ==")
    r = c.post("/api/admin/invites", json={"is_admin": False})
    check("create invite ok", r.status_code == 200)
    data = r.json()
    token = data["token"]
    check("returns token", bool(token))
    check("returns url with token", "/invite?token=" in data.get("url", ""))

    print("== invite info (public) ==")
    c.post("/api/logout")
    r = c.get(f"/api/invite/info?token={token}")
    check("info valid", r.status_code == 200 and r.json().get("valid") is True)
    check("info gives totp secret", len(r.json().get("totp_secret", "")) > 10)
    check("info gives qr", r.json().get("qr_data_uri", "").startswith("data:image"))
    secret = r.json()["totp_secret"]

    r = c.get("/api/invite/info?token=wrongtoken")
    check("wrong token rejected", r.status_code == 400)

    print("== invite page ==")
    r = c.get(f"/invite?token={token}")
    check("invite page serves", r.status_code == 200 and b"JOIN DARK ECHO" in r.content)

    print("== accept: register without 2FA ==")
    r = c.post("/api/invite/accept", json={
        "token": token, "username": "newplayer", "password": "theirpass123",
        "email": "new@example.com", "enable_totp": False,
    })
    check("register ok", r.status_code == 200 and r.json().get("ok"))
    u = db.get_user_by_username("newplayer")
    check("user created", u is not None)
    check("email saved", u["email"] == "new@example.com")
    check("2FA off by default", u["totp_enabled"] == 0)
    check("no forced setup", u["must_change_password"] == 0 and u["must_setup_totp"] == 0)
    # logged in via cookie -> game API accessible
    r = c.get("/api/state")
    check("logged in after register", r.status_code == 200)

    print("== invite is one-time ==")
    c.post("/api/logout")
    r = c.post("/api/invite/accept", json={
        "token": token, "username": "seconduser", "password": "theirpass123",
        "email": "second@example.com", "enable_totp": False,
    })
    check("reusing invite rejected", r.status_code == 400)
    r = c.get(f"/api/invite/info?token={token}")
    check("used invite no longer valid", r.status_code == 400)

    print("== accept: register WITH 2FA ==")
    # admin creates a new invite
    c.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    r = c.post("/api/admin/invites", json={"is_admin": False})
    token2 = r.json()["token"]
    c.post("/api/logout")
    r = c.get(f"/api/invite/info?token={token2}")
    secret2 = r.json()["totp_secret"]
    code = pyotp.TOTP(secret2).now()
    r = c.post("/api/invite/accept", json={
        "token": token2, "username": "secureplayer", "password": "theirpass123",
        "email": "secure@example.com", "enable_totp": True,
        "totp_secret": secret2, "totp_code": code,
    })
    check("register with 2FA ok", r.status_code == 200 and r.json().get("ok"))
    u2 = db.get_user_by_username("secureplayer")
    check("2FA enabled", u2["totp_enabled"] == 1)
    check("2FA secret saved", u2["totp_secret"] == secret2)

    print("== accept: 2FA with wrong code rejected ==")
    c.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    r = c.post("/api/admin/invites", json={})
    token3 = r.json()["token"]
    c.post("/api/logout")
    r = c.get(f"/api/invite/info?token={token3}")
    secret3 = r.json()["totp_secret"]
    r = c.post("/api/invite/accept", json={
        "token": token3, "username": "badcode", "password": "theirpass123",
        "email": "bad@example.com", "enable_totp": True,
        "totp_secret": secret3, "totp_code": "000000",
    })
    check("wrong 2FA code rejected", r.status_code == 400)
    check("user not created on bad code", db.get_user_by_username("badcode") is None)

    print("== validation ==")
    c.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    r = c.post("/api/admin/invites", json={})
    token4 = r.json()["token"]
    c.post("/api/logout")
    # short username
    r = c.post("/api/invite/accept", json={"token": token4, "username": "ab", "password": "theirpass123", "email": "a@b.co"})
    check("short username rejected", r.status_code == 400)
    # bad email
    r = c.post("/api/invite/accept", json={"token": token4, "username": "goodname", "password": "theirpass123", "email": "notanemail"})
    check("bad email rejected", r.status_code == 400)
    # short password
    r = c.post("/api/invite/accept", json={"token": token4, "username": "goodname", "password": "short", "email": "a@b.co"})
    check("short password rejected", r.status_code == 400)
    # duplicate username
    r = c.post("/api/invite/accept", json={"token": token4, "username": "newplayer", "password": "theirpass123", "email": "other@example.com"})
    check("duplicate username rejected", r.status_code == 409)

    print("== admin: list & revoke ==")
    c.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    r = c.get("/api/admin/invites")
    check("list invites", r.status_code == 200 and len(r.json()["invites"]) >= 1)
    # revoke the still-valid token4
    r = c.post(f"/api/admin/invites/{token4}/revoke")
    check("revoke ok", r.status_code == 200)
    c.post("/api/logout")
    r = c.get(f"/api/invite/info?token={token4}")
    check("revoked invite invalid", r.status_code == 400)

    print("== non-admin cannot create invites ==")
    c.post("/api/login", json={"username": "newplayer", "password": "theirpass123"})
    r = c.post("/api/admin/invites", json={})
    check("non-admin forbidden", r.status_code == 403)

print()
print("=" * 40)
print(f"PASSED: {passed}  FAILED: {failed}")
sys.exit(1 if failed else 0)
