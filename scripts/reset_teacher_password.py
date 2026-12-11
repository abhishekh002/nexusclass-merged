"""Allow the server operator to reset one classroom teacher password locally."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from getpass import getpass
from urllib.parse import urlsplit

from app.core.config import get_env
from app.core.security import revoke_teacher_sessions
from app.db.db import get_teacher_by_email, update_teacher_password
from scripts.check_database_config import main as check_configuration


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    if not (sys.stdin.isatty() and sys.stderr.isatty()):
        print("Open this tool in a local Command Prompt so password entry stays hidden.")
        return 1
    if check_configuration():
        return 1

    print("Supabase project:", urlsplit(get_env("SUPABASE_URL")).hostname)
    try:
        email = input("Enter your registered classroom teacher email: ").strip().lower()
        if not email or "@" not in email:
            print("Enter the email you use on the classroom Teacher sign-in page.")
            return 1
        teacher = get_teacher_by_email(email)
        if not teacher:
            print("No classroom teacher account matches that email. ExamSpace has a separate sign-in.")
            return 1
        password = getpass(f"Choose a new password for {email}: ")
        if len(password) < 12 or len(password.encode("utf-8")) > 72:
            print("Use at least 12 characters and at most 72 UTF-8 bytes.")
            return 1
        if password != getpass("Repeat the new password: "):
            print("Passwords did not match. No changes were made.")
            return 1

        teacher_id = teacher["teacher_id"]
        if not update_teacher_password(teacher_id, password):
            print("The database did not confirm a password change.")
            return 1
    except (EOFError, KeyboardInterrupt):
        print("\nPassword reset cancelled.")
        return 1
    except Exception:
        print("The database did not confirm the reset. Check the connection before retrying.")
        return 1

    try:
        revoke_teacher_sessions(teacher_id)
    except (OSError, sqlite3.Error):
        print("Password changed. Old sessions could not be revoked. Contact the server operator.")
        return 1

    print("Password changed. Sign in on the classroom Teacher page with your new password.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
