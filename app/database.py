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
    """)
    conn.commit()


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

def create_user(username: str, password: str, is_admin: bool = False) -> dict:
    conn = _connect()
    cur = conn.execute(
        "INSERT INTO users (username, password_hash, is_admin, created_at) VALUES (?,?,?,?)",
        (username, hash_password(password), int(is_admin), int(time.time())))
    conn.commit()
    return {"id": cur.lastrowid, "username": username, "is_admin": is_admin}


def get_user_by_username(username: str) -> dict | None:
    row = _connect().execute("SELECT * FROM users WHERE username = ?", (username,)).fetchone()
    return dict(row) if row else None


def get_user_by_id(user_id: int) -> dict | None:
    row = _connect().execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    return dict(row) if row else None


def list_users() -> list[dict]:
    rows = _connect().execute(
        "SELECT id, username, is_admin, created_at FROM users ORDER BY id").fetchall()
    return [dict(r) for r in rows]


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


def update_password(user_id: int, new_password: str):
    conn = _connect()
    conn.execute("UPDATE users SET password_hash = ? WHERE id = ?",
                 (hash_password(new_password), user_id))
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
