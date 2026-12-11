from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from app.core import security
from scripts import reset_teacher_password


class LocalTeacherResetTests(TestCase):
    def test_reset_targets_the_registered_teacher_and_revokes_sessions(self):
        self.enterContext(patch("sys.argv", ["reset_teacher_password"]))
        self.enterContext(patch("sys.stdin.isatty", return_value=True))
        self.enterContext(patch("sys.stderr.isatty", return_value=True))
        self.enterContext(patch.object(reset_teacher_password, "check_configuration", return_value=0))
        self.enterContext(patch("builtins.input", return_value=" Teacher@Example.test "))
        self.enterContext(patch("builtins.print"))
        find = self.enterContext(patch.object(reset_teacher_password, "get_teacher_by_email",
                                              return_value={"teacher_id": 17}))
        update = self.enterContext(patch.object(reset_teacher_password, "update_teacher_password", return_value=True))
        revoke = self.enterContext(patch.object(reset_teacher_password, "revoke_teacher_sessions"))

        with patch.object(reset_teacher_password, "getpass", side_effect=["test-password-1", "test-password-2"]):
            self.assertEqual(reset_teacher_password.main(), 1)
        update.assert_not_called()
        revoke.assert_not_called()

        with patch.object(reset_teacher_password, "getpass", side_effect=["test-password-1", "test-password-1"]):
            self.assertEqual(reset_teacher_password.main(), 0)
        find.assert_called_with("teacher@example.test")
        update.assert_called_once_with(17, "test-password-1")
        revoke.assert_called_once_with(17)

    def test_revoke_preserves_other_users_sessions(self):
        with TemporaryDirectory() as directory:
            with patch.object(security, "STORE_PATH", Path(directory) / "sessions.sqlite3"):
                entries = [
                    ("teacher", 9999999999, '{"teacher_data":{"teacher_id":17}}'),
                    ("code", 9999999999, '{"password_reset_otp":{"teacher_id":"17"}}'),
                    ("other", 9999999999, '{"teacher_data":{"teacher_id":18}}'),
                ]
                with security._database() as connection:
                    connection.executemany("INSERT INTO sessions (id, expires_at, data) VALUES (?, ?, ?)", entries)
                security.revoke_teacher_sessions(17)
                with security._database() as connection:
                    self.assertEqual(connection.execute("SELECT id FROM sessions").fetchall(), [("other",)])
