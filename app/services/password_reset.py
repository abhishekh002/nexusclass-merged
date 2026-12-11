"""Password reset codes delivered to the teacher's registered email."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import secrets as secure_random
import time

from app.core.config import get_env
from app.db.db import get_teacher_by_email, get_teacher_for_password_reset
from app.services.gmail_email import send_gmail_password_reset_email
from app.services.resend_email import send_password_reset_email


RESET_RESEND_SECONDS = 60


class PasswordResetCooldown(RuntimeError):
    def __init__(self, retry_after_seconds: int):
        super().__init__("Wait before requesting another reset code.")
        self.retry_after_seconds = retry_after_seconds


def _enforce_cooldown(sent_at: float) -> None:
    remaining = math.ceil(sent_at + RESET_RESEND_SECONDS - time.time())
    if remaining > 0:
        raise PasswordResetCooldown(remaining)


def _reset_secret() -> str:
    secret = get_env("PASSWORD_RESET_SECRET") or get_env("SESSION_SECRET")
    if not secret:
        raise RuntimeError("Configure PASSWORD_RESET_SECRET in .env.")
    return secret


def _reset_code_digest(teacher_id, email: str, code: str) -> str:
    secret = _reset_secret()
    message = f"{teacher_id}\0{email}\0{code}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


async def request_password_reset(
    identifier: str,
    session: dict,
) -> bool:
    api_key = get_env("RESEND_API_KEY")
    from_email = get_env("RESEND_FROM_EMAIL")
    gmail_address = get_env("GMAIL_SMTP_EMAIL")
    gmail_app_password = get_env("GMAIL_APP_PASSWORD")
    if api_key and from_email:
        send = send_password_reset_email
        credentials = (api_key, from_email)
    elif gmail_address and gmail_app_password:
        send = send_gmail_password_reset_email
        credentials = (gmail_address, gmail_app_password)
    else:
        raise RuntimeError("Password reset email is unavailable. Contact the system administrator.")
    _reset_secret()

    ident = identifier.strip()
    requested_as = ident.lower() if "@" in ident else ident
    last_delivery = session.get("password_reset_delivery") or {}
    if last_delivery.get("identifier") == requested_as:
        _enforce_cooldown(last_delivery["sent_at"])

    teacher = (
        get_teacher_by_email(requested_as)
        if "@" in ident
        else get_teacher_for_password_reset(ident)
    )
    normalized_email = (teacher.get("email") or "").strip().lower() if teacher else ""
    if not normalized_email:
        session.pop("password_reset_otp", None)
        session["password_reset_delivery"] = {"identifier": requested_as, "sent_at": time.time()}
        return False

    teacher_id = teacher["teacher_id"]
    existing = session.get("password_reset_otp") or {}
    if existing.get("teacher_id") == teacher_id:
        _enforce_cooldown(existing.get("sent_at", 0))

    number = secure_random.randbelow(1_000_000)
    code = f"{number:06d}"
    if existing.get("teacher_id") == teacher_id and existing.get("otp_hash") == _reset_code_digest(teacher_id, normalized_email, code):
        code = f"{(number + 1 + secure_random.randbelow(999_999)) % 1_000_000:06d}"
    await asyncio.to_thread(send, *credentials, normalized_email, code)

    now = time.time()
    session["password_reset_delivery"] = {"identifier": requested_as, "sent_at": now}
    session["password_reset_otp"] = {
        "email": normalized_email,
        "teacher_id": teacher_id,
        "otp_hash": _reset_code_digest(teacher_id, normalized_email, code),
        "sent_at": now,
        "expires_at": now + 600,
        "attempts": 0,
        "code_verified": False,
    }
    return True


def verify_password_reset_code(reset_state: dict | None, code: str) -> bool:
    if not isinstance(reset_state, dict) or not isinstance(code, str):
        return False
    if time.time() >= reset_state.get("expires_at", 0):
        return False
    if reset_state.get("attempts", 0) >= 5:
        return False
    expected = reset_state.get("otp_hash")
    if not expected:
        return False
    actual = _reset_code_digest(
        reset_state.get("teacher_id"), reset_state.get("email", ""), code.strip()
    )
    return hmac.compare_digest(str(expected), actual)
