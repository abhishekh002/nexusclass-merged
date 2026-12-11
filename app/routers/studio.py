"""AI Learning Studio API routes: file/image extraction and Gemini tutor chat."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Body, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse
from PIL import Image, UnidentifiedImageError

from app.ai.agent import ask_nexusclass_ai_async
from app.ai.document_reader import extract_document_text
from app.core.security import get_session, get_session_image, set_session_image

router = APIRouter(prefix="/api/studio", tags=["studio"])

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
IMAGE_FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
MAX_UPLOAD_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 16_000_000
ANSWER_FORMAT = r"""Start with the direct answer or a one-sentence summary. Match the detail to the question.
For longer answers, use short Markdown headings and concise paragraphs or lists. Use a numbered list when the steps have an order.
Write inline math as \( ... \) and display equations as \[ ... \] on their own lines. Keep equations out of code blocks.
For calculations, show the governing formula, define unfamiliar variables and units, substitute the values, and give the final result.
Only use formulas when they help answer the question. Keep simple answers short."""


def _err(message: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status_code)


@router.post("/extract")
async def api_studio_extract(request: Request, file: UploadFile = File(...)):
    try:
        payload = await file.read(MAX_UPLOAD_BYTES + 1)
    finally:
        await file.close()
    if len(payload) > MAX_UPLOAD_BYTES:
        return _err("Choose a file no larger than 5 MB.", status_code=413)
    fname = Path(file.filename or "upload").name[:255]
    if not payload:
        return _err("Uploaded file is empty.")

    ext = Path(fname).suffix.lower()
    session = get_session(request)

    if ext in IMAGE_EXTS:
        try:
            with Image.open(BytesIO(payload)) as image:
                mime = IMAGE_FORMATS.get(image.format)
                if not mime or image.width * image.height > MAX_IMAGE_PIXELS:
                    return _err("Choose a PNG, JPEG, or WebP image under 16 megapixels.")
                image.verify()
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError, SyntaxError):
            return _err("The uploaded file is not a readable image.")
        set_session_image(request, payload)
        session["studio_attached"] = {
            "kind": "image",
            "filename": fname,
            "mime_type": mime,
        }
        return {
            "ok": True,
            "kind": "image",
            "filename": fname,
            "message": f"Image {fname} attached for Gemini vision analysis.",
        }

    try:
        extracted = extract_document_text(fname, payload)
    except ValueError as exc:
        return _err(str(exc), status_code=400)

    set_session_image(request, None)
    session["studio_attached"] = {
        "kind": "document",
        "filename": fname,
        "text": extracted,
    }
    return {
        "ok": True,
        "kind": "document",
        "filename": fname,
        "preview": extracted[:600],
        "chars": len(extracted),
        "message": f"Extracted {len(extracted):,} characters from {fname}.",
    }


@router.post("/clear-file")
async def api_studio_clear_file(request: Request):
    get_session(request).pop("studio_attached", None)
    set_session_image(request, None)
    return {"ok": True}


@router.post("/chat")
async def api_studio_chat(
    request: Request,
    message: str = Form(...),
    mode: str = Form("understand"),
    history_json: str = Form("[]"),
    include_attachment: bool = Form(True),
):
    import json

    msg = message.strip()
    if not msg:
        return _err("Enter a question or prompt first.")
    if len(msg) > 8000 or len(history_json) > 100_000:
        return _err("The message or conversation history is too long.", status_code=413)

    try:
        history = json.loads(history_json)
        if not isinstance(history, list):
            history = []
    except Exception:
        history = []

    mode_prefix = {
        "understand": "Focus on clear intuition, step-by-step reasoning, and concrete examples.",
        "notes": (
            "Write concise study notes for the requested topic or attached material. "
            "Use Key Ideas, Formulas, and a Worked Example when they fit the topic. "
            "Put definitions and variable meanings next to the concepts they explain."
        ),
        "plan": "Structure the response as an actionable lesson or study plan with time blocks and checkpoints.",
        "practice": "Provide practice questions (MCQs or problems) followed by concise solutions and explanations.",
    }.get(mode, "")

    session = get_session(request)
    attached = session.get("studio_attached") if include_attachment else None

    prompt_parts = [ANSWER_FORMAT]
    if mode_prefix:
        prompt_parts.append(f"[Studio Mode: {mode.upper()} — {mode_prefix}]")

    image_bytes = None
    image_mime = None
    if attached:
        if attached.get("kind") == "document" and attached.get("text"):
            prompt_parts.append(
                f"Attached study document ({attached['filename']}):\n"
                f"<study_document>\n{attached['text'][:18000]}\n</study_document>"
            )
        elif attached.get("kind") == "image":
            image_bytes = get_session_image(request)
            image_mime = attached.get("mime_type") or "image/jpeg"
            prompt_parts.append(f"The learner attached an image ({attached['filename']}).")

    prompt_parts.append(msg)
    full_prompt = "\n\n".join(prompt_parts)

    try:
        reply = await ask_nexusclass_ai_async(
            full_prompt,
            conversation_history=history,
            image_bytes=image_bytes,
            image_mime_type=image_mime,
        )
    except Exception as exc:
        return _err(f"AI Studio could not reply right now: {exc}", status_code=500)

    return {"ok": True, "reply": reply}
