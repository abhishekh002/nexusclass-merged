"""Built-in Telegram Alerts service supporting both Telethon MTProto (api_id/api_hash) and Bot API."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from app.core.config import PROJECT_ROOT, get_env

logger = logging.getLogger(__name__)
LOCAL_TIMEZONE = ZoneInfo("Asia/Kolkata")
CONFIG_STATE_PATH = PROJECT_ROOT / ".secrets" / ".telegram_state.json"

# Active pending login client held between send-code and verify-code steps
_PENDING_LOGIN: dict[str, Any] = {}


def _load_state() -> dict[str, Any]:
    if not CONFIG_STATE_PATH.is_file():
        return {}
    try:
        data = json.loads(CONFIG_STATE_PATH.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_state(updates: dict[str, Any]) -> dict[str, Any]:
    state = _load_state()
    state.update(updates)
    CONFIG_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    CONFIG_STATE_PATH.write_text(json.dumps(state, indent=2), encoding="utf-8")
    return state


def _api_credentials() -> tuple[int, str]:
    raw_id = get_env("TELEGRAM_API_ID")
    api_hash = get_env("TELEGRAM_API_HASH")
    if not raw_id or not api_hash:
        raise RuntimeError("Configure TELEGRAM_API_ID and TELEGRAM_API_HASH in .env first.")
    try:
        api_id = int(raw_id)
    except ValueError as exc:
        raise RuntimeError("TELEGRAM_API_ID must be a numeric integer.") from exc
    return api_id, api_hash


def _bot_config() -> tuple[str, str]:
    state = _load_state()
    token = str(state.get("bot_token") or get_env("TELEGRAM_BOT_TOKEN") or "").strip()
    chat_id = str(state.get("bot_chat_id") or get_env("TELEGRAM_BOT_CHAT_ID") or "").strip()
    return token, chat_id


def _mtproto_target_chat() -> str:
    state = _load_state()
    return str(state.get("target_chat") or get_env("TELEGRAM_TARGET_CHAT") or "me").strip() or "me"


def save_bot_config(bot_token: str, chat_id: str) -> dict[str, Any]:
    existing_token, _ = _bot_config()
    token = bot_token.strip() or existing_token
    cid = chat_id.strip()
    if not token:
        raise ValueError("Enter your BotFather token (or set TELEGRAM_BOT_TOKEN in .secrets/secrets.toml).")
    if not cid:
        raise ValueError("Enter a Chat ID or click Auto-Detect My Chat ID after messaging your bot.")
    return _save_state({"bot_token": token, "bot_chat_id": cid})


def detect_bot_chat_id(bot_token: str = "") -> dict[str, Any]:
    """Poll Telegram getUpdates for the configured bot to auto-discover the user's or group's Chat ID."""
    existing_token, _ = _bot_config()
    token = bot_token.strip() or existing_token
    if not token:
        raise ValueError("Set TELEGRAM_BOT_TOKEN in .secrets/secrets.toml or paste it first.")

    url = f"https://api.telegram.org/bot{token}/getUpdates?limit=25"
    req = Request(url, headers={"User-Agent": "NexusclassAI/1.0"})
    try:
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        raise RuntimeError(f"Telegram API error (HTTP {err.code}). Check your bot token.") from err
    except URLError as err:
        raise RuntimeError(f"Could not reach Telegram API: {err}") from err

    if not data.get("ok"):
        raise RuntimeError(data.get("description") or "Telegram getUpdates failed.")

    chats: list[dict[str, Any]] = []
    seen: set[str] = set()
    for upd in reversed(data.get("result") or []):
        msg = upd.get("message") or upd.get("edited_message") or upd.get("channel_post") or upd.get("my_chat_member") or {}
        chat = msg.get("chat") if isinstance(msg, dict) else None
        if not isinstance(chat, dict) or chat.get("id") is None:
            continue
        cid = str(chat["id"])
        if cid in seen:
            continue
        seen.add(cid)
        label = (
            chat.get("title")
            or " ".join(p for p in [chat.get("first_name") or "", chat.get("last_name") or ""] if p).strip()
            or chat.get("username")
            or cid
        )
        chats.append({"chat_id": cid, "type": chat.get("type", "private"), "label": label, "username": chat.get("username") or ""})

    if not chats:
        raise RuntimeError(
            "No messages found yet. Open your bot in Telegram, press Start (or send 'hi'), then click Auto-Detect again."
        )

    primary = chats[0]
    _save_state({"bot_token": token, "bot_chat_id": primary["chat_id"]})
    return {"chat_id": primary["chat_id"], "label": primary["label"], "chats": chats}


def save_target_chat(target_chat: str) -> str:
    val = target_chat.strip() or "me"
    _save_state({"target_chat": val})
    return val


async def get_telegram_status() -> dict[str, Any]:
    state = _load_state()
    bot_token, bot_chat_id = _bot_config()
    has_api = bool(get_env("TELEGRAM_API_ID") and get_env("TELEGRAM_API_HASH"))
    session_str = str(state.get("mtproto_session") or "").strip()
    mtproto_user = state.get("mtproto_user")

    mtproto_connected = bool(session_str and mtproto_user)
    return {
        "has_api_credentials": has_api,
        "api_id": get_env("TELEGRAM_API_ID"),
        "mtproto_connected": mtproto_connected,
        "mtproto_user": mtproto_user,
        "target_chat": _mtproto_target_chat(),
        "bot_token_present": bool(bot_token),
        "bot_configured": bool(bot_token and bot_chat_id),
        "bot_chat_id": bot_chat_id,
        "any_active": mtproto_connected or bool(bot_token and bot_chat_id),
    }


async def start_mtproto_login(phone: str) -> dict[str, Any]:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    clean_phone = phone.strip()
    if not clean_phone:
        raise ValueError("Enter your Telegram phone number with country code (e.g. +919876543210).")

    api_id, api_hash = _api_credentials()
    prev_client = _PENDING_LOGIN.get("client")
    if prev_client is not None:
        try:
            await prev_client.disconnect()
        except Exception:
            pass

    client = TelegramClient(StringSession(), api_id, api_hash)
    await client.connect()
    sent = await client.send_code_request(clean_phone)
    _PENDING_LOGIN["client"] = client
    _PENDING_LOGIN["phone"] = clean_phone
    _PENDING_LOGIN["phone_code_hash"] = sent.phone_code_hash
    return {"ok": True, "phone": clean_phone, "message": f"OTP code sent to {clean_phone} via Telegram."}


async def verify_mtproto_code(code: str, password: str = "", target_chat: str = "") -> dict[str, Any]:
    from telethon.errors import SessionPasswordNeededError

    client = _PENDING_LOGIN.get("client")
    phone = _PENDING_LOGIN.get("phone")
    phone_code_hash = _PENDING_LOGIN.get("phone_code_hash")
    if client is None or not phone or not phone_code_hash:
        raise RuntimeError("Request a Telegram login code first.")

    clean_code = code.strip()
    if not clean_code and not password.strip():
        raise ValueError("Enter the verification code sent to your Telegram app.")

    try:
        if clean_code and not _PENDING_LOGIN.get("needs_password"):
            await client.sign_in(phone=phone, code=clean_code, phone_code_hash=phone_code_hash)
        elif password.strip():
            await client.sign_in(password=password.strip())
    except SessionPasswordNeededError:
        _PENDING_LOGIN["needs_password"] = True
        if password.strip():
            await client.sign_in(password=password.strip())
        else:
            return {"ok": False, "needs_password": True, "error": "Two-step verification enabled. Enter your Telegram cloud password."}

    me = await client.get_me()
    session_str = client.session.save()
    user_info = {
        "id": me.id,
        "name": " ".join(p for p in [me.first_name or "", me.last_name or ""] if p).strip() or "Telegram User",
        "username": me.username or "",
        "phone": phone,
    }
    updates: dict[str, Any] = {
        "mtproto_session": session_str,
        "mtproto_user": user_info,
    }
    if target_chat.strip():
        updates["target_chat"] = target_chat.strip()
    _save_state(updates)

    try:
        await client.disconnect()
    except Exception:
        pass
    _PENDING_LOGIN.clear()
    return {"ok": True, "user": user_info, "target_chat": _mtproto_target_chat()}


async def logout_mtproto() -> None:
    state = _load_state()
    session_str = str(state.get("mtproto_session") or "").strip()
    if session_str:
        try:
            from telethon import TelegramClient
            from telethon.sessions import StringSession

            api_id, api_hash = _api_credentials()
            client = TelegramClient(StringSession(session_str), api_id, api_hash)
            await client.connect()
            await client.log_out()
            await client.disconnect()
        except Exception:
            pass
    _save_state({"mtproto_session": "", "mtproto_user": None})


def _send_via_bot_api(token: str, chat_id: str, text: str) -> dict[str, Any]:
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps({
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }).encode("utf-8")
    req = Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "NexusclassAI/1.0"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except HTTPError as err:
        body = err.read().decode("utf-8", errors="ignore")
        raise RuntimeError(f"Telegram Bot API error (HTTP {err.code}): {body[:300]}") from err
    except URLError as err:
        raise RuntimeError(f"Could not reach Telegram Bot API: {err}") from err
    if not data.get("ok"):
        raise RuntimeError(data.get("description") or "Telegram Bot API rejected message.")
    return {"channel": "bot_api", "chat_id": chat_id}


async def _send_via_mtproto(text: str, target_chat: str | None = None) -> dict[str, Any]:
    from telethon import TelegramClient
    from telethon.sessions import StringSession

    state = _load_state()
    session_str = str(state.get("mtproto_session") or "").strip()
    if not session_str:
        raise RuntimeError("Connect your Telegram account via Phone + OTP first.")

    api_id, api_hash = _api_credentials()
    dest = (target_chat or _mtproto_target_chat() or "me").strip()
    if dest.lstrip("-").isdigit():
        dest_entity: Any = int(dest)
    else:
        dest_entity = dest

    client = TelegramClient(StringSession(session_str), api_id, api_hash)
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise RuntimeError("Telegram session expired. Please sign in again.")
        try:
            await client.send_message(dest_entity, text, parse_mode="html")
        except ValueError:
            # Resolve display name (e.g., "Abhishekh tiwari") via dialogs, or fall back to Saved Messages ("me")
            resolved = None
            if isinstance(dest_entity, str) and dest_entity.lower() != "me":
                needle = dest_entity.lower()
                async for dialog in client.iter_dialogs(limit=50):
                    if (dialog.name or "").strip().lower() == needle:
                        resolved = dialog.entity
                        break
            target = resolved if resolved is not None else "me"
            await client.send_message(target, text, parse_mode="html")
            dest = str(target if target == "me" else getattr(target, "id", dest))
    finally:
        await client.disconnect()
    return {"channel": "mtproto", "target_chat": dest}


async def send_telegram_alert(text: str, preferred: str | None = None) -> dict[str, Any]:
    """Send a Telegram alert via Telethon MTProto or Bot API, with automatic fallback."""
    bot_token, bot_chat_id = _bot_config()
    state = _load_state()
    has_mtproto = bool(state.get("mtproto_session"))

    if preferred == "bot" and bot_token and bot_chat_id:
        return _send_via_bot_api(bot_token, bot_chat_id, text)
    if preferred == "mtproto" and has_mtproto:
        return await _send_via_mtproto(text)

    if has_mtproto:
        try:
            return await _send_via_mtproto(text)
        except Exception as mt_err:
            if bot_token and bot_chat_id:
                logger.warning("MTProto send failed (%s); falling back to Bot API.", mt_err)
                return _send_via_bot_api(bot_token, bot_chat_id, text)
            raise
    if bot_token and bot_chat_id:
        return _send_via_bot_api(bot_token, bot_chat_id, text)

    raise RuntimeError("No Telegram channel is configured yet. Connect MTProto in Telegram Setup.")


def format_live_test_alert(test: dict[str, Any], subject_name: str = "") -> str:
    title = str(test.get("title") or "Course Live Test")
    topics = ", ".join(test.get("topics") or []) or "General"
    dur = int(test.get("duration_minutes") or 45)
    start_raw = str(test.get("scheduled_start") or "")
    try:
        start_dt = datetime.fromisoformat(start_raw.replace("Z", "+00:00"))
        start_str = start_dt.astimezone(LOCAL_TIMEZONE).strftime("%d %b %Y, %I:%M %p IST")
    except Exception:
        start_str = start_raw

    subj_line = f"<b>Course:</b> {subject_name}\n" if subject_name else ""
    return (
        "📢 <b>Nexusclass AI · Live Test Published</b>\n\n"
        f"<b>Title:</b> {title}\n"
        f"{subj_line}"
        f"<b>Schedule:</b> {start_str}\n"
        f"<b>Duration:</b> {dur} minutes\n"
        f"<b>Topics:</b> {topics}\n\n"
        "Open Nexusclass AI Student Portal → Live Tests to join on time."
    )


async def notify_live_test_published(test: dict[str, Any], subject_name: str = "") -> dict[str, Any]:
    status = await get_telegram_status()
    if not status["any_active"]:
        return {"sent": False, "reason": "not_configured"}
    try:
        msg = format_live_test_alert(test, subject_name)
        res = await send_telegram_alert(msg)
        return {"sent": True, **res}
    except Exception as exc:
        logger.warning("Telegram live test alert failed: %s", exc)
        return {"sent": False, "error": str(exc)}
