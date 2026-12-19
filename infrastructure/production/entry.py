"""Container boundary. No secrets in Compose variables, process arguments or failure messages."""
import os
from pathlib import Path
import re
import sys

os.umask(0o077)
env = os.environ


def secret(name):
    path = Path("/run/keys") / name
    if path.stat().st_mode & 0o077:
        raise ValueError("unsafe permissions")
    value = path.read_text().strip()
    if not re.fullmatch("[a-f0-9]{64}", value) or len(set(value)) < 10:
        raise ValueError("invalid secret")
    return value


def provision():
    import psycopg
    from psycopg import sql
    with psycopg.connect(host="db", dbname="celestial_recovery", user="cluster_admin",
                         password=secret("admin")) as conn:
        for role in ("migrator", "app", "backup"):
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                sql.Identifier("siriusos_" + role), sql.Literal(secret(role))))
        conn.execute("""
            REVOKE ALL ON DATABASE celestial_recovery FROM PUBLIC;
            REVOKE ALL ON DATABASE postgres, template1 FROM PUBLIC;
            REVOKE ALL ON SCHEMA public FROM PUBLIC;
            GRANT CONNECT ON DATABASE celestial_recovery TO siriusos_migrator,siriusos_backup,siriusos_app;
            ALTER SCHEMA public OWNER TO siriusos_migrator;
            GRANT USAGE ON SCHEMA public TO siriusos_app,siriusos_backup;
            GRANT EXECUTE ON FUNCTION pg_control_system() TO siriusos_app;
            ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public
                GRANT SELECT ON TABLES TO siriusos_backup;
            ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public
                GRANT SELECT ON SEQUENCES TO siriusos_backup;
            ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO siriusos_app;
            ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public
                GRANT USAGE, SELECT ON SEQUENCES TO siriusos_app
        """)


def main(command, *args):
    if command == "provision":
        return provision()
    env["SIRIUSOS_CSRF_SECRET_KEY"] = secret("csrf")
    if command in {"serve", "authority"}:
        env["SIRIUSOS_DB_APP_PASSWORD"] = secret("app")
    if command == "serve":
        from app.main import app
        import uvicorn
        uvicorn.run(app, host="0.0.0.0", port=8000, proxy_headers=False, access_log=False,
                    timeout_graceful_shutdown=120, log_level="warning")
        return
    if command == "migrate":
        env["SIRIUSOS_DB_MIGRATION_PASSWORD"] = secret("migrator")
        os.execvp("alembic", ["alembic", *args])
    if command == "authority":
        os.execvp("python", ["python", "-m", "app.cli.recovery_authority", *args])
    if command == "restore":
        if (any(Path("/vault").iterdir()) or "--target-env" not in args
                or args[args.index("--target-env") + 1] != "production"):
            raise ValueError("empty production replacement required")
        for role, name in [("MIGRATION", "migrator"), ("ADMIN", "admin"), ("APP", "app")]:
            env[f"SIRIUSOS_RESTORE_{role}_PASSWORD"] = secret(name)
        # Use the source profile for verification, an independent empty target for restoration.
        env.pop("SIRIUSOS_DB_HOST")
        env.pop("SIRIUSOS_STORAGE_ROOT")
    elif command in {"create", "scheduled-run"}:
        env["SIRIUSOS_DB_MIGRATION_USER"] = "siriusos_backup"
        env["SIRIUSOS_DB_MIGRATION_PASSWORD"] = secret("backup")
    if "--unencrypted" in args or "--no-revoke-sessions" in args:
        raise ValueError("unsafe operation")
    os.execvp("python", ["python", "-m", "app.cli.backup", command, *args])


if __name__ == "__main__":
    try:
        main(*sys.argv[1:])
    except Exception:
        sys.exit("Invalid private configuration or operation. Check mounts and profile.")
