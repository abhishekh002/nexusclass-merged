"""Server-side client for Abstract's Email Intelligence API."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
import socket
from typing import Optional
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from app.core.config import get_env

API_URL = "https://emailreputation.abstractapi.com/v1/"
API_KEY_ENV = "ABSTRACT_EMAIL_REPUTATION_API_KEY"
REQUEST_TIMEOUT_SECONDS = 10
_EMAIL_PATTERN = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@"
    r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


class EmailIntelligenceError(Exception):
    """Base exception for Email Intelligence configuration and API failures."""


class EmailIntelligenceConfigurationError(EmailIntelligenceError):
    """Raised when the server-side API key is missing."""


class InvalidEmailError(EmailIntelligenceError, ValueError):
    """Raised when the supplied address is not a valid email shape."""


class EmailIntelligenceAuthenticationError(EmailIntelligenceError):
    """Raised when Abstract rejects the configured API key."""


class EmailIntelligenceQuotaError(EmailIntelligenceError):
    """Raised when the account has no remaining API credits."""


class EmailIntelligenceRateLimitError(EmailIntelligenceError):
    """Raised when the API request rate limit is reached."""


class EmailIntelligenceUpstreamError(EmailIntelligenceError):
    """Raised when Abstract or the network cannot complete the request."""


@dataclass(frozen=True)
class EmailIntelligenceResult:
    email_address: Optional[str]
    suggested_correction: Optional[str]
    deliverability_status: Optional[str]
    deliverability_detail: Optional[str]
    is_format_valid: Optional[bool]
    is_smtp_valid: Optional[bool]
    is_mx_valid: Optional[bool]
    is_disposable: Optional[bool]
    address_risk_status: Optional[str]
    domain_risk_status: Optional[str]


def _validate_email(email: str) -> str:
    if not isinstance(email, str):
        raise InvalidEmailError("Enter a valid email address.")
    value = email.strip()
    if (
        not value
        or len(value) > 254
        or len(value.rsplit("@", 1)[0]) > 64
        or not _EMAIL_PATTERN.fullmatch(value)
    ):
        raise InvalidEmailError("Enter a valid email address.")
    return value


def _optional_bool(container, key):
    value = container.get(key) if isinstance(container, dict) else None
    return value if isinstance(value, bool) else None


def _optional_string(container, key):
    value = container.get(key) if isinstance(container, dict) else None
    return value if isinstance(value, str) else None


def check_email_reputation(email: str) -> EmailIntelligenceResult:
    normalized_email = _validate_email(email)
    key = get_env(API_KEY_ENV)
    if not key:
        raise EmailIntelligenceConfigurationError(f"Configure {API_KEY_ENV} in .env.")

    request = Request(
        f"{API_URL}?{urlencode({'email': normalized_email})}",
        headers={
            "Accept": "application/json",
            "Authorization": f"Bearer {key}",
            "User-Agent": "NexusclassAI/1.0",
        },
    )
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        error.close()
        if error.code == 401:
            raise EmailIntelligenceAuthenticationError("Invalid Email Intelligence API key.") from error
        if error.code in (402, 403, 422):
            raise EmailIntelligenceQuotaError("Email Intelligence quota exceeded.") from error
        if error.code == 429:
            raise EmailIntelligenceRateLimitError("Email Intelligence rate limit reached.") from error
        raise EmailIntelligenceUpstreamError(f"Email Intelligence HTTP {error.code}") from error
    except (URLError, socket.timeout, TimeoutError, json.JSONDecodeError) as error:
        raise EmailIntelligenceUpstreamError(str(error)) from error

    if not isinstance(payload, dict):
        raise EmailIntelligenceUpstreamError("Abstract returned an unreadable response.")

    deliverability = payload.get("email_deliverability")
    quality = payload.get("email_quality")
    risk = payload.get("email_risk")
    return EmailIntelligenceResult(
        email_address=_optional_string(payload, "email_address"),
        suggested_correction=_optional_string(payload, "suggested_correction"),
        deliverability_status=_optional_string(deliverability, "status"),
        deliverability_detail=_optional_string(deliverability, "status_detail"),
        is_format_valid=_optional_bool(deliverability, "is_format_valid"),
        is_smtp_valid=_optional_bool(deliverability, "is_smtp_valid"),
        is_mx_valid=_optional_bool(deliverability, "is_mx_valid"),
        is_disposable=_optional_bool(quality, "is_disposable"),
        address_risk_status=_optional_string(risk, "address_risk_status"),
        domain_risk_status=_optional_string(risk, "domain_risk_status"),
    )
