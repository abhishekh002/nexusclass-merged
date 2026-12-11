"""Core Supabase CRUD operations for teachers, students, subjects, and attendance."""

from __future__ import annotations

import bcrypt

from app.core.config import get_supabase_admin_client


def hash_pass(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def check_pass(password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(
        password.encode("utf-8"),
        hashed_password.encode("utf-8"),
    )


def check_teacher_exists(username: str) -> bool:
    response = get_supabase_admin_client().table("teachers").select("username").eq("username", username).execute()
    return bool(response.data)


def create_teacher(username: str, password: str, name: str, email: str):
    data = {
        "username": username,
        "password_hash": hash_pass(password),
        "name": name,
        "email": email.strip().lower(),
    }
    response = get_supabase_admin_client().table("teachers").insert(data).execute()
    return response.data


def get_teacher_by_email(email: str):
    response = (
        get_supabase_admin_client().table("teachers")
        .select("teacher_id, username, email, password_hash, name")
        .eq("email", email.strip().lower())
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def get_teacher_by_id(teacher_id: int):
    response = (
        get_supabase_admin_client().table("teachers")
        .select("teacher_id, username, email, password_hash, name")
        .eq("teacher_id", teacher_id)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def get_teacher_for_password_reset(username: str):
    response = (
        get_supabase_admin_client().table("teachers")
        .select("teacher_id, username, email, password_hash, name")
        .eq("username", username)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def update_teacher_password(identifier, password: str) -> bool:
    new_hash = hash_pass(password)
    if isinstance(identifier, int) or (isinstance(identifier, str) and identifier.isdigit()):
        res = (
            get_supabase_admin_client().table("teachers")
            .update({"password_hash": new_hash})
            .eq("teacher_id", int(identifier))
            .select("teacher_id, username")
            .execute()
        )
        return bool(res.data)

    if isinstance(identifier, str) and "@" in identifier:
        res = (
            get_supabase_admin_client().table("teachers")
            .update({"password_hash": new_hash})
            .eq("email", identifier.strip().lower())
            .select("teacher_id, username")
            .execute()
        )
        return bool(res.data)

    res = (
        get_supabase_admin_client().table("teachers")
        .update({"password_hash": new_hash})
        .eq("username", str(identifier))
        .select("teacher_id, username")
        .execute()
    )
    return bool(res.data)


def teacher_login(email: str, password: str):
    response = (
        get_supabase_admin_client().table("teachers")
        .select("*")
        .eq("email", email.strip().lower())
        .limit(1)
        .execute()
    )
    if response.data:
        teacher = response.data[0]
        if check_pass(password, teacher["password_hash"]):
            teacher.pop("password_hash", None)
            return teacher
        return None
    return None


def check_teacher_email_exists(email: str) -> bool:
    response = (
        get_supabase_admin_client().table("teachers")
        .select("username")
        .eq("email", email.strip().lower())
        .limit(1)
        .execute()
    )
    return bool(response.data)


def get_all_students():
    response = get_supabase_admin_client().table("students").select("*").execute()
    return response.data or []


def get_student_by_id(student_id: int | str):
    response = (
        get_supabase_admin_client().table("students")
        .select("*")
        .eq("student_id", student_id)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def create_student(
    new_name: str,
    registration_number: str | None = None,
    face_embedding=None,
    voice_embedding=None,
):
    data = {
        "name": new_name,
        "registration_number": registration_number,
        "face_embedding": face_embedding,
        "voice_embedding": voice_embedding,
    }
    response = get_supabase_admin_client().table("students").insert(data).execute()
    return response.data


def update_student_voice_embedding(student_id, voice_embedding) -> bool:
    if not voice_embedding:
        raise ValueError("A valid voice recording is required.")
    response = (
        get_supabase_admin_client().table("students")
        .update({"voice_embedding": voice_embedding})
        .eq("student_id", student_id)
        .select("student_id")
        .execute()
    )
    return bool(response.data)


def create_subject(subject_code: str, name: str, section: str, teacher_id: int):
    data = {
        "subject_code": subject_code.strip(),
        "name": name.strip(),
        "section": section.strip(),
        "teacher_id": teacher_id,
    }
    response = get_supabase_admin_client().table("subjects").insert(data).execute()
    return response.data


def get_teacher_subject(teacher_id: int | str) -> list[dict]:
    response = (
        get_supabase_admin_client().table("subjects")
        .select("*,subject_students(count),attendance_logs(count)")
        .eq("teacher_id", teacher_id)
        .execute()
    )
    subjects = response.data or []
    for subject in subjects:
        student_counts = subject.get("subject_students", [])
        subject["total_students"] = student_counts[0].get("count", 0) if student_counts else 0
        attendance_counts = subject.get("attendance_logs", [])
        subject["total_attendance_records"] = (
            attendance_counts[0].get("count", 0) if attendance_counts else 0
        )
        subject.pop("subject_students", None)
        subject.pop("attendance_logs", None)
    return subjects


def delete_teacher_subject(subject_id: int | str, teacher_id: int | str) -> bool:
    subject = (
        get_supabase_admin_client().table("subjects")
        .select("subject_id")
        .eq("subject_id", subject_id)
        .eq("teacher_id", teacher_id)
        .limit(1)
        .execute()
    )
    if not subject.data:
        return False

    get_supabase_admin_client().table("attendance_logs").delete().eq("subject_id", subject_id).execute()
    get_supabase_admin_client().table("subject_students").delete().eq("subject_id", subject_id).execute()
    deleted = (
        get_supabase_admin_client().table("subjects")
        .delete()
        .eq("subject_id", subject_id)
        .eq("teacher_id", teacher_id)
        .select("subject_id")
        .execute()
    )
    return bool(deleted.data)


def get_subject_by_code(subject_code: str):
    key = subject_code.strip("# ").lower()
    if not key:
        return None
    response = (
        get_supabase_admin_client().table("subjects")
        .select("subject_id, name, subject_code, section")
        .eq("subject_code_key", key)
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def enroll_student_to_subject(student_id, subject_id):
    existing = (
        get_supabase_admin_client().table("subject_students")
        .select("student_id")
        .eq("student_id", student_id)
        .eq("subject_id", subject_id)
        .limit(1)
        .execute()
    )
    if existing.data:
        return None

    data = {"student_id": student_id, "subject_id": subject_id}
    response = get_supabase_admin_client().table("subject_students").insert(data).execute()
    return response.data


def unenroll_student_to_subject(student_id, subject_id):
    response = (
        get_supabase_admin_client().table("subject_students")
        .delete()
        .eq("student_id", student_id)
        .eq("subject_id", subject_id)
        .execute()
    )
    return response.data


def get_students_subjects(student_id):
    response = (
        get_supabase_admin_client().table("subject_students")
        .select("*, subjects(*)")
        .eq("student_id", student_id)
        .execute()
    )
    return response.data or []


def get_subject_enrolled_students(subject_id: int | str) -> list[dict]:
    response = (
        get_supabase_admin_client().table("subject_students")
        .select("*, students(*)")
        .eq("subject_id", subject_id)
        .execute()
    )
    return [
        row["students"]
        for row in (response.data or [])
        if isinstance(row.get("students"), dict)
    ]


def get_student_attendance(student_id):
    response = (
        get_supabase_admin_client().table("attendance_logs")
        .select("*, subjects(*)")
        .eq("student_id", student_id)
        .execute()
    )
    return response.data or []


def create_attendance(logs: list[dict]):
    if not logs:
        raise ValueError("There are no attendance records to save.")
    response = get_supabase_admin_client().table("attendance_logs").insert(logs).execute()
    return response.data


def get_attendance_for_teacher(teacher_id: int | str) -> list[dict]:
    response = (
        get_supabase_admin_client().table("attendance_logs")
        .select(
            "*, subjects!inner(*), "
            "students(student_id, name, registration_number)"
        )
        .eq("subjects.teacher_id", teacher_id)
        .execute()
    )
    return response.data or []
