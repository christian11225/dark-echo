#!/usr/bin/env python3
"""Dark Echo — auth flow integration test (TOTP, setup, forgot/reset, admin)."""
import sys, os, time
sys.path.insert(0, ".")
os.environ["DARKECHO_DB"] = "/tmp/test_auth_flow.db"
os.environ["TURNSTILE_SECRET"] = ""   # disable turnstile for tests
os.environ["COOKIE_SECURE"] = "0"     # test client uses http://testserver
if os.path.exists("/tmp/test_auth_flow.db"):
    os.remove("/tmp/test_auth_flow.db")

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
    print("== bootstrap ==")
    # No users yet and no admin env -> login should fail
    r = c.post("/api/login", json={"username": "x", "password": "y"})
    check("login with no users fails", r.status_code == 401)

    # Create an admin directly in DB (simulates env bootstrap)
    db.create_user("admin1", "adminpass123", is_admin=True)
    # Create a player with must_change_password (simulates admin panel creation)
    db.create_user("player1", "temppass123", must_change_password=True)

    print("== landing & pages ==")
    r = c.get("/")
    check("GET / serves landing page", r.status_code == 200 and b"DARK ECHO" in r.content)
    check("landing mentions it is a game", b"browser game" in r.content.lower() or b"RPG" in r.content)
    check("landing has tagline", b"identify yourself" in r.content)
    r = c.get("/login")
    check("GET /login ok", r.status_code == 200)
    r = c.get("/forgot")
    check("GET /forgot ok", r.status_code == 200)
    r = c.get("/reset?token=abc")
    check("GET /reset ok", r.status_code == 200)

    print("== login: player must setup ==")
    r = c.post("/api/login", json={"username": "player1", "password": "temppass123"})
    check("login ok", r.status_code == 200)
    check("setup_required flag", r.json().get("setup_required") is True)
    # session cookie is set; game API must be blocked
    r = c.get("/api/state")
    check("game API blocked before setup", r.status_code == 403)
    check("X-Setup-Required header", r.headers.get("X-Setup-Required") == "1")
    r = c.get("/game", follow_redirects=False)
    check("GET /game redirects to /setup",
          r.status_code in (302, 303, 307) and r.headers.get("location", "").endswith("/setup"))

    print("== setup flow ==")
    r = c.get("/api/setup/info")
    check("setup info ok", r.status_code == 200)
    info = r.json()
    check("has qr data uri", info["qr_data_uri"].startswith("data:image/svg"))
    check("has totp secret", len(info["totp_secret"]) > 10)
    secret = info["totp_secret"]

    # wrong totp code
    r = c.post("/api/setup", json={"new_password": "newpass456", "email": "p1@example.com", "totp_code": "000000"})
    check("setup with wrong totp fails", r.status_code == 400)

    # correct totp code
    code = pyotp.TOTP(secret).now()
    r = c.post("/api/setup", json={"new_password": "newpass456", "email": "p1@example.com", "totp_code": code})
    check("setup completes", r.status_code == 200)

    # now game API works, and /api/setup/info is locked out (cannot wipe active 2FA)
    r = c.get("/api/state")
    check("game API works after setup", r.status_code == 200)
    r = c.get("/api/setup/info")
    check("setup info blocked after setup", r.status_code == 403)
    check("totp still enabled after setup/info attempt", db.get_user_by_username("player1")["totp_enabled"] == 1)
    # forged inline enemy must be rejected
    r = c.post("/api/hack/start", json={
        "target_id": "forged_enemy",
        "enemy": {"id": "forged_enemy", "name": "Cheat", "firewall": 1, "turn_limit": 99,
                  "trace_rate": 0, "loot": {"credits": 999999999, "data": 0, "xp": 0, "rep": 0}},
    })
    check("forged client enemy rejected", r.json().get("ok") is False)

    # old password no longer works, new one does
    c.post("/api/logout")
    r = c.post("/api/login", json={"username": "player1", "password": "temppass123"})
    check("old password rejected", r.status_code == 401)
    # new password + TOTP required
    r = c.post("/api/login", json={"username": "player1", "password": "newpass456"})
    check("login returns totp_required", r.json().get("totp_required") is True)
    # wrong totp
    r = c.post("/api/login", json={"username": "player1", "password": "newpass456", "totp_code": "000000"})
    check("wrong totp rejected", r.status_code == 401)
    # correct totp
    user = db.get_user_by_username("player1")
    code = pyotp.TOTP(user["totp_secret"]).now()
    r = c.post("/api/login", json={"username": "player1", "password": "newpass456", "totp_code": code})
    check("login with totp ok", r.status_code == 200 and r.json().get("ok"))
    c.post("/api/logout")

    print("== admin: create user with random password ==")
    # login as admin
    r = c.post("/api/login", json={"username": "admin1", "password": "adminpass123"})
    check("admin login ok", r.status_code == 200)
    r = c.post("/api/admin/users", json={"username": "player2", "email": ""})
    check("create user ok", r.status_code == 200)
    temp_pw = r.json().get("temporary_password")
    check("random password returned", temp_pw and len(temp_pw) >= 8)
    # player2 must change password
    u2 = db.get_user_by_username("player2")
    check("player2 must_change_password", u2["must_change_password"] == 1)

    print("== admin: reset game ==")
    # give player1 some progress
    from app.game import state as st
    gs = st.default_state()
    gs["level"] = 10
    gs["credits"] = 99999
    db.save_game_state(u2["id"], gs)
    r = c.post(f"/api/admin/users/{u2['id']}/reset-game")
    check("reset game ok", r.status_code == 200)
    check("game state wiped", db.load_game_state(u2["id"]) is None)

    print("== admin: reset password (random) ==")
    r = c.post(f"/api/admin/users/{u2['id']}/reset-password")
    check("reset password ok", r.status_code == 200)
    new_temp = r.json().get("temporary_password")
    check("new random password returned", new_temp and new_temp != temp_pw)
    u2 = db.get_user_by_username("player2")
    check("must_change set again", u2["must_change_password"] == 1)

    print("== admin: reset totp ==")
    r = c.post(f"/api/admin/users/{u2['id']}/reset-totp")
    check("reset totp ok", r.status_code == 200)
    u2 = db.get_user_by_username("player2")
    check("totp cleared", u2["totp_enabled"] == 0 and u2["totp_secret"] == "")

    print("== admin: smtp settings ==")
    r = c.post("/api/admin/settings/smtp", json={
        "host": "smtp.test.local", "port": 587, "user": "u", "password": "p", "sender": "de@test.local"})
    check("save smtp ok", r.status_code == 200)
    r = c.get("/api/admin/settings/smtp")
    check("get smtp returns saved host", r.json()["smtp"]["host"] == "smtp.test.local")
    check("get smtp does not leak plaintext password", "pass" not in r.json()["smtp"] and r.json()["smtp"].get("has_password") is True)

    print("== forgot / reset flow ==")
    c.post("/api/logout")
    # player1 has email p1@example.com
    r = c.post("/api/forgot", json={"email": "p1@example.com"})
    check("forgot returns ok (no enumeration)", r.status_code == 200)
    r = c.post("/api/forgot", json={"email": "nobody@example.com"})
    check("forgot unknown email also ok", r.status_code == 200)
    # grab the token from DB (email sending is not configured in test)
    conn = db._connect()
    row = conn.execute("SELECT token FROM password_resets WHERE used = 0 ORDER BY created_at DESC LIMIT 1").fetchone()
    check("reset token created", row is not None)
    token = row["token"]
    # reset with short password fails
    r = c.post("/api/reset", json={"token": token, "new_password": "short"})
    check("reset short password fails", r.status_code == 400)
    # reset with valid password + totp reset
    r = c.post("/api/reset", json={"token": token, "new_password": "brandnewpass1", "reset_totp": True})
    check("reset ok", r.status_code == 200)
    # token now used
    r = c.post("/api/reset", json={"token": token, "new_password": "anotherpass1"})
    check("token cannot be reused", r.status_code == 400)
    # totp was cleared and must_setup_totp is enforced
    u1 = db.get_user_by_username("player1")
    check("totp cleared after reset", u1["totp_enabled"] == 0 and u1["must_setup_totp"] == 1)
    # login with new password works (redirects to setup for new 2FA)
    r = c.post("/api/login", json={"username": "player1", "password": "brandnewpass1"})
    check("login with reset password ok", r.status_code == 200 and r.json().get("ok") and r.json().get("setup_required") is True)

print()
print("=" * 40)
print(f"PASSED: {passed}  FAILED: {failed}")
sys.exit(1 if failed else 0)
