"""Live tests, timed attempts, AI evaluation storage, and result publishing."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.core.config import get_supabase_admin_client

MAX_THEORY_ANSWER_CHARS = 12000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _student_enrolled(client, student_id: str, subject_id: str) -> bool:
    response = (
        client.table("subject_students")
        .select("student_id")
        .eq("student_id", student_id)
        .eq("subject_id", subject_id)
        .limit(1)
        .execute()
    )
    return bool(response.data)


def get_test_by_id(test_id: str, client=None) -> dict:
    admin = client or get_supabase_admin_client()
    response = admin.table("course_live_tests").select("*").eq("id", test_id).limit(1).execute()
    if not response.data:
        raise ValueError("This live test is no longer available.")
    return response.data[0]


def live_test_deadline(test: dict) -> datetime:
    scheduled_end = test.get("scheduled_end")
    if scheduled_end:
        end = datetime.fromisoformat(str(scheduled_end).replace("Z", "+00:00"))
        if end.tzinfo is None:
            raise ValueError("The live test deadline must include a timezone.")
        return end.astimezone(timezone.utc)
    start = datetime.fromisoformat(str(test["scheduled_start"]).replace("Z", "+00:00"))
    if start.tzinfo is None:
        raise ValueError("The live test start time must include a timezone.")
    return start.astimezone(timezone.utc) + timedelta(minutes=int(test["duration_minutes"]))


def _question_type(question: dict) -> str:
    return "theory" if question.get("type") == "theory" else "mcq"


def _question_max_marks(question: dict) -> float:
    raw = (
        question.get("max_marks")
        if _question_type(question) == "theory"
        else question.get("marks", question.get("points", 1))
    )
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not (0.5 <= raw <= 100):
        raise ValueError("Each question must be worth between 0.5 and 100 marks.")
    return float(raw)


def _question_negative_marks(question: dict) -> float:
    raw = question.get("negative_marks", 0)
    if isinstance(raw, bool) or not isinstance(raw, (int, float)) or not (0 <= raw <= _question_max_marks(question)):
        raise ValueError("MCQ negative marks must be between 0 and the question's maximum marks.")
    return float(raw)


def _validate_question(question: dict) -> None:
    if not isinstance(question, dict) or not str(question.get("question") or "").strip():
        raise ValueError("Every test question needs question text.")
    kind = _question_type(question)
    _question_max_marks(question)
    if kind == "mcq":
        options = question.get("options")
        answer_index = question.get("answer_index")
        if (
            not isinstance(options, list)
            or len(options) != 4
            or any(not str(option).strip() for option in options)
            or not isinstance(answer_index, int)
            or isinstance(answer_index, bool)
            or not 0 <= answer_index < 4
        ):
            raise ValueError("Each MCQ needs four options and one correct answer.")
        _question_negative_marks(question)
    else:
        if not str(question.get("model_answer") or "").strip():
            raise ValueError("Every theory question needs a model answer.")
        key_points = question.get("key_points", [])
        if not isinstance(key_points, list) or any(not str(point).strip() for point in key_points):
            raise ValueError("Theory key points must be a list of non-empty items.")
        word_limit = question.get("word_limit")
        if word_limit is not None and (
            isinstance(word_limit, bool) or not isinstance(word_limit, int) or not 1 <= word_limit <= 5000
        ):
            raise ValueError("A theory word limit must be between 1 and 5000 words.")


def _truncate_words(answer: str, word_limit: int | None) -> str:
    answer = (answer or "")[:MAX_THEORY_ANSWER_CHARS]
    if word_limit is not None:
        words = answer.split()
        if len(words) > word_limit:
            answer = " ".join(words[:word_limit])
    return answer


def _normalize_answers(questions: list[dict], answers) -> list[dict]:
    answers = answers if isinstance(answers, list) else []
    normalized = []
    for index, question in enumerate(questions):
        raw = answers[index] if index < len(answers) else None
        if isinstance(raw, dict):
            answer = raw.get("answer")
            review = bool(raw.get("marked_for_review", False))
        else:
            answer = raw
            review = False
        if _question_type(question) == "mcq":
            options = question.get("options", [])
            if isinstance(answer, str) and answer in options:
                answer = options.index(answer)
            if not isinstance(answer, int) or isinstance(answer, bool) or not 0 <= answer < 4:
                answer = None
        else:
            answer = _truncate_words(str(answer or ""), question.get("word_limit"))
        normalized.append({"answer": answer, "marked_for_review": review})
    return normalized


def _max_total_marks(questions: list[dict]) -> float:
    return sum(_question_max_marks(question) for question in questions)


def _mcq_marks(question: dict, answer) -> float:
    if answer == question.get("answer_index"):
        return _question_max_marks(question)
    return -_question_negative_marks(question) if answer is not None else 0.0


def create_live_test(
    *,
    teacher_id: int | str,
    subject_id: int | str,
    note_id: str | None = None,
    title: str,
    topics: list[str],
    scheduled_start: datetime,
    scheduled_end: datetime,
    duration_minutes: int,
    questions: list[dict],
    show_mcq_correct_answers: bool = False,
) -> dict:
    tid = str(teacher_id)
    if not title.strip() or not topics or not questions:
        raise ValueError("Add a title, topics, and at least one test question.")
    if not 5 <= duration_minutes <= 480:
        raise ValueError("The test duration must be between 5 minutes and 8 hours.")
    for question in questions:
        _validate_question(question)
    if scheduled_start.tzinfo is None:
        raise ValueError("Choose a date and time for the test.")
    if scheduled_end.tzinfo is None or scheduled_end <= scheduled_start:
        raise ValueError("The submission deadline must be after the test start time.")
    if scheduled_start.astimezone(timezone.utc) <= _now():
        raise ValueError("Choose a test start time in the future.")
    if scheduled_end.astimezone(timezone.utc) <= _now():
        raise ValueError("Choose a submission deadline in the future.")

    client = get_supabase_admin_client()
    owned_subject = (
        client.table("subjects")
        .select("subject_id")
        .eq("subject_id", subject_id)
        .eq("teacher_id", tid)
        .limit(1)
        .execute()
    )
    if not owned_subject.data:
        raise PermissionError("You can only publish live tests for your own courses.")

    payload = {
        "note_id": str(note_id) if note_id else None,
        "subject_id": str(subject_id),
        "teacher_id": tid,
        "title": title.strip(),
        "topics": [topic.strip() for topic in topics if topic.strip()],
        "scheduled_start": scheduled_start.astimezone(timezone.utc).isoformat(),
        "scheduled_end": scheduled_end.astimezone(timezone.utc).isoformat(),
        "duration_minutes": duration_minutes,
        "questions": questions,
        "results_published": False,
        "show_mcq_correct_answers": bool(show_mcq_correct_answers),
    }
    response = client.table("course_live_tests").insert(payload).execute()
    if not response.data:
        raise RuntimeError("The live test was not published.")
    return response.data[0]


def get_all_teacher_live_tests(teacher_id: int | str) -> list[dict]:
    client = get_supabase_admin_client()
    response = (
        client.table("course_live_tests")
        .select(
            "id,note_id,subject_id,teacher_id,title,topics,scheduled_start,"
            "scheduled_end,duration_minutes,created_at,questions,"
            "results_published,results_published_at,show_mcq_correct_answers"
        )
        .eq("teacher_id", str(teacher_id))
        .order("scheduled_start", desc=True)
        .execute()
    )
    return response.data or []


def get_teacher_live_test_attempts(test_id: str, teacher_id: int | str) -> list[dict]:
    client = get_supabase_admin_client()
    test = get_test_by_id(test_id, client)
    if str(test["teacher_id"]) != str(teacher_id):
        raise PermissionError("You can only view results for your own live tests.")

    response = (
        client.table("course_live_test_attempts")
        .select(
            "id,student_id,status,started_at,submitted_at,score,answers,"
            "cancel_reason,ai_evaluations,final_marks,grading_status,results_published"
        )
        .eq("test_id", test_id)
        .order("started_at")
        .execute()
    )
    attempts = response.data or []
    questions = test.get("questions", [])
    for attempt in attempts:
        answers = _normalize_answers(questions, attempt.get("answers"))
        attempt["answers"] = answers
        attempt["points_total"] = _max_total_marks(questions)
        attempt["points_earned"] = sum(
            _mcq_marks(question, answer["answer"])
            if _question_type(question) == "mcq"
            else 0.0
            for question, answer in zip(questions, answers)
        )
    ids = [attempt["student_id"] for attempt in attempts]
    if ids:
        students = (
            client.table("students")
            .select("student_id,name,registration_number")
            .in_("student_id", ids)
            .execute()
        ).data or []
        info = {str(row["student_id"]): row for row in students}
        for attempt in attempts:
            s = info.get(str(attempt["student_id"]), {})
            attempt["student_name"] = s.get("name", "Student")
            attempt["registration_number"] = s.get("registration_number", "")
    return attempts


def get_all_student_live_tests(
    student_id: int | str, *, active_attempt_ids: set[str] | None = None
) -> list[dict]:
    sid = str(student_id)
    client = get_supabase_admin_client()
    enroll_res = (
        client.table("subject_students")
        .select("subject_id,subjects(name,subject_code)")
        .eq("student_id", sid)
        .execute()
    )
    subjects_map = {}
    for row in enroll_res.data or []:
        subj = row.get("subjects") or {}
        subjects_map[str(row["subject_id"])] = {
            "subject_name": subj.get("name", "Course"),
            "subject_code": subj.get("subject_code", ""),
        }
    if not subjects_map:
        return []

    response = (
        client.table("course_live_tests")
        .select(
            "id,note_id,subject_id,title,topics,scheduled_start,scheduled_end,"
            "duration_minutes,questions,results_published,show_mcq_correct_answers"
        )
        .in_("subject_id", list(subjects_map.keys()))
        .order("scheduled_start")
        .execute()
    )
    tests = response.data or []
    if not tests:
        return []

    attempts = (
        client.table("course_live_test_attempts")
        .select(
            "test_id,status,started_at,submitted_at,score,cancel_reason,"
            "answers,final_marks,grading_status,results_published"
        )
        .eq("student_id", sid)
        .in_("test_id", [test["id"] for test in tests])
        .execute()
    ).data or []
    attempts_by_test = {attempt["test_id"]: attempt for attempt in attempts}
    now = _now()

    for test in tests:
        s_info = subjects_map.get(str(test["subject_id"]), {})
        test["subject_name"] = s_info.get("subject_name", "Course")
        test["subject_code"] = s_info.get("subject_code", "")
        questions = test.pop("questions", [])
        test["question_count"] = len(questions)
        start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
        end = live_test_deadline(test)
        test["ends_at"] = end.isoformat()
        attempt = attempts_by_test.get(test["id"])
        attempt_end = None
        if attempt and attempt.get("started_at"):
            attempt_start = datetime.fromisoformat(attempt["started_at"].replace("Z", "+00:00"))
            attempt_end = min(
                attempt_start + timedelta(minutes=int(test["duration_minutes"])), end
            )
        if (
            attempt
            and attempt["status"] == "in_progress"
            and attempt_end
            and now >= attempt_end
            and str(test["id"]) not in (active_attempt_ids or set())
        ):
            expired = (
                client.table("course_live_test_attempts")
                .update({"status": "expired", "submitted_at": now.isoformat()})
                .eq("test_id", test["id"])
                .eq("student_id", sid)
                .eq("status", "in_progress")
                .select(
                    "test_id,status,started_at,submitted_at,score,cancel_reason,"
                    "answers,final_marks,grading_status,results_published"
                )
                .execute()
            )
            attempt = expired.data[0] if expired.data else attempt

        if attempt and attempt.get("status") == "submitted" and attempt.get("results_published"):
            answers = _normalize_answers(questions, attempt.get("answers"))
            final_marks = attempt.get("final_marks") or []
            result_questions = []
            for index, question in enumerate(questions):
                kind = _question_type(question)
                final = final_marks[index] if index < len(final_marks) else {}
                result = {
                    "type": kind,
                    "question": question.get("question", ""),
                    "max_marks": _question_max_marks(question),
                    "marks_awarded": final.get("marks_awarded", 0),
                    "feedback": final.get("feedback", ""),
                    "student_answer": answers[index]["answer"],
                }
                if kind == "mcq":
                    options = question.get("options", [])
                    selected = answers[index]["answer"]
                    result["student_option"] = (
                        options[selected]
                        if isinstance(selected, int) and selected < len(options)
                        else None
                    )
                    if test.get("show_mcq_correct_answers"):
                        correct = question.get("answer_index")
                        result["correct_option"] = (
                            options[correct]
                            if isinstance(correct, int) and correct < len(options)
                            else None
                        )
                result_questions.append(result)
            test["result_questions"] = result_questions
            attempt["answers"] = answers
        else:
            attempt = dict(attempt) if attempt else None
            if attempt:
                attempt["score"] = None
                attempt.pop("answers", None)
                attempt.pop("final_marks", None)
                attempt.pop("ai_evaluations", None)
        test["attempt"] = attempt
        test["availability"] = "upcoming" if now < start else "closed" if now >= end else "open"
    return tests


def begin_live_test(test_id: str, student_id: int | str) -> dict:
    sid = str(student_id)
    client = get_supabase_admin_client()
    test = get_test_by_id(test_id, client)
    if not _student_enrolled(client, sid, str(test["subject_id"])):
        raise PermissionError("You are not enrolled in this course.")
    start = datetime.fromisoformat(test["scheduled_start"].replace("Z", "+00:00"))
    end = live_test_deadline(test)
    now = _now()
    if now < start:
        raise ValueError("This live test has not started yet.")
    if now >= end:
        raise ValueError("You missed this live test. Its submission deadline has passed.")

    response = (
        client.table("course_live_test_attempts")
        .select("*")
        .eq("test_id", test_id)
        .eq("student_id", sid)
        .limit(1)
        .execute()
    )
    attempt = response.data[0] if response.data else None
    if attempt and attempt["status"] != "in_progress":
        raise ValueError(f"This attempt is already {attempt['status']}.")
    if not attempt:
        created = client.table("course_live_test_attempts").insert({
            "test_id": test_id,
            "student_id": sid,
            "status": "in_progress",
            "started_at": now.isoformat(),
            "answers": [],
            "grading_status": "not_started",
            "ai_evaluations": [],
            "final_marks": [],
            "results_published": False,
        }).execute()
        if not created.data:
            raise RuntimeError("Your live test attempt could not be started.")
        attempt = created.data[0]

    attempt_start = datetime.fromisoformat(attempt["started_at"].replace("Z", "+00:00"))
    attempt_end = min(
        attempt_start + timedelta(minutes=int(test["duration_minutes"])), end
    )
    if now >= attempt_end:
        client.table("course_live_test_attempts").update({
            "status": "expired", "submitted_at": now.isoformat()
        }).eq("test_id", test_id).eq("student_id", sid).eq("status", "in_progress").execute()
        raise ValueError("Your test time or submission deadline has passed.")

    safe_questions = []
    for item in test.get("questions", []):
        kind = _question_type(item)
        safe = {
            "type": kind,
            "question": item["question"],
            "max_marks": _question_max_marks(item),
        }
        if kind == "mcq":
            safe.update({"options": item["options"], "negative_marks": _question_negative_marks(item)})
        else:
            safe["word_limit"] = item.get("word_limit")
        safe_questions.append(safe)
    return {
        "attempt": attempt,
        "answers": _normalize_answers(safe_questions, attempt.get("answers")),
        "questions": safe_questions,
        "ends_at": attempt_end.isoformat(),
        "title": test["title"],
        "topics": test.get("topics", []),
    }


def save_live_test_progress(test_id: str, student_id: int | str, answers: list) -> dict:
    sid = str(student_id)
    client = get_supabase_admin_client()
    test = get_test_by_id(test_id, client)
    if not _student_enrolled(client, sid, str(test["subject_id"])):
        raise PermissionError("You are not enrolled in this course.")
    attempt_response = (
        client.table("course_live_test_attempts")
        .select("started_at,status")
        .eq("test_id", test_id)
        .eq("student_id", sid)
        .limit(1)
        .execute()
    )
    if not attempt_response.data or attempt_response.data[0].get("status") != "in_progress":
        raise ValueError("This test attempt is no longer in progress.")
    attempt_start = datetime.fromisoformat(attempt_response.data[0]["started_at"].replace("Z", "+00:00"))
    attempt_end = min(
        attempt_start + timedelta(minutes=int(test["duration_minutes"])),
        live_test_deadline(test),
    )
    if _now() >= attempt_end:
        client.table("course_live_test_attempts").update({
            "status": "expired", "submitted_at": _now().isoformat()
        }).eq("test_id", test_id).eq("student_id", sid).eq("status", "in_progress").execute()
        raise ValueError("The test time or submission deadline has passed.")
    normalized = _normalize_answers(test.get("questions", []), answers)
    response = (
        client.table("course_live_test_attempts")
        .update({"answers": normalized})
        .eq("test_id", test_id)
        .eq("student_id", sid)
        .eq("status", "in_progress")
        .select("id,answers")
        .execute()
    )
    if not response.data:
        raise ValueError("This test attempt is no longer in progress.")
    return response.data[0]


def finish_live_test(
    test_id: str,
    student_id: int | str,
    answers: list,
    *,
    status: str = "submitted",
    cancel_reason: str | None = None,
) -> dict:
    sid = str(student_id)
    if status not in {"submitted", "cancelled", "expired"}:
        raise ValueError("Invalid live test result status.")
    client = get_supabase_admin_client()
    test = get_test_by_id(test_id, client)
    if not _student_enrolled(client, sid, str(test["subject_id"])):
        raise PermissionError("You are not enrolled in this course.")
    attempt_response = (
        client.table("course_live_test_attempts")
        .select("*")
        .eq("test_id", test_id)
        .eq("student_id", sid)
        .limit(1)
        .execute()
    )
    if not attempt_response.data:
        raise ValueError("Start the live test before submitting it.")
    attempt = attempt_response.data[0]
    if attempt["status"] != "in_progress":
        return attempt

    end = live_test_deadline(test)
    now = _now()
    attempt_start = datetime.fromisoformat(attempt["started_at"].replace("Z", "+00:00"))
    attempt_end = min(
        attempt_start + timedelta(minutes=int(test["duration_minutes"])), end
    )
    final_status = "expired" if now >= attempt_end and status == "submitted" else status
    questions = test.get("questions", [])
    clean_answers = _normalize_answers(questions, answers)
    evaluations = []
    has_nonblank_theory = False
    for index, (question, answer) in enumerate(zip(questions, clean_answers)):
        kind = _question_type(question)
        if kind == "mcq":
            awarded = _mcq_marks(question, answer["answer"])
            evaluations.append({
                "question_index": index,
                "type": "mcq",
                "status": "graded",
                "marks_awarded": awarded,
                "feedback": str(question.get("explanation") or ""),
                "confidence": "high",
                "key_points_covered": [],
                "key_points_missed": [],
            })
        elif not str(answer["answer"] or "").strip():
            evaluations.append({
                "question_index": index,
                "type": "theory",
                "status": "graded",
                "marks_awarded": 0,
                "feedback": "No answer was submitted for this question.",
                "confidence": "high",
                "key_points_covered": [],
                "key_points_missed": question.get("key_points") or [],
            })
        else:
            has_nonblank_theory = True
            evaluations.append({
                "question_index": index,
                "type": "theory",
                "status": "checking",
                "marks_awarded": None,
                "feedback": "AI grading is in progress.",
                "confidence": "low",
                "key_points_covered": [],
                "key_points_missed": [],
            })
    ai_total = sum(
        float(item.get("marks_awarded") or 0)
        for item in evaluations
        if item["status"] == "graded"
    )
    total_marks = _max_total_marks(questions)
    payload = {
        "status": final_status,
        "submitted_at": now.isoformat(),
        "answers": clean_answers,
        "ai_evaluations": evaluations if final_status == "submitted" else [],
        "final_marks": [],
        "grading_status": (
            "checking" if has_nonblank_theory else "ready"
        ) if final_status == "submitted" else "not_started",
        "ai_score": round(100 * ai_total / total_marks, 2) if total_marks and not has_nonblank_theory else None,
        "score": None,
        "cancel_reason": (cancel_reason or "")[:500] or None,
    }
    updated = (
        client.table("course_live_test_attempts")
        .update(payload)
        .eq("id", attempt["id"])
        .eq("status", "in_progress")
        .select("*")
        .execute()
    )
    if not updated.data:
        raise RuntimeError("Your live test result could not be saved.")
    return updated.data[0]


def save_ai_evaluations(
    test_id: str, student_id: int | str, evaluations: list[dict], audit_entries: list[dict]
) -> dict:
    sid = str(student_id)
    client = get_supabase_admin_client()
    test = get_test_by_id(test_id, client)
    attempt_response = (
        client.table("course_live_test_attempts")
        .select("id,ai_evaluations,status")
        .eq("test_id", test_id)
        .eq("student_id", sid)
        .limit(1)
        .execute()
    )
    if not attempt_response.data or attempt_response.data[0]["status"] != "submitted":
        raise ValueError("This submitted attempt is no longer available for grading.")
    attempt = attempt_response.data[0]
    merged = {item["question_index"]: item for item in attempt.get("ai_evaluations") or []}
    for item in evaluations:
        index = item.get("question_index")
        if isinstance(index, int) and 0 <= index < len(test.get("questions", [])):
            merged[index] = {key: value for key, value in item.items() if key != "audit"}
    ordered = [
        merged.get(index, {"question_index": index, "status": "pending_manual_review"})
        for index in range(len(test.get("questions", [])))
    ]
    pending = any(item.get("status") in {"checking", "pending_manual_review"} for item in ordered)
    max_total = _max_total_marks(test.get("questions", []))
    ai_total = sum(float(item.get("marks_awarded") or 0) for item in ordered if item.get("status") == "graded")
    updated = (
        client.table("course_live_test_attempts")
        .update({
            "ai_evaluations": ordered,
            "ai_score": round(100 * ai_total / max_total, 2) if max_total and not pending else None,
            "grading_status": "pending_manual_review" if pending else "ready",
        })
        .eq("id", attempt["id"])
        .select("id,ai_evaluations,ai_score,grading_status")
        .execute()
    )
    if audit_entries:
        audit_payload = [
            {
                "test_id": str(test_id),
                "attempt_id": str(attempt["id"]),
                "question_index": int(entry.get("question_index", 0)),
                "model": str(entry.get("model", "gemini-3.1-flash-lite")),
                "prompt": str(entry.get("prompt", ""))[:30000],
                "response": str(entry.get("response", ""))[:30000],
                "elapsed_ms": int(entry.get("elapsed_ms", 0)),
                "status": str(entry.get("status", "error")),
                "error": str(entry.get("error") or "")[:2000] or None,
            }
            for entry in audit_entries
        ]
        client.table("course_live_test_ai_audit").insert(audit_payload).execute()
    if not updated.data:
        raise RuntimeError("AI grading results could not be saved.")
    return updated.data[0]


def publish_live_test_results(
    test_id: str,
    teacher_id: int | str,
    final_marks_by_attempt: dict[str, list[dict]],
    *,
    show_mcq_correct_answers: bool,
) -> dict:
    tid = str(teacher_id)
    client = get_supabase_admin_client()
    test = get_test_by_id(test_id, client)
    if str(test["teacher_id"]) != tid:
        raise PermissionError("You can only publish results for your own live tests.")
    questions = test.get("questions", [])
    attempts = (
        client.table("course_live_test_attempts")
        .select("id,status")
        .eq("test_id", test_id)
        .eq("status", "submitted")
        .execute()
    ).data or []
    if not attempts:
        raise ValueError("There are no submitted tests to publish yet.")

    for attempt in attempts:
        key = str(attempt["id"])
        raw_marks = final_marks_by_attempt.get(key)
        if not isinstance(raw_marks, list) or len(raw_marks) != len(questions):
            raise ValueError("Review marks and feedback for every question before publishing.")
        clean_marks = []
        earned_total = 0.0
        max_total = _max_total_marks(questions)
        for question, raw in zip(questions, raw_marks):
            kind = _question_type(question)
            maximum = _question_max_marks(question)
            minimum = -_question_negative_marks(question) if kind == "mcq" else 0.0
            value = raw.get("marks_awarded") if isinstance(raw, dict) else None
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not minimum <= value <= maximum:
                raise ValueError("Approved marks must stay within each question's allowed range.")
            value = round(float(value) * 2) / 2
            value = min(max(value, minimum), maximum)
            feedback = str(raw.get("feedback") or "")[:3000]
            earned_total += value
            clean_marks.append({"marks_awarded": value, "feedback": feedback})
        score = round(min(max(earned_total, 0.0), max_total) * 100 / max_total, 2) if max_total else 0
        client.table("course_live_test_attempts").update({
            "final_marks": clean_marks,
            "score": score,
            "grading_status": "approved",
            "results_published": True,
        }).eq("id", attempt["id"]).execute()

    result = (
        client.table("course_live_tests")
        .update({
            "results_published": True,
            "results_published_at": _now().isoformat(),
            "show_mcq_correct_answers": bool(show_mcq_correct_answers),
        })
        .eq("id", test_id)
        .eq("teacher_id", tid)
        .select("id,results_published,results_published_at,show_mcq_correct_answers")
        .execute()
    )
    if not result.data:
        raise RuntimeError("Test results were not published.")
    return result.data[0]
