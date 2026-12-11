"""Email OTP verification codes for teacher account registration."""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import math
import secrets as secure_random
import time

from app.core.config import get_env
from app.services.gmail_email import send_gmail_verification_otp
from app.services.resend_email import send_email_verification_otp

OTP_RESEND_SECONDS = 60
OTP_TTL_SECONDS = 600
OTP_MAX_ATTEMPTS = 5


class VerificationCooldown(RuntimeError):
    def __init__(self, retry_after_seconds: int):
        super().__init__("Wait before requesting another verification code.")
        self.retry_after_seconds = retry_after_seconds


def _otp_secret() -> str:
    secret = get_env("PASSWORD_RESET_SECRET") or get_env("SESSION_SECRET")
    if not secret:
        raise RuntimeError("Configure PASSWORD_RESET_SECRET or SESSION_SECRET in .env.")
    return secret


def _signup_code_digest(email: str, code: str) -> str:
    secret = _otp_secret()
    message = f"teacher-signup\0{email.strip().lower()}\0{code}".encode("utf-8")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _enforce_cooldown(sent_at: float) -> None:
    remaining = math.ceil(sent_at + OTP_RESEND_SECONDS - time.time())
    if remaining > 0:
        raise VerificationCooldown(remaining)


async def request_teacher_signup_otp(email: str, session: dict) -> None:
    api_key = get_env("RESEND_API_KEY")
    from_email = get_env("RESEND_FROM_EMAIL")
    gmail_address = get_env("GMAIL_SMTP_EMAIL")
    gmail_app_password = get_env("GMAIL_APP_PASSWORD")
    if api_key and from_email:
        send = send_email_verification_otp
        credentials = (api_key, from_email)
    elif gmail_address and gmail_app_password:
        send = send_gmail_verification_otp
        credentials = (gmail_address, gmail_app_password)
    else:
        raise RuntimeError("Email verification delivery is unavailable. Contact the system administrator.")
    _otp_secret()

    normalized_email = email.strip().lower()
    existing = session.get("teacher_signup_otp") or {}
    if existing.get("email") == normalized_email and existing.get("sent_at"):
        _enforce_cooldown(float(existing["sent_at"]))

    number = secure_random.randbelow(1_000_000)
    code = f"{number:06d}"
    if existing.get("email") == normalized_email and existing.get("otp_hash") == _signup_code_digest(normalized_email, code):
        code = f"{(number + 1 + secure_random.randbelow(999_999)) % 1_000_000:06d}"

    await asyncio.to_thread(send, *credentials, normalized_email, code)

    now = time.time()
    session["teacher_signup_otp"] = {
        "email": normalized_email,
        "otp_hash": _signup_code_digest(normalized_email, code),
        "sent_at": now,
        "expires_at": now + OTP_TTL_SECONDS,
        "attempts": 0,
        "verified": False,
    }


def verify_teacher_signup_otp(state: dict | None, email: str, code: str) -> bool:
    if not isinstance(state, dict) or not isinstance(code, str):
        return False
    normalized_email = email.strip().lower()
    if state.get("email") != normalized_email:
        return False
    if time.time() >= state.get("expires_at", 0):
        return False
    if state.get("attempts", 0) >= OTP_MAX_ATTEMPTS:
        return False
    expected = state.get("otp_hash")
    if not expected:
        return False
    actual = _signup_code_digest(normalized_email, code.strip())
    return hmac.compare_digest(str(expected), actual)
