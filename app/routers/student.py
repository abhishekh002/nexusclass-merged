"""Student Workspace API endpoints: subjects, notes, AI tools, assessments, live tests, GPA & buddies."""

from __future__ import annotations

import logging
import mimetypes
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Body, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response

from app.ai.agent import ask_nexusclass_ai_async
from app.ai.digitizer import (
    digitize_blackboard_image_async,
    explain_note_concept_async,
    generate_note_quiz_async,
)
from app.ai.document_reader import extract_document_text
from app.core.security import get_current_student
from app.db.assessments_db import (
    download_assessment_file,
    get_student_dashboard_assessments,
    submit_online_assessment,
)
from app.core.config import get_supabase_admin_client
from app.db.db import (
    enroll_student_to_subject,
    get_student_attendance,
    get_students_subjects,
    get_subject_by_code,
    unenroll_student_to_subject,
    update_student_voice_embedding,
)
from app.db.live_tests_db import (
    begin_live_test,
    finish_live_test,
    get_all_student_live_tests,
    save_live_test_progress,
)
from app.db.notes_db import get_note_by_id, get_note_download, get_notes_for_student
from app.pipelines.voice_pipeline import get_voice_embedding

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/student", tags=["student"])


def _require_student(request: Request) -> dict[str, Any]:
    student = get_current_student(request)
    if not student:
        raise HTTPException(status_code=401, detail="Student login required.")
    return student


def _err(message: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status_code)


def get_projected_grade(attendance_pct: float) -> dict[str, str]:
    if attendance_pct >= 95:
        return {"grade": "A+", "tone": "success", "advice": "Exceptional consistency! You are in the top tier."}
    if attendance_pct >= 85:
        return {"grade": "A", "tone": "success", "advice": "Strong standing! Keep up this attendance habit."}
    if attendance_pct >= 75:
        return {"grade": "B+", "tone": "primary", "advice": "Good standing. Meets the mandatory 75% university criteria."}
    if attendance_pct >= 65:
        return {"grade": "C", "tone": "warning", "advice": "Attendance Warning! Risk of debarment if you miss more classes."}
    return {"grade": "D/F", "tone": "error", "advice": "Critical Deficit! You are currently below the required threshold."}


def _projected_gpa_from_pct(pct: float) -> float:
    if pct >= 95:
        return 4.0
    if pct >= 90:
        return 3.85
    if pct >= 85:
        return 3.7
    if pct >= 80:
        return 3.45
    if pct >= 75:
        return 3.2
    if pct >= 70:
        return 2.85
    if pct >= 65:
        return 2.4
    return 1.9


@router.get("/dashboard")
async def api_student_dashboard(request: Request):
    student = _require_student(request)
    sid = student["student_id"]

    try:
        enrolled_rows = get_students_subjects(sid)
        attendance_logs = get_student_attendance(sid)
        notes = get_notes_for_student(sid)
        assessments = get_student_dashboard_assessments(sid, notes)
        live_tests = get_all_student_live_tests(sid)
    except Exception as exc:
        return _err(f"Could not load student workspace: {exc}", status_code=500)

    stats_by_subject: dict[str, dict[str, int]] = {}
    for log in attendance_logs:
        subj_id = log.get("subject_id", log.get("subjects_id"))
        if subj_id is None:
            continue
        entry = stats_by_subject.setdefault(str(subj_id), {"total": 0, "attended": 0})
        entry["total"] += 1
        if log.get("is_present"):
            entry["attended"] += 1

    notes_count_by_subj: dict[str, int] = {}
    for n in notes:
        key = str(n.get("subject_id"))
        notes_count_by_subj[key] = notes_count_by_subj.get(key, 0) + 1

    subjects = []
    pcts = []
    for row in enrolled_rows:
        subj = row.get("subjects")
        if not subj:
            continue
        sub_id = str(subj["subject_id"])
        st_data = stats_by_subject.get(sub_id, {"total": 0, "attended": 0})
        pct = round(100.0 * st_data["attended"] / st_data["total"], 1) if st_data["total"] else 100.0
        pcts.append(pct)
        grade_info = get_projected_grade(pct)
        subjects.append({
            "subject_id": subj["subject_id"],
            "name": subj.get("name", "Course"),
            "subject_code": subj.get("subject_code", ""),
            "section": subj.get("section", ""),
            "total_classes": st_data["total"],
            "attended_classes": st_data["attended"],
            "attendance_pct": pct,
            "notes_count": notes_count_by_subj.get(sub_id, 0),
            "standing": grade_info,
        })

    avg_pct = sum(pcts) / len(pcts) if pcts else 100.0
    projected_gpa = round(_projected_gpa_from_pct(avg_pct), 2)

    return {
        "ok": True,
        "student": student,
        "subjects": subjects,
        "notes": notes,
        "assessments": assessments,
        "live_tests": live_tests,
        "projected_gpa": projected_gpa,
        "average_attendance": round(avg_pct, 1),
    }


@router.post("/enroll")
async def api_student_enroll(request: Request, payload: dict = Body(...)):
    student = _require_student(request)
    sid = student["student_id"]
    code = str(payload.get("join_code") or "").strip()
    if not code:
        return _err("Enter a subject join code.")
    subj = get_subject_by_code(code)
    if not subj:
        return _err(f"No subject found for join code '{code}'.", status_code=404)
    res = enroll_student_to_subject(sid, subj["subject_id"])
    if res is None:
        return {"ok": True, "already_enrolled": True, "subject": subj, "message": f"Already enrolled in {subj['name']}."}
    return {"ok": True, "already_enrolled": False, "subject": subj, "message": f"Enrolled in {subj['name']}!"}


@router.post("/unenroll/{subject_id}")
async def api_student_unenroll(request: Request, subject_id: str):
    student = _require_student(request)
    unenroll_student_to_subject(student["student_id"], subject_id)
    return {"ok": True}


@router.post("/voice")
async def api_student_update_voice(request: Request, audio: UploadFile = File(...)):
    student = _require_student(request)
    sid = student["student_id"]
    audio_bytes = await audio.read()
    if not audio_bytes:
        return _err("Record your voice before saving.")
    try:
        emb = get_voice_embedding(audio_bytes)
        ok = update_student_voice_embedding(sid, emb)
    except Exception as exc:
        return _err(f"Could not save voice profile: {exc}", status_code=400)
    if not ok:
        return _err("Could not save voice profile.", status_code=500)
    student["has_voice"] = True
    return {"ok": True, "message": "Voiceprint saved to your student profile."}


def _verify_student_note(student_id, note_id: str) -> dict[str, Any]:
    notes = get_notes_for_student(student_id)
    note = next((n for n in notes if str(n.get("id")) == str(note_id)), None)
    if not note:
        raise HTTPException(status_code=404, detail="Course note not found for your enrolled subjects.")
    return note


async def _extract_note_content(note: dict[str, Any]) -> str:
    parts = []
    if note.get("description"):
        parts.append(str(note["description"]))
    if note.get("file_path") and note.get("file_name"):
        try:
            dl = get_note_download(note)
            if dl:
                fbytes, fname = dl
                if Path(fname).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                    if not parts:
                        parts.append(await digitize_blackboard_image_async(fbytes))
                else:
                    parts.append(extract_document_text(fname, fbytes))
        except Exception:
            pass
    return "\n\n".join(p for p in parts if p.strip()).strip()


@router.get("/notes/{note_id}/download")
async def api_student_download_note(request: Request, note_id: str):
    student = _require_student(request)
    note = _verify_student_note(student["student_id"], note_id)
    dl = get_note_download(note)
    if not dl:
        raise HTTPException(status_code=404, detail="No attachment on this note.")
    data, fname = dl
    mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.get("/notes/{note_id}/content")
async def api_student_note_content(request: Request, note_id: str):
    student = _require_student(request)
    note = _verify_student_note(student["student_id"], note_id)
    content = await _extract_note_content(note)
    return {"ok": True, "note": note, "content": content}


@router.post("/notes/{note_id}/eli5")
async def api_student_note_eli5(request: Request, note_id: str):
    student = _require_student(request)
    note = _verify_student_note(student["student_id"], note_id)
    content = await _extract_note_content(note)
    if not content:
        return _err("This note has no readable text to simplify.")
    try:
        explanation = await explain_note_concept_async(content)
    except Exception as exc:
        return _err(f"Could not simplify note: {exc}", status_code=500)
    return {"ok": True, "explanation": explanation}


@router.post("/notes/{note_id}/quiz")
async def api_student_note_quiz(request: Request, note_id: str):
    student = _require_student(request)
    note = _verify_student_note(student["student_id"], note_id)
    content = await _extract_note_content(note)
    if not content:
        return _err("This note has no readable text to generate a quiz from.")
    try:
        questions = await generate_note_quiz_async(content)
    except Exception as exc:
        return _err(f"Could not generate quiz: {exc}", status_code=500)
    return {"ok": True, "questions": questions}


@router.post("/notes/{note_id}/ask")
async def api_student_note_ask(request: Request, note_id: str, payload: dict = Body(...)):
    student = _require_student(request)
    note = _verify_student_note(student["student_id"], note_id)
    question = str(payload.get("question") or "").strip()
    if not question:
        return _err("Enter a question about this note.")
    content = await _extract_note_content(note)
    prompt = (
        f"Regarding the following lecture notes for {note.get('subject_name', 'Course')} "
        f"('{note.get('title', '')}'):\n\n{content[:15000]}\n\nStudent asks: {question}\n"
        "Provide a clear, direct, educational answer."
    )
    try:
        answer = await ask_nexusclass_ai_async(prompt)
    except Exception as exc:
        return _err(f"AI Tutor failed: {exc}", status_code=500)
    return {"ok": True, "answer": answer}


@router.post("/assessments/{assessment_id}/submit")
async def api_student_submit_assessment(
    request: Request,
    assessment_id: str,
    file: UploadFile = File(...),
):
    student = _require_student(request)
    sid = student["student_id"]
    payload = await file.read()
    fname = file.filename or "submission.pdf"
    ctype = file.content_type or mimetypes.guess_type(fname)[0] or "application/octet-stream"
    try:
        sub = submit_online_assessment(assessment_id, sid, fname, payload, ctype)
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "submission": sub}


@router.get("/assessments/download")
async def api_student_download_assessment(request: Request, path: str):
    student = _require_student(request)
    try:
        data = download_assessment_file(path, student_id=student["student_id"])
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    fname = Path(path).name
    mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/live-tests/{test_id}/begin")
async def api_student_begin_live_test(request: Request, test_id: str):
    student = _require_student(request)
    try:
        data = begin_live_test(test_id, student["student_id"])
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, **data}


@router.post("/live-tests/{test_id}/progress")
async def api_student_save_live_test(request: Request, test_id: str, payload: dict = Body(...)):
    student = _require_student(request)
    try:
        res = save_live_test_progress(test_id, student["student_id"], payload.get("answers") or [])
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "saved": res}


@router.post("/live-tests/{test_id}/finish")
async def api_student_finish_live_test(request: Request, test_id: str, payload: dict = Body(...)):
    student = _require_student(request)
    try:
        res = finish_live_test(
            test_id,
            student["student_id"],
            payload.get("answers") or [],
            status=str(payload.get("status") or "submitted"),
            cancel_reason=payload.get("cancel_reason"),
        )
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "attempt": res}


def _require_buddy_membership(student_id: str, subject_id: str) -> None:
    rows = get_students_subjects(student_id)
    if not any(str(row.get("subject_id")) == subject_id for row in rows):
        raise HTTPException(status_code=403, detail="Join this subject to use Study Buddies.")


@router.get("/study-buddies/{subject_id}")
async def api_study_buddies(request: Request, subject_id: str):
    student = _require_student(request)
    sid = str(student["student_id"])
    _require_buddy_membership(sid, subject_id)
    try:
        res = (
            get_supabase_admin_client().table("subject_students")
            .select("student_id, students(student_id, name, registration_number)")
            .eq("subject_id", subject_id)
            .execute()
        )
    except Exception as exc:
        return _err(f"Could not load classmates: {exc}", status_code=500)

    peers = []
    for row in res.data or []:
        peer = row.get("students")
        if peer and str(peer.get("student_id")) != sid and peer.get("name"):
            peers.append(peer)
    return {"ok": True, "peers": peers}


@router.post("/study-buddies/{subject_id}/challenge")
async def api_study_buddy_challenge(request: Request, subject_id: str, payload: dict = Body(...)):
    student = _require_student(request)
    _require_buddy_membership(str(student["student_id"]), subject_id)
    subject_name = str(payload.get("subject_name") or "this course")
    prompt = (
        f"Create an engaging, collaborative 5-minute study problem for two students "
        f"enrolled in '{subject_name}'. Include: 1) The Challenge Scenario, "
        f"2) Question for Student A, 3) Question for Student B, and "
        f"4) How their solutions connect."
    )
    try:
        challenge = await ask_nexusclass_ai_async(prompt)
    except Exception as exc:
        return _err(f"Could not generate challenge: {exc}", status_code=500)
    return {"ok": True, "challenge": challenge}
