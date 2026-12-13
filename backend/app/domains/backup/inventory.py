"""Authoritative PostgreSQL, schema, role, application, and file-vault inventory and verification."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
from typing import Any

from sqlalchemy import Text, cast, func, inspect, literal_column, select, text
from sqlalchemy.engine import Connection

import app.models  # noqa: F401  Ensure all 57 domain ORM tables register
from app.database.base import Base
from app.domains.backup.exceptions import BackupCompatibilityError, BackupIntegrityError, BackupReconciliationError
from app.domains.storage import canonical_storage_key

REPO_ROOT = Path(__file__).resolve().parents[4]
BACKUP_FORMAT_VERSION = 1
STORAGE_LAYOUT_VERSION = 1

_AUTH_NORMALIZED_TABLES = frozenset(
    {
        "owner_sessions",
        "owner_bootstrap_tokens",
        "storage_upload_reservations",
        "security_events",
    }
)


def _set_canonical_session_gucs(conn: Connection) -> None:
    conn.execute(text("SET LOCAL TIME ZONE 'UTC'"))
    conn.execute(text("SET LOCAL DateStyle = 'ISO, YMD'"))
    conn.execute(text("SET LOCAL bytea_output = 'hex'"))


def _resolve_git_commit() -> str:
    if not (REPO_ROOT / ".git").exists():
        return "unknown"
    git_exe = shutil.which("git")
    if git_exe is None:
        return "unknown"
    try:
        out = subprocess.run(
            [git_exe, "rev-parse", "HEAD"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            timeout=5,
        )
        if out.returncode == 0 and out.stdout.strip():
            return out.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        pass
    return "unknown"


def collect_application_metadata(*, pg_dump_version: str, storage_env: str) -> dict[str, Any]:
    return {
        "application": "siriusos-backend",
        "applicationVersion": "0.4.0",
        "gitCommit": _resolve_git_commit(),
        "backupFormatVersion": BACKUP_FORMAT_VERSION,
        "storageLayoutVersion": STORAGE_LAYOUT_VERSION,
        "storageEnvironment": storage_env,
        "pgDumpVersion": pg_dump_version,
        "capturedAt": datetime.now(timezone.utc).isoformat(),
    }


def collect_schema_and_roles(conn: Connection) -> tuple[dict[str, Any], dict[str, Any]]:
    """Collect schema structure, functions, triggers, indexes, extensions, and non-secret role metadata."""
    _set_canonical_session_gucs(conn)
    inspector = inspect(conn)
    db_tables = sorted(set(inspector.get_table_names(schema="public")))
    orm_tables = sorted(Base.metadata.tables.keys())
    if "alembic_version" not in db_tables:
        raise BackupCompatibilityError("Source database is missing alembic_version table.")
    missing_orm = sorted(set(orm_tables) - set(db_tables))
    if missing_orm:
        raise BackupCompatibilityError(f"Source database missing expected ORM tables: {missing_orm}")

    alembic_rev = conn.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one_or_none()
    if not alembic_rev:
        raise BackupCompatibilityError("Source database has empty alembic_version.")

    pg_version_full = str(conn.execute(text("SELECT version()")).scalar_one())
    pg_server_num = int(conn.execute(text("SHOW server_version_num")).scalar_one())
    current_db = str(conn.execute(text("SELECT current_database()")).scalar_one())

    extensions = [
        {"name": str(r[0]), "version": str(r[1])}
        for r in conn.execute(
            text("SELECT extname, extversion FROM pg_extension ORDER BY extname")
        ).all()
    ]
    functions = [
        str(r[0])
        for r in conn.execute(
            text(
                "SELECT p.proname FROM pg_proc p "
                "JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'public' AND p.proname LIKE 'sirius_%' ORDER BY p.proname"
            )
        ).all()
    ]
    triggers = [
        {"table": str(r[0]), "trigger": str(r[1])}
        for r in conn.execute(
            text(
                "SELECT c.relname, t.tgname FROM pg_trigger t "
                "JOIN pg_class c ON c.oid = t.tgrelid "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND NOT t.tgisinternal ORDER BY c.relname, t.tgname"
            )
        ).all()
    ]
    indexes = [
        {"table": str(r[0]), "index": str(r[1])}
        for r in conn.execute(
            text(
                "SELECT tablename, indexname FROM pg_indexes "
                "WHERE schemaname = 'public' ORDER BY tablename, indexname"
            )
        ).all()
    ]

    table_meta: dict[str, dict[str, Any]] = {}
    for tname in sorted(set(db_tables) - {"alembic_version"}):
        cols = [str(c["name"]) for c in inspector.get_columns(tname, schema="public")]
        table_meta[tname] = {"columns": cols, "columnCount": len(cols)}

    roles = []
    for row in conn.execute(
        text(
            "SELECT rolname, rolsuper, rolinherit, rolcreaterole, rolcreatedb, rolcanlogin, rolbypassrls "
            "FROM pg_roles WHERE rolname IN ('siriusos_migrator', 'siriusos_app') ORDER BY rolname"
        )
    ).all():
        roles.append(
            {
                "roleName": str(row[0]),
                "rolsuper": bool(row[1]),
                "rolinherit": bool(row[2]),
                "rolcreaterole": bool(row[3]),
                "rolcreatedb": bool(row[4]),
                "rolcanlogin": bool(row[5]),
                "rolbypassrls": bool(row[6]),
            }
        )

    schema_doc = {
        "databaseName": current_db,
        "alembicRevision": str(alembic_rev),
        "postgresVersion": pg_version_full,
        "postgresServerVersionNum": pg_server_num,
        "postgresMajor": pg_server_num // 10000,
        "ormTableCount": len(orm_tables),
        "publicTableCount": len(db_tables) - 1,
        "extensions": extensions,
        "functions": functions,
        "triggers": triggers,
        "indexes": indexes,
        "tables": table_meta,
    }
    roles_doc = {
        "roles": roles,
        "grantModel": {
            "schemaOwner": "siriusos_migrator",
            "runtimeRole": "siriusos_app",
            "runtimePrivileges": ["SELECT", "INSERT", "UPDATE", "DELETE on tables", "USAGE, SELECT on sequences"],
        },
        "note": "Cluster-level role passwords are excluded and must be configured securely during target initialization.",
    }
    return schema_doc, roles_doc


def collect_recovery_inventory(conn: Connection) -> dict[str, Any]:
    """Stream every row in all 57 tables to build an independent deterministic recovery inventory."""
    _set_canonical_session_gucs(conn)
    alembic_rev = str(conn.execute(text("SELECT version_num FROM public.alembic_version")).scalar_one())
    orm_tables = sorted(Base.metadata.tables.keys())

    table_stats: dict[str, dict[str, Any]] = {}
    total_rows = 0
    for tname in orm_tables:
        table_obj = Base.metadata.tables[tname]
        alias_tbl = table_obj.alias("t")
        pk_cols = [c.name for c in table_obj.primary_key.columns] or [c.name for c in table_obj.columns]
        order_cols = [alias_tbl.c[c] for c in pk_cols]

        row_hasher = hashlib.sha256()
        pk_hasher = hashlib.sha256()
        count = 0

        query = (
            select(
                cast(func.to_jsonb(literal_column("t")), Text),
                func.concat_ws("|", *(cast(col, Text) for col in order_cols)),
            )
            .select_from(alias_tbl)
            .order_by(*order_cols)
        )
        with conn.execution_options(stream_results=True).execute(query) as result:
            for row in result:
                count += 1
                row_hasher.update(str(row[0]).encode("utf-8") + b"\n")
                pk_hasher.update(str(row[1]).encode("utf-8") + b"\n")
        conn.execution_options(stream_results=False)

        total_rows += count
        table_stats[tname] = {
            "rowCount": count,
            "tableSha256": row_hasher.hexdigest(),
            "pkSha256": pk_hasher.hexdigest(),
        }

    # Authoritative physical file objects & attachment reference counts
    file_rows = conn.execute(
        text(
            "SELECT f.id::text, f.content_hash, f.byte_size, f.mime_type, f.storage_key, "
            "f.upload_status, f.integrity_status, f.verified_page_count, "
            "COUNT(a.id)::int AS ref_count "
            "FROM public.file_objects f "
            "LEFT JOIN public.attachments a ON a.file_object_id = f.id "
            "GROUP BY f.id "
            "ORDER BY f.content_hash ASC, f.id ASC"
        )
    ).all()

    file_objects: list[dict[str, Any]] = []
    for r in file_rows:
        file_objects.append(
            {
                "id": str(r[0]),
                "contentHash": str(r[1]),
                "byteSize": int(r[2]),
                "mimeType": str(r[3]),
                "storageKey": str(r[4]),
                "uploadStatus": str(r[5]),
                "integrityStatus": str(r[6]),
                "verifiedPageCount": int(r[7]) if r[7] is not None else None,
                "attachmentRefs": int(r[8]),
            }
        )

    owner_count = int(conn.execute(text("SELECT COUNT(*) FROM public.owners")).scalar_one())
    owner_cred_ver = conn.execute(
        text("SELECT credential_version FROM public.owners LIMIT 1")
    ).scalar_one_or_none()
    active_sessions = int(
        conn.execute(text("SELECT COUNT(*) FROM public.owner_sessions WHERE revoked_at IS NULL")).scalar_one()
    )
    active_bootstrap = int(
        conn.execute(
            text("SELECT COUNT(*) FROM public.owner_bootstrap_tokens WHERE consumed_at IS NULL AND revoked_at IS NULL")
        ).scalar_one()
    )
    active_reservations = int(
        conn.execute(
            text("SELECT COUNT(*) FROM public.storage_upload_reservations WHERE status = 'active'")
        ).scalar_one()
    )

    entity_counts = {
        str(r[0]): int(r[1])
        for r in conn.execute(
            text("SELECT entity_type, COUNT(*) FROM public.workspace_entities GROUP BY entity_type ORDER BY entity_type")
        ).all()
    }

    return {
        "inventoryFormatVersion": 1,
        "alembicRevision": alembic_rev,
        "tableCount": len(orm_tables),
        "totalRows": total_rows,
        "tables": table_stats,
        "fileObjects": file_objects,
        "entityTypeCounts": entity_counts,
        "securitySnapshot": {
            "ownerCount": owner_count,
            "ownerCredentialVersion": int(owner_cred_ver) if owner_cred_ver is not None else None,
            "activeSessions": active_sessions,
            "activeBootstrapTokens": active_bootstrap,
            "activeUploadReservations": active_reservations,
        },
    }


def reconcile_restored_database(
    conn: Connection,
    *,
    expected_schema: dict[str, Any],
    expected_inventory: dict[str, Any],
    allow_normalized_auth_delta: bool,
) -> dict[str, Any]:
    """Independently verify schema, triggers, functions, indexes, row values, and file metadata after restore."""
    actual_schema, _ = collect_schema_and_roles(conn)
    actual_inventory = collect_recovery_inventory(conn)

    mismatches: list[str] = []

    if actual_schema["alembicRevision"] != expected_schema["alembicRevision"]:
        mismatches.append(
            f"alembic_version mismatch: expected {expected_schema['alembicRevision']}, got {actual_schema['alembicRevision']}"
        )
    if set(actual_schema["functions"]) != set(expected_schema["functions"]):
        mismatches.append("PL/pgSQL function set mismatch after restore.")
    actual_triggers = {(t["table"], t["trigger"]) for t in actual_schema["triggers"]}
    expected_triggers = {(t["table"], t["trigger"]) for t in expected_schema["triggers"]}
    if actual_triggers != expected_triggers:
        missing_tr = sorted(expected_triggers - actual_triggers)
        mismatches.append(f"Trigger mismatch after restore (missing: {missing_tr}).")

    actual_indexes = {(i["table"], i["index"]) for i in actual_schema["indexes"]}
    expected_indexes = {(i["table"], i["index"]) for i in expected_schema["indexes"]}
    if not expected_indexes.issubset(actual_indexes):
        missing_ix = sorted(expected_indexes - actual_indexes)
        mismatches.append(f"Missing indexes after restore: {missing_ix}")

    expected_tables: dict[str, dict[str, Any]] = expected_inventory["tables"]
    actual_tables: dict[str, dict[str, Any]] = actual_inventory["tables"]

    if set(actual_tables.keys()) != set(expected_tables.keys()):
        mismatches.append("Restored table inventory differs from expected 57-table schema.")

    verified_tables = 0
    normalized_tables: list[str] = []

    for tname in sorted(expected_tables.keys()):
        exp_t = expected_tables[tname]
        act_t = actual_tables.get(tname)
        if act_t is None:
            mismatches.append(f"Missing restored table: {tname}")
            continue
        if allow_normalized_auth_delta and tname in _AUTH_NORMALIZED_TABLES:
            normalized_tables.append(tname)
            if tname in {"owner_sessions", "owner_bootstrap_tokens", "storage_upload_reservations"}:
                if act_t["rowCount"] != exp_t["rowCount"] or act_t["pkSha256"] != exp_t["pkSha256"]:
                    mismatches.append(f"Normalized security table {tname} lost or added rows/PKs during restore.")
            elif tname == "security_events":
                # Recovery appends at least the revocation audit event while preserving prior event PKs
                if act_t["rowCount"] < exp_t["rowCount"]:
                    mismatches.append("security_events lost historical records during restore.")
            continue

        if (
            act_t["rowCount"] != exp_t["rowCount"]
            or act_t["tableSha256"] != exp_t["tableSha256"]
            or act_t["pkSha256"] != exp_t["pkSha256"]
        ):
            mismatches.append(
                f"Table {tname} mismatch: expected rows={exp_t['rowCount']} digest={exp_t['tableSha256'][:12]}, "
                f"got rows={act_t['rowCount']} digest={act_t['tableSha256'][:12]}"
            )
        else:
            verified_tables += 1

    # Verify normalized security invariants explicitly
    sec_actual = actual_inventory["securitySnapshot"]
    sec_expected = expected_inventory["securitySnapshot"]
    if sec_actual["ownerCount"] != sec_expected["ownerCount"]:
        mismatches.append("Owner record count mismatch after restore.")
    if sec_actual["ownerCredentialVersion"] != sec_expected["ownerCredentialVersion"]:
        mismatches.append("Owner credential_version mismatch after restore.")
    if allow_normalized_auth_delta:
        if sec_actual["activeSessions"] != 0:
            mismatches.append("Active historical sessions remained unrevoked after disaster recovery normalization.")
        if sec_actual["activeBootstrapTokens"] != 0:
            mismatches.append("Active bootstrap tokens remained unrevoked after normalization.")
        if sec_actual["activeUploadReservations"] != 0:
            mismatches.append("Stale active upload reservations remained open after normalization.")

    # Verify FileObject rows match expectations
    if actual_inventory["fileObjects"] != expected_inventory["fileObjects"]:
        mismatches.append("FileObject metadata or attachment reference counts differ after restore.")
    for fo in actual_inventory["fileObjects"]:
        if fo["uploadStatus"] not in {"ready", "orphaned", "pending_deletion", "pending"}:
            mismatches.append(f"Unhealthy FileObject status {fo['uploadStatus']!r} in restored database.")
        if fo["storageKey"] != canonical_storage_key(fo["contentHash"]):
            mismatches.append(f"Unexpected FileObject storage_key for object {fo['id']}.")

    if mismatches:
        raise BackupReconciliationError("; ".join(mismatches[:10]))

    return {
        "ok": True,
        "alembicRevision": actual_schema["alembicRevision"],
        "verifiedTables": verified_tables,
        "normalizedAuthTables": normalized_tables,
        "totalTablesChecked": len(expected_tables),
        "totalRowsRestored": actual_inventory["totalRows"],
        "fileObjectsVerified": len(actual_inventory["fileObjects"]),
        "securitySnapshot": sec_actual,
    }


def validate_pre_backup_file_objects(inventory: dict[str, Any]) -> None:
    """Validate source FileObjects state before finalizing a backup point."""
    for fo in inventory.get("fileObjects", []):
        status = fo["uploadStatus"]
        if status in {"missing", "corrupted"}:
            raise BackupIntegrityError(
                f"Source file object {fo['id']} is marked {status!r}; resolve storage integrity before backup."
            )
        if fo["storageKey"] != canonical_storage_key(fo["contentHash"]):
            raise BackupIntegrityError(f"Source file object {fo['id']} has non-canonical storage key.")
