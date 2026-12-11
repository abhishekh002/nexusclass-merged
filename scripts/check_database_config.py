"""Check local Supabase settings without contacting the database."""

from app.core.config import exam_client_config, get_supabase_admin_client, get_env


def main() -> int:
    public_config = exam_client_config()
    if not public_config["url"] or not public_config["anonKey"]:
        print("Set your new project's SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY in .env.")
        return 1
    if not (get_env("SUPABASE_SECRET_KEY") or get_env("SUPABASE_SERVICE_ROLE_KEY")):
        print("Set the new project's server-side SUPABASE_SECRET_KEY in .env.")
        return 1
    try:
        get_supabase_admin_client()
    except Exception:
        print("The Supabase settings could not be read. Check the URL and server-side key format.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

