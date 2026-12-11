"""Teacher Workspace API endpoints: attendance, subjects, notes, assessments, live tests."""

from __future__ import annotations

import csv
import io
import logging
import mimetypes
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Optional
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import segno
from fastapi import APIRouter, Body, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from postgrest.exceptions import APIError
from pydantic import BaseModel, Field, StrictBool
from storage3.exceptions import StorageApiError

from app.ai.digitizer import digitize_blackboard_image_async, generate_study_notes_async
from app.ai.document_reader import extract_document_text
from app.ai.gemini_grader import evaluate_theory_answer
from app.ai.live_test_generator import generate_live_test_questions_async
from app.core.config import get_env
from app.core.security import get_current_teacher
from app.db.assessments_db import (
    create_assessment,
    download_assessment_file,
    get_assessment_submissions,
    get_enrolled_students,
    get_teacher_assessments,
    grade_assessment_submission,
    record_physical_submission,
    release_assessment_results,
)
from app.db.db import (
    create_attendance,
    create_subject,
    delete_teacher_subject,
    get_attendance_for_teacher,
    get_subject_enrolled_students,
    get_teacher_subject,
)
from app.db.live_tests_db import (
    create_live_test,
    get_all_teacher_live_tests,
    get_teacher_live_test_attempts,
    get_test_by_id,
    live_test_deadline,
    publish_live_test_results,
    save_ai_evaluations,
)
from app.db.notes_db import (
    create_note,
    delete_note,
    get_note_by_id,
    get_note_download,
    get_notes_for_teacher,
)
from app.pipelines.face_pipeline import bytes_to_rgb_array, predict_attendance
from app.pipelines.voice_pipeline import process_bulk_audio
from app.services.telegram_alerts import notify_live_test_published

logger = logging.getLogger(__name__)
LOCAL_TIMEZONE = ZoneInfo("Asia/Kolkata")
router = APIRouter(prefix="/api/teacher", tags=["teacher"])


def _require_teacher(request: Request) -> dict[str, Any]:
    teacher = get_current_teacher(request)
    if not teacher:
        raise HTTPException(status_code=401, detail="Teacher login required.")
    return teacher


def _teacher_id(teacher: dict[str, Any]):
    return teacher.get("teacher_id") or teacher.get("id")


def _err(message: str, status_code: int = 400) -> JSONResponse:
    return JSONResponse({"ok": False, "error": message}, status_code=status_code)


@router.get("/dashboard")
async def api_teacher_dashboard(request: Request):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        subjects = get_teacher_subject(tid)
        notes = get_notes_for_teacher(tid)
        attendance_logs = get_attendance_for_teacher(tid)
        live_tests = get_all_teacher_live_tests(tid)
        assessments = get_teacher_assessments(None, tid)
    except Exception as exc:
        return _err(f"Could not load teacher workspace data: {exc}", status_code=500)

    # Format live test deadlines & local display times
    formatted_tests = []
    for t in live_tests:
        item = dict(t)
        try:
            start = datetime.fromisoformat(str(t["scheduled_start"]).replace("Z", "+00:00"))
            end = live_test_deadline(t)
            item["start_local"] = start.astimezone(LOCAL_TIMEZONE).strftime("%d %b %Y, %I:%M %p IST")
            item["end_local"] = end.astimezone(LOCAL_TIMEZONE).strftime("%d %b %Y, %I:%M %p IST")
        except Exception:
            item["start_local"] = str(t.get("scheduled_start", ""))
            item["end_local"] = str(t.get("scheduled_end", ""))
        formatted_tests.append(item)

    return {
        "ok": True,
        "teacher": teacher,
        "subjects": subjects,
        "notes": notes,
        "attendance_logs": attendance_logs,
        "live_tests": formatted_tests,
        "assessments": assessments,
    }


@router.post("/subjects")
async def api_create_subject(
    request: Request,
    subject_code: str = Form(...),
    name: str = Form(...),
    section: str = Form(...),
):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    if not all((subject_code.strip(), name.strip(), section.strip())):
        return _err("Subject code, name, and section are required.")
    try:
        created = create_subject(subject_code.strip(), name.strip(), section.strip(), tid)
    except APIError as exc:
        return _err(f"Could not create subject: {exc.message}", status_code=400)
    except Exception as exc:
        return _err(f"Error creating subject: {exc}", status_code=500)
    return {"ok": True, "subject": created[0] if created else None}


@router.delete("/subjects/{subject_id}")
async def api_delete_subject(request: Request, subject_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        deleted = delete_teacher_subject(subject_id, tid)
    except Exception as exc:
        return _err(f"Could not delete subject: {exc}", status_code=500)
    if not deleted:
        return _err("Subject not found or permission denied.", status_code=404)
    return {"ok": True}


@router.get("/subjects/{subject_id}/qr")
async def api_subject_qr(request: Request, subject_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    subjects = get_teacher_subject(tid)
    subj = next((s for s in subjects if str(s["subject_id"]) == str(subject_id)), None)
    if not subj:
        raise HTTPException(status_code=404, detail="Subject not found.")

    base = get_env("NEXUSCLASS_PUBLIC_URL") or str(request.base_url).rstrip("/")
    join_url = f"{base}/?{urlencode({'join-code': subj['subject_code']})}"
    qr = segno.make(join_url)
    buf = io.BytesIO()
    qr.save(buf, kind="png", scale=10, border=1)
    return Response(content=buf.getvalue(), media_type="image/png")


@router.post("/attendance/face")
async def api_attendance_face(
    request: Request,
    subject_id: str = Form(...),
    photos: list[UploadFile] = File(...),
):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    subjects = get_teacher_subject(tid)
    if not any(str(s["subject_id"]) == str(subject_id) for s in subjects):
        return _err("Subject not found for this teacher.", status_code=403)

    if not photos:
        return _err("Upload or capture at least one classroom photo.")

    enrolled = get_subject_enrolled_students(subject_id)
    if not enrolled:
        return _err("No students are enrolled in this subject yet.")

    candidate_ids = [s["student_id"] for s in enrolled if s.get("student_id") is not None]
    detected_ids: set[str] = set()
    total_faces = 0

    for photo in photos:
        raw = await photo.read()
        if not raw:
            continue
        try:
            rgb = bytes_to_rgb_array(raw)
            detected, _, face_count = predict_attendance(rgb, candidate_student_ids=candidate_ids)
            total_faces += face_count
            for sid, present in detected.items():
                if present:
                    detected_ids.add(str(sid))
        except Exception as exc:
            return _err(f"Face analysis failed on {photo.filename or 'photo'}: {exc}", status_code=400)

    results = []
    for student in enrolled:
        sid = str(student["student_id"])
        results.append({
            "student_id": student["student_id"],
            "name": student.get("name", "Student"),
            "registration_number": student.get("registration_number", ""),
            "is_present": sid in detected_ids,
        })

    return {
        "ok": True,
        "subject_id": subject_id,
        "faces_detected": total_faces,
        "present_count": sum(1 for r in results if r["is_present"]),
        "total_enrolled": len(results),
        "results": results,
    }


@router.post("/attendance/voice")
async def api_attendance_voice(
    request: Request,
    subject_id: str = Form(...),
    audio: UploadFile = File(...),
):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    subjects = get_teacher_subject(tid)
    if not any(str(s["subject_id"]) == str(subject_id) for s in subjects):
        return _err("Subject not found for this teacher.", status_code=403)

    audio_bytes = await audio.read()
    if not audio_bytes:
        return _err("Record or upload classroom audio first.")

    enrolled = get_subject_enrolled_students(subject_id)
    if not enrolled:
        return _err("No students are enrolled in this subject.")

    candidates = {
        str(s["student_id"]): s["voice_embedding"]
        for s in enrolled
        if s.get("voice_embedding") is not None
    }
    if not candidates:
        return _err("No enrolled students have registered voice profiles yet.")

    try:
        detected_scores = process_bulk_audio(audio_bytes, candidates)
    except Exception as exc:
        return _err(str(exc), status_code=400)

    results = []
    for student in enrolled:
        sid = str(student["student_id"])
        score = detected_scores.get(sid)
        results.append({
            "student_id": student["student_id"],
            "name": student.get("name", "Student"),
            "registration_number": student.get("registration_number", ""),
            "voice_score": round(float(score), 2) if score is not None else None,
            "is_present": score is not None,
        })

    return {
        "ok": True,
        "subject_id": subject_id,
        "present_count": sum(1 for r in results if r["is_present"]),
        "total_enrolled": len(results),
        "results": results,
    }


class AttendanceRecord(BaseModel):
    student_id: int | str
    is_present: StrictBool


class AttendanceBatch(BaseModel):
    subject_id: int | str
    records: list[AttendanceRecord] = Field(min_length=1)


@router.post("/attendance/save")
async def api_attendance_save(request: Request, payload: AttendanceBatch):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    subject_id = payload.subject_id
    subjects = get_teacher_subject(tid)
    if not any(str(s["subject_id"]) == str(subject_id) for s in subjects):
        return _err("Subject not found for this teacher.", status_code=403)

    enrolled = {
        str(student["student_id"]): student["student_id"]
        for student in get_subject_enrolled_students(subject_id)
    }
    student_ids = [str(row.student_id) for row in payload.records]
    if any(sid not in enrolled for sid in student_ids):
        return _err("Every attendance record must belong to a student enrolled in this subject.")
    if len(set(student_ids)) != len(student_ids):
        return _err("Submit one attendance record per student.")

    logged_at = datetime.now(timezone.utc).isoformat()
    logs = [
        {
            "student_id": enrolled[str(row.student_id)],
            "subject_id": subject_id,
            "logged_at": logged_at,
            "is_present": row.is_present,
        }
        for row in payload.records
    ]
    try:
        create_attendance(logs)
    except Exception:
        logger.exception("Could not save attendance")
        return _err("Could not save attendance. Please try again.", status_code=500)
    return {"ok": True, "saved": len(logs)}


@router.get("/attendance/export.csv")
async def api_attendance_export_csv(request: Request, subject_id: Optional[str] = None):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    logs = get_attendance_for_teacher(tid)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Logged At", "Subject", "Code", "Student Name", "Registration No", "Status"])
    for row in logs:
        subj = row.get("subjects") or {}
        if subject_id and str(subj.get("subject_id")) != str(subject_id):
            continue
        stud = row.get("students") or {}
        writer.writerow([
            row.get("logged_at", ""),
            subj.get("name", ""),
            subj.get("subject_code", ""),
            stud.get("name", ""),
            stud.get("registration_number", ""),
            "Present" if row.get("is_present") else "Absent",
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="attendance_records.csv"'},
    )


@router.post("/notes")
async def api_create_note(
    request: Request,
    subject_id: str = Form(...),
    title: str = Form(...),
    description: str = Form(""),
    file: Optional[UploadFile] = File(None),
):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    subjects = get_teacher_subject(tid)
    subj = next((s for s in subjects if str(s["subject_id"]) == str(subject_id)), None)
    if not subj:
        return _err("Select one of your subjects.")

    file_bytes = None
    file_name = None
    ctype = "application/octet-stream"
    if file is not None and file.filename:
        file_bytes = await file.read()
        file_name = file.filename
        ctype = file.content_type or mimetypes.guess_type(file_name)[0] or "application/octet-stream"

    try:
        note = create_note(
            subject_id=subj["subject_id"],
            subject_name=subj["name"],
            teacher_id=tid,
            teacher_name=teacher.get("name") or teacher.get("username") or "Teacher",
            title=title,
            description=description,
            file_name=file_name,
            file_bytes=file_bytes,
            content_type=ctype,
        )
    except Exception as exc:
        return _err(f"Could not save note: {exc}", status_code=400)
    return {"ok": True, "note": note}


@router.post("/notes/digitize")
async def api_digitize_blackboard(
    request: Request,
    image: UploadFile = File(...),
):
    _require_teacher(request)
    payload = await image.read()
    if not payload:
        return _err("Upload or capture a blackboard photo.")
    mime = image.content_type or "image/jpeg"
    try:
        markdown_notes = await digitize_blackboard_image_async(payload, mime)
    except Exception as exc:
        return _err(f"Blackboard digitization failed: {exc}", status_code=500)
    return {"ok": True, "markdown": markdown_notes}


@router.get("/notes/{note_id}/download")
async def api_teacher_download_note(request: Request, note_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    note = get_note_by_id(note_id)
    if not note or str(note.get("teacher_id")) != str(tid):
        raise HTTPException(status_code=404, detail="Note not found.")
    download = get_note_download(note)
    if not download:
        raise HTTPException(status_code=404, detail="No attachment on this note.")
    data, fname = download
    mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.delete("/notes/{note_id}")
async def api_teacher_delete_note(request: Request, note_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        deleted = delete_note(note_id, tid)
    except Exception as exc:
        return _err(f"Could not delete note: {exc}", status_code=500)
    if not deleted:
        return _err("Note not found.", status_code=404)
    return {"ok": True}


@router.get("/notes/{note_id}/assessments")
async def api_note_assessments(request: Request, note_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    return {"ok": True, "assessments": get_teacher_assessments(note_id, tid)}


@router.post("/notes/{note_id}/assessments")
async def api_create_assessment(
    request: Request,
    note_id: str,
    title: str = Form(...),
    instructions: str = Form(""),
    due_date: str = Form(...),
    submission_mode: str = Form("online"),
    max_score: float = Form(100.0),
    file: Optional[UploadFile] = File(None),
):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    note = get_note_by_id(note_id)
    if not note or str(note.get("teacher_id")) != str(tid):
        return _err("Course note not found.", status_code=404)

    fbytes = None
    fname = None
    ftype = ""
    if file is not None and file.filename:
        fbytes = await file.read()
        fname = file.filename
        ftype = file.content_type or "application/octet-stream"

    try:
        parsed_due = date.fromisoformat(due_date)
        created = create_assessment(
            note_id=note_id,
            subject_id=note["subject_id"],
            teacher_id=tid,
            title=title,
            instructions=instructions,
            due_date=parsed_due,
            submission_mode=submission_mode,
            max_score=float(max_score),
            assignment_file_name=fname,
            assignment_file_bytes=fbytes,
            assignment_file_type=ftype,
        )
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "assessment": created}


@router.get("/assessments/{assessment_id}/submissions")
async def api_assessment_submissions(request: Request, assessment_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        submissions = get_assessment_submissions(assessment_id, tid)
        all_assessments = get_teacher_assessments(None, tid)
        assessment = next((a for a in all_assessments if a["id"] == assessment_id), None)
        enrolled = get_enrolled_students(assessment["subject_id"], tid) if assessment else []
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {
        "ok": True,
        "assessment": assessment,
        "submissions": submissions,
        "enrolled_students": enrolled,
    }


@router.post("/assessments/{assessment_id}/physical")
async def api_record_physical_submission(
    request: Request,
    assessment_id: str,
    student_id: str = Form(...),
    submitted_on: str = Form(...),
):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        rec = record_physical_submission(
            assessment_id, tid, student_id, date.fromisoformat(submitted_on)
        )
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "submission": rec}


@router.post("/assessments/{assessment_id}/grade")
async def api_grade_assessment(
    request: Request,
    assessment_id: str,
    submission_id: str = Form(...),
    score: float = Form(...),
    feedback: str = Form(""),
):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        updated = grade_assessment_submission(submission_id, assessment_id, tid, score, feedback)
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "submission": updated}


@router.post("/assessments/{assessment_id}/release")
async def api_release_assessment(request: Request, assessment_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        release_assessment_results(assessment_id, tid)
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True}


@router.get("/assessments/download")
async def api_teacher_download_assessment(request: Request, path: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        data = download_assessment_file(path, teacher_id=tid)
    except Exception as exc:
        raise HTTPException(status_code=403, detail=str(exc))
    fname = Path(path).name
    mime = mimetypes.guess_type(fname)[0] or "application/octet-stream"
    return Response(
        content=data,
        media_type=mime,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@router.post("/live-tests/extract-source")
async def api_extract_live_test_source(request: Request, file: UploadFile = File(...)):
    _require_teacher(request)
    payload = await file.read()
    fname = file.filename or "document.txt"
    if not payload:
        return _err("Uploaded file is empty.")
    try:
        if Path(fname).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            text = await digitize_blackboard_image_async(payload, file.content_type or "image/jpeg")
        else:
            text = extract_document_text(fname, payload)
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "text": text, "filename": fname}


@router.post("/live-tests/generate-notes")
async def api_generate_notes_from_source(request: Request, payload: dict = Body(...)):
    _require_teacher(request)
    try:
        notes_md = await generate_study_notes_async(str(payload.get("source_text") or ""))
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "markdown": notes_md}


@router.post("/live-tests/generate-questions")
async def api_generate_live_test_questions(request: Request, payload: dict = Body(...)):
    _require_teacher(request)
    note_text = str(payload.get("note_text") or "")
    note_id = payload.get("note_id")
    if not note_text.strip() and note_id:
        note = get_note_by_id(str(note_id))
        if note:
            note_text = str(note.get("description") or "")
            if not note_text.strip() and note.get("file_path"):
                try:
                    dl = get_note_download(note)
                    if dl:
                        fbytes, fname = dl
                        if Path(fname).suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
                            note_text = await digitize_blackboard_image_async(fbytes)
                        else:
                            note_text = extract_document_text(fname, fbytes)
                except Exception:
                    pass

    raw_topics = payload.get("topics") or []
    if isinstance(raw_topics, str):
        topics = [t.strip() for t in raw_topics.split(",") if t.strip()]
    else:
        topics = [str(t).strip() for t in raw_topics if str(t).strip()]

    try:
        questions = await generate_live_test_questions_async(
            note_text=note_text,
            topics=topics,
            question_count=int(payload.get("question_count", 5)),
            difficulty=str(payload.get("difficulty", "Medium")),
            question_mix=str(payload.get("question_mix", "Mixed")),
        )
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "questions": questions}


@router.post("/live-tests")
async def api_publish_live_test(request: Request, payload: dict = Body(...)):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        start_dt = datetime.fromisoformat(str(payload["scheduled_start"]))
        if start_dt.tzinfo is None:
            start_dt = start_dt.replace(tzinfo=LOCAL_TIMEZONE)
        end_dt = datetime.fromisoformat(str(payload["scheduled_end"]))
        if end_dt.tzinfo is None:
            end_dt = end_dt.replace(tzinfo=LOCAL_TIMEZONE)

        topics = payload.get("topics") or []
        if isinstance(topics, str):
            topics = [t.strip() for t in topics.split(",") if t.strip()]

        created = create_live_test(
            teacher_id=tid,
            subject_id=payload["subject_id"],
            note_id=payload.get("note_id") or None,
            title=str(payload.get("title") or ""),
            topics=topics,
            scheduled_start=start_dt,
            scheduled_end=end_dt,
            duration_minutes=int(payload.get("duration_minutes", 45)),
            questions=payload.get("questions") or [],
            show_mcq_correct_answers=bool(payload.get("show_mcq_correct_answers", False)),
        )
        subjects = get_teacher_subject(tid)
        subj = next((s for s in subjects if str(s["subject_id"]) == str(payload["subject_id"])), None)
        tg_alert = await notify_live_test_published(created, subj.get("name", "") if subj else "")
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "test": created, "telegram_alert": tg_alert}


@router.get("/live-tests/{test_id}/attempts")
async def api_live_test_attempts(request: Request, test_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        test = get_test_by_id(test_id)
        if str(test["teacher_id"]) != str(tid):
            return _err("Permission denied.", status_code=403)
        attempts = get_teacher_live_test_attempts(test_id, tid)
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "test": test, "attempts": attempts}


@router.post("/live-tests/{test_id}/grade-ai")
async def api_live_test_grade_ai(request: Request, test_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        test = get_test_by_id(test_id)
        if str(test["teacher_id"]) != str(tid):
            return _err("Permission denied.", status_code=403)
        attempts = get_teacher_live_test_attempts(test_id, tid)
        questions = test.get("questions") or []
        graded_count = 0

        for attempt in attempts:
            if attempt.get("status") != "submitted":
                continue
            existing = {e["question_index"]: e for e in (attempt.get("ai_evaluations") or [])}
            tasks = []
            answers = attempt.get("answers") or []
            for idx, question in enumerate(questions):
                if question.get("type") != "theory":
                    continue
                if existing.get(idx, {}).get("status") == "graded":
                    continue
                ans_text = str((answers[idx] if idx < len(answers) else {}).get("answer") or "")
                if not ans_text.strip():
                    continue
                tasks.append((idx, question, ans_text, float(question.get("max_marks", 5))))

            if not tasks:
                continue

            evals = []
            audits = []
            with ThreadPoolExecutor(max_workers=4) as pool:
                futs = [
                    pool.submit(
                        evaluate_theory_answer,
                        question_index=idx,
                        question=q,
                        student_answer=ans,
                        max_marks=mm,
                    )
                    for idx, q, ans, mm in tasks
                ]
                for fut in as_completed(futs):
                    res = fut.result()
                    audits.append(res.get("audit"))
                    evals.append(res)
            save_ai_evaluations(test_id, attempt["student_id"], evals, [a for a in audits if a])
            graded_count += len(evals)
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "graded_questions": graded_count}


@router.post("/live-tests/{test_id}/publish-results")
async def api_publish_live_test_results(request: Request, test_id: str, payload: dict = Body(...)):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    try:
        res = publish_live_test_results(
            test_id,
            tid,
            payload.get("final_marks_by_attempt") or {},
            show_mcq_correct_answers=bool(payload.get("show_mcq_correct_answers", False)),
        )
    except Exception as exc:
        return _err(str(exc), status_code=400)
    return {"ok": True, "result": res}


@router.get("/live-tests/{test_id}/export.csv")
async def api_export_live_test_csv(request: Request, test_id: str):
    teacher = _require_teacher(request)
    tid = _teacher_id(teacher)
    attempts = get_teacher_live_test_attempts(test_id, tid)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Student Name", "Registration No", "Status", "Grading Status", "Score (%)", "Submitted At"])
    for row in attempts:
        writer.writerow([
            row.get("student_name", "Student"),
            row.get("registration_number", ""),
            row.get("status", ""),
            row.get("grading_status", ""),
            row.get("score") if row.get("score") is not None else "",
            row.get("submitted_at", ""),
        ])
    return Response(
        content=buf.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="live_test_{test_id}.csv"'},
    )
