from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from app.services import gmail_email, password_reset


class GmailResetTests(TestCase):
    @patch("app.services.gmail_email.smtplib.SMTP")
    def test_sender_logs_in_over_tls_and_emails_teacher(self, smtp):
        gmail_email.send_gmail_password_reset_email(
            "classroom@example.test", "abcd efgh ijkl mnop", "teacher@example.test", "042913"
        )
        smtp.assert_called_once_with("smtp.gmail.com", 587, timeout=10)
        client = smtp.return_value.__enter__.return_value
        self.assertEqual(
            [invocation[0] for invocation in client.method_calls],
            ["starttls", "login", "send_message"],
        )
        client.login.assert_called_once_with("classroom@example.test", "abcdefghijklmnop")
        args, kwargs = client.send_message.call_args
        self.assertIn("042913", args[0].get_content())
        self.assertEqual(kwargs["from_addr"], "classroom@example.test")
        self.assertEqual(kwargs["to_addrs"], ["teacher@example.test"])


class GmailResetFlowTests(IsolatedAsyncioTestCase):
    async def test_reset_uses_gmail_when_resend_is_unconfigured(self):
        settings = {
            "PASSWORD_RESET_SECRET": "local-test-secret",
            "GMAIL_SMTP_EMAIL": "classroom@example.test",
            "GMAIL_APP_PASSWORD": "test-app-password",
        }
        with (
            patch.object(password_reset, "get_env", side_effect=lambda key: settings.get(key, "")),
            patch.object(password_reset, "get_teacher_by_email", return_value={
                "teacher_id": 7, "email": "teacher@example.test",
            }),
            patch.object(password_reset, "send_gmail_password_reset_email") as send,
            patch.object(password_reset, "send_password_reset_email") as resend,
        ):
            session = {}
            self.assertTrue(await password_reset.request_password_reset("Teacher@Example.Test", session))
            send.assert_called_once()
            resend.assert_not_called()
            email, password, recipient, code = send.call_args.args
            self.assertEqual((email, password, recipient),
                             ("classroom@example.test", "test-app-password", "teacher@example.test"))
            self.assertTrue(password_reset.verify_password_reset_code(session["password_reset_otp"], code))
