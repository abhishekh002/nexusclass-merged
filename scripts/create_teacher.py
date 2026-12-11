"""Create the first classroom teacher using the locally configured Supabase project."""

import argparse
from getpass import getpass
from urllib.parse import urlsplit

from postgrest.exceptions import APIError

from app.core.config import get_env
from app.db.db import create_teacher
from scripts.check_database_config import main as check_configuration


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--username", required=True)
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    email, username, name = args.email.strip().lower(), args.username.strip(), args.name.strip()
    if "@" not in email or not username or not name:
        parser.error("Enter an email, username, and display name.")
    if check_configuration():
        return 1
    print("Create a teacher in:", urlsplit(get_env("SUPABASE_URL")).hostname)
    password = getpass("Choose a password (12 characters or more): ")
    if len(password) < 12 or len(password.encode("utf-8")) > 72:
        print("Use at least 12 characters and at most 72 UTF-8 bytes.")
        return 1
    if password != getpass("Repeat the password: "):
        print("Passwords did not match.")
        return 1
    try:
        created = create_teacher(username, password, name, email)
    except APIError as error:
        if error.code == "23505":
            print("A teacher with that email or username already exists.")
            return 1
        print(f"Supabase rejected the account creation (code {error.code}). Check that the classroom migration ran.")
        return 1
    except Exception:
        print("Could not reach the configured Supabase project.")
        return 1
    if not created:
        print("The server did not confirm account creation.")
        return 1
    print("Teacher created. Sign in on the Teacher page with your email and chosen password.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

