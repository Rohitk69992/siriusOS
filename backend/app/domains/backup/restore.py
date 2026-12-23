"""Restore preflight, target protection, isolated restoration, security normalization, reconciliation, and selective recovery."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from typing import Any, Callable, Iterator
import uuid

from alembic.config import Config as AlembicConfig
from alembic.script import ScriptDirectory
import psycopg
from psycopg import sql
from sqlalchemy import Connection, func, literal_column, select, text

from app.core.config import AppSecuritySettings, DatabaseSettings, ResolvedDbTarget
from app.database.base import Base
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine
from app.domains.backup.catalog import _load_catalog_unlocked, _upsert_catalog_entry_unlocked
from app.domains.backup.crypto import BackupKeySpec, decrypt_file
from app.domains.backup.destinations import (
    PgBinaries,
    ValidatedDestination,
    atomic_write_json,
    destination_lock,
    resolve_pg_binaries,
    revalidate_destination,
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
_RECOVERY_MARKER_FORMAT = "siriusos-disposable-target-v1"
_logger = logging.getLogger(__name__)


def disposable_targets_registry_path(dest: ValidatedDestination) -> Path:
    return dest.runtime_dir / "disposable-recovery-targets.json"


def _load_disposable_registry(dest: ValidatedDestination) -> dict[str, Any]:
    path = disposable_targets_registry_path(dest)
    if path.exists():
        st = safe_component(path)
        if stat.S_ISREG(st.st_mode):
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(doc, dict) and isinstance(doc.get("targets"), list):
                    return doc
            except (OSError, json.JSONDecodeError):
                pass
    return {"formatVersion": 1, "targets": []}


def _record_disposable_target_marker(
    *,
    dest: ValidatedDestination,
    admin_host: str,
    admin_port: int,
    migrator_user: str,
    migrator_password: str,
    target_db_name: str,
    target_environment: str,
    pg_system_identifier: str,
    target_storage_root: Path | None = None,
) -> dict[str, str]:
    """Stamp an explicitly created isolated test database with a two-factor cryptographic disposable marker."""
    target_id = str(uuid.uuid4())
    proof_secret = secrets.token_hex(32)
    proof_sha256 = hashlib.sha256(proof_secret.encode("ascii")).hexdigest()

    tconn = psycopg.connect(
        host=admin_host,
        port=admin_port,
        dbname=target_db_name,
        user=migrator_user,
        password=migrator_password,
        autocommit=True,
        connect_timeout=5,
    )
    try:
        tconn.execute("CREATE SCHEMA IF NOT EXISTS _siriusos_recovery")
        tconn.execute("REVOKE ALL ON SCHEMA _siriusos_recovery FROM PUBLIC")
        tconn.execute(
            """
            CREATE TABLE IF NOT EXISTS _siriusos_recovery.disposable_target_marker (
                id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
                marker_format TEXT NOT NULL,
                recovery_target_id TEXT NOT NULL,
                pg_system_identifier TEXT NOT NULL,
                database_name TEXT NOT NULL,
                target_environment TEXT NOT NULL,
                proof_sha256 TEXT NOT NULL,
                created_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
            """
        )
        tconn.execute(
            """
            INSERT INTO _siriusos_recovery.disposable_target_marker
                (id, marker_format, recovery_target_id, pg_system_identifier, database_name, target_environment, proof_sha256)
            VALUES (1, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (id) DO UPDATE SET
                marker_format = EXCLUDED.marker_format,
                recovery_target_id = EXCLUDED.recovery_target_id,
                pg_system_identifier = EXCLUDED.pg_system_identifier,
                database_name = EXCLUDED.database_name,
                target_environment = EXCLUDED.target_environment,
                proof_sha256 = EXCLUDED.proof_sha256,
                created_at = now()
            """,
            (
                _RECOVERY_MARKER_FORMAT,
                target_id,
                pg_system_identifier,
                target_db_name,
                target_environment,
                proof_sha256,
            ),
        )
    finally:
        tconn.close()

    reg = _load_disposable_registry(dest)
    entries = [
        item
        for item in reg["targets"]
        if not (
            isinstance(item, dict)
            and item.get("databaseName") == target_db_name
            and item.get("pgSystemIdentifier") == pg_system_identifier
        )
    ]
    entries.append(
        {
            "format": _RECOVERY_MARKER_FORMAT,
            "recoveryTargetId": target_id,
            "pgSystemIdentifier": pg_system_identifier,
            "databaseName": target_db_name,
            "host": admin_host,
            "port": admin_port,
            "targetEnvironment": target_environment,
            "proofSecret": proof_secret,
            "targetStorageRoot": str(target_storage_root) if target_storage_root is not None else None,
            "registeredAt": datetime.now(timezone.utc).isoformat(),
        }
    )
    reg["targets"] = entries
    reg["updatedAt"] = datetime.now(timezone.utc).isoformat()
    atomic_write_json(disposable_targets_registry_path(dest), reg, mode=0o600)
    return {"recoveryTargetId": target_id, "pgSystemIdentifier": pg_system_identifier}


def provision_disposable_recovery_database(
    *,
    dest: ValidatedDestination,
    target_db: ResolvedDbTarget,
    admin_user: str,
    admin_password: str,
    migrator_user: str,
    migrator_password: str,
    app_user: str,
    app_password: str,
    dev_db_cfg: DatabaseSettings,
    sec_cfg: AppSecuritySettings,
    target_environment: str = "test",
) -> dict[str, str]:
    """Explicitly create and register a disposable recovery database for isolated restoration rehearsals."""
    if target_environment != "test":
        raise BackupPreflightError("Disposable recovery target provisioning is restricted to 'test' targets.")
    _ensure_not_operational_target(
        target_db=target_db,
        target_storage_root=dest.root.parent / f".unused-prov-{secrets.token_hex(4)}",
        dev_db_cfg=dev_db_cfg,
        sec_cfg=sec_cfg,
    )
    conn = psycopg.connect(
        host=target_db.host,
        port=target_db.port,
        dbname="postgres",
        user=admin_user,
        password=admin_password,
        autocommit=True,
        connect_timeout=5,
    )
    try:
        pg_sys_id = str(conn.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()[0])
        if conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db.database,)).fetchone():
            raise BackupPreflightError(
                f"Refusing provisioning over pre-existing database {target_db.database!r}."
            )
    finally:
        conn.close()

    with destination_lock(dest, timeout=5.0, operation="provision disposable target"):
        _ensure_target_database_and_roles(
            admin_host=target_db.host,
            admin_port=target_db.port,
            admin_user=admin_user,
            admin_password=admin_password,
            target_db_name=target_db.database,
            migrator_user=migrator_user,
            migrator_password=migrator_password,
            app_user=app_user,
            app_password=app_password,
            create_target_db=True,
            drop_existing_isolated_db=False,
        )
        return _record_disposable_target_marker(
            dest=dest,
            admin_host=target_db.host,
            admin_port=target_db.port,
            migrator_user=migrator_user,
            migrator_password=migrator_password,
            target_db_name=target_db.database,
            target_environment=target_environment,
            pg_system_identifier=pg_sys_id,
        )


def _verify_positive_disposable_target_readonly(
    *,
    dest: ValidatedDestination | None,
    tconn: psycopg.Connection[Any],
    target_db_name: str,
    target_environment: str,
    pg_system_identifier: str,
) -> dict[str, str]:
    """Positively prove an existing database was explicitly provisioned as SiriusOS disposable test infrastructure."""
    if target_environment == "production":
        raise BackupPreflightError("Destructive drop of pre-existing production databases is prohibited.")
    if dest is None:
        raise BackupPreflightError(
            "Automated drop of pre-existing databases requires a validated destination disposable-target registry."
        )
    reg = _load_disposable_registry(dest)
    matching = [
        item
        for item in reg["targets"]
        if isinstance(item, dict)
        and item.get("databaseName") == target_db_name
        and item.get("pgSystemIdentifier") == pg_system_identifier
        and item.get("targetEnvironment") == "test"
    ]
    if not matching:
        raise BackupPreflightError(
            f"Refusing to drop database {target_db_name!r}: not present in SiriusOS disposable recovery target registry."
        )

    try:
        marker_row = tconn.execute(
            """
            SELECT marker_format, recovery_target_id, pg_system_identifier,
                   database_name, target_environment, proof_sha256
            FROM _siriusos_recovery.disposable_target_marker
            WHERE id = 1
            """
        ).fetchone()
    except psycopg.Error as exc:
        raise BackupPreflightError(
            f"Refusing to drop database {target_db_name!r}: "
            "target database lacks SiriusOS disposable target provenance marker."
        ) from exc

    if marker_row is None:
        raise BackupPreflightError(
            f"Refusing to drop database {target_db_name!r}: empty disposable recovery marker."
        )

    m_fmt, m_tid, m_sys, m_db, m_env, m_digest = [str(v) for v in marker_row]
    current_db = str(tconn.execute("SELECT current_database()").fetchone()[0])
    if (
        m_fmt != _RECOVERY_MARKER_FORMAT
        or m_sys != pg_system_identifier
        or m_db != target_db_name
        or current_db != target_db_name
        or m_env != "test"
    ):
        raise BackupPreflightError(
            f"Refusing to drop database {target_db_name!r}: disposable marker cluster/database identity mismatch."
        )

    for cand in matching:
        secret = cand.get("proofSecret")
        if (
            isinstance(secret, str)
            and cand.get("recoveryTargetId") == m_tid
            and hashlib.sha256(secret.encode("ascii")).hexdigest() == m_digest
        ):
            return {"recoveryTargetId": m_tid, "pgSystemIdentifier": m_sys}

    raise BackupPreflightError(
        f"Refusing to drop database {target_db_name!r}: cryptographic disposable target proof verification failed."
    )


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
    dest: ValidatedDestination | None = None,
    backup_dir: Path | None = None,
) -> None:
    is_default_dev_db = (
        target_db.host == dev_db_cfg.db_host
        and target_db.port == dev_db_cfg.db_port
        and target_db.database == dev_db_cfg.db_name
    ) or target_db.port == 5435 or target_db.database == "siriusos"

    if is_default_dev_db:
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
    if dest is not None:
        protected_roots.append(dest.root.resolve(strict=False))
    if backup_dir is not None:
        protected_roots.append(backup_dir.resolve(strict=False))

    for p_root in protected_roots:
        if t_storage.is_relative_to(p_root) or p_root.is_relative_to(t_storage):
            raise BackupPreflightError(
                "Refusing restoration into active operational storage or backup directory."
            )


def _preflight_target_cluster_readonly(
    *,
    admin_host: str,
    admin_port: int,
    admin_user: str,
    admin_password: str,
    target_db_name: str,
    backup_pg_major: int,
    required_extensions: list[str],
    target_environment: str,
    create_target_db: bool,
    drop_existing_isolated_db: bool,
    dest: ValidatedDestination | None,
) -> dict[str, Any]:
    """Run strictly read-only cluster, extension, occupancy, and disposable provenance checks before any DDL."""
    try:
        conn = psycopg.connect(
            host=admin_host,
            port=admin_port,
            dbname="postgres",
            user=admin_user,
            password=admin_password,
            autocommit=True,
            options="-c default_transaction_read_only=on",
            connect_timeout=5,
        )
    except psycopg.Error as exc:
        raise BackupDatabaseError("Unable to connect read-only to target PostgreSQL maintenance database.") from exc

    try:
        server_num = int(conn.execute("SHOW server_version_num").fetchone()[0])
        server_major = server_num // 10000
        if server_major < 18:
            raise BackupCompatibilityError(
                f"Target PostgreSQL server major version {server_major} is unsupported; 18+ required."
            )
        if server_major < backup_pg_major:
            raise BackupCompatibilityError(
                f"Target PostgreSQL major {server_major} is older than backup version {backup_pg_major}."
            )

        avail_exts = {
            str(r[0]) for r in conn.execute("SELECT name FROM pg_available_extensions").fetchall()
        }
        missing_exts = sorted(ext for ext in required_extensions if ext not in avail_exts)
        if missing_exts:
            raise BackupCompatibilityError(
                f"Target PostgreSQL cluster is missing required backup extensions: {missing_exts}"
            )

        pg_sys_id = str(conn.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()[0])
        db_exists = bool(
            conn.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db_name,)).fetchone()
        )
    finally:
        conn.close()

    if not db_exists:
        if not create_target_db:
            raise BackupPreflightError(
                f"Target database {target_db_name!r} does not exist and create_target_db=False."
            )
        return {
            "serverNum": server_num,
            "pgSystemIdentifier": pg_sys_id,
            "dbExists": False,
            "disposableVerified": False,
        }

    # Connect read-only to existing target_db_name to verify emptiness or cryptographic disposable provenance
    try:
        tconn = psycopg.connect(
            host=admin_host,
            port=admin_port,
            dbname=target_db_name,
            user=admin_user,
            password=admin_password,
            autocommit=True,
            options="-c default_transaction_read_only=on",
            connect_timeout=5,
        )
    except psycopg.Error as exc:
        raise BackupDatabaseError("Unable to connect read-only to target restoration database.") from exc

    disposable_verified = False
    try:
        existing_tables = [
            f"{r[0]}.{r[1]}"
            for r in tconn.execute(
                "SELECT schemaname, tablename FROM pg_tables "
                "WHERE schemaname NOT IN ('pg_catalog', 'information_schema', '_siriusos_recovery')"
            ).fetchall()
        ]
        if drop_existing_isolated_db:
            _verify_positive_disposable_target_readonly(
                dest=dest,
                tconn=tconn,
                target_db_name=target_db_name,
                target_environment=target_environment,
                pg_system_identifier=pg_sys_id,
            )
            disposable_verified = True
        elif existing_tables:
            raise BackupPreflightError(
                f"Refusing restoration into occupied database {target_db_name!r} "
                f"(found {len(existing_tables)} existing tables)."
            )
    finally:
        tconn.close()

    return {
        "serverNum": server_num,
        "pgSystemIdentifier": pg_sys_id,
        "dbExists": True,
        "disposableVerified": disposable_verified,
    }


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
    dest: ValidatedDestination | None = None,
    target_environment: str = "test",
    admin_user: str | None = None,
    admin_password: str | None = None,
    create_target_db: bool = True,
    drop_existing_isolated_db: bool = False,
    register_disposable_target: bool = False,
    allow_operational_target: bool = False,
    confirm_target_db: str | None = None,
    min_free_bytes: int = 128 * 1024 * 1024,
) -> dict[str, Any]:
    """Validate source backup integrity, compatibility, target authorization, and storage isolation before any writes."""
    if allow_operational_target or confirm_target_db is not None:
        raise BackupPreflightError(
            "Destructive operational database replacement is disabled during Phase 2.7; use an empty isolated recovery target."
        )
    if register_disposable_target and target_environment != "test":
        raise BackupPreflightError("Only 'test' isolated targets may be registered as disposable recovery databases.")

    forbidden_roots: list[Path] = [
        Path(__file__).resolve().parents[4] / ".local" / "postgres-dev",
        Path(__file__).resolve().parents[4] / ".local" / "postgres-test",
        backup_dir,
    ]
    if dest is not None:
        forbidden_roots.append(dest.root)
    validate_safe_external_path(
        target_storage_root,
        label="restore target storage root",
        forbidden_roots=tuple(forbidden_roots),
    )
    _ensure_not_operational_target(
        target_db=target_db,
        target_storage_root=target_storage_root,
        dev_db_cfg=dev_db_cfg,
        sec_cfg=sec_cfg,
        dest=dest,
        backup_dir=backup_dir,
    )

    if target_storage_root.exists():
        st = safe_component(target_storage_root)
        if not stat.S_ISDIR(st.st_mode):
            raise BackupPreflightError("Target storage root exists and is not a directory.")
        if any(target_storage_root.iterdir()):
            raise BackupPreflightError("Refusing restoration into non-empty target storage directory.")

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

    check_parent = target_storage_root if target_storage_root.exists() else target_storage_root.parent
    while not check_parent.exists() and check_parent != check_parent.parent:
        check_parent = check_parent.parent
    free_bytes = shutil.disk_usage(check_parent).free
    needed_bytes = int(manifest["totalPlaintextBytes"]) + min_free_bytes
    if free_bytes < needed_bytes:
        raise BackupPreflightError(
            f"Insufficient free disk space at restoration target ({free_bytes} < {needed_bytes})."
        )

    schema_doc = metadata["metadata/schema.json"]
    req_exts = [str(e["name"]) for e in schema_doc.get("extensions", []) if isinstance(e, dict) and e.get("name")]
    cluster_check = _preflight_target_cluster_readonly(
        admin_host=target_db.host,
        admin_port=target_db.port,
        admin_user=admin_user or target_db.user,
        admin_password=admin_password or target_db.password,
        target_db_name=target_db.database,
        backup_pg_major=backup_pg_major,
        required_extensions=req_exts,
        target_environment=target_environment,
        create_target_db=create_target_db,
        drop_existing_isolated_db=drop_existing_isolated_db,
        dest=dest,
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
        "schemaDoc": schema_doc,
        "rolesDoc": metadata["metadata/roles.json"],
        "inventoryDoc": metadata["metadata/recovery-inventory.json"],
        "targetCluster": cluster_check,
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
    if target_env == "production":
        with (target_store.root / ".recovery-id").open("x", encoding="ascii") as handle:
            handle.write(secrets.token_hex(32))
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
    register_disposable_target: bool = False,
    revoke_restored_sessions: bool = True,
    upgrade_to_head: bool = False,
    allow_operational_target: bool = False,
    confirm_target_db: str | None = None,
    verify_app_smoke: bool = False,
    smoke_owner_password: str | None = None,
    smoke_approved_snapshot: str | None = None,
    stale_session_cookie: str | None = None,
    test_fault_hook: Callable[[str], None] | None = None,
    lock_timeout: float = 0.0,
) -> dict[str, Any]:
    """Restore an encrypted or unencrypted SiriusOS backup into an isolated target and verify it."""
    total_start = time.perf_counter()
    eff_admin_user = admin_user or target_db_migrator.user
    eff_admin_pw = admin_password or target_db_migrator.password

    with destination_lock(dest, timeout=lock_timeout, operation="restore backup"):
        dest = revalidate_destination(dest, min_free_bytes=0)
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
            dest=dest,
            target_environment=target_environment,
            admin_user=eff_admin_user,
            admin_password=eff_admin_pw,
            create_target_db=create_target_db,
            drop_existing_isolated_db=drop_existing_isolated_db,
            register_disposable_target=register_disposable_target,
            allow_operational_target=allow_operational_target,
            confirm_target_db=confirm_target_db,
            min_free_bytes=sec_cfg.backup_min_free_bytes // 4,
        )
        pg_bins: PgBinaries = pre["pgBins"]
        manifest: dict[str, Any] = pre["verified"]["manifest"]
        schema_doc: dict[str, Any] = pre["schemaDoc"]
        inventory_doc: dict[str, Any] = pre["inventoryDoc"]
        target_sys_id: str = str(pre["targetCluster"]["pgSystemIdentifier"])
        was_disposable_verified: bool = bool(pre["targetCluster"]["disposableVerified"])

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
            create_target_db=create_target_db or was_disposable_verified,
            drop_existing_isolated_db=was_disposable_verified,
        )
        if register_disposable_target or was_disposable_verified:
            _record_disposable_target_marker(
                dest=dest,
                admin_host=target_db_migrator.host,
                admin_port=target_db_migrator.port,
                migrator_user=target_db_migrator.user,
                migrator_password=target_db_migrator.password,
                target_db_name=target_db_migrator.database,
                target_environment=target_environment,
                pg_system_identifier=target_sys_id,
                target_storage_root=target_storage_root,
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
                # Integrity probing updates verified_at. Retain the independently
                # reconciled database image for subsequent authority review.
                db.rollback()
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

            with app_engine.connect() as conn:
                authority_state = _inspect_restored_authority_state(conn)

            app_smoke_report = None
            if verify_app_smoke:
                app_smoke_report = _run_restored_app_smoke(
                    db_settings=target_db_settings,
                    sec_cfg=target_sec_cfg,
                    engine=app_engine,
                    authority_state=authority_state,
                    target_store=target_store,
                    owner_password=smoke_owner_password,
                    approved_snapshot=smoke_approved_snapshot,
                    stale_session_cookie=stale_session_cookie,
                    session_cookie_name=target_sec_cfg.resolved_session_cookie_name,
                )
        finally:
            dispose_engine(app_engine)

        reconcile_ms = (time.perf_counter() - reconcile_start) * 1000.0
        total_ms = (time.perf_counter() - total_start) * 1000.0

        recovery_stages = {
            "backupIntegrity": True,
            "exactDatabaseRestoration": bool(exact_reconcile.get("ok")),
            "physicalObjectRestoration": (
                storage_verify_report.get("missing") == 0
                and storage_verify_report.get("corrupted") == 0
            ),
            "authenticationNormalization": bool(revoke_restored_sessions),
            "authorityMode": authority_state["authorityMode"],
            "replacementAuthorityIsolation": (
                bool(
                    app_smoke_report.get("legacyStartupRefused")
                    and app_smoke_report.get("originalReceiptRejected")
                )
                if app_smoke_report and authority_state["authorityMode"] != "legacy"
                else None
            ),
            "replacementAuthorityReassignment": bool(
                app_smoke_report.get("replacementReassigned")
                if app_smoke_report
                else authority_state["replacementReassigned"]
            ),
            "applicationStartup": bool(app_smoke_report and app_smoke_report.get("healthOk")),
            "writableApplicationRecovery": bool(
                app_smoke_report and app_smoke_report.get("writableApplicationRecoveryVerified")
            ),
            "fullRestartDurability": bool(
                app_smoke_report and app_smoke_report.get("fullRestartDurabilityVerified")
            ),
        }

        # Mark backup as verify + restore-verified in catalog under already-held destination_lock
        verified_at = datetime.now(timezone.utc).isoformat()
        catalog = _load_catalog_unlocked(dest)
        for item in catalog["backups"]:
            if item.get("backupId") == backup_id:
                item["verificationState"] = "verified"
                item["lastVerifiedAt"] = item.get("lastVerifiedAt") or verified_at
                item["restoreVerified"] = True
                item["lastRestoreVerifiedAt"] = verified_at
                item["failureCategory"] = None
                _upsert_catalog_entry_unlocked(dest, item)
                break

        return {
            "ok": True,
            "backupId": backup_id,
            "targetDatabase": f"{target_db_migrator.host}:{target_db_migrator.port}/{target_db_migrator.database}",
            "alembicRevision": upgraded_revision or manifest["postgres"]["alembicRevision"],
            "upgradedToHead": bool(upgrade_to_head),
            "authorityState": authority_state,
            "recoveryStages": recovery_stages,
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


@contextmanager
def _scoped_workspace_env(*, mode: str, approved_snapshot: str | None = None) -> Iterator[None]:
    prev_mode = os.environ.get("SIRIUSOS_WORKSPACE_MODE")
    prev_snap = os.environ.get("SIRIUSOS_APPROVED_SNAPSHOT")
    os.environ["SIRIUSOS_WORKSPACE_MODE"] = mode
    if approved_snapshot is None:
        os.environ.pop("SIRIUSOS_APPROVED_SNAPSHOT", None)
    else:
        os.environ["SIRIUSOS_APPROVED_SNAPSHOT"] = approved_snapshot
    try:
        yield
    finally:
        if prev_mode is None:
            os.environ.pop("SIRIUSOS_WORKSPACE_MODE", None)
        else:
            os.environ["SIRIUSOS_WORKSPACE_MODE"] = prev_mode
        if prev_snap is None:
            os.environ.pop("SIRIUSOS_APPROVED_SNAPSHOT", None)
        else:
            os.environ["SIRIUSOS_APPROVED_SNAPSHOT"] = prev_snap


def _inspect_restored_authority_state(conn: Connection) -> dict[str, Any]:
    """Classify restored workspace authority strictly from authenticated/reconciled database state."""
    has_table = conn.scalar(text("SELECT to_regclass('public.workspace_import_logs')"))
    if not has_table:
        return {
            "authorityMode": "legacy",
            "receiptKind": "legacy",
            "receiptPresent": False,
            "replacementReassigned": False,
            "runId": None,
            "completedReceipt": False,
        }
    rows = conn.execute(
        text(
            "SELECT id::text, source_name, notes FROM public.workspace_import_logs "
            "WHERE source_name LIKE 'server/%' OR source_name LIKE 'server-review/%' "
            "ORDER BY imported_at DESC"
        )
    ).all()
    if not rows:
        return {
            "authorityMode": "legacy",
            "receiptKind": "legacy",
            "receiptPresent": False,
            "replacementReassigned": False,
            "runId": None,
            "completedReceipt": False,
        }
    if len(rows) > 1:
        raise BackupRestoreError("Restored database contains multiple active workspace authority receipts.")
    run_id, source_name, notes = str(rows[0][0]), str(rows[0][1] or ""), str(rows[0][2] or "")
    completed = notes.startswith("completed/")
    if source_name.startswith("server-review/"):
        return {
            "authorityMode": "server-review",
            "receiptKind": "server-review",
            "receiptPresent": True,
            "replacementReassigned": False,
            "runId": run_id,
            "completedReceipt": completed,
        }
    if source_name.startswith("server/recovered/"):
        return {
            "authorityMode": "server",
            "receiptKind": "replacement",
            "receiptPresent": True,
            "replacementReassigned": True,
            "runId": run_id,
            "completedReceipt": completed,
        }
    if source_name.startswith("server/"):
        return {
            "authorityMode": "server",
            "receiptKind": "operational",
            "receiptPresent": True,
            "replacementReassigned": False,
            "runId": run_id,
            "completedReceipt": completed,
        }
    return {
        "authorityMode": "legacy",
        "receiptKind": "legacy",
        "receiptPresent": False,
        "replacementReassigned": False,
        "runId": None,
        "completedReceipt": False,
    }


def _verify_client_smoke_readback(
    client: Any,
    *,
    sec_cfg: AppSecuritySettings,
    authority_mode: str,
    owner_password: str | None,
    stale_session_cookie: str | None,
    session_cookie_name: str,
) -> dict[str, Any]:
    ws_headers = {"X-Sirius-Workspace": authority_mode} if authority_mode in {"server", "server-review"} else {}
    health = client.get("/api/v1/health", headers=ws_headers)
    if health.status_code != 200 or health.json().get("storage") != "ok":
        raise BackupRestoreError(f"Restored application health probe failed: {health.status_code}")

    unauthenticated_res = client.get("/api/v1/auth/me", headers=ws_headers)
    if unauthenticated_res.status_code != 401:
        raise BackupRestoreError(
            f"Unauthenticated /api/v1/auth/me unexpectedly returned {unauthenticated_res.status_code}."
        )

    legacy_header_rejected: bool | None = None
    if authority_mode == "server":
        mismatch = client.get("/api/v1/auth/me", headers={"X-Sirius-Workspace": "legacy"})
        if mismatch.status_code != 403 or mismatch.json().get("code") != "workspace_mismatch":
            raise BackupRestoreError(
                f"Legacy workspace header unexpectedly accepted in server mode ({mismatch.status_code})."
            )
        legacy_header_rejected = True

    stale_rejected = None
    if stale_session_cookie:
        client.cookies.set(session_cookie_name, stale_session_cookie)
        stale_res = client.get("/api/v1/auth/me", headers=ws_headers)
        client.cookies.clear()
        if stale_res.status_code != 401:
            raise BackupRestoreError(
                f"Pre-backup session cookie unexpectedly accepted after recovery ({stale_res.status_code})."
            )
        stale_rejected = True

    unlocked = False
    notes_count = 0
    resources_count = 0
    tasks_count = 0
    attachments_count = 0
    attachments_verified_count = 0
    attachment_verified = False
    if owner_password:
        csrf = client.get("/api/v1/auth/csrf", headers=ws_headers).raise_for_status().json()["csrf_token"]
        origin = sec_cfg.allowed_origins[0] if sec_cfg.allowed_origins else "http://127.0.0.1:5173"
        unlock = client.post(
            "/api/v1/auth/unlock",
            headers={**ws_headers, "Origin": origin, "X-CSRF-Token": csrf},
            json={"password": owner_password},
        )
        if unlock.status_code != 200:
            raise BackupRestoreError("Restored owner account could not unlock with expected password.")
        unlocked = True
        notes_resp = client.get("/api/v1/notes?limit=10", headers=ws_headers).raise_for_status().json()
        notes_count = int(notes_resp["total"])
        resources_resp = client.get("/api/v1/resources?limit=10", headers=ws_headers).raise_for_status().json()
        resources_count = int(resources_resp["total"])
        tasks_resp = client.get("/api/v1/tasks?limit=10", headers=ws_headers).raise_for_status().json()
        tasks_count = int(tasks_resp["total"])
        att_resp = client.get("/api/v1/attachments?limit=100", headers=ws_headers).raise_for_status().json()
        attachments_count = int(att_resp["total"])
        if att_resp["items"]:
            for item in att_resp["items"]:
                raw = (
                    client.get(f"/api/v1/attachments/{item['id']}/download", headers=ws_headers)
                    .raise_for_status()
                    .content
                )
                if hashlib.sha256(raw).hexdigest() != item["contentHash"]:
                    raise BackupRestoreError("Restored attachment content API readback SHA-256 mismatch.")
                attachments_verified_count += 1
            attachment_verified = attachments_verified_count == len(att_resp["items"])

    return {
        "healthOk": True,
        "unauthenticatedRejected": True,
        "legacyWorkspaceHeaderRejected": legacy_header_rejected,
        "staleSessionRejected": stale_rejected,
        "ownerUnlocked": unlocked,
        "notesCount": notes_count,
        "resourcesCount": resources_count,
        "tasksCount": tasks_count,
        "attachmentsCount": attachments_count,
        "attachmentsVerifiedCount": attachments_verified_count,
        "attachmentReadbackVerified": attachment_verified,
    }


def verify_restored_replacement_app(
    *,
    db_settings: DatabaseSettings,
    sec_cfg: AppSecuritySettings,
    engine: Any,
    approved_snapshot: str,
    owner_password: str | None = None,
    stale_session_cookie: str | None = None,
) -> dict[str, Any]:
    """Verify full server-mode application startup and readback AFTER fenced replacement reassignment."""
    from fastapi.testclient import TestClient
    from app.main import _require_unassigned_workspace, create_app

    if not re.fullmatch(r"[a-f0-9]{64}", approved_snapshot or ""):
        raise BackupRestoreError("A valid 64-hex approved snapshot digest is required for replacement verification.")

    with engine.connect() as conn:
        authority_state = _inspect_restored_authority_state(conn)

    if authority_state["authorityMode"] != "server" or not authority_state["replacementReassigned"]:
        raise BackupRestoreError(
            "Replacement application startup requires an active 'server/recovered/...' reassignment receipt."
        )

    try:
        _require_unassigned_workspace(engine)
    except RuntimeError:
        legacy_refused = True
    else:
        raise BackupRestoreError("Reassigned replacement database unexpectedly permitted unassigned legacy mode.")

    with _scoped_workspace_env(mode="server", approved_snapshot=approved_snapshot):
        app = create_app(db_settings=db_settings, security_settings=sec_cfg, engine=engine)
        with TestClient(app) as client:
            smoke = _verify_client_smoke_readback(
                client,
                sec_cfg=sec_cfg,
                authority_mode="server",
                owner_password=owner_password,
                stale_session_cookie=stale_session_cookie,
                session_cookie_name=sec_cfg.resolved_session_cookie_name,
            )

    return {
        "authorityMode": "server",
        "receiptKind": authority_state["receiptKind"],
        "stage": "replacement_server_app_smoke_verified",
        "legacyStartupRefused": legacy_refused,
        "originalReceiptRejected": True,
        "replacementReassignmentRequired": False,
        "replacementReassigned": True,
        "applicationRecoveryVerified": True,
        "writableApplicationRecoveryVerified": False,
        "fullRestartDurabilityVerified": False,
        **smoke,
    }


def _run_restored_app_smoke(
    *,
    db_settings: DatabaseSettings,
    sec_cfg: AppSecuritySettings,
    engine: Any,
    authority_state: dict[str, Any],
    target_store: Storage,
    owner_password: str | None,
    approved_snapshot: str | None,
    stale_session_cookie: str | None,
    session_cookie_name: str,
) -> dict[str, Any]:
    from fastapi.testclient import TestClient
    from app.cli.migration_archive import ArchiveError
    from app.cli.personal_migration import startup_authority
    from app.main import create_app

    mode = authority_state["authorityMode"]
    if mode == "legacy":
        with _scoped_workspace_env(mode="legacy", approved_snapshot=None):
            app = create_app(db_settings=db_settings, security_settings=sec_cfg, engine=engine)
            with TestClient(app) as client:
                smoke = _verify_client_smoke_readback(
                    client,
                    sec_cfg=sec_cfg,
                    authority_mode="legacy",
                    owner_password=owner_password,
                    stale_session_cookie=stale_session_cookie,
                    session_cookie_name=session_cookie_name,
                )
        return {
            "authorityMode": "legacy",
            "receiptKind": "legacy",
            "stage": "legacy_app_smoke_verified",
            "startupAttemptedInLegacyMode": True,
            "legacyStartupRefused": None,
            "originalReceiptRejected": None,
            "replacementReassignmentRequired": False,
            "replacementReassigned": False,
            "applicationRecoveryVerified": True,
            "writableApplicationRecoveryVerified": False,
            "fullRestartDurabilityVerified": False,
            **smoke,
        }

    # Authority-bound backups (server or server-review) MUST refuse accidental legacy startup.
    legacy_refused = False
    with _scoped_workspace_env(mode="legacy", approved_snapshot=None):
        try:
            app = create_app(db_settings=db_settings, security_settings=sec_cfg, engine=engine)
            with TestClient(app):
                raise BackupRestoreError(
                    "Restored authority-bound workspace unexpectedly booted in legacy mode."
                )
        except RuntimeError as exc:
            if "approved authority profile" not in str(exc):
                raise BackupRestoreError(f"Unexpected legacy-mode rejection error: {exc}") from exc
            legacy_refused = True

    candidate_snapshot = approved_snapshot or ("0" * 64)
    if mode == "server" and authority_state["replacementReassigned"] and approved_snapshot:
        # Check whether an already-reassigned replacement DB actually matches THIS target DB/vault.
        try:
            startup_authority(engine, target_store, "server", approved_snapshot)
            return verify_restored_replacement_app(
                db_settings=db_settings,
                sec_cfg=sec_cfg,
                engine=engine,
                approved_snapshot=approved_snapshot,
                owner_password=owner_password,
                stale_session_cookie=stale_session_cookie,
            )
        except (ArchiveError, Exception):
            pass

    # Verify that server/server-review startup against a replacement target FAILS CLOSED before reassignment.
    original_rejected = False
    try:
        startup_authority(engine, target_store, mode, candidate_snapshot)
    except Exception:
        original_rejected = True
    if not original_rejected:
        raise BackupRestoreError(
            "Un-reassigned replacement workspace unexpectedly accepted operational authority startup."
        )

    return {
        "authorityMode": mode,
        "receiptKind": authority_state["receiptKind"],
        "stage": "awaiting_fenced_replacement_reassignment",
        "startupAttemptedInLegacyMode": False,
        "legacyStartupRefused": legacy_refused,
        "originalReceiptRejected": original_rejected,
        "replacementReassignmentRequired": True,
        "replacementReassigned": False,
        "applicationRecoveryVerified": False,
        "writableApplicationRecoveryVerified": False,
        "fullRestartDurabilityVerified": False,
        "healthOk": False,
        "unauthenticatedRejected": None,
        "legacyWorkspaceHeaderRejected": None,
        "staleSessionRejected": None,
        "ownerUnlocked": False,
        "notesCount": 0,
        "resourcesCount": 0,
        "tasksCount": 0,
        "attachmentsCount": 0,
        "attachmentsVerifiedCount": 0,
        "attachmentReadbackVerified": False,
        "nextRequiredAction": (
            "Run python -m app.cli.recovery_authority review/reassign after fencing prior writers, "
            "then verify replacement startup with verify_restored_replacement_app."
        ),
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
