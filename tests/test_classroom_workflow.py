"""Local workflow tests. External services use fixtures and mocks."""

from __future__ import annotations

import importlib
import time
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, Mock, patch

from fastapi.testclient import TestClient
from PIL import Image


class ClassroomFlowTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.enterClassContext(patch.dict("os.environ", {
            "NEXUSCLASS_CONFIG_FILE": str(cls.root / "no-live-config.toml"),
            "SUPABASE_URL": "https://validation.supabase.co",
            "SUPABASE_KEY": "sb_publishable_validation",
            "SESSION_SECRET": "local-validation-secret",
            "SESSION_COOKIE_SECURE": "0",
            "TELEGRAM_ADMIN_EMAILS": "admin@example.test",
        }))
        cls.app = importlib.import_module("app.main").app
        cls.security = importlib.import_module("app.core.security")
        cls.auth = importlib.import_module("app.routers.auth")
        cls.studio = importlib.import_module("app.routers.studio")
        cls.teacher = importlib.import_module("app.routers.teacher")
        cls.telegram = importlib.import_module("app.routers.telegram")

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory(dir=self.root)))
        self.enterContext(patch.object(self.security, "STORE_PATH", self.directory / "sessions.sqlite3"))
        self.client = self.enterContext(TestClient(self.app))

    def sign_in(self, email="teacher@example.test"):
        teacher = {"teacher_id": 5, "name": "Test Teacher", "email": email}
        with patch.object(self.auth, "teacher_login", return_value=teacher):
            response = self.client.post("/api/auth/teacher/login", data={"email": email, "password": "test-password"})
        self.assertEqual(response.status_code, 200, response.text)

    def test_main_pages_and_shared_exam_link(self):
        for page in ("/health", "/", "/teacher/auth", "/student/auth", "/studio", "/examspace", "/exam",
                     "/exam/test/12345678-1234-1234-1234-123456789abc"):
            with self.subTest(page=page):
                response = self.client.get(page)
                self.assertEqual(response.status_code, 200)
                if page.startswith("/exam/"):
                    self.assertIn('"basePath": "/exam"', response.text)
                    self.assertIn("testShareUrl", response.text)
        self.assertFalse(self.security.STORE_PATH.exists())

    def test_studio_image_and_login_persist_in_separate_sessions(self):
        self.sign_in()
        other = self.enterContext(TestClient(self.app))
        pixels = BytesIO()
        Image.new("RGB", (12, 12)).save(pixels, format="PNG")
        picture = pixels.getvalue()
        response = other.post("/api/studio/extract", files={"file": ("sample.png", picture, "image/png")})
        self.assertEqual(response.status_code, 200, response.text)

        resumed = self.enterContext(TestClient(self.app, cookies=dict(other.cookies)))
        with patch.object(self.studio, "ask_nexusclass_ai_async", AsyncMock(return_value="Image noted")) as ask:
            response = resumed.post("/api/studio/chat", data={"message": "Describe the image"})
            self.assertEqual(response.json()["reply"], "Image noted")
            self.assertEqual(ask.await_args.kwargs["image_bytes"], picture)
            self.assertEqual(resumed.post("/api/studio/clear-file").status_code, 200)
            resumed.post("/api/studio/chat", data={"message": "Describe the image"})
            self.assertIsNone(ask.await_args.kwargs["image_bytes"])

    def test_studio_notes_mode_requests_clear_equations(self):
        page = self.client.get("/studio?mode=notes")
        self.assertEqual(page.status_code, 200)
        self.assertIn('let currentMode = "notes"', page.text)
        self.assertIn("/static/js/studio_notes.js", page.text)
        with patch.object(self.studio, "ask_nexusclass_ai_async", AsyncMock(return_value="Notes ready")) as ask:
            response = self.client.post("/api/studio/chat", data={
                "message": "Explain Ohm's law.", "mode": "notes", "include_attachment": "false",
            })
        self.assertEqual(response.json(), {"ok": True, "reply": "Notes ready"})
        prompt = ask.await_args.args[0]
        self.assertIn("Studio Mode: NOTES", prompt)
        self.assertIn("Worked Example", prompt)
        self.assertIn(r"\[ ... \]", prompt)
        self.assertIn("Explain Ohm's law.", prompt)

        response = self.client.get("/teacher", follow_redirects=False)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.client.post("/api/auth/logout").status_code, 200)
        response = self.client.get("/teacher", follow_redirects=False)
        self.assertEqual(response.headers["location"], "/teacher/auth")

    def test_telegram_settings_require_designated_teacher(self):
        get_status = self.enterContext(patch.object(self.telegram, "get_telegram_status", AsyncMock(return_value={})))
        self.assertEqual(self.client.get("/api/telegram/status").status_code, 401)
        self.sign_in()
        self.assertEqual(self.client.get("/api/telegram/status").status_code, 403)
        get_status.assert_not_called()

        self.sign_in("admin@example.test")
        self.assertEqual(self.client.get("/api/telegram/status").status_code, 200)
        get_status.assert_awaited_once()

    def test_password_reset_delivers_to_registered_email_and_updates_password(self):
        service = importlib.import_module("app.services.password_reset")
        credentials = {
            "RESEND_API_KEY": "test-key",
            "RESEND_FROM_EMAIL": "office@example.test",
            "PASSWORD_RESET_SECRET": "reset-validation-secret",
        }
        self.enterContext(patch.dict("os.environ", credentials))
        teacher = {"teacher_id": 5, "email": "teacher@example.test"}
        self.enterContext(patch.object(service, "get_teacher_by_email", return_value=teacher))
        send = self.enterContext(patch.object(service, "send_password_reset_email"))
        update = self.enterContext(patch.object(self.auth, "update_teacher_password", return_value=True))

        response = self.client.post("/api/auth/teacher/reset/request", data={"email": teacher["email"]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(send.call_args.args[:3], ("test-key", "office@example.test", teacher["email"]))
        code = send.call_args.args[3]
        response = self.client.post("/api/auth/teacher/reset/verify", data={"code": code})
        self.assertEqual(response.status_code, 200, response.text)
        response = self.client.post("/api/auth/teacher/reset/complete", data={
            "new_password": "replacement-password", "confirm_password": "replacement-password",
        })
        self.assertEqual(response.status_code, 200, response.text)
        update.assert_called_once_with(teacher["teacher_id"], "replacement-password")

    def test_registration_pages_keep_sign_in_and_join_code_links(self):
        teacher = self.client.get("/teacher/auth", params={"mode": "register"})
        self.assertEqual(teacher.status_code, 200)
        self.assertIn('id="teacher-registration-form"', teacher.text)
        self.assertIn('action="/api/auth/teacher/register"', teacher.text)
        self.assertNotIn('id="auth-panel-reset"', teacher.text)

        student = self.client.get("/student/auth", params={"mode": "register", "join_code": "CLASS+01"})
        self.assertEqual(student.status_code, 200)
        self.assertIn('action="/api/auth/student/register"', student.text)
        self.assertIn('value="CLASS+01"', student.text)
        self.assertIn('href="/student/auth?join_code=CLASS%2B01"', student.text)
        self.assertIn('id="record-voice-btn"', student.text)

        login = self.client.get("/student/auth", params={"join_code": "CLASS+01"})
        self.assertIn('class="registration-layout"', login.text)
        self.assertIn("Sign in to Student Space", login.text)
        self.assertIn('src="/static/assets/auth-biometrics.png"', login.text)
        self.assertIn('action="/api/auth/student/face-login"', login.text)
        self.assertIn('href="/student/auth?mode=register&amp;join_code=CLASS%2B01"', login.text)
        self.assertNotIn('id="record-voice-btn"', login.text)

    def test_teacher_registration_returns_profile_without_password_hash(self):
        source = {
            "teacher_id": 4, "name": "Sample Teacher", "username": "sample",
            "email": "faculty@example.test", "password_hash": "synthetic-hash",
        }
        with (
            patch.object(self.auth, "check_teacher_exists", return_value=False),
            patch.object(self.auth, "check_teacher_email_exists", return_value=False),
            patch.object(self.auth, "check_email_reputation", side_effect=self.auth.EmailIntelligenceError("test")),
            patch.object(self.auth, "create_teacher", return_value=[source]),
        ):
            result = self.client.post("/api/auth/teacher/register", data={
                "name": "Sample Teacher", "username": "sample", "email": "faculty@example.test",
                "password": "test-password", "confirm_password": "test-password",
            })
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()["teacher"]["teacher_id"], 4)
        self.assertNotIn("password_hash", result.json()["teacher"])

    def test_password_reset_resend_waits_one_minute_and_replaces_the_old_code(self):
        service = importlib.import_module("app.services.password_reset")
        self.enterContext(patch.dict("os.environ", {
            "RESEND_API_KEY": "test-key",
            "RESEND_FROM_EMAIL": "office@example.test",
            "PASSWORD_RESET_SECRET": "reset-validation-secret",
        }))
        teacher = {"teacher_id": 5, "email": "teacher@example.test"}
        self.enterContext(patch.object(service, "get_teacher_by_email", return_value=teacher))
        send = self.enterContext(patch.object(service, "send_password_reset_email"))
        self.enterContext(patch.object(service, "secure_random", SimpleNamespace(
            randbelow=Mock(side_effect=[123456, 987654]),
        )))
        clock = [time.time()]
        self.enterContext(patch.object(service, "time", SimpleNamespace(time=lambda: clock[0])))
        request_url = "/api/auth/teacher/reset/request"
        payload = {"email": teacher["email"]}

        first = self.client.post(request_url, data=payload)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["resend_after_seconds"], 60)
        old_code = send.call_args.args[-1]

        clock[0] += 59
        early = self.client.post(request_url, data=payload)
        self.assertEqual(early.status_code, 429)
        self.assertEqual(early.headers["retry-after"], "1")
        self.assertEqual(early.json()["retry_after_seconds"], 1)
        send.assert_called_once()

        clock[0] += 1
        resent = self.client.post(request_url, data=payload)
        self.assertEqual(resent.status_code, 200)
        self.assertEqual(resent.json()["resend_after_seconds"], 60)
        self.assertEqual(send.call_count, 2)
        new_code = send.call_args.args[-1]
        self.assertNotEqual(old_code, new_code)
        verify = "/api/auth/teacher/reset/verify"
        self.assertEqual(self.client.post(verify, data={"code": old_code}).status_code, 400)
        self.assertEqual(self.client.post(verify, data={"code": new_code}).status_code, 200)

    def test_attendance_saves_enrolled_student_and_preserves_absent(self):
        self.sign_in()
        self.enterContext(patch.object(self.teacher, "get_teacher_subject", return_value=[{"subject_id": 9}]))
        self.enterContext(patch.object(self.teacher, "get_subject_enrolled_students", return_value=[{"student_id": 21}]))
        save = self.enterContext(patch.object(self.teacher, "create_attendance"))
        url = "/api/teacher/attendance/save"
        for student_id, status, expected in ((23, False, 400), (21, "false", 422)):
            response = self.client.post(url, json={"subject_id": 9, "records": [
                {"student_id": student_id, "is_present": status}
            ]})
            self.assertEqual(response.status_code, expected, response.text)
        save.assert_not_called()

        response = self.client.post(url, json={"subject_id": 9, "records": [
            {"student_id": 21, "is_present": False}
        ]})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIs(save.call_args.args[0][0]["is_present"], False)

