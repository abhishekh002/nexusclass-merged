"""Telegram Alerts configuration and test routes."""

from __future__ import annotations

from fastapi import APIRouter, Body, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from app.core.config import get_env
from app.core.security import get_current_teacher
from app.services.telegram_alerts import (
    detect_bot_chat_id,
    get_telegram_status,
    logout_mtproto,
    save_bot_config,
    save_target_chat,
    send_telegram_alert,
    start_mtproto_login,
    verify_mtproto_code,
)

def require_telegram_admin(request: Request) -> None:
    teacher = get_current_teacher(request)
    if not teacher:
        raise HTTPException(401, "Sign in with an authorized teacher account to configure Telegram.")
    allowed = {email.strip().casefold() for email in get_env("TELEGRAM_ADMIN_EMAILS").split(",") if email.strip()}
    if str(teacher.get("email") or "").casefold() not in allowed:
        raise HTTPException(403, "This teacher account does not have Telegram configuration access.")


router = APIRouter(
    prefix="/api/telegram", tags=["telegram"], dependencies=[Depends(require_telegram_admin)]
)


def _err(msg: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": msg}, status_code=status_code)


@router.get("/status")
async def api_telegram_status():
    return {"ok": True, **(await get_telegram_status())}


@router.post("/mtproto/send-code")
async def api_mtproto_send_code(payload: dict = Body(...)):
    try:
        res = await start_mtproto_login(str(payload.get("phone") or ""))
    except Exception as exc:
        return _err(str(exc))
    return res


@router.post("/mtproto/verify-code")
async def api_mtproto_verify_code(payload: dict = Body(...)):
    try:
        res = await verify_mtproto_code(
            str(payload.get("code") or ""),
            str(payload.get("password") or ""),
            str(payload.get("target_chat") or ""),
        )
    except Exception as exc:
        return _err(str(exc))
    if not res.get("ok"):
        return JSONResponse(res, status_code=400 if not res.get("needs_password") else 200)
    return res


@router.post("/mtproto/logout")
async def api_mtproto_logout():
    await logout_mtproto()
    return {"ok": True}


@router.post("/target")
async def api_telegram_target(payload: dict = Body(...)):
    target = save_target_chat(str(payload.get("target_chat") or "me"))
    return {"ok": True, "target_chat": target}


@router.post("/bot/save")
async def api_telegram_bot_save(payload: dict = Body(...)):
    try:
        save_bot_config(
            str(payload.get("bot_token") or ""),
            str(payload.get("chat_id") or ""),
        )
    except Exception as exc:
        return _err(str(exc))
    return {"ok": True, "message": "Telegram Bot settings saved."}


@router.post("/bot/detect-chat")
async def api_telegram_bot_detect_chat(payload: dict = Body(default={})):
    try:
        res = detect_bot_chat_id(str(payload.get("bot_token") or ""))
    except Exception as exc:
        return _err(str(exc))
    return {"ok": True, **res}


@router.post("/test")
async def api_telegram_test(payload: dict = Body(default={})):
    msg = str(payload.get("message") or "").strip() or (
        "✅ <b>Nexusclass AI</b>\nTelegram live test notifications are connected and active!"
    )
    preferred = payload.get("preferred")
    try:
        res = await send_telegram_alert(msg, preferred=preferred)
    except Exception as exc:
        return _err(str(exc))
    return {"ok": True, **res}
