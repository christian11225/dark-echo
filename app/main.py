"""
Dark Echo — main application.
FastAPI app serving the game frontend and JSON API.

Accounts are NOT open for registration: the first admin is created from
environment variables (ADMIN_USERNAME / ADMIN_PASSWORD) on first start, and
additional accounts can only be created by an admin on the /admin page.
"""

import os
import re
import secrets
import time
import logging
import threading
import random
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, Response, HTTPException, Depends
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import database as db
from . import auth as auth_mod
from . import totp as totp_mod
from . import emailer
from .game import state as st
from .game import (engine, hack, loot as loot_mod, achievements as ach_mod,
                   enemies as enemies_mod, defense as defense_mod,
                   store as store_mod, codebreaker as cb_mod,
                   portgrid as pg_mod)
from .game.content import (SCRIPTS, SKILLS, BRANCHES, ALL_ACTIONS,
                           available_targets, xp_for_level)

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("dark-echo")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
STATIC_DIR = os.path.join(BASE_DIR, "static")

COOKIE_NAME = "darkEcho_session"
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "1") == "1"

ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").strip().rstrip("/")

# Short-lived one-time tokens bridging step 1 (password + Turnstile) and step 2 (TOTP)
TOTP_PENDING_TTL = 120
_totp_pending_lock = threading.Lock()
_totp_pending: dict[str, tuple[int, float]] = {}


def _create_totp_pending(user_id: int) -> str:
    now = time.monotonic()
    tok = secrets.token_urlsafe(24)
    with _totp_pending_lock:
        # prune expired
        expired = [k for k, (_, exp) in _totp_pending.items() if exp <= now]
        for k in expired:
            del _totp_pending[k]
        _totp_pending[tok] = (user_id, now + TOTP_PENDING_TTL)
    return tok


def _peek_totp_pending(tok: str) -> int | None:
    if not tok:
        return None
    now = time.monotonic()
    with _totp_pending_lock:
        entry = _totp_pending.get(tok)
        if not entry or entry[1] <= now:
            _totp_pending.pop(tok, None)
            return None
        return entry[0]


def _consume_totp_pending(tok: str):
    with _totp_pending_lock:
        _totp_pending.pop(tok, None)


# --- bootstrap ------------------------------------------------------------------

@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    db.purge_expired_sessions()
    if db.count_users() == 0:
        if ADMIN_USERNAME and ADMIN_PASSWORD:
            db.create_user(ADMIN_USERNAME, ADMIN_PASSWORD, is_admin=True)
            log.info("Created initial admin account '%s' from environment.", ADMIN_USERNAME)
        else:
            log.warning("No users and no ADMIN_USERNAME/ADMIN_PASSWORD set! "
                        "Set both env vars to create the first admin account.")
    yield


app = FastAPI(title="Dark Echo", lifespan=lifespan)


@app.middleware("http")
async def no_cache_static(request: Request, call_next):
    """Prevent browsers from serving stale JS/CSS/HTML after a deploy."""
    response = await call_next(request)
    path = request.url.path
    if path.endswith((".js", ".css", ".html")) or path in ("/", "/game", "/login", "/admin"):
        response.headers["Cache-Control"] = "no-cache, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# --- auth dependencies ------------------------------------------------------------

def get_session_token(request: Request) -> str:
    return request.cookies.get(COOKIE_NAME, "")


def current_user(request: Request) -> dict:
    user = db.get_session_user(get_session_token(request))
    if not user:
        raise HTTPException(status_code=401, detail="Not logged in.")
    return user


def full_user(user: dict = Depends(current_user)) -> dict:
    """Like current_user, but blocks accounts that must still finish first-login setup."""
    if user.get("must_change_password") or user.get("must_setup_totp"):
        raise HTTPException(status_code=403, detail="Complete account setup first.",
                            headers={"X-Setup-Required": "1"})
    return user


def admin_user(user: dict = Depends(full_user)) -> dict:
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin only.")
    return user


def set_session_cookie(response: Response, token: str):
    response.set_cookie(COOKIE_NAME, token, max_age=db.SESSION_TTL_SECONDS,
                        httponly=True, samesite="lax", secure=COOKIE_SECURE,
                        path="/")


# --- login rate limiting & client IP ------------------------------------------------

LOGIN_RATE_LIMIT = 10
LOGIN_RATE_WINDOW = 300  # 5 minutes
_login_attempts_lock = threading.Lock()
_login_attempts: dict[str, deque[float]] = defaultdict(deque)


def get_client_ip(request: Request) -> str:
    cf_ip = request.headers.get("cf-connecting-ip", "").strip()
    if cf_ip:
        return cf_ip
    xff = request.headers.get("x-forwarded-for", "").strip()
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else ""


def _check_login_rate_limit(ip: str):
    now = time.monotonic()
    with _login_attempts_lock:
        q = _login_attempts[ip]
        while q and now - q[0] > LOGIN_RATE_WINDOW:
            q.popleft()
        if len(q) >= LOGIN_RATE_LIMIT:
            raise HTTPException(
                status_code=429,
                detail="Too many login attempts. Please wait a few minutes.",
            )
        q.append(now)


def _clear_login_rate_limit(ip: str):
    with _login_attempts_lock:
        _login_attempts.pop(ip, None)


# --- state helper -------------------------------------------------------------------

def with_state(user_id: int, fn):
    """Load state, tick idle engine, run fn(state), save, return fn's result.
    Serialised per user with a lock to avoid lost updates on concurrent requests.
    fn may return (result_dict, response_extra_dict)."""
    with db.get_user_lock(user_id):
        state = db.load_game_state(user_id)
        if state is None:
            state = st.default_state()
        else:
            state = st.migrate(state)
        # idle progress (online tick; offline cap applied to long absences)
        now = int(time.time())
        last = int(state.get("last_tick", now))
        elapsed = now - last
        if elapsed > engine.offline_cap_hours(state) * 3600:
            # clamp long absences to the offline cap
            state["last_tick"] = now - engine.offline_cap_hours(state) * 3600
        gains = engine.tick(state, now)

        # offline raid roll: if the player was away a while, they may get hacked
        raid = None
        if elapsed >= 900:  # only for absences of 15+ minutes
            raid = defense_mod.roll_offline_raid(state, elapsed, random)

        result = fn(state)
        # achievements can unlock from any state change
        new_achievements = ach_mod.check_achievements(state)
        db.save_game_state(user_id, state)
        if isinstance(result, tuple):
            payload, extra = result
        else:
            payload, extra = result, {}
        payload.setdefault("gains", gains)
        if raid:
            payload["raid"] = raid
        if new_achievements:
            payload["achievements_unlocked"] = new_achievements
        payload.update(extra)
        return payload


def public_state(state: dict, user: dict) -> dict:
    """Serialize the full game state for the frontend."""
    out = engine.script_output(state)
    xp_need = xp_for_level(state["level"])
    return {
        "created_at": state.get("created_at", 0),
        "user": {"username": user["username"], "is_admin": bool(user["is_admin"]),
                 "title": state.get("active_title")},
        "resources": {
            "credits": int(state["credits"]),
            "data": int(state["data"]),
            "crypto": int(state.get("crypto", 0)),
            "xp": state["xp"],
            "xp_need": xp_need,
            "level": state["level"],
            "rep": state["rep"],
            "heat": round(state.get("heat", 0.0), 1),
        },
        "rates": {"credits": round(out["credits"], 2), "data": round(out["data"], 2)},
        "skill_points": state["skill_points"],
        "skills": state.get("skills", {}),
        "researched": state.get("researched", []),
        "cleared": state.get("cleared", []),
        "board_cleared": state.get("board_cleared", []),
        "prestiges": state.get("prestiges", 0),
        "prestige_mult": state.get("prestige_mult", 1.0),
        "prestige_gain": engine.prestige_gain(state),
        "can_prestige": engine.can_prestige(state),
        "scripts": state.get("scripts", {}),
        "inventory": state.get("inventory", []),
        "achievements": state.get("achievements", []),
        "seen_hints": state.get("seen_hints", []),
        "max_equipped": loot_mod.MAX_EQUIPPED,
        "stats": {
            "total_earned": int(state.get("total_earned", 0.0)),
            "hacks_won": state.get("hacks_won", 0),
            "hacks_lost": state.get("hacks_lost", 0),
        },
        "log": state.get("log", [])[:20],
        "hack": hack.get_hack_view(state),
        "defense": {
            "firewall": defense_mod.firewall_level(state),
            "antivirus": defense_mod.antivirus_level(state),
            "raid_chance_per_hour": round(defense_mod.raid_chance(state, 3600) * 100, 1),
            "traceback_chance": round(defense_mod.traceback_chance(state) * 100, 0),
            "last_raid": state.get("last_raid"),
        },
        "codebreaker_attempts": cb_mod.attempts_remaining_today(state),
        "offline_cap_hours": engine.offline_cap_hours(state),
        "turnstile_enabled": auth_mod.TURNSTILE_ENABLED,
    }


# --- public pages -------------------------------------------------------------------

@app.get("/")
def root(request: Request):
    """Landing page — the public face of the game on the domain root."""
    return FileResponse(os.path.join(STATIC_DIR, "landing.html"))


@app.get("/login")
def login_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if user:
        return RedirectResponse("/game")
    return FileResponse(os.path.join(STATIC_DIR, "login.html"))


@app.get("/game")
def game_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if not user:
        return RedirectResponse("/login")
    if user.get("must_change_password") or user.get("must_setup_totp"):
        return RedirectResponse("/setup")
    return FileResponse(os.path.join(STATIC_DIR, "index.html"))


@app.get("/admin")
def admin_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if not user:
        return RedirectResponse("/login")
    if user.get("must_change_password") or user.get("must_setup_totp"):
        return RedirectResponse("/setup")
    if not user.get("is_admin"):
        raise HTTPException(status_code=403, detail="Admin only.")
    return FileResponse(os.path.join(STATIC_DIR, "admin.html"))


# --- auth API ---------------------------------------------------------------------

@app.get("/api/config")
def api_config():
    """Public runtime config for the login page (safe to expose)."""
    return {
        "turnstile_enabled": auth_mod.TURNSTILE_ENABLED,
        "turnstile_sitekey": auth_mod.TURNSTILE_SITEKEY if auth_mod.TURNSTILE_ENABLED else "",
    }


class LoginBody(BaseModel):
    username: str = ""
    password: str = ""
    turnstile_token: str = ""
    totp_code: str = ""
    totp_token: str = ""


@app.post("/api/login")
def api_login(body: LoginBody, request: Request, response: Response):
    client_ip = get_client_ip(request)
    _check_login_rate_limit(client_ip)
    # Step 2 of 2FA login: exchange short-lived pre-auth token + TOTP code (no second Turnstile)
    if body.totp_token:
        uid = _peek_totp_pending(body.totp_token)
        if uid is None:
            raise HTTPException(status_code=401, detail="Login session expired. Please sign in again.")
        user = db.get_user_by_id(uid)
        if not user or not user.get("totp_enabled"):
            _consume_totp_pending(body.totp_token)
            raise HTTPException(status_code=401, detail="Invalid login session.")
        if not totp_mod.verify_code(user, body.totp_code):
            raise HTTPException(status_code=401, detail="Invalid authenticator code.")
        _consume_totp_pending(body.totp_token)
    else:
        if not auth_mod.verify_turnstile(body.turnstile_token, client_ip):
            raise HTTPException(status_code=400, detail="Turnstile verification failed.")
        user = db.get_user_by_username(body.username.strip())
        if not user or not db.verify_password(body.password, user["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid username or password.")
        # TOTP second factor
        if user.get("totp_enabled"):
            if not body.totp_code:
                return {"ok": False, "totp_required": True,
                        "totp_token": _create_totp_pending(user["id"])}
            if not totp_mod.verify_code(user, body.totp_code):
                raise HTTPException(status_code=401, detail="Invalid authenticator code.")
    _clear_login_rate_limit(client_ip)
    token = db.create_session(user["id"])
    set_session_cookie(response, token)
    needs_setup = bool(user.get("must_change_password") or user.get("must_setup_totp"))
    return {"ok": True, "username": user["username"], "is_admin": bool(user["is_admin"]),
            "setup_required": needs_setup}


# --- first-login setup (change password + email + TOTP enrolment) -------------------

def _needs_setup(user: dict) -> bool:
    return bool(user.get("must_change_password") or user.get("must_setup_totp"))


@app.get("/setup")
def setup_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if not user:
        return RedirectResponse("/login")
    if not _needs_setup(user):
        return RedirectResponse("/game")
    return FileResponse(os.path.join(STATIC_DIR, "setup.html"))


@app.get("/api/setup/info")
def api_setup_info(user: dict = Depends(current_user)):
    """Provide a fresh TOTP secret + QR for enrolment during setup."""
    if not _needs_setup(user):
        raise HTTPException(status_code=403, detail="Account setup is already complete.")
    totp_enabled = bool(user.get("totp_enabled"))
    secret = user.get("totp_secret", "")
    # Never overwrite an already-enabled TOTP secret!
    if not totp_enabled and not secret:
        secret = totp_mod.generate_secret()
        # store as pending (not yet enabled)
        db.set_totp_secret(user["id"], secret, enabled=False)
    return {
        "username": user["username"],
        "email": user.get("email", ""),
        "totp_enabled": totp_enabled,
        "must_change_password": bool(user.get("must_change_password")),
        "totp_secret": "" if totp_enabled else secret,
        "qr_data_uri": "" if totp_enabled else totp_mod.qr_code_data_uri(user["username"], secret),
        "smtp_configured": emailer.is_configured(),
    }


class SetupBody(BaseModel):
    new_password: str = ""
    email: str = ""
    totp_code: str = ""


@app.post("/api/setup")
def api_setup(body: SetupBody, user: dict = Depends(current_user)):
    if not _needs_setup(user):
        raise HTTPException(status_code=403, detail="Account setup is already complete.")
    errors = []
    if user.get("must_change_password"):
        if len(body.new_password) < 8:
            errors.append("Password must be at least 8 characters.")
    email = body.email.strip()
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        errors.append("A valid email address is required.")
    secret = user.get("totp_secret", "")
    if not user.get("totp_enabled"):
        if not secret:
            errors.append("No TOTP enrolment in progress. Reload the page.")
        elif not totp_mod.verify_fresh_secret(secret, body.totp_code):
            errors.append("Invalid authenticator code. Scan the QR and enter the 6-digit code.")
    if errors:
        raise HTTPException(status_code=400, detail=" ".join(errors))

    if user.get("must_change_password"):
        db.update_password(user["id"], body.new_password, clear_must_change=True)
    db.set_email(user["id"], email)
    if not user.get("totp_enabled"):
        db.set_totp_secret(user["id"], secret, enabled=True)
        db.update_totp_step(user["id"], -1)
    db.set_must_setup_totp(user["id"], False)
    log.info("User %s completed first-login setup.", user["username"])
    return {"ok": True}


# --- forgot / reset password ---------------------------------------------------------

@app.get("/forgot")
def forgot_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if user:
        return RedirectResponse("/game")
    return FileResponse(os.path.join(STATIC_DIR, "forgot.html"))


@app.get("/reset")
def reset_page(request: Request):
    return FileResponse(os.path.join(STATIC_DIR, "reset.html"))


class ForgotBody(BaseModel):
    email: str
    turnstile_token: str = ""


@app.post("/api/forgot")
def api_forgot(body: ForgotBody, request: Request):
    client_ip = get_client_ip(request)
    _check_login_rate_limit(client_ip)
    if not auth_mod.verify_turnstile(body.turnstile_token, client_ip):
        raise HTTPException(status_code=400, detail="Turnstile verification failed.")
    email = body.email.strip()
    user = db.get_user_by_email(email)
    if user:
        token = db.create_reset_token(user["id"])
        # Prefer explicit PUBLIC_URL env var to prevent Host header injection.
        if PUBLIC_URL:
            base_url = PUBLIC_URL
        else:
            host = request.headers.get("host", "").strip()
            if not host or not re.fullmatch(r"[A-Za-z0-9.\-:]+", host):
                raise HTTPException(status_code=400, detail="Invalid Host header.")
            scheme = "https" if request.headers.get("x-forwarded-proto", "https") == "https" else "http"
            base_url = f"{scheme}://{host}"
        link = f"{base_url}/reset?token={token}"
        ok, msg = emailer.send_email(
            email,
            "Dark Echo — password reset",
            f"Hello operator {user['username']},\n\n"
            f"A password reset was requested for your Dark Echo account.\n\n"
            f"Reset link (valid 1 hour):\n{link}\n\n"
            f"If you did not request this, you can ignore this email.\n\n"
            f"— Dark Echo")
        if not ok:
            log.error("Failed to send reset email to %s: %s", email, msg)
    # Always return ok to prevent account enumeration.
    return {"ok": True, "message": "If that email is registered, a reset link is on its way."}


class ResetBody(BaseModel):
    token: str
    new_password: str
    reset_totp: bool = False


@app.post("/api/reset")
def api_reset(body: ResetBody):
    if len(body.new_password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    row = db.get_reset_token(body.token)
    if not row:
        raise HTTPException(status_code=400, detail="Reset link is invalid or expired.")
    db.update_password(row["user_id"], body.new_password, clear_must_change=True)
    if body.reset_totp:
        db.clear_totp(row["user_id"])
        db.set_must_setup_totp(row["user_id"], True)
    db.use_reset_token(body.token)
    # kill existing sessions so the old password/sessions can't be reused
    conn = db._connect()
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (row["user_id"],))
    conn.commit()
    log.info("Password reset completed for user id %d (totp_reset=%s)",
             row["user_id"], body.reset_totp)
    return {"ok": True}


# --- invites: self-service registration via a one-time link ---------------------------

@app.get("/invite")
def invite_page(request: Request):
    user = db.get_session_user(get_session_token(request))
    if user:
        return RedirectResponse("/game")
    return FileResponse(os.path.join(STATIC_DIR, "invite.html"))


@app.get("/api/invite/info")
def api_invite_info(token: str = ""):
    """Validate an invite token and provide a fresh TOTP secret/QR (used only if
    the registrant opts into 2FA)."""
    inv = db.get_invite(token)
    if not inv:
        raise HTTPException(status_code=400, detail="This invite link is invalid, used or expired.")
    secret = totp_mod.generate_secret()
    return {
        "valid": True,
        "is_admin": bool(inv.get("is_admin")),
        "expires_at": inv["expires_at"],
        "totp_secret": secret,
        "qr_data_uri": totp_mod.qr_code_data_uri("new-operator", secret),
    }


class InviteAcceptBody(BaseModel):
    token: str
    username: str
    password: str
    email: str
    enable_totp: bool = False
    totp_secret: str = ""
    totp_code: str = ""


@app.post("/api/invite/accept")
def api_invite_accept(body: InviteAcceptBody, request: Request, response: Response):
    client_ip = get_client_ip(request)
    _check_login_rate_limit(client_ip)
    inv = db.get_invite(body.token)
    if not inv:
        raise HTTPException(status_code=400, detail="This invite link is invalid, used or expired.")

    username = body.username.strip()
    email = body.email.strip()
    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters.")
    if not re.fullmatch(r"[A-Za-z0-9_.-]+", username):
        raise HTTPException(status_code=400, detail="Username may only contain letters, numbers, dots, dashes and underscores.")
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    if not email or "@" not in email or "." not in email.split("@")[-1]:
        raise HTTPException(status_code=400, detail="A valid email address is required.")
    if db.get_user_by_username(username):
        raise HTTPException(status_code=409, detail="Username already taken.")
    if db.get_user_by_email(email):
        raise HTTPException(status_code=409, detail="That email is already registered.")

    # Optional 2FA: only verified + enabled if the registrant opted in.
    totp_secret = ""
    totp_enabled = False
    if body.enable_totp:
        if not body.totp_secret or not totp_mod.verify_fresh_secret(body.totp_secret, body.totp_code):
            raise HTTPException(status_code=400, detail="Invalid authenticator code. Scan the QR and enter the 6-digit code, or leave 2FA off.")
        totp_secret = body.totp_secret
        totp_enabled = True

    # Create the account. Invite registrations choose their own password/email,
    # so no forced setup afterwards.
    new_user = db.create_user(username, body.password, is_admin=bool(inv.get("is_admin")),
                              email=email, must_change_password=False)
    if totp_enabled:
        db.set_totp_secret(new_user["id"], totp_secret, enabled=True)
        db.update_totp_step(new_user["id"], -1)
    # consume the invite (one-time use)
    if not db.use_invite(body.token, new_user["id"]):
        raise HTTPException(status_code=400, detail="This invite was already used.")

    _clear_login_rate_limit(client_ip)
    token = db.create_session(new_user["id"])
    set_session_cookie(response, token)
    log.info("New account '%s' registered via invite (admin=%s, 2fa=%s).",
             username, bool(inv.get("is_admin")), totp_enabled)
    return {"ok": True, "username": username, "is_admin": bool(inv.get("is_admin"))}


@app.post("/api/logout")
def api_logout(request: Request, response: Response):
    db.delete_session(get_session_token(request))
    response.delete_cookie(COOKIE_NAME, path="/")
    return {"ok": True}


@app.get("/api/me")
def api_me(user: dict = Depends(current_user)):
    return {"id": user["id"], "username": user["username"], "is_admin": bool(user["is_admin"])}


# --- game API ------------------------------------------------------------------------

@app.get("/api/state")
def api_state(user: dict = Depends(full_user)):
    return with_state(user["id"], lambda s: public_state(s, user))


@app.get("/api/content")
def api_content(user: dict = Depends(full_user)):
    """Static content + per-player unlock status, for building the UI."""
    state = db.load_game_state(user["id"]) or st.default_state()
    return {
        "scripts": {sid: {**s, "cost": engine.script_cost(state, sid),
                          "owned": state.get("scripts", {}).get(sid, 0),
                          "unlocked": (state.get("scripts", {}).get(sid, 0) > 0
                                       if s.get("store_only")
                                       else state["level"] >= s["unlock_level"])}
                    for sid, s in SCRIPTS.items()},
        "skills": {sid: {**sk, "rank": st.skill_rank(state, sid),
                         "unlocked": state["level"] >= sk["unlock_level"]}
                   for sid, sk in SKILLS.items()},
        "branches": BRANCHES,
        "actions": {aid: {**a, "unlocked": engine.is_action_unlocked(state, aid)}
                    for aid, a in ALL_ACTIONS.items()},
    }


class BuyBody(BaseModel):
    script_id: str
    amount: int = 1


@app.post("/api/script/buy")
def api_buy_script(body: BuyBody, user: dict = Depends(full_user)):
    def fn(s):
        result = engine.buy_script(s, body.script_id, body.amount)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


class ResearchBody(BaseModel):
    action_id: str


@app.post("/api/research")
def api_research(body: ResearchBody, user: dict = Depends(full_user)):
    def fn(s):
        result = engine.research_action(s, body.action_id)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


class SkillBody(BaseModel):
    skill_id: str


@app.post("/api/skill/upgrade")
def api_skill(body: SkillBody, user: dict = Depends(full_user)):
    def fn(s):
        result = engine.upgrade_skill(s, body.skill_id)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


@app.post("/api/laylow")
def api_laylow(user: dict = Depends(full_user)):
    def fn(s):
        result = engine.lay_low(s)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


@app.post("/api/prestige")
def api_prestige(user: dict = Depends(full_user)):
    # do_prestige replaces the whole state, so handle it under the user lock.
    with db.get_user_lock(user["id"]):
        state = db.load_game_state(user["id"]) or st.default_state()
        state = st.migrate(state)
        engine.tick(state)
        result = engine.do_prestige(state)
        if not result.get("ok"):
            return result
        new_state = result["state"]
        new_achievements = ach_mod.check_achievements(new_state)
        db.save_game_state(user["id"], new_state)
    payload = {"ok": True, "gain": result["gain"], "state": public_state(new_state, user)}
    if new_achievements:
        payload["achievements_unlocked"] = new_achievements
    return payload


@app.get("/api/targets")
def api_targets(user: dict = Depends(full_user)):
    """Fixed story targets (kept for progression) — the random board is separate."""
    state = db.load_game_state(user["id"]) or st.default_state()
    state = st.migrate(state)
    targets = available_targets(state["level"], state["rep"], state.get("cleared", []))
    return {"targets": targets, "cleared": state.get("cleared", [])}


# --- random enemy board ---------------------------------------------------------

def _ensure_board(state: dict):
    """Generate a board if there isn't one or it's stale."""
    if not state.get("target_board"):
        state["target_board"] = enemies_mod.generate_board(state["level"], state=state)
        state["board_updated"] = int(time.time())


@app.get("/api/board")
def api_board(user: dict = Depends(full_user)):
    def fn(s):
        _ensure_board(s)
        return {
            "board": s["target_board"],
            "board_updated": s.get("board_updated", 0),
            "refresh_cooldown": enemies_mod.REFRESH_COOLDOWN,
            "refresh_cost": enemies_mod.REFRESH_COST,
        }
    return with_state(user["id"], fn)


@app.post("/api/board/refresh")
def api_board_refresh(user: dict = Depends(full_user)):
    def fn(s):
        now = int(time.time())
        last = s.get("board_updated", 0)
        elapsed = now - last
        if elapsed < enemies_mod.REFRESH_COOLDOWN:
            # within cooldown: charge credits
            cost = enemies_mod.REFRESH_COST
            if s["credits"] < cost:
                return {"ok": False, "error": f"Refresh costs {cost} credits during cooldown ({enemies_mod.REFRESH_COOLDOWN - elapsed}s left)."}
            s["credits"] -= cost
        s["target_board"] = enemies_mod.generate_board(s["level"], state=s)
        s["board_cleared"] = []
        s["board_updated"] = now
        st.add_log(s, "Scanned for new targets.", "info")
        return {"ok": True, "board": s["target_board"]}
    return with_state(user["id"], fn)


# --- hack API ---------------------------------------------------------------------

class HackStartBody(BaseModel):
    target_id: str
    enemy: dict | None = None   # ignored server-side; looked up from state["target_board"]


@app.post("/api/hack/start")
def api_hack_start(body: HackStartBody, user: dict = Depends(full_user)):
    def fn(s):
        # Security: never trust client-supplied enemy stats/loot; look up
        # random enemies from the player's server-side target_board instead.
        board_enemy = next(
            (e for e in s.get("target_board", []) if e.get("id") == body.target_id),
            None,
        )
        result = hack.start_hack(s, body.target_id, enemy=board_enemy)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


@app.get("/api/hack")
def api_hack_view(user: dict = Depends(full_user)):
    def fn(s):
        return {"hack": hack.get_hack_view(s)}
    return with_state(user["id"], fn)


class HackActionBody(BaseModel):
    action_id: str


@app.post("/api/hack/action")
def api_hack_action(body: HackActionBody, user: dict = Depends(full_user)):
    def fn(s):
        result = hack.perform_action(s, body.action_id)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


@app.post("/api/hack/endturn")
def api_hack_endturn(user: dict = Depends(full_user)):
    def fn(s):
        result = hack.end_turn(s)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


@app.post("/api/hack/abandon")
def api_hack_abandon(user: dict = Depends(full_user)):
    def fn(s):
        hack.abandon_hack(s)
        return {"ok": True}, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


# --- inventory / loot API -------------------------------------------------------

@app.get("/api/inventory")
def api_inventory(user: dict = Depends(full_user)):
    state = db.load_game_state(user["id"]) or st.default_state()
    state = st.migrate(state)
    inv = state.get("inventory", [])
    equipped = sum(1 for i in inv if i.get("kind") == "gear" and i.get("equipped"))
    rarity_rank = {r: idx for idx, r in enumerate(loot_mod.RARITY_ORDER)}
    return {
        "items": sorted(
            inv,
            key=lambda i: (i.get("equipped", False), rarity_rank.get(i.get("rarity", "common"), 0)),
            reverse=True,
        ),
        "equipped_count": equipped,
        "max_equipped": loot_mod.MAX_EQUIPPED,
        "titles": loot_mod.owned_titles(state),
        "active_title": state.get("active_title"),
        "rarities": loot_mod.RARITIES,
    }


class EquipBody(BaseModel):
    uid: str


@app.post("/api/inventory/equip")
def api_equip(body: EquipBody, user: dict = Depends(full_user)):
    def fn(s):
        result = loot_mod.equip_item(s, body.uid)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


class TitleBody(BaseModel):
    title: str | None = None


@app.post("/api/inventory/title")
def api_set_title(body: TitleBody, user: dict = Depends(full_user)):
    def fn(s):
        if body.title and body.title not in loot_mod.owned_titles(s):
            return {"ok": False, "error": "Title not owned."}
        result = loot_mod.set_title(s, body.title)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


# --- leaderboard API -------------------------------------------------------------

@app.get("/api/leaderboard")
def api_leaderboard(user: dict = Depends(full_user)):
    """Operator rankings across all accounts."""
    rows = []
    for u in db.list_users():
        gs = db.load_game_state(u["id"])
        gs = st.migrate(gs) if gs else st.default_state()
        rows.append({
            "username": u["username"],
            "title": gs.get("active_title"),
            "level": gs.get("level", 1),
            "prestiges": gs.get("prestiges", 0),
            "prestige_mult": gs.get("prestige_mult", 1.0),
            "rep": gs.get("rep", 0),
            "hacks_won": gs.get("hacks_won", 0),
            "cleared": sum(1 for c in gs.get("cleared", []) if not str(c).startswith("rnd")),
            "is_me": u["id"] == user["id"],
        })
    rows.sort(key=lambda r: (r["prestiges"], r["level"], r["cleared"], r["rep"]), reverse=True)
    return {"operators": rows}


# --- achievements API -------------------------------------------------------------

@app.get("/api/achievements")
def api_achievements(user: dict = Depends(full_user)):
    state = db.load_game_state(user["id"]) or st.default_state()
    state = st.migrate(state)
    return {"achievements": ach_mod.achievement_view(state)}


# --- hints / onboarding API ---------------------------------------------------------

class HintBody(BaseModel):
    hint_id: str


@app.post("/api/hints/seen")
def api_hint_seen(body: HintBody, user: dict = Depends(full_user)):
    def fn(s):
        seen = s.setdefault("seen_hints", [])
        if body.hint_id not in seen:
            seen.append(body.hint_id)
        return {"ok": True}
    return with_state(user["id"], fn)


@app.post("/api/hints/reset")
def api_hints_reset(user: dict = Depends(full_user)):
    """Clear all seen hints so the contextual tutorials show again."""
    def fn(s):
        s["seen_hints"] = []
        return {"ok": True}
    return with_state(user["id"], fn)


# --- defence API -----------------------------------------------------------------

@app.post("/api/defense/traceback")
def api_traceback(user: dict = Depends(full_user)):
    def fn(s):
        result = defense_mod.do_traceback(s, random)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


# --- store API ---------------------------------------------------------------------

@app.get("/api/store")
def api_store(user: dict = Depends(full_user)):
    state = db.load_game_state(user["id"]) or st.default_state()
    state = st.migrate(state)
    engine.tick(state)
    return store_mod.get_stock(state)


class StoreBuyBody(BaseModel):
    item_id: str


@app.post("/api/store/buy")
def api_store_buy(body: StoreBuyBody, user: dict = Depends(full_user)):
    def fn(s):
        result = store_mod.buy_item(s, body.item_id)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


class StoreSellBody(BaseModel):
    uid: str


@app.post("/api/store/sell")
def api_store_sell(body: StoreSellBody, user: dict = Depends(full_user)):
    def fn(s):
        result = store_mod.sell_item(s, body.uid)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


# --- codebreaker (bank heist) API ---------------------------------------------------

@app.get("/api/codebreaker")
def api_codebreaker(user: dict = Depends(full_user)):
    state = db.load_game_state(user["id"]) or st.default_state()
    state = st.migrate(state)
    return cb_mod.get_view(state)


class CBStartBody(BaseModel):
    tier: int | None = None


@app.post("/api/codebreaker/start")
def api_cb_start(body: CBStartBody, user: dict = Depends(full_user)):
    def fn(s):
        result = cb_mod.start_heist(s, body.tier, random)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


class CBGuessBody(BaseModel):
    guess: list[str]


@app.post("/api/codebreaker/guess")
def api_cb_guess(body: CBGuessBody, user: dict = Depends(full_user)):
    def fn(s):
        result = cb_mod.make_guess(s, body.guess)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


@app.post("/api/codebreaker/abandon")
def api_cb_abandon(user: dict = Depends(full_user)):
    def fn(s):
        cb_mod.abandon_heist(s)
        return {"ok": True}, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


# --- crypto exchange API ---------------------------------------------------------------

@app.get("/api/crypto/crate")
def api_crypto_crate(user: dict = Depends(full_user)):
    state = db.load_game_state(user["id"]) or st.default_state()
    state = st.migrate(state)
    return store_mod.get_crate_view(state)


@app.post("/api/crypto/open")
def api_crypto_open(user: dict = Depends(full_user)):
    def fn(s):
        result = store_mod.open_crate(s, random)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


# --- port override (firewall grid) API -------------------------------------------------

@app.get("/api/portgrid")
def api_portgrid(user: dict = Depends(full_user)):
    state = db.load_game_state(user["id"]) or st.default_state()
    state = st.migrate(state)
    return pg_mod.get_view(state)


class PGStartBody(BaseModel):
    tier: int | None = None


@app.post("/api/portgrid/start")
def api_pg_start(body: PGStartBody, user: dict = Depends(full_user)):
    def fn(s):
        result = pg_mod.start_puzzle(s, body.tier, random)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


class PGClickBody(BaseModel):
    r: int
    c: int


@app.post("/api/portgrid/click")
def api_pg_click(body: PGClickBody, user: dict = Depends(full_user)):
    def fn(s):
        result = pg_mod.click(s, body.r, body.c)
        return result, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


@app.post("/api/portgrid/abandon")
def api_pg_abandon(user: dict = Depends(full_user)):
    def fn(s):
        pg_mod.abandon(s)
        return {"ok": True}, {"state": public_state(s, user)}
    return with_state(user["id"], fn)


@app.get("/api/portgrid/hint")
def api_pg_hint(user: dict = Depends(full_user)):
    """Return the recommended clicks to solve the active grid."""
    state = db.load_game_state(user["id"]) or st.default_state()
    state = st.migrate(state)
    return pg_mod.hint(state)


# --- admin API ---------------------------------------------------------------------

@app.get("/api/admin/users")
def api_admin_users(user: dict = Depends(admin_user)):
    users = db.list_users()
    for u in users:
        gs = db.load_game_state(u["id"])
        u["level"] = gs.get("level", 1) if gs else 1
        u["credits"] = int(gs.get("credits", 0)) if gs else 0
        u["totp_enabled"] = bool(u.get("totp_enabled"))
        u["must_change_password"] = bool(u.get("must_change_password"))
    return {"users": users}


class CreateUserBody(BaseModel):
    username: str
    email: str = ""
    is_admin: bool = False


@app.post("/api/admin/users")
def api_admin_create_user(body: CreateUserBody, user: dict = Depends(admin_user)):
    username = body.username.strip()
    if len(username) < 3:
        raise HTTPException(status_code=400, detail="Username must be at least 3 characters.")
    if db.get_user_by_username(username):
        raise HTTPException(status_code=409, detail="Username already exists.")
    # Always generate a random temporary password; the player picks their own
    # password + TOTP at first login. Admins never choose passwords directly.
    password = db.generate_random_password()
    new_user = db.create_user(username, password, body.is_admin,
                              email=body.email.strip(),
                              must_change_password=True)
    log.info("Admin %s created user %s (admin=%s)", user["username"], username, body.is_admin)
    return {"ok": True, "user": new_user, "temporary_password": password}


@app.post("/api/admin/users/{user_id}/reset-game")
def api_admin_reset_game(user_id: int, user: dict = Depends(admin_user)):
    target = db.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    db.reset_game_state(user_id)
    log.info("Admin %s reset game progress for user %s (id %d)",
             user["username"], target["username"], user_id)
    return {"ok": True}


@app.post("/api/admin/users/{user_id}/reset-password")
def api_admin_reset_password(user_id: int, user: dict = Depends(admin_user)):
    target = db.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    new_pw = db.generate_random_password()
    db.update_password(user_id, new_pw, clear_must_change=False)
    db.set_must_change_password(user_id, True)
    db.set_must_setup_totp(user_id, True)
    # kill sessions so the old password stops working immediately
    conn = db._connect()
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.commit()
    log.info("Admin %s reset password for user %s (id %d)",
             user["username"], target["username"], user_id)
    return {"ok": True, "temporary_password": new_pw}


@app.post("/api/admin/users/{user_id}/reset-totp")
def api_admin_reset_totp(user_id: int, user: dict = Depends(admin_user)):
    target = db.get_user_by_id(user_id)
    if not target:
        raise HTTPException(status_code=404, detail="User not found.")
    db.clear_totp(user_id)
    db.set_must_setup_totp(user_id, True)
    log.info("Admin %s reset TOTP for user %s (id %d)",
             user["username"], target["username"], user_id)
    return {"ok": True}


# --- admin: invites (one-time registration links) -------------------------------------

def _invite_url(request: Request, token: str) -> str:
    if PUBLIC_URL:
        base = PUBLIC_URL
    else:
        host = request.headers.get("host", "").strip()
        scheme = "https" if request.headers.get("x-forwarded-proto", "https") == "https" else "http"
        base = f"{scheme}://{host}"
    return f"{base}/invite?token={token}"


class InviteCreateBody(BaseModel):
    is_admin: bool = False


@app.post("/api/admin/invites")
def api_admin_create_invite(body: InviteCreateBody, request: Request, user: dict = Depends(admin_user)):
    token = db.create_invite(created_by=user["id"], is_admin=body.is_admin)
    log.info("Admin %s created an invite (admin=%s).", user["username"], body.is_admin)
    return {"ok": True, "token": token, "url": _invite_url(request, token),
            "expires_in_hours": db.INVITE_TTL_SECONDS // 3600}


@app.get("/api/admin/invites")
def api_admin_list_invites(user: dict = Depends(admin_user)):
    invites = db.list_invites()
    now = int(time.time())
    for inv in invites:
        inv["active"] = (not inv["used"]) and inv["expires_at"] > now
        inv["expired"] = inv["expires_at"] <= now
    return {"invites": invites}


@app.post("/api/admin/invites/{token}/revoke")
def api_admin_revoke_invite(token: str, user: dict = Depends(admin_user)):
    db.revoke_invite(token)
    log.info("Admin %s revoked invite %s.", user["username"], token[:8])
    return {"ok": True}


# --- admin: SMTP settings -----------------------------------------------------------

SMTP_KEYS = ["smtp_host", "smtp_port", "smtp_user", "smtp_pass", "smtp_from"]


@app.get("/api/admin/settings/smtp")
def api_admin_get_smtp(user: dict = Depends(admin_user)):
    cfg = emailer.smtp_config()
    return {"smtp": {
        "host": cfg["host"], "port": cfg["port"], "user": cfg["user"],
        "has_password": bool(cfg["pass"]), "from": cfg["from"],
    }}


class SmtpBody(BaseModel):
    host: str = ""
    port: int = 587
    user: str = ""
    password: str = ""
    sender: str = ""


@app.post("/api/admin/settings/smtp")
def api_admin_set_smtp(body: SmtpBody, user: dict = Depends(admin_user)):
    db.set_setting("smtp_host", body.host.strip())
    db.set_setting("smtp_port", str(body.port))
    db.set_setting("smtp_user", body.user.strip())
    if body.password:
        db.set_setting("smtp_pass", body.password)
    db.set_setting("smtp_from", body.sender.strip())
    log.info("Admin %s updated SMTP settings.", user["username"])
    return {"ok": True}


@app.post("/api/admin/settings/smtp/test")
def api_admin_test_smtp(user: dict = Depends(admin_user)):
    ok, msg = emailer.test_connection()
    return {"ok": ok, "message": msg}


@app.delete("/api/admin/users/{user_id}")
def api_admin_delete_user(user_id: int, user: dict = Depends(admin_user)):
    if user_id == user["id"]:
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    if not db.get_user_by_id(user_id):
        raise HTTPException(status_code=404, detail="User not found.")
    db.delete_user(user_id)
    log.info("Admin %s deleted user id %d", user["username"], user_id)
    return {"ok": True}


class PasswordBody(BaseModel):
    password: str


@app.post("/api/admin/users/{user_id}/password")
def api_admin_set_password(user_id: int, body: PasswordBody, user: dict = Depends(admin_user)):
    if len(body.password) < 8:
        raise HTTPException(status_code=400, detail="Password must be at least 8 characters.")
    if not db.get_user_by_id(user_id):
        raise HTTPException(status_code=404, detail="User not found.")
    db.update_password(user_id, body.password, clear_must_change=False)
    db.set_must_change_password(user_id, True)
    return {"ok": True}


class AdminFlagBody(BaseModel):
    is_admin: bool


@app.post("/api/admin/users/{user_id}/admin")
def api_admin_set_admin(user_id: int, body: AdminFlagBody, user: dict = Depends(admin_user)):
    if user_id == user["id"] and not body.is_admin:
        raise HTTPException(status_code=400, detail="You cannot remove your own admin rights.")
    if not db.get_user_by_id(user_id):
        raise HTTPException(status_code=404, detail="User not found.")
    db.set_admin(user_id, body.is_admin)
    return {"ok": True}


@app.get("/api/admin/stats")
def api_admin_stats(user: dict = Depends(admin_user)):
    users = db.list_users()
    total = len(users)
    admins = sum(1 for u in users if u["is_admin"])
    return {"total_users": total, "admins": admins,
            "turnstile_enabled": auth_mod.TURNSTILE_ENABLED}
