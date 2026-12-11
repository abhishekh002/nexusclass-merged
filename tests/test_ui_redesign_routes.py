"""Verification tests for all 20 Studio Grotesk UI routes and templates."""

from __future__ import annotations

import importlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from fastapi.testclient import TestClient


class StudioGroteskUIRoutesTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = Path(cls.enterClassContext(TemporaryDirectory()))
        cls.enterClassContext(patch.dict("os.environ", {
            "NEXUSCLASS_CONFIG_FILE": str(cls.root / "no-live-config.toml"),
            "SUPABASE_URL": "https://validation.supabase.co",
            "SUPABASE_KEY": "sb_publishable_validation",
            "SESSION_SECRET": "local-validation-secret",
            "SESSION_COOKIE_SECURE": "0",
        }))
        cls.app = importlib.import_module("app.main").app
        cls.security = importlib.import_module("app.core.security")
        cls.auth = importlib.import_module("app.routers.auth")

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory(dir=self.root)))
        self.enterContext(patch.object(self.security, "STORE_PATH", self.directory / "sessions.sqlite3"))
        self.client = self.enterContext(TestClient(self.app))

    def sign_in_teacher(self):
        teacher = {"teacher_id": 5, "name": "Dr. Elena Vance", "username": "elena_vance", "email": "elena@example.test"}
        with patch.object(self.auth, "teacher_login", return_value=teacher):
            res = self.client.post("/api/auth/teacher/login", data={"email": teacher["email"], "password": "pw"})
        self.assertEqual(res.status_code, 200)

    def sign_in_student(self):
        student = {
            "student_id": 21,
            "name": "Aarav Mehta",
            "registration_number": "NX-2026-0418",
            "has_voice": True,
        }
        with patch.object(self.auth, "bytes_to_rgb_array", return_value=object()), \
             patch.object(self.auth, "identify_student_by_face", return_value=student):
            res = self.client.post(
                "/api/auth/student/face-login",
                files={"image": ("face.jpg", b"fake-jpeg-bytes", "image/jpeg")},
            )
        self.assertEqual(res.status_code, 200)

    def test_public_studio_grotesk_pages_render(self):
        pages = [
            ("/", "Pure classroom flow, max clarity."),
            ("/student/auth", "Sign in to Student Space"),
            ("/student/auth?mode=register&join_code=CS-402-NX", "Create Student Account"),
            ("/teacher/auth", "Sign in to Teacher Space"),
            ("/teacher/auth?mode=register", "Create Teacher Account"),
            ("/studio", "AI Learning Studio"),
            ("/examspace", "Proctored ExamSpace Pre-Flight"),
            ("/exam", "ExamSpace"),
            ("/exam/test/12345678-1234-1234-1234-123456789abc", "3-Strike Guard"),
        ]
        for url, marker in pages:
            with self.subTest(url=url):
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200)
                self.assertIn(marker, res.text)
                self.assertTrue(
                    "Plus Jakarta Sans" in res.text or "Plus+Jakarta+Sans" in res.text,
                    f"Missing Studio Grotesk font on {url}",
                )

    def test_authenticated_student_pages_render_and_redirect_when_logged_out(self):
        student_pages = [
            ("/student", "Face-ID Verified"),
            ("/student/settings", "Profile &amp; Settings"),
            ("/student/challenge", "Paired Study Buddy Challenge"),
            ("/student/notes", "Interactive Notes Reader"),
            ("/student/subjects/cs-402", "Course Timeline"),
        ]
        for url, _ in student_pages:
            res = self.client.get(url, follow_redirects=False)
            self.assertEqual(res.status_code, 302)
            self.assertEqual(res.headers["location"], "/student/auth")

        self.sign_in_student()
        for url, marker in student_pages:
            with self.subTest(url=url):
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200)
                self.assertIn(marker, res.text)
                self.assertTrue(
                    "Plus Jakarta Sans" in res.text or "Plus+Jakarta+Sans" in res.text,
                    f"Missing Studio Grotesk font on {url}",
                )

    def test_authenticated_teacher_pages_render_and_redirect_when_logged_out(self):
        teacher_pages = [
            ("/teacher", "Biometric Roll Call"),
            ("/teacher/exam-builder", "Configure &amp; Author Questions"),
            ("/teacher/exam-grading", "Student Results &amp; Proctor Log"),
            ("/teacher/exam-grading/test-uuid-1", "AI RUBRIC REVIEW"),
            ("/teacher/settings", "Faculty Profile &amp; Settings"),
        ]
        for url, _ in teacher_pages:
            res = self.client.get(url, follow_redirects=False)
            self.assertEqual(res.status_code, 302)
            self.assertEqual(res.headers["location"], "/teacher/auth")

        self.sign_in_teacher()
        for url, marker in teacher_pages:
            with self.subTest(url=url):
                res = self.client.get(url)
                self.assertEqual(res.status_code, 200)
                self.assertIn(marker, res.text)
                self.assertTrue(
                    "Plus Jakarta Sans" in res.text or "Plus+Jakarta+Sans" in res.text,
                    f"Missing Studio Grotesk font on {url}",
                )
