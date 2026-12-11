"""Course notes storage and retrieval via Supabase."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from postgrest.exceptions import APIError
from storage3.exceptions import StorageApiError

from app.core.config import get_supabase_admin_client
from app.db.db import get_students_subjects

NOTES_TABLE = "course_notes"
NOTES_BUCKET = "course-note-files"


def create_note(
    *,
    subject_id: int | str,
    subject_name: str,
    teacher_id: int | str,
    teacher_name: str,
    title: str,
    description: str = "",
    file_name: str | None = None,
    file_bytes: bytes | None = None,
    content_type: str = "application/octet-stream",
) -> dict[str, Any]:
    """Create a course note in Supabase and store its attachment privately."""
    if not title.strip():
        raise ValueError("Enter a note title.")

    client = get_supabase_admin_client()
    owned_subject = (
        client.table("subjects")
        .select("subject_id")
        .eq("subject_id", subject_id)
        .eq("teacher_id", teacher_id)
        .limit(1)
        .execute()
    )
    if not owned_subject.data:
        raise PermissionError("You can only upload notes for your own subjects.")

    note_id = str(uuid.uuid4())
    stored_file_name = None
    file_path = None
    file_size_kb = 0.0

    if file_bytes is not None and file_name:
        stored_file_name = Path(file_name).name
        if not file_bytes:
            raise ValueError("Choose a non-empty note file.")
        safe_name = stored_file_name.replace(" ", "_")
        file_path = f"{note_id}/{uuid.uuid4().hex}_{safe_name}"
        client.storage.from_(NOTES_BUCKET).upload(
            file_path,
            file_bytes,
            {"content-type": content_type or "application/octet-stream", "upsert": "false"},
        )
        file_size_kb = round(len(file_bytes) / 1024, 1)

    note = {
        "id": note_id,
        "subject_id": str(subject_id),
        "subject_name": subject_name,
        "teacher_id": str(teacher_id),
        "teacher_name": teacher_name,
        "title": title.strip(),
        "description": description.strip(),
        "file_name": stored_file_name,
        "file_path": file_path,
        "file_size_kb": file_size_kb,
        "created_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
    }

    try:
        response = client.table(NOTES_TABLE).insert(note).execute()
    except APIError:
        if file_path:
            try:
                client.storage.from_(NOTES_BUCKET).remove([file_path])
            except StorageApiError as cleanup_error:
                raise RuntimeError(
                    "The note was not saved and its uploaded file could not be cleaned up."
                ) from cleanup_error
        raise

    if not response.data:
        raise RuntimeError("The note was not saved to Supabase.")
    return response.data[0]


def get_note_by_id(note_id: str) -> dict[str, Any] | None:
    response = (
        get_supabase_admin_client()
        .table(NOTES_TABLE)
        .select("*")
        .eq("id", str(note_id))
        .limit(1)
        .execute()
    )
    return response.data[0] if response.data else None


def get_notes_for_teacher(teacher_id: int | str) -> list[dict[str, Any]]:
    response = (
        get_supabase_admin_client()
        .table(NOTES_TABLE)
        .select("*")
        .eq("teacher_id", str(teacher_id))
        .order("created_at", desc=True)
        .execute()
    )
    return response.data or []


def get_notes_for_student(student_id: int | str) -> list[dict[str, Any]]:
    enrolled_data = get_students_subjects(student_id)
    subject_ids = {
        str(subject["subject_id"])
        for item in enrolled_data or []
        if (subject := item.get("subjects")) and subject.get("subject_id") is not None
    }
    if not subject_ids:
        return []

    response = (
        get_supabase_admin_client()
        .table(NOTES_TABLE)
        .select("*")
        .in_("subject_id", list(subject_ids))
        .order("created_at", desc=True)
        .execute()
    )
    return response.data or []


def get_note_download(note: dict[str, Any]) -> tuple[bytes, str] | None:
    file_path = note.get("file_path")
    file_name = note.get("file_name")
    if not file_path or not file_name:
        return None
    client = get_supabase_admin_client()
    payload = client.storage.from_(NOTES_BUCKET).download(file_path)
    return payload, file_name


def delete_note(note_id: str, teacher_id: int | str) -> bool:
    client = get_supabase_admin_client()
    note_response = (
        client.table(NOTES_TABLE)
        .select("id, file_path")
        .eq("id", str(note_id))
        .eq("teacher_id", str(teacher_id))
        .limit(1)
        .execute()
    )
    if not note_response.data:
        return False

    file_path = note_response.data[0].get("file_path")
    if file_path:
        client.storage.from_(NOTES_BUCKET).remove([file_path])

    deleted = (
        client.table(NOTES_TABLE)
        .delete()
        .eq("id", str(note_id))
        .eq("teacher_id", str(teacher_id))
        .select("id")
        .execute()
    )
    return bool(deleted.data)
