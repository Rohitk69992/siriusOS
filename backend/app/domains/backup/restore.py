"""Restore preflight, target protection, isolated restoration, security normalization, reconciliation, and selective recovery."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable
import uuid

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
import psycopg
from psycopg import sql
from sqlalchemy import func, literal_column, select, text

from app.core.config import AppSecuritySettings, DatabaseSettings, ResolvedDbTarget
from app.database.base import Base
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine
from app.domains.backup.catalog import load_catalog, upsert_catalog_entry
from app.domains.backup.crypto import BackupKeySpec, decrypt_file
from app.domains.backup.destinations import (
    PgBinaries,
    ValidatedDestination,
    atomic_write_json,
    resolve_pg_binaries,
    validate_safe_external_path,
)
from app.domains.backup.engine import verify_backup_set
from app.domains.backup.exceptions import (
    BackupCompatibilityError,
    BackupDatabaseError,
    BackupPreflightError,
    BackupRestoreError,
)
from app.domains.backup.inventory import reconcile_restored_database
from app.domains.storage import Storage, Unavailable, canonical_storage_key, safe_component, verify

BACKEND_DIR = Path(__file__).resolve().parents[3]
_SUPPORTED_ALEMBIC_REVISIONS = frozenset({"0001", "0002", "0003", "0004", "0005", "0006"})
_logger = logging.getLogger(__name__)


def _pg_env(password: str) -> dict[str, str]:
    env = dict(os.environ)
    env["PGPASSWORD"] = password
    return env


def _quote_ident(name: str) -> sql.Identifier:
    return sql.Identifier(name)


def _ensure_not_operational_target(
    *,
    target_db: ResolvedDbTarget,
    target_storage_root: Path,
    dev_db_cfg: DatabaseSettings,
    sec_cfg: AppSecuritySettings,
    allow_operational_target: bool = False,
    confirm_target_db: str | None = None,
) -> None:
    is_default_dev_db = (
        target_db.host == dev_db_cfg.db_host
        and target_db.port == dev_db_cfg.db_port
        and target_db.database == dev_db_cfg.db_name
    ) or (target_db.port == 5435 and target_db.database == "siriusos")

    if is_default_dev_db and not (
        allow_operational_target and confirm_target_db == target_db.database
    ):
        raise BackupPreflightError(
            "Refusing restoration targeting the operational development database "
            f"({target_db.host}:{target_db.port}/{target_db.database}). Use an isolated target."
        )

    if target_db.database in {"postgres", "template0", "template1"}:
        raise BackupPreflightError(f"Refusing restoration into system database {target_db.database!r}.")

    t_storage = target_storage_root.resolve(strict=False)
    protected_roots: list[Path] = []
    for attr in ("storage_root", "storage_staging_root", "storage_quarantine_root", "backup_root", "backup_secondary_root"):
        val = getattr(sec_cfg, attr, None)
        if val is not None:
            protected_roots.append(Path(val).resolve(strict=False))

    for p_root in protected_roots:
        if t_storage.is_relative_to(p_root) or p_root.is_relative_to(t_storage):
            if not allow_operational_target:
                raise BackupPreflightError(
                    "Refusing restoration into active operational storage or backup directory."
                )


def _check_supported_alembic_revision(rev: str) -> None:
    alembic_cfg = AlembicConfig(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    script = ScriptDirectory.from_config(alembic_cfg)
    known = {r.revision for r in script.walk_revisions()}
    if rev not in known or rev not in _SUPPORTED_ALEMBIC_REVISIONS:
        raise BackupCompatibilityError(
            f"Backup Alembic revision {rev!r} is incompatible with this application build."
        )


def _ensure_target_database_and_roles(
    *,
    admin_host: str,
    admin_port: int,
    admin_user: str,
    admin_password: str,
    target_db_name: str,
    migrator_user: str,
    migrator_password: str,
    app_user: str,
    app_password: str,
    create_target_db: bool,
    drop_existing_isolated_db: bool,
) -> int:
    try:
        conn = psycopg.connect(
            host=admin_host,
            port=admin_port,
            dbname="postgres",
            user=admin_user,
            password=admin_password,
            autocommit=True,
            connect_timeout=5,
        )
    except psycopg.Error as exc:
        raise BackupDatabaseError("Unable to connect to target PostgreSQL maintenance database.") from exc

    try:
        server_num = int(conn.execute("SHOW server_version_num").fetchone()[0])
        if server_num // 10000 < 18:
            raise BackupCompatibilityError(
                f"Target PostgreSQL server major version {server_num // 10000} is unsupported; 18+ required."
            )

        # Ensure required roles exist on replacement clusters
        for role_name, role_pw in ((migrator_user, migrator_password), (app_user, app_password)):
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role_name,)).fetchone()
            if not exists:
                conn.execute(
                    sql.SQL(
                        "CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
                    ).format(_quote_ident(role_name), sql.Literal(role_pw))
                )

        db_exists = bool(
            conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db_name,)).fetchone()
        )
        if db_exists:
            if drop_existing_isolated_db:
                conn.execute(
                    sql.SQL(
                        "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                        "WHERE datname = %s AND pid <> pg_backend_pid()"
                    ),
                    (target_db_name,),
                )
                conn.execute(sql.SQL("DROP DATABASE {}").format(_quote_ident(target_db_name)))
                db_exists = False
            elif create_target_db:
                # Verify existing target database is empty before proceeding
                pass
        elif not create_target_db:
            raise BackupPreflightError(
                f"Target database {target_db_name!r} does not exist and create_target_db=False."
            )

        if not db_exists:
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER {} ENCODING 'UTF8'").format(
                    _quote_ident(target_db_name),
                    _quote_ident(migrator_user),
                )
            )
    finally:
        conn.close()

    # Check emptiness & configure public schema baseline privileges on target_db
    try:
        tconn = psycopg.connect(
            host=admin_host,
            port=admin_port,
            dbname=target_db_name,
            user=admin_user,
            password=admin_password,
            autocommit=True,
            connect_timeout=5,
        )
    except psycopg.Error as exc:
        raise BackupDatabaseError("Unable to connect to target restoration database.") from exc

    try:
        existing_tables = [
            str(r[0])
            for r in tconn.execute(
                "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
            ).fetchall()
        ]
        if existing_tables:
            raise BackupPreflightError(
                f"Refusing restoration into occupied database {target_db_name!r} "
                f"(found {len(existing_tables)} existing tables)."
            )
        tconn.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(_quote_ident(target_db_name)))
        tconn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        tconn.execute(
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}, {}").format(
                _quote_ident(target_db_name),
                _quote_ident(migrator_user),
                _quote_ident(app_user),
            )
        )
        tconn.execute(sql.SQL("GRANT ALL ON SCHEMA public TO {}").format(_quote_ident(migrator_user)))
        tconn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(_quote_ident(app_user)))
    finally:
        tconn.close()

    return server_num


def _apply_least_privilege_grants(
    *,
    host: str,
    port: int,
    database: str,
    migrator_user: str,
    migrator_password: str,
    app_user: str,
) -> None:
    conn = psycopg.connect(
        host=host,
        port=port,
        dbname=database,
        user=migrator_user,
        password=migrator_password,
        autocommit=True,
        connect_timeout=5,
    )
    try:
        conn.execute("REVOKE ALL ON SCHEMA public FROM PUBLIC")
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(_quote_ident(app_user)))
        conn.execute(
            sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(
                _quote_ident(app_user)
            )
        )
        conn.execute(
            sql.SQL("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {}").format(
                _quote_ident(app_user)
            )
        )
        conn.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {}"
            ).format(_quote_ident(migrator_user), _quote_ident(app_user))
        )
        conn.execute(
            sql.SQL(
                "ALTER DEFAULT PRIVILEGES FOR ROLE {} IN SCHEMA public "
                "GRANT USAGE, SELECT ON SEQUENCES TO {}"
            ).format(_quote_ident(migrator_user), _quote_ident(app_user))
        )
    finally:
        conn.close()


def preflight_restore(
    *,
    backup_dir: Path,
    target_db: ResolvedDbTarget,
    target_storage_root: Path,
    dev_db_cfg: DatabaseSettings,
    sec_cfg: AppSecuritySettings,
    key_spec: BackupKeySpec | None = None,
    allow_operational_target: bool = False,
    confirm_target_db: str | None = None,
    min_free_bytes: int = 128 * 1024 * 1024,
) -> dict[str, Any]:
    """Validate source backup integrity, schema compatibility, target safety, and storage readiness."""
    validate_safe_external_path(
        target_storage_root,
        label="restore target storage root",
        forbidden_roots=(
            Path(__file__).resolve().parents[4] / ".local" / "postgres-dev",
            Path(__file__).resolve().parents[4] / ".local" / "postgres-test",
        ),
    )
    _ensure_not_operational_target(
        target_db=target_db,
        target_storage_root=target_storage_root,
        dev_db_cfg=dev_db_cfg,
        sec_cfg=sec_cfg,
        allow_operational_target=allow_operational_target,
        confirm_target_db=confirm_target_db,
    )

    pg_bins = resolve_pg_binaries()
    verified = verify_backup_set(backup_dir, key_spec=key_spec, pg_bins=pg_bins)
    manifest = verified["manifest"]
    metadata = verified["metadata"]

    backup_rev = str(manifest["postgres"]["alembicRevision"])
    _check_supported_alembic_revision(backup_rev)
    backup_pg_major = int(manifest["postgres"]["major"])
    if pg_bins.pg_dump_major < backup_pg_major:
        raise BackupCompatibilityError(
            f"Installed pg_restore major {pg_bins.pg_dump_major} is older than backup PostgreSQL major {backup_pg_major}."
        )

    if target_storage_root.exists():
        st = safe_component(target_storage_root)
        if not stat.S_ISDIR(st.st_mode):
            raise BackupPreflightError("Target storage root exists and is not a directory.")
        if any(target_storage_root.iterdir()):
            raise BackupPreflightError("Refusing restoration into non-empty target storage directory.")

    check_parent = target_storage_root if target_storage_root.exists() else target_storage_root.parent
    while not check_parent.exists() and check_parent != check_parent.parent:
        check_parent = check_parent.parent
    free_bytes = shutil.disk_usage(check_parent).free
    needed_bytes = int(manifest["totalPlaintextBytes"]) + min_free_bytes
    if free_bytes < needed_bytes:
        raise BackupPreflightError(
            f"Insufficient free disk space at restoration target ({free_bytes} < {needed_bytes})."
        )

    return {
        "ok": True,
        "backupId": manifest["backupId"],
        "alembicRevision": backup_rev,
        "postgresMajor": backup_pg_major,
        "totalPlaintextBytes": manifest["totalPlaintextBytes"],
        "objectCount": len(manifest["objects"]),
        "verified": verified,
        "pgBins": pg_bins,
        "schemaDoc": metadata["metadata/schema.json"],
        "rolesDoc": metadata["metadata/roles.json"],
        "inventoryDoc": metadata["metadata/recovery-inventory.json"],
    }


def _restore_file_objects(
    *,
    backup_dir: Path,
    manifest: dict[str, Any],
    target_storage_root: Path,
    target_env: str,
    key_spec: BackupKeySpec | None,
    buffer_size: int,
    test_fault_hook: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    target_sec = AppSecuritySettings(environment=target_env, storage_root=target_storage_root)
    target_store = Storage(target_sec)
    restored_count = 0
    restored_bytes = 0
    encrypted = bool(manifest["encryption"]["enabled"])

    for obj_info in manifest["objects"]:
        sha = str(obj_info["contentHash"])
        expected_size = int(obj_info["byteSize"])
        storage_key = str(obj_info["storageKey"])
        src_path = backup_dir / str(obj_info["storedEntry"])
        dest_obj_path = target_store.path(sha, create=True)
        temp_part = target_store.staging / f".restore-{sha}-{secrets.token_hex(4)}.part"
        try:
            if encrypted:
                if key_spec is None:
                    raise BackupRestoreError("Encryption key material is required to restore an encrypted vault object.")
                dec_stats = decrypt_file(
                    src_path,
                    temp_part,
                    key_spec=key_spec,
                    expected_entry_name=storage_key,
                    expected_purpose="vault-object",
                )
                if dec_stats["plaintext_sha256"] != sha or dec_stats["plaintext_bytes"] != expected_size:
                    raise BackupRestoreError(f"Decrypted object mismatch during restore ({sha[:12]}).")
            else:
                h = hashlib.sha256()
                nbytes = 0
                with src_path.open("rb") as s, temp_part.open("xb") as d:
                    while chunk := s.read(buffer_size):
                        h.update(chunk)
                        d.write(chunk)
                        nbytes += len(chunk)
                    d.flush()
                    os.fsync(d.fileno())
                if h.hexdigest() != sha or nbytes != expected_size:
                    raise BackupRestoreError(f"Plaintext object mismatch during restore ({sha[:12]}).")

            if test_fault_hook:
                test_fault_hook("during_object_restore")

            os.replace(temp_part, dest_obj_path)
            if os.name != "nt":
                os.chmod(dest_obj_path, 0o600)
            with verify(dest_obj_path, sha, expected_size):
                pass
            restored_count += 1
            restored_bytes += expected_size
        finally:
            temp_part.unlink(missing_ok=True)

    return {
        "restoredObjects": restored_count,
        "restoredBytes": restored_bytes,
        "storageReadiness": target_store.check_readiness(),
    }


def _normalize_restored_security_state(
    conn: Any,
    *,
    backup_id: str,
) -> dict[str, int]:
    """Revoke pre-backup sessions/bootstrap tokens and expire stale upload reservations on recovery."""
    revoked_sessions = int(
        conn.execute(
            text("UPDATE public.owner_sessions SET revoked_at = now() WHERE revoked_at IS NULL")
        ).rowcount
        or 0
    )
    revoked_tokens = int(
        conn.execute(
            text(
                "UPDATE public.owner_bootstrap_tokens SET revoked_at = now() "
                "WHERE consumed_at IS NULL AND revoked_at IS NULL"
            )
        ).rowcount
        or 0
    )
    expired_reservations = int(
        conn.execute(
            text(
                "UPDATE public.storage_upload_reservations "
                "SET status = 'expired', released_at = now() "
                "WHERE status = 'active'"
            )
        ).rowcount
        or 0
    )
    owner_id = conn.execute(text("SELECT id FROM public.owners LIMIT 1")).scalar_one_or_none()
    conn.execute(
        text(
            "INSERT INTO public.security_events (owner_id, event_type, outcome, details) "
            "VALUES (:owner_id, 'disaster_recovery_session_revocation', 'info', CAST(:details AS jsonb))"
        ),
        {
            "owner_id": owner_id,
            "details": json.dumps(
                {
                    "backup_id": backup_id,
                    "revoked_sessions": revoked_sessions,
                    "revoked_bootstrap_tokens": revoked_tokens,
                    "expired_upload_reservations": expired_reservations,
                }
            ),
        },
    )
    return {
        "revokedSessions": revoked_sessions,
        "revokedBootstrapTokens": revoked_tokens,
        "expiredUploadReservations": expired_reservations,
    }


def restore_backup(
    *,
    backup_id: str,
    dest: ValidatedDestination,
    target_db_migrator: ResolvedDbTarget,
    target_db_app: ResolvedDbTarget,
    target_storage_root: Path,
    target_environment: str,
    dev_db_cfg: DatabaseSettings,
    sec_cfg: AppSecuritySettings,
    admin_user: str | None = None,
    admin_password: str | None = None,
    key_spec: BackupKeySpec | None = None,
    create_target_db: bool = False,
    drop_existing_isolated_db: bool = False,
    revoke_restored_sessions: bool = True,
    upgrade_to_head: bool = False,
    allow_operational_target: bool = False,
    confirm_target_db: str | None = None,
    verify_app_smoke: bool = False,
    smoke_owner_password: str | None = None,
    stale_session_cookie: str | None = None,
    test_fault_hook: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Restore an encrypted or unencrypted SiriusOS backup into an isolated target and verify it."""
    total_start = time.perf_counter()
    backup_dir = dest.backups_dir / backup_id
    if not backup_dir.is_dir():
        raise BackupPreflightError(f"Backup {backup_id!r} not found in destination.")

    pre = preflight_restore(
        backup_dir=backup_dir,
        target_db=target_db_migrator,
        target_storage_root=target_storage_root,
        dev_db_cfg=dev_db_cfg,
        sec_cfg=sec_cfg,
        key_spec=key_spec,
        allow_operational_target=allow_operational_target,
        confirm_target_db=confirm_target_db,
        min_free_bytes=sec_cfg.backup_min_free_bytes // 4,
    )
    pg_bins: PgBinaries = pre["pgBins"]
    manifest: dict[str, Any] = pre["verified"]["manifest"]
    schema_doc: dict[str, Any] = pre["schemaDoc"]
    inventory_doc: dict[str, Any] = pre["inventoryDoc"]

    eff_admin_user = admin_user or target_db_migrator.user
    eff_admin_pw = admin_password or target_db_migrator.password

    server_num = _ensure_target_database_and_roles(
        admin_host=target_db_migrator.host,
        admin_port=target_db_migrator.port,
        admin_user=eff_admin_user,
        admin_password=eff_admin_pw,
        target_db_name=target_db_migrator.database,
        migrator_user=target_db_migrator.user,
        migrator_password=target_db_migrator.password,
        app_user=target_db_app.user,
        app_password=target_db_app.password,
        create_target_db=create_target_db,
        drop_existing_isolated_db=drop_existing_isolated_db,
    )
    if server_num // 10000 < int(manifest["postgres"]["major"]):
        raise BackupCompatibilityError("Target PostgreSQL version is older than backup version.")

    db_restore_start = time.perf_counter()
    encrypted = bool(manifest["encryption"]["enabled"])
    dump_rel = str(manifest["database"]["entry"])
    with tempfile.TemporaryDirectory() as tmp_dir:
        tmp_root = Path(tmp_dir)
        if encrypted:
            if key_spec is None:
                raise BackupRestoreError("Encryption key material is required to restore an encrypted database dump.")
            dump_file = tmp_root / "restore.dump"
            dec = decrypt_file(
                backup_dir / dump_rel,
                dump_file,
                key_spec=key_spec,
                expected_entry_name="database/workspace.dump",
                expected_purpose="database-dump",
            )
            if dec["plaintext_sha256"] != manifest["database"]["plaintextSha256"]:
                raise BackupRestoreError("Decrypted dump checksum mismatch before pg_restore.")
        else:
            dump_file = backup_dir / dump_rel

        if test_fault_hook:
            test_fault_hook("before_pg_restore")

        cmd = [
            str(pg_bins.pg_restore),
            "--exit-on-error",
            "--single-transaction",
            "--no-owner",
            "--no-privileges",
            "-h",
            target_db_migrator.host,
            "-p",
            str(target_db_migrator.port),
            "-U",
            target_db_migrator.user,
            "-d",
            target_db_migrator.database,
            str(dump_file),
        ]
        proc = subprocess.run(
            cmd,
            env=_pg_env(target_db_migrator.password),
            capture_output=True,
            text=True,
            timeout=sec_cfg.backup_pg_timeout_seconds,
        )
        if proc.returncode != 0:
            err_line = (proc.stderr or proc.stdout or "").strip().splitlines()[:1]
            raise BackupRestoreError(
                f"pg_restore failed: {err_line[0][:160] if err_line else proc.returncode}"
            )
    db_restore_ms = (time.perf_counter() - db_restore_start) * 1000.0

    _apply_least_privilege_grants(
        host=target_db_migrator.host,
        port=target_db_migrator.port,
        database=target_db_migrator.database,
        migrator_user=target_db_migrator.user,
        migrator_password=target_db_migrator.password,
        app_user=target_db_app.user,
    )

    files_start = time.perf_counter()
    files_result = _restore_file_objects(
        backup_dir=backup_dir,
        manifest=manifest,
        target_storage_root=target_storage_root,
        target_env=target_environment,
        key_spec=key_spec,
        buffer_size=sec_cfg.backup_copy_buffer_bytes,
        test_fault_hook=test_fault_hook,
    )
    files_restore_ms = (time.perf_counter() - files_start) * 1000.0

    # Exact database + file reconciliation BEFORE session normalization or optional schema upgrade
    reconcile_start = time.perf_counter()
    target_db_settings = DatabaseSettings(
        test_db_host=target_db_migrator.host,
        test_db_port=target_db_migrator.port,
        test_db_name=target_db_migrator.database,
        test_db_migration_user=target_db_migrator.user,
        test_db_migration_password=target_db_migrator.password,
        test_db_app_user=target_db_app.user,
        test_db_app_password=target_db_app.password,
    )
    app_engine = create_postgres_engine(target_db_settings, use_app_role=True, use_test_db=True)
    try:
        with app_engine.begin() as conn:
            exact_reconcile = reconcile_restored_database(
                conn,
                expected_schema=schema_doc,
                expected_inventory=inventory_doc,
                allow_normalized_auth_delta=False,
            )

        normalization_summary = None
        normalized_reconcile = None
        if revoke_restored_sessions:
            with app_engine.begin() as conn:
                normalization_summary = _normalize_restored_security_state(conn, backup_id=backup_id)
            with app_engine.begin() as conn:
                normalized_reconcile = reconcile_restored_database(
                    conn,
                    expected_schema=schema_doc,
                    expected_inventory=inventory_doc,
                    allow_normalized_auth_delta=True,
                )

        # Verify runtime storage integrity via Storage.verify_integrity
        target_sec_cfg = AppSecuritySettings(
            environment=target_environment,
            storage_root=target_storage_root,
            allowed_origins=sec_cfg.allowed_origins,
            trusted_hosts=sec_cfg.trusted_hosts,
        )
        target_store = Storage(target_sec_cfg)
        sf = create_session_factory(app_engine)
        with sf() as db:
            storage_verify_report = target_store.verify_integrity(
                db, limit=max(100, len(manifest["objects"]) + 10)
            )
            db.commit()
        if storage_verify_report["missing"] or storage_verify_report["corrupted"]:
            raise BackupRestoreError(
                "Post-restore Storage.verify_integrity reported missing or corrupted objects."
            )

        upgraded_revision = None
        if upgrade_to_head:
            alembic_env = dict(
                os.environ,
                SIRIUSOS_USE_TEST_DB="1",
                SIRIUSOS_TEST_DB_HOST=target_db_migrator.host,
                SIRIUSOS_TEST_DB_PORT=str(target_db_migrator.port),
                SIRIUSOS_TEST_DB_NAME=target_db_migrator.database,
                SIRIUSOS_TEST_DB_MIGRATION_USER=target_db_migrator.user,
                SIRIUSOS_TEST_DB_MIGRATION_PASSWORD=target_db_migrator.password,
                SIRIUSOS_TEST_DB_APP_USER=target_db_app.user,
                SIRIUSOS_TEST_DB_APP_PASSWORD=target_db_app.password,
            )
            upg = subprocess.run(
                [sys.executable, "-m", "alembic", "-x", "target=test", "upgrade", "head"],
                cwd=BACKEND_DIR,
                env=alembic_env,
                capture_output=True,
                text=True,
                timeout=90,
            )
            if upg.returncode != 0:
                raise BackupRestoreError("Post-restore Alembic schema upgrade failed.")
            chk = subprocess.run(
                [sys.executable, "-m", "alembic", "-x", "target=test", "check"],
                cwd=BACKEND_DIR,
                env=alembic_env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            if chk.returncode != 0:
                raise BackupRestoreError("Post-upgrade alembic check detected drift.")
            with app_engine.connect() as conn:
                upgraded_revision = str(conn.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one())

        app_smoke_report = None
        if verify_app_smoke:
            app_smoke_report = _run_restored_app_smoke(
                db_settings=target_db_settings,
                sec_cfg=target_sec_cfg,
                engine=app_engine,
                owner_password=smoke_owner_password,
                stale_session_cookie=stale_session_cookie,
                session_cookie_name=target_sec_cfg.resolved_session_cookie_name,
            )
    finally:
        dispose_engine(app_engine)

    reconcile_ms = (time.perf_counter() - reconcile_start) * 1000.0
    total_ms = (time.perf_counter() - total_start) * 1000.0

    # Mark backup as restore-verified in catalog
    verified_at = datetime.now(timezone.utc).isoformat()
    catalog = load_catalog(dest)
    for item in catalog["backups"]:
        if item.get("backupId") == backup_id:
            item["restoreVerified"] = True
            item["lastRestoreVerifiedAt"] = verified_at
            upsert_catalog_entry(dest, item)
            break

    return {
        "ok": True,
        "backupId": backup_id,
        "targetDatabase": f"{target_db_migrator.host}:{target_db_migrator.port}/{target_db_migrator.database}",
        "alembicRevision": upgraded_revision or manifest["postgres"]["alembicRevision"],
        "upgradedToHead": bool(upgrade_to_head),
        "exactReconciliation": exact_reconcile,
        "securityNormalization": normalization_summary,
        "postNormalizationReconciliation": normalized_reconcile,
        "filesRestored": files_result,
        "storageIntegrity": storage_verify_report,
        "appSmoke": app_smoke_report,
        "timingsMs": {
            "pgRestore": round(db_restore_ms, 2),
            "filesRestore": round(files_restore_ms, 2),
            "reconcileAndVerify": round(reconcile_ms, 2),
            "total": round(total_ms, 2),
        },
    }


def _run_restored_app_smoke(
    *,
    db_settings: DatabaseSettings,
    sec_cfg: AppSecuritySettings,
    engine: Any,
    owner_password: str | None,
    stale_session_cookie: str | None,
    session_cookie_name: str,
) -> dict[str, Any]:
    from fastapi.testclient import TestClient
    from app.main import create_app

    app = create_app(db_settings=db_settings, security_settings=sec_cfg, engine=engine)
    with TestClient(app) as client:
        health = client.get("/api/v1/health")
        if health.status_code != 200 or health.json().get("storage") != "ok":
            raise BackupRestoreError(f"Restored application health probe failed: {health.status_code}")

        stale_rejected = None
        if stale_session_cookie:
            client.cookies.set(session_cookie_name, stale_session_cookie)
            stale_res = client.get("/api/v1/auth/me")
            client.cookies.clear()
            if stale_res.status_code != 401:
                raise BackupRestoreError(
                    f"Pre-backup session cookie unexpectedly accepted after recovery ({stale_res.status_code})."
                )
            stale_rejected = True

        unlocked = False
        notes_count = 0
        attachments_count = 0
        attachment_verified = False
        if owner_password:
            csrf = client.get("/api/v1/auth/csrf").raise_for_status().json()["csrf_token"]
            origin = sec_cfg.allowed_origins[0] if sec_cfg.allowed_origins else "http://127.0.0.1:5173"
            unlock = client.post(
                "/api/v1/auth/unlock",
                headers={"Origin": origin, "X-CSRF-Token": csrf},
                json={"password": owner_password},
            )
            if unlock.status_code != 200:
                raise BackupRestoreError("Restored owner account could not unlock with expected password.")
            unlocked = True
            notes_resp = client.get("/api/v1/notes?limit=10").raise_for_status().json()
            notes_count = int(notes_resp["total"])
            att_resp = client.get("/api/v1/attachments?limit=10").raise_for_status().json()
            attachments_count = int(att_resp["total"])
            if att_resp["items"]:
                first = att_resp["items"][0]
                raw = client.get(f"/api/v1/attachments/{first['id']}/content").raise_for_status().content
                if hashlib.sha256(raw).hexdigest() != first["contentHash"]:
                    raise BackupRestoreError("Restored attachment content API readback SHA-256 mismatch.")
                attachment_verified = True

    return {
        "healthOk": True,
        "staleSessionRejected": stale_rejected,
        "ownerUnlocked": unlocked,
        "notesCount": notes_count,
        "attachmentsCount": attachments_count,
        "attachmentReadbackVerified": attachment_verified,
    }


def selective_export(
    *,
    backup_id: str,
    dest: ValidatedDestination,
    entity_type: str,
    entity_id: uuid.UUID,
    out_dir: Path,
    admin_host: str,
    admin_port: int,
    admin_user: str,
    admin_password: str,
    migrator_user: str,
    migrator_password: str,
    app_user: str,
    app_password: str,
    dev_db_cfg: DatabaseSettings,
    sec_cfg: AppSecuritySettings,
    key_spec: BackupKeySpec | None = None,
) -> dict[str, Any]:
    """Restore a backup into an ephemeral isolated DB + vault and export one selected record and its dependencies."""
    supported = {
        "note": "notes",
        "resource": "resources",
        "task": "tasks",
        "project": "projects",
        "attachment": "attachments",
    }
    if entity_type not in supported:
        raise BackupPreflightError(f"Unsupported selective recovery entity type: {entity_type!r}")
    table_name = supported[entity_type]

    validate_safe_external_path(out_dir, label="selective recovery export directory")
    if out_dir.exists() and any(out_dir.iterdir()):
        raise BackupPreflightError("Selective export output directory must be empty.")
    out_dir.mkdir(mode=0o700, parents=True, exist_ok=True)

    ephemeral_db_name = f"siriusos_sel_{secrets.token_hex(4)}"
    with tempfile.TemporaryDirectory() as tmp_vault_parent:
        ephemeral_vault = Path(tmp_vault_parent) / "vault"
        mig_target = ResolvedDbTarget(
            host=admin_host,
            port=admin_port,
            database=ephemeral_db_name,
            user=migrator_user,
            password=migrator_password,
            role_kind="isolated-migrator",
        )
        app_target = ResolvedDbTarget(
            host=admin_host,
            port=admin_port,
            database=ephemeral_db_name,
            user=app_user,
            password=app_password,
            role_kind="isolated-app",
        )
        try:
            restore_backup(
                backup_id=backup_id,
                dest=dest,
                target_db_migrator=mig_target,
                target_db_app=app_target,
                target_storage_root=ephemeral_vault,
                target_environment=sec_cfg.environment,
                dev_db_cfg=dev_db_cfg,
                sec_cfg=sec_cfg,
                admin_user=admin_user,
                admin_password=admin_password,
                key_spec=key_spec,
                create_target_db=True,
                drop_existing_isolated_db=False,
                revoke_restored_sessions=True,
                upgrade_to_head=False,
            )

            ephem_db_cfg = DatabaseSettings(
                test_db_host=admin_host,
                test_db_port=admin_port,
                test_db_name=ephemeral_db_name,
                test_db_migration_user=migrator_user,
                test_db_migration_password=migrator_password,
                test_db_app_user=app_user,
                test_db_app_password=app_password,
            )
            engine = create_postgres_engine(ephem_db_cfg, use_app_role=True, use_test_db=True)
            try:
                with engine.connect() as conn:
                    alias_tbl = Base.metadata.tables[table_name].alias("t")
                    row = conn.execute(
                        select(func.to_jsonb(literal_column("t"))).select_from(alias_tbl).where(alias_tbl.c.id == entity_id)
                    ).scalar_one_or_none()
                    if row is None:
                        raise BackupPreflightError(
                            f"Selected {entity_type} {entity_id} was not found in backup {backup_id!r}."
                        )
                    bundle: dict[str, Any] = {
                        "format": "siriusos-selective-recovery-v1",
                        "sourceBackupId": backup_id,
                        "entityType": entity_type,
                        "entityId": str(entity_id),
                        "exportedAt": datetime.now(timezone.utc).isoformat(),
                        "record": row,
                        "dependencies": {},
                        "exportedFiles": [],
                    }
                    if entity_type == "note":
                        revs = list(
                            conn.execute(
                                text(
                                    "SELECT to_jsonb(r) FROM public.note_revisions r "
                                    "WHERE r.note_id = :eid ORDER BY r.revision_timestamp ASC"
                                ),
                                {"eid": entity_id},
                            ).scalars()
                        )
                        tags = list(
                            conn.execute(
                                text(
                                    "SELECT t.name FROM public.tags t "
                                    "JOIN public.note_tags nt ON nt.tag_id = t.id "
                                    "WHERE nt.note_id = :eid ORDER BY t.name"
                                ),
                                {"eid": entity_id},
                            ).scalars()
                        )
                        bundle["dependencies"]["revisions"] = revs
                        bundle["dependencies"]["tags"] = tags
                    elif entity_type == "attachment":
                        fo_row = conn.execute(
                            text(
                                "SELECT f.id::text, f.content_hash, f.byte_size, f.mime_type, f.storage_key, a.original_name "
                                "FROM public.attachments a JOIN public.file_objects f ON a.file_object_id = f.id "
                                "WHERE a.id = :eid"
                            ),
                            {"eid": entity_id},
                        ).first()
                        if fo_row:
                            sha = str(fo_row[1])
                            size = int(fo_row[2])
                            src_obj = ephemeral_vault / canonical_storage_key(sha)
                            with verify(src_obj, sha, size):
                                pass
                            files_dir = out_dir / "files"
                            files_dir.mkdir(mode=0o700, exist_ok=True)
                            dst_file = files_dir / sha
                            shutil.copyfile(src_obj, dst_file)
                            with verify(dst_file, sha, size):
                                pass
                            bundle["exportedFiles"].append(
                                {
                                    "contentHash": sha,
                                    "byteSize": size,
                                    "mimeType": str(fo_row[3]),
                                    "originalName": str(fo_row[5]),
                                    "exportedRelativePath": f"files/{sha}",
                                }
                            )
                    atomic_write_json(out_dir / "selective-record.json", bundle, mode=0o600)
                    return {
                        "ok": True,
                        "backupId": backup_id,
                        "entityType": entity_type,
                        "entityId": str(entity_id),
                        "exportedFiles": len(bundle["exportedFiles"]),
                        "outputDir": str(out_dir),
                    }
            finally:
                dispose_engine(engine)
        finally:
            # Always drop ephemeral throwaway recovery database
            try:
                cleanup_conn = psycopg.connect(
                    host=admin_host,
                    port=admin_port,
                    dbname="postgres",
                    user=admin_user,
                    password=admin_password,
                    autocommit=True,
                    connect_timeout=5,
                )
                try:
                    cleanup_conn.execute(
                        sql.SQL(
                            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                            "WHERE datname = %s AND pid <> pg_backend_pid()"
                        ),
                        (ephemeral_db_name,),
                    )
                    cleanup_conn.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(_quote_ident(ephemeral_db_name)))
                finally:
                    cleanup_conn.close()
            except Exception as cleanup_exc:
                _logger.warning(
                    "Failed dropping ephemeral selective-recovery database %s: %s",
                    ephemeral_db_name,
                    type(cleanup_exc).__name__,
                )
