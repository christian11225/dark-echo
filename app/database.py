"""
Dark Echo — persistence layer (SQLite).
Tables: users, sessions, game_states. No ORM; plain sqlite3 with helpers.
"""

import json
import os
import sqlite3
import hashlib
import secrets
import time
import threading

DB_PATH = os.environ.get("DARKECHO_DB", "/var/lib/dark-echo/dark-echo.db")
SESSION_TTL_SECONDS = 60 * 60 * 24 * 30   # 30 days
PBKDF2_ITERATIONS = 210_000

_local = threading.local()
_locks_guard = threading.Lock()
_user_locks: dict[int, threading.Lock] = {}


def get_user_lock(user_id: int) -> threading.Lock:
    """Per-user lock to serialise state read-modify-write cycles."""
    with _locks_guard:
        lock = _user_locks.get(user_id)
        if lock is None:
            lock = threading.Lock()
            _user_locks[user_id] = lock
        return lock


def _connect() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
        conn = sqlite3.connect(DB_PATH, timeout=10.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.execute("PRAGMA foreign_keys=ON")
        _local.conn = conn
    return conn


def init_db():
    conn = _connect()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            is_admin INTEGER NOT NULL DEFAULT 0,
            created_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS sessions (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS game_states (
            user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
            state TEXT NOT NULL,
            updated_at INTEGER NOT NULL
        );
        CREATE TABLE IF NOT EXISTS settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL DEFAULT ''
        );
        CREATE TABLE IF NOT EXISTS password_resets (
            token TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            used INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS invites (
            token TEXT PRIMARY KEY,
            created_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            used INTEGER NOT NULL DEFAULT 0,
            used_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
            is_admin INTEGER NOT NULL DEFAULT 0,
            created_by INTEGER REFERENCES users(id) ON DELETE SET NULL
        );
    """)
    # --- migrations: add new columns to existing users table ---
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(users)").fetchall()}
    migrations = [
        ("email", "TEXT NOT NULL DEFAULT ''"),
        ("totp_secret", "TEXT NOT NULL DEFAULT ''"),
        ("totp_enabled", "INTEGER NOT NULL DEFAULT 0"),
        ("must_change_password", "INTEGER NOT NULL DEFAULT 0"),
        ("must_setup_totp", "INTEGER NOT NULL DEFAULT 0"),
        ("last_totp_step", "INTEGER NOT NULL DEFAULT -1"),
    ]
    for name, ddl in migrations:
        if name not in cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {name} {ddl}")
    conn.commit()


# --- settings (SMTP etc., stored in DB — never in git) ---------------------------

def get_setting(key: str, default: str = "") -> str:
    row = _connect().execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str):
    conn = _connect()
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?,?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, value))
    conn.commit()


def get_all_settings() -> dict:
    rows = _connect().execute("SELECT key, value FROM settings").fetchall()
    return {r["key"]: r["value"] for r in rows}


# --- password hashing ----------------------------------------------------------

def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(),
                                 PBKDF2_ITERATIONS).hex()
    return f"{salt}${digest}"


def verify_password(password: str, stored: str) -> bool:
    try:
        salt, digest = stored.split("$", 1)
    except ValueError:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(),
                                    PBKDF2_ITERATIONS).hex()
    return secrets.compare_digest(candidate, digest)


# --- users ----------------------------------------------------------------------

def create_user(username: str, password: str, is_admin: bool = False,
                email: str = "", must_change_password: bool = False) -> dict:
    conn = _connect()
    cur = conn.execute(
        "INSERT INTO users (username, password_hash, is_admin, created_at, email, must_change_password, must_setup_totp) "
        "VALUES (?,?,?,?,?,?,?)",
        (username, hash_password(password), int(is_admin), int(time.time()),
         email, int(must_change_password), int(must_change_password)))
    conn.commit()
    return {"id": cur.lastrowid, "username": username, "is_admin": is_admin,
            "email": email, "must_change_password": must_change_password}


def generate_random_password(length: int = 14) -> str:
    """Generate a readable random password (avoids ambiguous chars)."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKMNPQRSTUVWXYZ23456789!@#$%"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def get_user_by_username(username: str) -> dict | None:
    row = _connect().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id: int) -> dict | None:
    row = _connect().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def list_users() -> list[dict]:
    rows = _connect().execute(
        "SELECT id, username, is_admin, created_at, email, totp_enabled, must_change_password "
        "FROM users ORDER BY id").fetchall()
    return [dict(r) for r in rows]


def set_email(user_id: int, email: str):
    conn = _connect()
    conn.execute("UPDATE users SET email = ? WHERE id = ?", (email, user_id))
    conn.commit()


def get_user_by_email(email: str) -> dict | None:
    row = _connect().execute("SELECT * FROM users WHERE email = ? AND email != ''", (email,)).fetchone()
    return dict(row) if row else None


def set_totp_secret(user_id: int, secret: str, enabled: bool = True):
    conn = _connect()
    conn.execute("UPDATE users SET totp_secret = ?, totp_enabled = ? WHERE id = ?",
                 (secret, int(enabled), user_id))
    conn.commit()


def clear_totp(user_id: int):
    conn = _connect()
    conn.execute("UPDATE users SET totp_secret = '', totp_enabled = 0, last_totp_step = -1 WHERE id = ?",
                 (user_id,))
    conn.commit()


def set_must_change_password(user_id: int, value: bool):
    conn = _connect()
    conn.execute("UPDATE users SET must_change_password = ? WHERE id = ?",
                 (int(value), user_id))
    conn.commit()


def set_must_setup_totp(user_id: int, value: bool):
    conn = _connect()
    conn.execute("UPDATE users SET must_setup_totp = ? WHERE id = ?",
                 (int(value), user_id))
    conn.commit()


def update_totp_step(user_id: int, step: int):
    conn = _connect()
    conn.execute("UPDATE users SET last_totp_step = ? WHERE id = ?", (step, user_id))
    conn.commit()


def reset_game_state(user_id: int):
    """Reset a player's game progress to a fresh level-1 state."""
    conn = _connect()
    conn.execute("DELETE FROM game_states WHERE user_id = ?", (user_id,))
    conn.commit()


def delete_user(user_id: int):
    conn = _connect()
    conn.execute("DELETE FROM sessions WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM game_states WHERE user_id = ?", (user_id,))
    conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    conn.commit()


def set_admin(user_id: int, is_admin: bool):
    conn = _connect()
    conn.execute("UPDATE users SET is_admin = ? WHERE id = ?", (int(is_admin), user_id))
    conn.commit()


def update_password(user_id: int, new_password: str, clear_must_change: bool = True):
    conn = _connect()
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                 (hash_password(new_password), user_id))
    if clear_must_change:
        conn.execute("UPDATE users SET must_change_password = 0 WHERE id = ?", (user_id,))
    conn.commit()


# --- password reset tokens ---------------------------------------------------------

RESET_TOKEN_TTL = 3600  # 1 hour


def create_reset_token(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    conn = _connect()
    # invalidate any outstanding tokens for this user
    conn.execute("UPDATE password_resets SET used = 1 WHERE user_id = ? AND used = 0", (user_id,))
    conn.execute(
        "INSERT INTO password_resets (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
        (token, user_id, now, now + RESET_TOKEN_TTL))
    conn.commit()
    return token


def get_reset_token(token: str) -> dict | None:
    row = _connect().execute(
        "SELECT * FROM password_resets WHERE token = ? AND used = 0 AND expires_at > ?",
        (token, int(time.time()))).fetchone()
    return dict(row) if row else None


def use_reset_token(token: str):
    conn = _connect()
    conn.execute("UPDATE password_resets SET used = 1 WHERE token = ?", (token,))
    conn.commit()


# --- invites (one-time registration links) ----------------------------------------

INVITE_TTL_SECONDS = 60 * 60 * 48  # 48 hours


def create_invite(created_by: int, is_admin: bool = False) -> str:
    token = secrets.token_urlsafe(24)
    now = int(time.time())
    conn = _connect()
    conn.execute(
        "INSERT INTO invites (token, created_at, expires_at, is_admin, created_by) VALUES (?,?,?,?,?)",
        (token, now, now + INVITE_TTL_SECONDS, int(is_admin), created_by))
    conn.commit()
    return token


def get_invite(token: str) -> dict | None:
    """Return a valid (unused, unexpired) invite, or None."""
    row = _connect().execute(
        "SELECT * FROM invites WHERE token = ? AND used = 0 AND expires_at > ?",
        (token, int(time.time()))).fetchone()
    return dict(row) if row else None


def list_invites() -> list[dict]:
    rows = _connect().execute(
        "SELECT i.*, u.username AS used_by_name, c.username AS created_by_name "
        "FROM invites i LEFT JOIN users u ON u.id = i.used_by "
        "LEFT JOIN users c ON c.id = i.created_by ORDER BY i.created_at DESC LIMIT 50").fetchall()
    return [dict(r) for r in rows]


def use_invite(token: str, user_id: int) -> bool:
    """Mark an invite as used. Returns False if it was already used/invalid."""
    conn = _connect()
    cur = conn.execute(
        "UPDATE invites SET used = 1, used_by = ? WHERE token = ? AND used = 0 AND expires_at > ?",
        (user_id, token, int(time.time())))
    conn.commit()
    return cur.rowcount > 0


def revoke_invite(token: str):
    conn = _connect()
    conn.execute("UPDATE invites SET used = 1 WHERE token = ?", (token,))
    conn.commit()


def count_users() -> int:
    return _connect().execute("SELECT COUNT(*) c FROM users").fetchone()["c"]


# --- sessions -------------------------------------------------------------------

def create_session(user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    conn = _connect()
    conn.execute("INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?,?,?,?)",
                 (token, user_id, now, now + SESSION_TTL_SECONDS))
    conn.commit()
    return token


def get_session_user(token: str) -> dict | None:
    if not token:
        return None
    row = _connect().execute(
        "SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id "
        "WHERE s.token = ? AND s.expires_at > ?", (token, int(time.time()))).fetchone()
    return dict(row) if row else None


def delete_session(token: str):
    conn = _connect()
    conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    conn.commit()


def purge_expired_sessions():
    conn = _connect()
    conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
    conn.commit()


# --- game states ------------------------------------------------------------------

def load_game_state(user_id: int) -> dict | None:
    row = _connect().execute("SELECT state FROM game_states WHERE user_id = ?",
                             (user_id,)).fetchone()
    if not row:
        return None
    try:
        return json.loads(row["state"])
    except json.JSONDecodeError:
        return None


def save_game_state(user_id: int, state: dict):
    conn = _connect()
    conn.execute(
        "INSERT INTO game_states (user_id, state, updated_at) VALUES (?,?,?) "
        "ON CONFLICT(user_id) DO UPDATE SET state=excluded.state, updated_at=excluded.updated_at",
        (user_id, json.dumps(state), int(time.time())))
    conn.commit()
