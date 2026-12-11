"""Application settings (reading private API keys from .secrets/secrets.toml) and Supabase client helpers."""

from __future__ import annotations

import base64
import binascii
import json
import os
import tomllib
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from supabase import Client, create_client

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SECRETS_PATH = Path(
    os.environ.get("NEXUSCLASS_CONFIG_FILE") or PROJECT_ROOT / ".secrets" / "secrets.toml"
).expanduser()

load_dotenv(PROJECT_ROOT / ".env")


@lru_cache(maxsize=1)
def load_secrets_file() -> dict[str, str]:
    """Load private API keys and secrets from .secrets/secrets.toml."""
    if not SECRETS_PATH.is_file():
        return {}
    with open(SECRETS_PATH, "rb") as f:
        raw: dict[str, Any] = tomllib.load(f)
    return {str(k): str(v).strip() for k, v in raw.items() if v is not None}


def get_env(name: str, default: str = "") -> str:
    """Return a setting from .secrets/secrets.toml, environment variables, or default."""
    secrets = load_secrets_file()
    val = secrets.get(name) or secrets.get(name.lower()) or os.environ.get(name)
    if val is None or not str(val).strip():
        return default
    return str(val).strip()


def _legacy_key_role(key: str) -> str | None:
    try:
        payload = key.split(".")[1]
        decoded = base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4))
        return json.loads(decoded).get("role")
    except (IndexError, AttributeError, ValueError, binascii.Error):
        return None


def exam_client_config(base_path: str = "") -> dict[str, str]:
    """Return only an anon JWT or publishable key for the browser."""
    url = get_env("SUPABASE_URL")
    key = get_env("SUPABASE_PUBLISHABLE_KEY") or get_env("SUPABASE_ANON_KEY") or get_env("SUPABASE_KEY")
    is_public = key.startswith("sb_publishable_") or _legacy_key_role(key) == "anon"
    return {"url": url if is_public else "", "anonKey": key if is_public else "", "basePath": base_path}


@lru_cache(maxsize=1)
def get_supabase_admin_client() -> Client:
    """Return the server-side Supabase admin client."""
    url = get_env("SUPABASE_URL")
    service_key = get_env("SUPABASE_SECRET_KEY") or get_env("SUPABASE_SERVICE_ROLE_KEY")
    if not url or not (service_key.startswith("sb_secret_") or _legacy_key_role(service_key) == "service_role"):
        raise RuntimeError(
            "Configure SUPABASE_SECRET_KEY in .env or .secrets/secrets.toml. "
            "Older projects can use SUPABASE_SERVICE_ROLE_KEY."
        )
    return create_client(url, service_key)

