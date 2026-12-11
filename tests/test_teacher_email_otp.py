"""Tests for Teacher Registration Email OTP verification flow."""

from __future__ import annotations

import importlib
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient


class TeacherRegistrationOtpTests(TestCase):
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
        cls.ev = importlib.import_module("app.services.email_verification")

    def setUp(self):
        self.directory = Path(self.enterContext(TemporaryDirectory(dir=self.root)))
        self.enterContext(patch.object(self.security, "STORE_PATH", self.directory / "sessions.sqlite3"))
        self.client = self.enterContext(TestClient(self.app))

    def test_teacher_registration_page_renders_verify_email_and_otp_controls(self):
        res = self.client.get("/teacher/auth?mode=register")
        self.assertEqual(res.status_code, 200)
        self.assertIn('id="teacher-send-otp-btn"', res.text)
        self.assertIn('id="teacher-otp-box"', res.text)
        self.assertIn('id="teacher-otp-input"', res.text)
        self.assertIn('id="teacher-verify-otp-btn"', res.text)
        self.assertIn('name="require_email_verification" value="1"', res.text)

    def test_send_verify_otp_and_complete_teacher_registration(self):
        self.enterContext(patch.dict("os.environ", {
            "RESEND_API_KEY": "test-key",
            "RESEND_FROM_EMAIL": "office@example.test",
            "PASSWORD_RESET_SECRET": "otp-validation-secret",
        }))
        self.enterContext(patch.object(self.auth, "check_teacher_exists", return_value=False))
        self.enterContext(patch.object(self.auth, "check_teacher_email_exists", return_value=False))
        self.enterContext(patch.object(
            self.auth, "check_email_reputation", side_effect=self.auth.EmailIntelligenceError("test")
        ))
        send_mail = self.enterContext(patch.object(self.ev, "send_email_verification_otp"))
        self.enterContext(patch.object(self.ev, "secure_random", SimpleNamespace(
            randbelow=Mock(return_value=482913),
        )))
        source = {
            "teacher_id": 9, "name": "Dr. Elena Vance", "username": "elena_vance",
            "email": "elena@example.test", "password_hash": "hash",
        }
        create = self.enterContext(patch.object(self.auth, "create_teacher", return_value=[source]))

        # Unverified submission with require_email_verification=1 is rejected
        unverified = self.client.post("/api/auth/teacher/register", data={
            "name": "Dr. Elena Vance", "username": "elena_vance", "email": "elena@example.test",
            "password": "test-password", "confirm_password": "test-password",
            "require_email_verification": "1",
        })
        self.assertEqual(unverified.status_code, 400)
        create.assert_not_called()

        # Send OTP
        sent = self.client.post("/api/auth/teacher/register/send-otp", data={"email": "elena@example.test"})
        self.assertEqual(sent.status_code, 200, sent.text)
        self.assertEqual(sent.json()["resend_after_seconds"], 60)
        self.assertEqual(send_mail.call_args.args, ("test-key", "office@example.test", "elena@example.test", "482913"))

        # Wrong OTP is rejected
        bad = self.client.post("/api/auth/teacher/register/verify-otp", data={
            "email": "elena@example.test", "code": "000000",
        })
        self.assertEqual(bad.status_code, 400)

        # Correct OTP marks email verified
        good = self.client.post("/api/auth/teacher/register/verify-otp", data={
            "email": "elena@example.test", "code": "482913",
        })
        self.assertEqual(good.status_code, 200, good.text)
        self.assertTrue(good.json()["verified"])

        # Completing registration with a different unverified email fails
        mismatch = self.client.post("/api/auth/teacher/register", data={
            "name": "Dr. Elena Vance", "username": "elena_vance", "email": "other@example.test",
            "password": "test-password", "confirm_password": "test-password",
            "require_email_verification": "1",
        })
        self.assertEqual(mismatch.status_code, 400)
        create.assert_not_called()

        # Completing registration with verified email succeeds
        ok = self.client.post("/api/auth/teacher/register", data={
            "name": "Dr. Elena Vance", "username": "elena_vance", "email": "elena@example.test",
            "password": "test-password", "confirm_password": "test-password",
            "require_email_verification": "1",
        })
        self.assertEqual(ok.status_code, 200, ok.text)
        self.assertEqual(ok.json()["teacher"]["teacher_id"], 9)
        create.assert_called_once()

    def test_send_otp_enforces_cooldown_and_rejects_existing_teacher_email(self):
        self.enterContext(patch.dict("os.environ", {
            "GMAIL_SMTP_EMAIL": "sender@gmail.com",
            "GMAIL_APP_PASSWORD": "app-password",
            "PASSWORD_RESET_SECRET": "otp-validation-secret",
        }))
        self.enterContext(patch.object(
            self.auth, "check_email_reputation", side_effect=self.auth.EmailIntelligenceError("test")
        ))

        with patch.object(self.auth, "check_teacher_email_exists", return_value=True):
            dup = self.client.post("/api/auth/teacher/register/send-otp", data={"email": "taken@example.test"})
            self.assertEqual(dup.status_code, 400)

        self.enterContext(patch.object(self.auth, "check_teacher_email_exists", return_value=False))
        send_gmail = self.enterContext(patch.object(self.ev, "send_gmail_verification_otp"))
        clock = [time.time()]
        self.enterContext(patch.object(self.ev, "time", SimpleNamespace(time=lambda: clock[0])))

        first = self.client.post("/api/auth/teacher/register/send-otp", data={"email": "new@example.test"})
        self.assertEqual(first.status_code, 200)
        send_gmail.assert_called_once()

        clock[0] += 30
        early = self.client.post("/api/auth/teacher/register/send-otp", data={"email": "new@example.test"})
        self.assertEqual(early.status_code, 429)
        self.assertEqual(early.headers["retry-after"], "30")
