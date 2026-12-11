"""Signed cookies and per-session SQLite storage."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from typing import Any

from fastapi import Request, Response
from fastapi.responses import JSONResponse

from app.core.config import PROJECT_ROOT, get_env

COOKIE_NAME = "nexusclass_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7
STORE_PATH = PROJECT_ROOT / ".secrets" / "sessions.sqlite3"


@contextmanager
def _database():
    STORE_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(STORE_PATH, timeout=5)
    try:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    expires_at REAL NOT NULL,
                    data TEXT NOT NULL,
                    image BLOB,
                    revision INTEGER NOT NULL DEFAULT 0
                )
            """)
            connection.execute("CREATE INDEX IF NOT EXISTS sessions_expiry ON sessions(expires_at)")
            connection.execute("""
                CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)
            """)
            yield connection
    finally:
        connection.close()


def _secret() -> bytes:
    configured = get_env("SESSION_SECRET")
    if configured:
        return configured.encode("utf-8")
    with _database() as connection:
        row = connection.execute("SELECT value FROM settings WHERE key = 'signing_secret'").fetchone()
        if row is None:
            connection.execute(
                "INSERT OR IGNORE INTO settings VALUES ('signing_secret', ?)",
                (secrets.token_hex(32),),
            )
            row = connection.execute("SELECT value FROM settings WHERE key = 'signing_secret'").fetchone()
        return row[0].encode("utf-8")


def _sign(sid: str) -> str:
    sig = hmac.new(_secret(), sid.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{sid}.{sig}"


def _verify(cookie: str | None) -> str | None:
    if not cookie:
        return None
    sid, dot, sig = cookie.partition(".")
    if not dot or len(sid) != 43 or len(sig) != 64 or not cookie.isascii():
        return None
    expected = _sign(sid).rsplit(".", 1)[1]
    return sid if hmac.compare_digest(sig, expected) else None


def get_session(request: Request) -> dict[str, Any]:
    if hasattr(request.state, "nx_data"):
        return request.state.nx_data

    sid = _verify(request.cookies.get(COOKIE_NAME))
    row = None
    if sid:
        with _database() as connection:
            row = connection.execute(
                "SELECT data, revision FROM sessions WHERE id = ? AND expires_at > ?",
                (sid, time.time()),
            ).fetchone()
    request.state.nx_id = sid if row else None
    request.state.nx_revision = row[1] if row else None
    request.state.nx_original = row[0] if row else "{}"
    request.state.nx_data = json.loads(request.state.nx_original)
    return request.state.nx_data


def set_session_image(request: Request, image: bytes | None) -> None:
    get_session(request)
    request.state.nx_image = image


def get_session_image(request: Request) -> bytes | None:
    get_session(request)
    if hasattr(request.state, "nx_image"):
        return request.state.nx_image
    if request.state.nx_id:
        with _database() as connection:
            row = connection.execute(
                "SELECT image FROM sessions WHERE id = ? AND expires_at > ?",
                (request.state.nx_id, time.time()),
            ).fetchone()
            return row[0] if row else None
    return None


def clear_session(request: Request) -> None:
    get_session(request)
    if request.state.nx_id:
        with _database() as connection:
            connection.execute("DELETE FROM sessions WHERE id = ?", (request.state.nx_id,))
    request.state.nx_id = None
    request.state.nx_revision = None
    request.state.nx_original = "{}"
    request.state.nx_data = {}
    request.state.nx_deleted = True
    request.state.nx_image = None


def start_session(request: Request, role: str, user: dict[str, Any]) -> None:
    clear_session(request)
    request.state.nx_data.update({f"{role}_data": user, "user_role": role})


def attach_session_cookie(request: Request, response: Response) -> Response:
    if not hasattr(request.state, "nx_data"):
        return response
    data = json.dumps(request.state.nx_data, sort_keys=True)
    sid = request.state.nx_id
    if not request.state.nx_data and not sid:
        if getattr(request.state, "nx_deleted", False):
            response.delete_cookie(COOKIE_NAME, path="/", httponly=True, samesite="lax")
        return response
    image_changed = hasattr(request.state, "nx_image")
    if sid and data == request.state.nx_original and not image_changed:
        return response

    now = time.time()
    expires = now + SESSION_TTL_SECONDS
    with _database() as connection:
        if sid:
            updated = connection.execute(
                """UPDATE sessions SET data = ?, expires_at = ?, revision = revision + 1,
                   image = CASE WHEN ? THEN ? ELSE image END
                   WHERE id = ? AND expires_at > ? AND revision = ?""",
                (data, expires, image_changed, getattr(request.state, "nx_image", None),
                 sid, now, request.state.nx_revision),
            )
            if not updated.rowcount:
                return JSONResponse({"ok": False, "error": "Session changed. Please retry."}, status_code=409)
        else:
            connection.execute("DELETE FROM sessions WHERE expires_at <= ?", (now,))
            sid = secrets.token_urlsafe(32)
            connection.execute(
                "INSERT INTO sessions (id, expires_at, data, image) VALUES (?, ?, ?, ?)",
                (sid, expires, data, getattr(request.state, "nx_image", None)),
            )
    response.set_cookie(
        COOKIE_NAME, _sign(sid), max_age=SESSION_TTL_SECONDS, path="/", httponly=True,
        secure=request.url.scheme == "https" or get_env("SESSION_COOKIE_SECURE") == "1",
        samesite="lax",
    )
    return response


def get_current_teacher(request: Request) -> dict[str, Any] | None:
    return get_session(request).get("teacher_data")


def get_current_student(request: Request) -> dict[str, Any] | None:
    return get_session(request).get("student_data")


def revoke_teacher_sessions(teacher_id: int | str) -> None:
    """Invalidate this teacher's sessions and pending reset codes on this server."""
    if not STORE_PATH.is_file():
        return
    value = str(teacher_id)
    with _database() as connection:
        connection.execute(
            """DELETE FROM sessions
               WHERE CAST(json_extract(data, '$.teacher_data.teacher_id') AS TEXT) = ?
                  OR CAST(json_extract(data, '$.password_reset_otp.teacher_id') AS TEXT) = ?""",
            (value, value),
        )

