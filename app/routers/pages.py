"""HTML page routes rendering the Nexusclass AI Tailwind templates."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional
from urllib.parse import urlencode

from fastapi import APIRouter, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from app.core.config import PROJECT_ROOT, exam_client_config
from app.core.security import get_current_student, get_current_teacher
from app.db.db import enroll_student_to_subject, get_subject_by_code

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

router = APIRouter(tags=["pages"])


@router.get("/", response_class=HTMLResponse)
async def page_home(request: Request, join_code: Optional[str] = Query(default=None, alias="join-code")):
    teacher = get_current_teacher(request)
    student = get_current_student(request)
    auto_enroll_msg = None

    if join_code:
        if student:
            subj = get_subject_by_code(join_code)
            if subj:
                enroll_student_to_subject(student["student_id"], subj["subject_id"])
                return RedirectResponse(
                    url=f"/student?{urlencode({'enrolled': subj['name']})}",
                    status_code=302,
                )
            auto_enroll_msg = f"No subject found for join code {join_code}."
        else:
            return RedirectResponse(
                url=f"/student/auth?{urlencode({'join_code': join_code})}",
                status_code=302,
            )

    return templates.TemplateResponse(
        request=request,
        name="home.html",
        context={
            "teacher": teacher,
            "student": student,
            "auto_enroll_msg": auto_enroll_msg,
        },
    )


@router.get("/teacher/auth", response_class=HTMLResponse)
async def page_teacher_auth(request: Request, mode: str = "login"):
    if get_current_teacher(request):
        return RedirectResponse(url="/teacher", status_code=302)
    if mode == "register":
        return templates.TemplateResponse(request=request, name="teacher_registration.html")
    return templates.TemplateResponse(
        request=request,
        name="teacher_auth.html",
        context={"initial_mode": "reset" if mode == "reset" else "login"},
    )


@router.get("/student/auth", response_class=HTMLResponse)
async def page_student_auth(request: Request, join_code: Optional[str] = None, mode: str = "login"):
    if get_current_student(request):
        if join_code:
            return RedirectResponse(url=f"/?{urlencode({'join-code': join_code})}", status_code=302)
        return RedirectResponse(url="/student", status_code=302)
    join_params = {"join_code": join_code} if join_code else {}
    login_url = "/student/auth" + (f"?{urlencode(join_params)}" if join_params else "")
    registration_url = "/student/auth?" + urlencode({"mode": "register", **join_params})
    return templates.TemplateResponse(
        request=request,
        name="student_registration.html" if mode == "register" else "student_auth.html",
        context={
            "join_code": join_code or "",
            "student_login_url": login_url,
            "student_registration_url": registration_url,
        },
    )


@router.get("/teacher", response_class=HTMLResponse)
async def page_teacher_dashboard(request: Request, tab: str = "attendance"):
    teacher = get_current_teacher(request)
    if not teacher:
        return RedirectResponse(url="/teacher/auth", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="teacher_dashboard.html",
        context={"teacher": teacher, "initial_tab": tab},
    )


@router.get("/student", response_class=HTMLResponse)
async def page_student_dashboard(
    request: Request,
    tab: str = "subjects",
    enrolled: Optional[str] = None,
):
    student = get_current_student(request)
    if not student:
        return RedirectResponse(url="/student/auth", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="student_dashboard.html",
        context={
            "student": student,
            "initial_tab": tab,
            "enrolled_banner": enrolled or "",
        },
    )


@router.get("/student/settings", response_class=HTMLResponse)
async def page_student_settings(request: Request):
    student = get_current_student(request)
    if not student:
        return RedirectResponse(url="/student/auth", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="student_profile_settings.html",
        context={"student": student},
    )


@router.get("/student/challenge", response_class=HTMLResponse)
async def page_student_challenge(request: Request):
    student = get_current_student(request)
    if not student:
        return RedirectResponse(url="/student/auth", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="paired_study_buddy_challenge.html",
        context={"student": student},
    )


@router.get("/student/notes", response_class=HTMLResponse)
@router.get("/student/subjects/{subject_id}", response_class=HTMLResponse)
async def page_subject_notes_reader(request: Request, subject_id: Optional[str] = None):
    student = get_current_student(request)
    if not student:
        return RedirectResponse(url="/student/auth", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="subject_notes_reader.html",
        context={"student": student, "subject_id": subject_id or ""},
    )


@router.get("/teacher/exam-builder", response_class=HTMLResponse)
async def page_teacher_exam_builder(request: Request):
    teacher = get_current_teacher(request)
    if not teacher:
        return RedirectResponse(url="/teacher/auth", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="teacher_exam_builder.html",
        context={"teacher": teacher},
    )


@router.get("/teacher/exam-grading", response_class=HTMLResponse)
@router.get("/teacher/exam-grading/{test_id}", response_class=HTMLResponse)
async def page_teacher_exam_grading(request: Request, test_id: Optional[str] = None):
    teacher = get_current_teacher(request)
    if not teacher:
        return RedirectResponse(url="/teacher/auth", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="teacher_exam_grading.html",
        context={"teacher": teacher, "test_id": test_id or ""},
    )


@router.get("/teacher/settings", response_class=HTMLResponse)
async def page_teacher_settings(request: Request):
    teacher = get_current_teacher(request)
    if not teacher:
        return RedirectResponse(url="/teacher/auth", status_code=302)
    return templates.TemplateResponse(
        request=request,
        name="teacher_profile_settings.html",
        context={"teacher": teacher},
    )


@router.get("/studio", response_class=HTMLResponse)
async def page_learning_studio(
    request: Request,
    prompt: Optional[str] = None,
    mode: str = "understand",
):
    teacher = get_current_teacher(request)
    student = get_current_student(request)
    back_url = "/teacher" if teacher else "/student" if student else "/"
    back_label = "Back to dashboard" if (teacher or student) else "Back to home"
    display_name = (
        teacher.get("name")
        if teacher
        else student.get("name")
        if student
        else ""
    )
    role = "teacher" if teacher else "student" if student else "guest"
    return templates.TemplateResponse(
        request=request,
        name="learning_studio.html",
        context={
            "back_url": back_url,
            "back_label": back_label,
            "display_name": display_name or "",
            "role": role,
            "initial_prompt": prompt or "",
            "initial_mode": mode if mode in {"understand", "notes", "plan", "practice"} else "understand",
        },
    )


def _serve_examspace_html() -> HTMLResponse:
    exam_html_path = PROJECT_ROOT / "exam-platform" / "index.html"
    if not exam_html_path.is_file():
        return HTMLResponse("<h1>ExamSpace not found</h1>", status_code=404)
    html = exam_html_path.read_text(encoding="utf-8")
    config = json.dumps(exam_client_config("/exam")).replace("<", "\\u003c")
    script = f"<script>window.EXAM_SUPABASE_CONFIG = {config};</script>"
    html = html.replace("<!-- EXAM_CONFIG -->", script, 1)
    return HTMLResponse(html, headers={"Cache-Control": "no-store"})


@router.get("/examspace", response_class=HTMLResponse)
async def page_examspace_detail(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="examspace_detail.html",
        context={},
    )


@router.get("/exam", response_class=HTMLResponse)
@router.get("/exam/", response_class=HTMLResponse)
@router.get("/exam/test/{test_id}", response_class=HTMLResponse)
async def page_examspace(test_id: Optional[str] = None):
    return _serve_examspace_html()
