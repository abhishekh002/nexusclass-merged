# Nexusclass AI + Snap Class

FastAPI classroom app for teacher and student accounts, biometric attendance, course materials, assignments, live tests, AI tutoring, and ExamSpace.

## Start with an empty database

Follow [New database setup](supabase/README.md) to create a fresh Supabase project, apply the two migrations, and create the first teacher. The [optional demo dataset](supabase/demo_dataset.sql) contains fictional records. Leave it unloaded for an empty classroom.

The Windows launchers require the settings from your new database. They may reuse the installed Snap Class Python environment on this PC. They do not automatically read the old Nexusclass database configuration.

## Run on Windows

- On this PC, run `start-on-this-pc.cmd` and open <http://127.0.0.1:8001/>. Choose another free port with `start-on-this-pc.cmd 8002`.
- On a new PC, install Python and Git. Run `./setup.ps1` from PowerShell, supply the database settings, then run `./run.ps1`. If Windows cannot resolve `python`, use `./setup.ps1 -Python 'C:/path/to/python.exe'`.

## Optional integrations

- **Gemini** uses `GOOGLE_API_KEY` for tutoring, notes, and assisted grading.
- **Resend** uses `RESEND_API_KEY`, `RESEND_FROM_EMAIL`, and a strong `PASSWORD_RESET_SECRET` or `SESSION_SECRET` for teacher password reset.
- **Gmail** can deliver password reset emails without your own domain. Enable [2-Step Verification](https://support.google.com/accounts/answer/185839) on an eligible personal Google account, create a [Google app password](https://support.google.com/accounts/answer/185833), and set `GMAIL_SMTP_EMAIL` and `GMAIL_APP_PASSWORD` in `.env`. Use a strong `PASSWORD_RESET_SECRET` or `SESSION_SECRET`. Resend takes precedence when both Resend settings are present. Restart Nexusclass after changing email settings.
- If reset email is unavailable, the operator can run `reset-teacher-password.cmd` on the server PC. It asks for the registered classroom teacher email and a new password with hidden entry. It revokes that teacher's local sessions and never sends a reset email.
- **Telegram** setup is available after sign-in to teachers listed in `TELEGRAM_ADMIN_EMAILS`. Notifications are separate from password reset.
- **Zep** reference import is available with `python -m scripts.ingest_to_graph`, configured Zep credentials, and public study excerpts in `data/chunked-docs.json`.
- **ExamSpace** is served at `/exam`. See [ExamSpace setup](exam-platform/README.md) for its separate teacher sign-in.

## Verify locally

- App workflow tests use temporary sessions and substitute test data for external services. Run `./.venv/Scripts/python.exe -m unittest discover -s tests -v`.
- Database tests execute both migrations and the synthetic seed on temporary PostgreSQL with test versions of Supabase's Auth and Storage schema. Run `npm install --prefix .local-db-check --no-save --ignore-scripts @electric-sql/pglite@0.6.3` once, then `node scripts/verify_database.mjs`.

Use HTTPS for classroom access. Verify live Supabase, Storage, Auth email, and any external services on a test project before collecting student records. Face sign-in still compares one image. Attendance and browser proctoring flags should be reviewed by a teacher.

