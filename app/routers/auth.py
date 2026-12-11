"""Authentication & biometric registration API routes."""

from __future__ import annotations

import logging
import time
from typing import Optional

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse
from postgrest.exceptions import APIError

from app.core.security import clear_session, get_session, start_session
from app.db.db import (
    check_teacher_email_exists,
    check_teacher_exists,
    create_student,
    create_teacher,
    enroll_student_to_subject,
    get_subject_by_code,
    teacher_login,
    update_teacher_password,
)
from app.pipelines.face_pipeline import (
    bytes_to_rgb_array,
    get_face_embeddings,
    identify_student_by_face,
    train_classifier,
)
from app.pipelines.voice_pipeline import get_voice_embedding
from app.services.email_intelligence import EmailIntelligenceError, check_email_reputation
from app.services.email_verification import (
    OTP_RESEND_SECONDS,
    VerificationCooldown,
    request_teacher_signup_otp,
    verify_teacher_signup_otp,
)
from app.services.password_reset import (
    RESET_RESEND_SECONDS,
    PasswordResetCooldown,
    request_password_reset,
    verify_password_reset_code,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/auth", tags=["auth"])


def _err(message: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status_code)


@router.post("/logout")
async def api_logout(request: Request):
    clear_session(request)
    return {"ok": True}


def _validate_teacher_email_format(email: str) -> str | None:
    temail = email.strip().lower()
    email_parts = temail.rsplit("@", 1)
    if len(email_parts) != 2 or not email_parts[0] or "." not in email_parts[1]:
        return None
    return temail


def _check_email_reputation_or_warn(temail: str) -> tuple[str | None, str | None]:
    try:
        reputation = check_email_reputation(temail)
    except EmailIntelligenceError as exc:
        return None, (
            f"Email reputation check skipped ({exc}). "
            "Make sure you have access to this inbox for verification."
        )
    if reputation.is_format_valid is False or reputation.is_mx_valid is False:
        return "That email address or its domain cannot receive email.", None
    if reputation.is_disposable is True:
        return "Please register with a permanent institutional or personal email.", None
    if reputation.deliverability_status == "undeliverable":
        return "That email address appears unable to receive email.", None
    return None, None


@router.post("/teacher/register/send-otp")
async def api_teacher_register_send_otp(
    request: Request,
    email: str = Form(...),
):
    temail = _validate_teacher_email_format(email)
    if not temail:
        return _err("Enter a valid email address.")

    try:
        if check_teacher_email_exists(temail):
            return _err("That email address is already in use.")
        rep_err, warning = _check_email_reputation_or_warn(temail)
        if rep_err:
            return _err(rep_err)
    except APIError as exc:
        return _err(f"Could not check email: {exc.message}", status_code=500)
    except Exception as exc:
        return _err(f"Email check error: {exc}", status_code=500)

    try:
        await request_teacher_signup_otp(temail, get_session(request))
    except VerificationCooldown as exc:
        return JSONResponse(
            {
                "ok": False,
                "error": str(exc),
                "retry_after_seconds": exc.retry_after_seconds,
            },
            status_code=429,
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )
    except RuntimeError as exc:
        return _err(str(exc), status_code=400)
    except Exception:
        return _err("Could not send the verification code. Please try again later.", status_code=502)

    return {
        "ok": True,
        "message": f"A 6-digit verification code was sent to {temail}.",
        "resend_after_seconds": OTP_RESEND_SECONDS,
        "warning": warning,
    }


@router.post("/teacher/register/verify-otp")
async def api_teacher_register_verify_otp(
    request: Request,
    email: str = Form(...),
    code: str = Form(...),
):
    temail = _validate_teacher_email_format(email)
    if not temail:
        return _err("Enter a valid email address.")

    session = get_session(request)
    state = session.get("teacher_signup_otp")
    if not state or state.get("email") != temail:
        return _err("Request a verification code for this email first.")
    if time.time() >= state.get("expires_at", 0):
        session.pop("teacher_signup_otp", None)
        return _err("That verification code expired. Request a new code.")
    if state.get("attempts", 0) >= 5:
        return _err("Too many incorrect attempts. Request a new verification code.")

    if not verify_teacher_signup_otp(state, temail, code):
        state["attempts"] = state.get("attempts", 0) + 1
        return _err("Invalid verification code.")

    state["verified"] = True
    state["verified_at"] = time.time()
    return {
        "ok": True,
        "verified": True,
        "email": temail,
        "message": "Email verified! You can now complete registration.",
    }


@router.post("/teacher/register")
async def api_teacher_register(
    request: Request,
    username: str = Form(...),
    name: str = Form(...),
    email: str = Form(...),
    password: str = Form(...),
    confirm_password: str = Form(""),
    require_email_verification: str = Form(""),
):
    uname = username.strip()
    tname = name.strip()
    temail = _validate_teacher_email_format(email) or ""
    if not all((uname, tname, email.strip(), password)):
        return _err("All fields are required.")
    if not temail:
        return _err("Enter a valid email address.")
    if confirm_password and password != confirm_password:
        return _err("Passwords don't match.")
    if len(password) < 6:
        return _err("Password must be at least 6 characters.")

    session = get_session(request)
    if require_email_verification == "1":
        otp_state = session.get("teacher_signup_otp")
        if (
            not isinstance(otp_state, dict)
            or not otp_state.get("verified")
            or otp_state.get("email") != temail
            or time.time() >= otp_state.get("expires_at", 0) + 900
        ):
            return _err("Please verify your institutional email with the 6-digit OTP before creating your account.")

    warning = None
    try:
        if check_teacher_exists(uname):
            return _err("That username is already taken.")
        if check_teacher_email_exists(temail):
            return _err("That email address is already in use.")

        rep_err, warning = _check_email_reputation_or_warn(temail)
        if rep_err:
            return _err(rep_err)

        created = create_teacher(uname, password, tname, temail)
    except APIError as exc:
        return _err(f"Could not register teacher: {exc.message}", status_code=500)
    except Exception as exc:
        return _err(f"Registration error: {exc}", status_code=500)

    if not created:
        return _err("Could not create the teacher account. Please try again.", status_code=500)
    session.pop("teacher_signup_otp", None)
    teacher = {key: created[0][key] for key in ("teacher_id", "name", "username", "email") if key in created[0]}
    return {
        "ok": True,
        "message": "Account created successfully. Sign in to open your teacher workspace.",
        "warning": warning,
        "teacher": teacher,
    }


@router.post("/teacher/login")
async def api_teacher_login(
    request: Request,
    email: str = Form(...),
    password: str = Form(...),
):
    temail = email.strip().lower()
    if not temail or not password:
        return _err("Enter your email and password.")

    try:
        teacher = teacher_login(temail, password)
    except Exception as exc:
        return _err(f"Login failed: {exc}", status_code=500)

    if not teacher:
        return _err("Invalid email or password.", status_code=401)

    start_session(request, "teacher", teacher)
    return {"ok": True, "redirect": "/teacher", "teacher": teacher}


@router.post("/teacher/reset/request")
async def api_teacher_reset_request(
    request: Request,
    email: str = Form(...),
):
    ident = email.strip()
    if not ident:
        return _err("Enter your registered faculty email or username.")

    try:
        await request_password_reset(ident, get_session(request))
    except PasswordResetCooldown as exc:
        return JSONResponse(
            {
                "ok": False,
                "error": str(exc),
                "retry_after_seconds": exc.retry_after_seconds,
            },
            status_code=429,
            headers={"Retry-After": str(exc.retry_after_seconds)},
        )
    except RuntimeError as exc:
        return _err(str(exc), status_code=400)
    except Exception:
        return _err("Could not send a reset code. Please try again later.", status_code=502)
    return {
        "ok": True,
        "message": "If the account has a registered email, a 6-digit code was sent.",
        "resend_after_seconds": RESET_RESEND_SECONDS,
    }


@router.post("/teacher/reset/verify")
async def api_teacher_reset_verify(request: Request, code: str = Form(...)):
    session = get_session(request)
    state = session.get("password_reset_otp")
    if not state:
        return _err("Request a reset code first.")
    if time.time() >= state.get("expires_at", 0):
        session.pop("password_reset_otp", None)
        return _err("That verification code expired. Request a new code.")
    if state.get("attempts", 0) >= 5:
        return _err("Too many attempts. Request a new verification code.")

    if not verify_password_reset_code(state, code):
        state["attempts"] = state.get("attempts", 0) + 1
        return _err("Invalid verification code.")

    state["code_verified"] = True
    return {"ok": True, "message": "Code verified. Choose a new password."}


@router.post("/teacher/reset/complete")
async def api_teacher_reset_complete(
    request: Request,
    new_password: str = Form(...),
    confirm_password: str = Form(...),
):
    session = get_session(request)
    state = session.get("password_reset_otp")
    if not state or not state.get("code_verified"):
        return _err("Verify your reset code before setting a new password.")
    if time.time() >= state.get("expires_at", 0):
        session.pop("password_reset_otp", None)
        return _err("That verification code expired. Request a new code.")
    if new_password != confirm_password:
        return _err("Passwords do not match.")
    if len(new_password) < 6:
        return _err("Password must be at least 6 characters.")

    try:
        updated = update_teacher_password(state["teacher_id"], new_password)
    except Exception as exc:
        return _err(f"Could not update password: {exc}", status_code=500)
    if not updated:
        return _err("Could not update password. Try again.", status_code=500)

    session.pop("password_reset_otp", None)
    session.pop("password_reset_delivery", None)
    return {"ok": True, "message": "Password updated. You can now sign in."}


@router.post("/student/face-login")
async def api_student_face_login(
    request: Request,
    image: UploadFile = File(...),
    join_code: Optional[str] = Form(None),
):
    payload = await image.read()
    if not payload:
        return _err("Capture or upload a clear photo of your face.")

    try:
        rgb = bytes_to_rgb_array(payload)
        student = identify_student_by_face(rgb)
    except ValueError as exc:
        return _err(str(exc), status_code=401)
    except Exception as exc:
        logger.exception("Face login error")
        return _err(f"Face recognition failed: {exc}", status_code=500)

    enrolled_subject = None
    if join_code and join_code.strip():
        subj = get_subject_by_code(join_code.strip())
        if subj:
            try:
                enroll_student_to_subject(student["student_id"], subj["subject_id"])
                enrolled_subject = subj
            except Exception:
                pass

    start_session(request, "student", student)
    return {
        "ok": True,
        "redirect": "/student",
        "student": student,
        "enrolled_subject": enrolled_subject,
    }


@router.post("/student/register")
async def api_student_register(
    request: Request,
    name: str = Form(...),
    registration_number: str = Form(...),
    join_code: Optional[str] = Form(None),
    face_image: UploadFile = File(...),
    voice_audio: Optional[UploadFile] = File(None),
):
    sname = name.strip()
    reg_no = registration_number.strip()
    if not sname or not reg_no:
        return _err("Full name and Registration No. are required.")

    face_bytes = await face_image.read()
    if not face_bytes:
        return _err("Capture or upload a Face ID photo to register.")

    try:
        rgb = bytes_to_rgb_array(face_bytes)
        encodings = get_face_embeddings(rgb)
    except Exception as exc:
        return _err(f"Could not read the face image: {exc}", status_code=400)

    if not encodings:
        return _err("No face detected in the sample. Center your face in good lighting and try again.")
    if len(encodings) > 1:
        return _err("Multiple faces detected. Only the registering student should appear in the frame.")

    face_embedding = encodings[0].tolist()

    voice_embedding = None
    if voice_audio is not None:
        audio_bytes = await voice_audio.read()
        if audio_bytes:
            try:
                voice_embedding = get_voice_embedding(audio_bytes)
            except Exception as exc:
                return _err(f"Could not process voice sample: {exc}", status_code=400)

    try:
        created = create_student(
            sname,
            registration_number=reg_no,
            face_embedding=face_embedding,
            voice_embedding=voice_embedding,
        )
    except APIError as exc:
        return _err(f"Could not create student profile: {exc.message}", status_code=500)
    except Exception as exc:
        return _err(f"Registration failed: {exc}", status_code=500)

    if not created:
        return _err("Could not create student profile.", status_code=500)

    train_classifier()
    student = dict(created[0])
    has_voice = student.get("voice_embedding") is not None
    student.pop("face_embedding", None)
    student.pop("voice_embedding", None)
    student["has_voice"] = has_voice

    enrolled_subject = None
    if join_code and join_code.strip():
        subj = get_subject_by_code(join_code.strip())
        if subj:
            try:
                enroll_student_to_subject(student["student_id"], subj["subject_id"])
                enrolled_subject = subj
            except Exception:
                pass

    start_session(request, "student", student)
    return {
        "ok": True,
        "redirect": "/student",
        "student": student,
        "enrolled_subject": enrolled_subject,
    }
