"""User accounts: sign up, log in, log out, sessions.

Exposes `router` (auto-wired by app.main) with:
    POST /auth/signup   create a user + start a session
    POST /auth/login    verify credentials + start a session
    POST /auth/logout   end the current session
    GET  /auth/me       the logged-in user (401 if not authed)

Passwords are hashed with stdlib `hashlib.pbkdf2_hmac` (per-user random salt,
many iterations) — no third-party crypto deps. Login state lives in the
`sessions` table and is carried by the HttpOnly `doodle_session` cookie.

Other features should depend on `current_user` (raises 401 when not authed) or
`current_user_optional` (returns None) to identify the caller.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, field_validator

from . import config, db

router = APIRouter()

# --- Password hashing (stdlib pbkdf2_hmac) ---------------------------------
_HASH_NAME = "sha256"
_ITERATIONS = 240_000
_SALT_BYTES = 16

# How long a login lasts.
SESSION_TTL = timedelta(days=14)


def hash_password(password: str) -> str:
    """Return a self-describing `algo$iters$salt$hash` string (all hex)."""
    salt = secrets.token_bytes(_SALT_BYTES)
    derived = hashlib.pbkdf2_hmac(_HASH_NAME, password.encode("utf-8"), salt, _ITERATIONS)
    return f"pbkdf2_{_HASH_NAME}${_ITERATIONS}${salt.hex()}${derived.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """Constant-time check of `password` against a `hash_password` string."""
    try:
        algo, iters_s, salt_hex, hash_hex = stored.split("$")
        algo_name = algo.split("_", 1)[1]
        iterations = int(iters_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
    except (ValueError, IndexError):
        return False
    derived = hashlib.pbkdf2_hmac(algo_name, password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(derived, expected)


# --- Request models --------------------------------------------------------
class Credentials(BaseModel):
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def _clean_username(cls, v: str) -> str:
        v = v.strip()
        if not (3 <= len(v) <= 32):
            raise ValueError("username must be 3–32 characters")
        if not all(c.isalnum() or c in "_-." for c in v):
            raise ValueError("username may use letters, numbers, and _-. only")
        return v

    @field_validator("password")
    @classmethod
    def _check_password(cls, v: str) -> str:
        if len(v) < 6:
            raise ValueError("password must be at least 6 characters")
        return v


# --- Session helpers -------------------------------------------------------
def _now() -> datetime:
    return datetime.now(timezone.utc)


def _create_session(conn: sqlite3.Connection, user_id: int) -> str:
    token = secrets.token_urlsafe(32)
    expires_at = (_now() + SESSION_TTL).isoformat()
    conn.execute(
        "INSERT INTO sessions (token, user_id, expires_at) VALUES (?, ?, ?)",
        (token, user_id, expires_at),
    )
    conn.commit()
    return token


def _set_session_cookie(response: Response, token: str) -> None:
    response.set_cookie(
        key=config.SESSION_COOKIE,
        value=token,
        max_age=int(SESSION_TTL.total_seconds()),
        httponly=True,
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: Response) -> None:
    response.delete_cookie(key=config.SESSION_COOKIE, path="/")


def _public_user(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "username": row["username"], "created_at": row["created_at"]}


# --- Auth dependencies (importable by other features) ----------------------
def current_user_optional(request: Request) -> dict | None:
    """Return the logged-in user as a dict, or None if not authenticated.

    Expired sessions are treated as logged-out (and pruned).
    """
    token = request.cookies.get(config.SESSION_COOKIE)
    if not token:
        return None
    conn = db.connect()
    try:
        row = conn.execute(
            """
            SELECT u.id, u.username, u.created_at, s.expires_at
            FROM sessions s JOIN users u ON u.id = s.user_id
            WHERE s.token = ?
            """,
            (token,),
        ).fetchone()
        if row is None:
            return None
        if datetime.fromisoformat(row["expires_at"]) < _now():
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
            return None
        return _public_user(row)
    finally:
        conn.close()


def current_user(request: Request) -> dict:
    """Like `current_user_optional`, but raises 401 when not authenticated."""
    user = current_user_optional(request)
    if user is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    return user


# --- Routes ----------------------------------------------------------------
@router.post("/auth/signup")
def signup(creds: Credentials, response: Response) -> dict:
    conn = db.connect()
    try:
        try:
            cur = conn.execute(
                "INSERT INTO users (username, password_hash) VALUES (?, ?)",
                (creds.username, hash_password(creds.password)),
            )
            conn.commit()
        except sqlite3.IntegrityError:
            raise HTTPException(status_code=409, detail="Username already taken")
        user_id = cur.lastrowid
        token = _create_session(conn, user_id)
        row = conn.execute(
            "SELECT id, username, created_at FROM users WHERE id = ?", (user_id,)
        ).fetchone()
    finally:
        conn.close()
    _set_session_cookie(response, token)
    return {"user": _public_user(row)}


@router.post("/auth/login")
def login(creds: Credentials, response: Response) -> dict:
    conn = db.connect()
    try:
        row = conn.execute(
            "SELECT id, username, password_hash, created_at FROM users WHERE username = ?",
            (creds.username,),
        ).fetchone()
        if row is None or not verify_password(creds.password, row["password_hash"]):
            raise HTTPException(status_code=401, detail="Invalid username or password")
        token = _create_session(conn, row["id"])
    finally:
        conn.close()
    _set_session_cookie(response, token)
    return {"user": _public_user(row)}


@router.post("/auth/logout")
def logout(request: Request, response: Response) -> dict:
    token = request.cookies.get(config.SESSION_COOKIE)
    if token:
        conn = db.connect()
        try:
            conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
            conn.commit()
        finally:
            conn.close()
    _clear_session_cookie(response)
    return {"ok": True}


@router.get("/auth/me")
def me(user: dict = Depends(current_user)) -> dict:
    return {"user": user}
