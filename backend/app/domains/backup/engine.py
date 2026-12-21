"""Consistent PostgreSQL + Private File Vault backup, verification, and secondary-copy transfer engine."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timezone
import hashlib
import logging
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import tempfile
import time
from typing import Any, Callable

from filelock import FileLock, Timeout
import psycopg
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import AppSecuritySettings, ResolvedDbTarget
from app.domains.backup.catalog import (
    _load_catalog_unlocked,
    _rebuild_catalog_unlocked,
    _upsert_catalog_entry_unlocked,
    reconcile_interrupted_staging_unlocked,
    record_backup_attempt_unlocked,
)
from app.domains.backup.crypto import (
    BackupKeySpec,
    decrypt_file,
    decrypt_file_to_bytes,
    encrypt_bytes_to_file,
    encrypt_file,
    encrypt_stream,
)
from app.domains.backup.destinations import (
    PgBinaries,
    ValidatedDestination,
    atomic_write_json,
    destination_lock,
    fsync_dir,
    resolve_pg_binaries,
)
from app.domains.backup.exceptions import (
    BackupCompatibilityError,
    BackupConflictError,
    BackupCryptoError,
    BackupDatabaseError,
    BackupDestinationError,
    BackupError,
    BackupIntegrityError,
    BackupPreflightError,
)
from app.domains.backup.inventory import (
    BACKUP_FORMAT_VERSION,
    collect_application_metadata,
    collect_recovery_inventory,
    collect_schema_and_roles,
    validate_pre_backup_file_objects,
)
from app.domains.storage import Storage, Unavailable, canonical_storage_key, safe_component, verify

_VALID_BACKUP_TYPES = frozenset({"manual", "pre_migration", "pre_upgrade", "pre_personal_migration", "scheduled"})
_logger = logging.getLogger(__name__)


def _pg_env(target: ResolvedDbTarget) -> dict[str, str]:
    env = dict(os.environ)
    env["PGPASSWORD"] = target.password
    return env


def _hash_and_copy_plain(src_stream: Any, dst_path: Path, *, buffer_size: int) -> tuple[str, int]:
    dst_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    hasher = hashlib.sha256()
    total = 0
    with dst_path.open("xb") as dst:
        while chunk := src_stream.read(buffer_size):
            hasher.update(chunk)
            dst.write(chunk)
            total += len(chunk)
        dst.flush()
        os.fsync(dst.fileno())
    if os.name != "nt":
        os.chmod(dst_path, 0o600)
    return hasher.hexdigest(), total


def _hash_existing_file(path: Path, *, buffer_size: int = 1024 * 1024) -> tuple[str, int]:
    st = safe_component(path)
    if not stat.S_ISREG(st.st_mode):
        raise BackupIntegrityError(f"Expected regular file in backup set: {path.name}")
    hasher = hashlib.sha256()
    total = 0
    with path.open("rb") as handle:
        while chunk := handle.read(buffer_size):
            hasher.update(chunk)
            total += len(chunk)
    return hasher.hexdigest(), total


def _write_state(stage_dir: Path, backup_id: str, state: str, **extra: Any) -> None:
    payload = {
        "backupId": backup_id,
        "state": state,
        "updatedAt": datetime.now(timezone.utc).isoformat(),
        **extra,
    }
    atomic_write_json(stage_dir / "state.json", payload, mode=0o600)


_SNAPSHOT_ID_RE = re.compile(r"^[0-9A-Za-z._:-]{3,64}$")


def _run_pg_dump(
    pg_bins: PgBinaries,
    db_target: ResolvedDbTarget,
    out_dump: Path,
    *,
    snapshot_id: str | None = None,
    timeout_seconds: int,
) -> None:
    cmd = [
        str(pg_bins.pg_dump),
        "-h",
        db_target.host,
        "-p",
        str(db_target.port),
        "-U",
        db_target.user,
        "-d",
        db_target.database,
        "--exclude-schema=_siriusos_recovery",
        "-Fc",
        "-Z",
        "6",
    ]
    if snapshot_id is not None:
        if not _SNAPSHOT_ID_RE.fullmatch(snapshot_id):
            raise BackupDatabaseError("Refusing invalid PostgreSQL exported snapshot identifier.")
        cmd.append(f"--snapshot={snapshot_id}")
    cmd.extend(["-f", str(out_dump)])
    try:
        proc = subprocess.run(
            cmd,
            env=_pg_env(db_target),
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise BackupDatabaseError(f"pg_dump timed out after {timeout_seconds}s.") from exc
    except OSError as exc:
        raise BackupDatabaseError("Failed launching pg_dump process.") from exc
    if proc.returncode != 0 or not out_dump.is_file() or out_dump.stat().st_size == 0:
        err_line = (proc.stderr or proc.stdout or "").strip().splitlines()[:1]
        detail = err_line[0][:160] if err_line else f"exit code {proc.returncode}"
        raise BackupDatabaseError(f"pg_dump failed: {detail}")


def _verify_pg_dump_catalog(
    pg_bins: PgBinaries,
    dump_path: Path,
    *,
    timeout_seconds: int = 60,
) -> int:
    try:
        proc = subprocess.run(
            [str(pg_bins.pg_restore), "--list", str(dump_path)],
            capture_output=True,
            text=True,
            timeout=timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        raise BackupIntegrityError("pg_restore --list timed out verifying dump catalog.") from exc
    except OSError as exc:
        raise BackupIntegrityError("Failed executing pg_restore --list.") from exc
    if proc.returncode != 0:
        raise BackupIntegrityError("Database dump archive catalog is unreadable or corrupted.")
    lines = [line for line in proc.stdout.splitlines() if line.strip() and not line.strip().startswith(";")]
    if "TABLE DATA public owners" not in proc.stdout or "TABLE DATA public file_objects" not in proc.stdout:
        raise BackupIntegrityError("Database dump catalog is missing required SiriusOS core tables.")
    return len(lines)


def create_backup(
    *,
    db_target: ResolvedDbTarget,
    store: Storage,
    dest: ValidatedDestination,
    sec_cfg: AppSecuritySettings,
    key_spec: BackupKeySpec | None = None,
    require_encryption: bool = True,
    backup_type: str = "manual",
    pinned: bool = False,
    note: str | None = None,
    test_fault_hook: Callable[[str], None] | None = None,
) -> dict[str, Any]:
    """Create a consistent PostgreSQL + Private File Vault recovery point with atomic publication."""
    if backup_type not in _VALID_BACKUP_TYPES:
        raise BackupPreflightError(f"Unsupported backup type: {backup_type!r}")
    if require_encryption and key_spec is None:
        raise BackupCryptoError(
            "Backup encryption is required; configure SIRIUSOS_BACKUP_KEY_FILE or supply key/passphrase."
        )
    if key_spec is not None and key_spec.mode == "passphrase":
        # Ensure each backup receives a fresh random Argon2id salt rather than reusing an earlier session salt.
        key_spec = BackupKeySpec(mode="passphrase", _passphrase=key_spec._passphrase)

    pg_bins = resolve_pg_binaries()
    total_start = time.perf_counter()

    pg_bins = resolve_pg_binaries()
    total_start = time.perf_counter()

    backup_id = f"bkp-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}-{secrets.token_hex(4)}"
    stage_dir = dest.staging_dir / backup_id
    created_at = datetime.now(timezone.utc).isoformat()
    copy_buf = sec_cfg.backup_copy_buffer_bytes
    pg_timeout = sec_cfg.backup_pg_timeout_seconds

    with destination_lock(dest, timeout=0.0, operation="backup creation"):
        try:
            reconcile_interrupted_staging_unlocked(dest)
            stage_dir.mkdir(mode=0o700, parents=True, exist_ok=False)
            _write_state(stage_dir, backup_id, "created", backupType=backup_type)
            record_backup_attempt_unlocked(
                dest,
                backup_id=backup_id,
                backup_type=backup_type,
                status="in_progress",
            )
            if test_fault_hook:
                test_fault_hook("after_created")

            _write_state(stage_dir, backup_id, "preparing")

            # Establish coordinator PostgreSQL connection (migrator role required for full dump & catalog inspection)
            from app.core.config import DatabaseSettings
            from app.database.session import create_postgres_engine, dispose_engine

            coord_db_settings = DatabaseSettings(
                db_host=db_target.host,
                db_port=db_target.port,
                db_name=db_target.database,
                db_migration_user=db_target.user,
                db_migration_password=db_target.password,
            )
            coord_engine = create_postgres_engine(coord_db_settings, use_app_role=False, use_test_db=False)
            temp_dump = stage_dir / f".pgdump-{secrets.token_hex(6)}.tmp"
            maintenance_ms = 0.0
            snapshot_tx_ms = 0.0
            pg_dump_ms = 0.0
            objects_ms = 0.0
            encryption_ms = 0.0
            verify_ms = 0.0

            try:
                with coord_engine.connect() as coord_conn:
                    coord_conn = coord_conn.execution_options(isolation_level="AUTOCOMMIT")

                    if not coord_conn.scalar(
                        text("SELECT pg_try_advisory_lock(hashtext('siriusos:backup:worker'))")
                    ):
                        raise BackupConflictError("Another backup worker currently holds the database coordinator lock.")
                    if not coord_conn.scalar(
                        text("SELECT pg_try_advisory_lock(hashtext('siriusos:migration:worker'))")
                    ):
                        raise BackupConflictError("Migration worker is active; backup cannot run concurrently.")
                    if not coord_conn.scalar(
                        text("SELECT pg_try_advisory_lock(hashtext('siriusos:backup:deletion_hold'))")
                    ):
                        raise BackupConflictError("Unable to acquire backup physical-deletion hold.")

                    try:
                        # Short quiesced window under publish.lock solely to align File Vault & PG snapshot S
                        pub_lock_path = store.directory(store.runtime) / "publish.lock"
                        if pub_lock_path.exists() or pub_lock_path.is_symlink():
                            safe_component(pub_lock_path)
                        pub_lock = FileLock(pub_lock_path, timeout=store.cfg.storage_timeout_seconds, thread_local=False)

                        snap_conn = coord_engine.connect().execution_options(isolation_level="REPEATABLE READ")
                        snap_tx = None
                        snap_start: float | None = None
                        snapshot_id: str | None = None
                        try:
                            maint_start = time.perf_counter()
                            try:
                                pub_lock.acquire()
                            except Timeout as exc:
                                raise BackupConflictError("Storage publication lock busy; retry backup shortly.") from exc

                            try:
                                coord_conn.execute(text("SELECT pg_advisory_lock(hashtext('siriusos:library:publication'))"))
                                try:
                                    snap_start = time.perf_counter()
                                    snap_tx = snap_conn.begin()
                                    snap_conn.execute(text("SET TRANSACTION READ ONLY"))
                                    raw_snap = snap_conn.execute(text("SELECT pg_export_snapshot()")).scalar_one_or_none()
                                    if not isinstance(raw_snap, str) or not _SNAPSHOT_ID_RE.fullmatch(raw_snap):
                                        raise BackupDatabaseError(
                                            "Failed exporting PostgreSQL snapshot identifier for consistent capture."
                                        )
                                    snapshot_id = raw_snap

                                    if test_fault_hook:
                                        test_fault_hook("inside_quiesced_window")

                                    schema_doc, roles_doc = collect_schema_and_roles(snap_conn)
                                    recovery_inv = collect_recovery_inventory(snap_conn)
                                    app_meta = collect_application_metadata(
                                        pg_dump_version=pg_bins.pg_dump_version,
                                        storage_env=sec_cfg.environment,
                                    )
                                    validate_pre_backup_file_objects(recovery_inv)

                                    unique_objects: dict[str, dict[str, Any]] = {}
                                    for fo in recovery_inv["fileObjects"]:
                                        sha = fo["contentHash"]
                                        if sha not in unique_objects:
                                            unique_objects[sha] = fo
                                            src_p = store.path(sha)
                                            if not src_p.exists():
                                                raise BackupIntegrityError(
                                                    f"Missing physical vault object for FileObject {fo['id']} ({sha[:12]})."
                                                )

                                    total_unique_obj_bytes = sum(int(fo["byteSize"]) for fo in unique_objects.values())
                                    required_free = (
                                        total_unique_obj_bytes + sec_cfg.backup_min_free_bytes + (64 * 1024 * 1024)
                                    )
                                    if dest.free_bytes < required_free:
                                        raise BackupDestinationError(
                                            f"Insufficient backup destination space: {dest.free_bytes} bytes free, "
                                            f"need >= {required_free} bytes."
                                        )
                                finally:
                                    coord_conn.execute(
                                        text("SELECT pg_advisory_unlock(hashtext('siriusos:library:publication'))")
                                    )
                            finally:
                                pub_lock.release()
                                maintenance_ms = (time.perf_counter() - maint_start) * 1000.0

                            # Snapshot transaction S stays open so pg_dump --snapshot=<snapshot_id> observes the
                            # exact same PostgreSQL snapshot as recovery_inv without blocking concurrent DB writes!
                            _write_state(stage_dir, backup_id, "capturing_database")
                            if test_fault_hook:
                                test_fault_hook("after_snapshot_before_pg_dump")
                            if test_fault_hook:
                                test_fault_hook("before_pg_dump")
                            dump_start = time.perf_counter()
                            _run_pg_dump(
                                pg_bins,
                                db_target,
                                temp_dump,
                                snapshot_id=snapshot_id,
                                timeout_seconds=pg_timeout,
                            )
                            pg_dump_ms = (time.perf_counter() - dump_start) * 1000.0
                            if test_fault_hook:
                                test_fault_hook("after_pg_dump")
                        finally:
                            try:
                                if snap_tx is not None:
                                    snap_tx.rollback()
                            finally:
                                snap_conn.close()
                                if snap_start is not None:
                                    snapshot_tx_ms = (time.perf_counter() - snap_start) * 1000.0

                        # Physical object capture window: backup:deletion_hold & migration:worker stay locked!
                        _write_state(stage_dir, backup_id, "capturing_objects")
                        obj_start = time.perf_counter()
                        if test_fault_hook:
                            test_fault_hook("before_objects")

                        manifest_objects: list[dict[str, Any]] = []
                        for fo in unique_objects.values():
                            sha = str(fo["contentHash"])
                            expected_size = int(fo["byteSize"])
                            storage_key = str(fo["storageKey"])
                            src_path = store.path(sha)
                            try:
                                with verify(src_path, sha, expected_size) as verified_stream:
                                    if key_spec is not None:
                                        rel_entry = f"objects/{sha[:2]}/{sha[2:4]}/{sha}.senc"
                                        dst_path = stage_dir / rel_entry
                                        dst_path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                                        with dst_path.open("xb") as dst_handle:
                                            enc_stats = encrypt_stream(
                                                verified_stream,
                                                dst_handle,
                                                key_spec=key_spec,
                                                entry_name=storage_key,
                                                purpose="vault-object",
                                                chunk_size=copy_buf,
                                            )
                                            dst_handle.flush()
                                            os.fsync(dst_handle.fileno())
                                        if os.name != "nt":
                                            os.chmod(dst_path, 0o600)
                                        if enc_stats["plaintext_sha256"] != sha or enc_stats["plaintext_bytes"] != expected_size:
                                            raise BackupIntegrityError(f"Object verification mismatch while capturing {sha[:12]}.")
                                        stored_sha = str(enc_stats["ciphertext_sha256"])
                                        stored_bytes = int(enc_stats["ciphertext_bytes"])
                                    else:
                                        rel_entry = storage_key
                                        dst_path = stage_dir / rel_entry
                                        plain_sha, plain_bytes = _hash_and_copy_plain(
                                            verified_stream, dst_path, buffer_size=copy_buf
                                        )
                                        if plain_sha != sha or plain_bytes != expected_size:
                                            raise BackupIntegrityError(f"Object copy checksum mismatch for {sha[:12]}.")
                                        stored_sha = plain_sha
                                        stored_bytes = plain_bytes
                            except (FileNotFoundError, Unavailable, OSError) as exc:
                                raise BackupIntegrityError(
                                    f"Physical file missing or corrupted during backup capture ({sha[:12]})."
                                ) from exc

                            manifest_objects.append(
                                {
                                    "contentHash": sha,
                                    "byteSize": expected_size,
                                    "storageKey": storage_key,
                                    "storedEntry": rel_entry,
                                    "storedSha256": stored_sha,
                                    "storedBytes": stored_bytes,
                                    "attachmentRefs": int(fo["attachmentRefs"]),
                                }
                            )
                            if test_fault_hook:
                                test_fault_hook("after_object")

                        objects_ms = (time.perf_counter() - obj_start) * 1000.0
                    finally:
                        for lock_name in (
                            "siriusos:backup:deletion_hold",
                            "siriusos:migration:worker",
                            "siriusos:backup:worker",
                        ):
                            try:
                                coord_conn.execute(text("SELECT pg_advisory_unlock(hashtext(:k))"), {"k": lock_name})
                            except Exception as unlock_exc:
                                _logger.warning("Failed releasing advisory lock %s: %s", lock_name, type(unlock_exc).__name__)
            except SQLAlchemyError as exc:
                raise BackupDatabaseError("Source PostgreSQL database is unavailable or unreachable.") from exc
            finally:
                dispose_engine(coord_engine)

            # Verify dump catalog before encrypting & discarding temporary plaintext dump
            _verify_pg_dump_catalog(pg_bins, temp_dump)

            enc_start = time.perf_counter()
            if key_spec is not None:
                _write_state(stage_dir, backup_id, "encrypting")
                if test_fault_hook:
                    test_fault_hook("before_encrypt_dump")
                db_dir = stage_dir / "database"
                db_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
                dump_entry = "database/workspace.dump.senc"
                dump_stats = encrypt_file(
                    temp_dump,
                    stage_dir / dump_entry,
                    key_spec=key_spec,
                    entry_name="database/workspace.dump",
                    purpose="database-dump",
                    chunk_size=copy_buf,
                )
                temp_dump.unlink(missing_ok=True)
                dump_info = {
                    "entry": dump_entry,
                    "logicalName": "database/workspace.dump",
                    "plaintextSha256": dump_stats["plaintext_sha256"],
                    "plaintextBytes": dump_stats["plaintext_bytes"],
                    "storedSha256": dump_stats["ciphertext_sha256"],
                    "storedBytes": dump_stats["ciphertext_bytes"],
                }
            else:
                db_dir = stage_dir / "database"
                db_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
                dump_entry = "database/workspace.dump"
                os.replace(temp_dump, stage_dir / dump_entry)
                dump_sha, dump_bytes = _hash_existing_file(stage_dir / dump_entry, buffer_size=copy_buf)
                dump_info = {
                    "entry": dump_entry,
                    "logicalName": "database/workspace.dump",
                    "plaintextSha256": dump_sha,
                    "plaintextBytes": dump_bytes,
                    "storedSha256": dump_sha,
                    "storedBytes": dump_bytes,
                }

            # Write metadata files
            import json

            meta_docs = {
                "metadata/schema.json": schema_doc,
                "metadata/roles.json": roles_doc,
                "metadata/application.json": app_meta,
                "metadata/recovery-inventory.json": recovery_inv,
            }
            meta_entries: dict[str, dict[str, Any]] = {}
            key_id = None
            kdf_name = "none"
            if key_spec is not None:
                master_k, kdf_name, _ = key_spec.master_key_for_encryption()
                from app.domains.backup.crypto import derive_key_id

                key_id = derive_key_id(master_k)

            for logical_name, doc_obj in meta_docs.items():
                raw_json = json.dumps(doc_obj, indent=2, sort_keys=True).encode("utf-8")
                pt_sha = hashlib.sha256(raw_json).hexdigest()
                if key_spec is not None:
                    stored_rel = logical_name + ".senc"
                    enc_meta = encrypt_bytes_to_file(
                        raw_json,
                        stage_dir / stored_rel,
                        key_spec=key_spec,
                        entry_name=logical_name,
                        purpose="metadata",
                    )
                    meta_entries[logical_name] = {
                        "entry": stored_rel,
                        "plaintextSha256": pt_sha,
                        "plaintextBytes": len(raw_json),
                        "storedSha256": enc_meta["ciphertext_sha256"],
                        "storedBytes": enc_meta["ciphertext_bytes"],
                    }
                else:
                    target_meta = stage_dir / logical_name
                    target_meta.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    atomic_write_json(target_meta, doc_obj, mode=0o600)
                    disk_sha, disk_bytes = _hash_existing_file(target_meta)
                    meta_entries[logical_name] = {
                        "entry": logical_name,
                        "plaintextSha256": disk_sha,
                        "plaintextBytes": disk_bytes,
                        "storedSha256": disk_sha,
                        "storedBytes": disk_bytes,
                    }
            encryption_ms = (time.perf_counter() - enc_start) * 1000.0

            # Build & write manifest
            _write_state(stage_dir, backup_id, "generating_manifest")
            if test_fault_hook:
                test_fault_hook("before_manifest")

            total_plaintext = (
                int(dump_info["plaintextBytes"])
                + sum(int(o["byteSize"]) for o in manifest_objects)
                + sum(int(m["plaintextBytes"]) for m in meta_entries.values())
            )
            total_stored = (
                int(dump_info["storedBytes"])
                + sum(int(o["storedBytes"]) for o in manifest_objects)
                + sum(int(m["storedBytes"]) for m in meta_entries.values())
            )

            manifest_doc = {
                "format": "siriusos-server-backup",
                "formatVersion": BACKUP_FORMAT_VERSION,
                "backupId": backup_id,
                "backupType": backup_type,
                "sourceDestinationId": dest.destination_id,
                "environment": sec_cfg.environment,
                "createdAt": created_at,
                "application": app_meta,
                "postgres": {
                    "version": schema_doc["postgresVersion"],
                    "major": schema_doc["postgresMajor"],
                    "alembicRevision": schema_doc["alembicRevision"],
                    "pgDumpVersion": pg_bins.pg_dump_version,
                },
                "consistency": {
                    "strategy": "postgresql-exported-snapshot-plus-deletion-hold",
                    "exportedSnapshotUsed": True,
                    "maintenanceWindowMs": round(maintenance_ms, 2),
                    "snapshotTransactionMs": round(snapshot_tx_ms, 2),
                    "pgDumpMs": round(pg_dump_ms, 2),
                    "objectsCaptureMs": round(objects_ms, 2),
                },
                "encryption": {
                    "enabled": key_spec is not None,
                    "cipher": "AES-256-GCM" if key_spec is not None else "none",
                    "kdf": kdf_name,
                    "keyId": key_id,
                },
                "database": dump_info,
                "metadataEntries": meta_entries,
                "objects": manifest_objects,
                "counts": {
                    "tableCount": schema_doc["publicTableCount"],
                    "totalRows": recovery_inv["totalRows"],
                    "uniqueObjects": len(manifest_objects),
                    "logicalAttachments": sum(int(o["attachmentRefs"]) for o in manifest_objects),
                    "fileObjectRows": len(recovery_inv["fileObjects"]),
                },
                "totalPlaintextBytes": total_plaintext,
                "totalStoredBytes": total_stored,
            }
            manifest_bytes = json.dumps(manifest_doc, indent=2, sort_keys=True).encode("utf-8")
            manifest_plain_sha = hashlib.sha256(manifest_bytes).hexdigest()

            if key_spec is not None:
                manifest_entry = "manifest.senc"
                m_enc = encrypt_bytes_to_file(
                    manifest_bytes,
                    stage_dir / manifest_entry,
                    key_spec=key_spec,
                    entry_name="manifest.json",
                    purpose="manifest",
                )
                manifest_stored_sha = str(m_enc["ciphertext_sha256"])
            else:
                manifest_entry = "manifest.json"
                atomic_write_json(stage_dir / manifest_entry, manifest_doc, mode=0o600)
                manifest_stored_sha, _ = _hash_existing_file(stage_dir / manifest_entry)
                manifest_plain_sha = manifest_stored_sha

            envelope_doc = {
                "format": "siriusos-server-backup",
                "formatVersion": BACKUP_FORMAT_VERSION,
                "backupId": backup_id,
                "backupType": backup_type,
                "environment": sec_cfg.environment,
                "alembicRevision": schema_doc["alembicRevision"],
                "createdAt": created_at,
                "completedAt": None,
                "encrypted": key_spec is not None,
                "keyId": key_id,
                "manifestEntry": manifest_entry,
                "manifestPlaintextSha256": manifest_plain_sha,
                "manifestStoredSha256": manifest_stored_sha,
                "pinned": bool(pinned),
                "note": (note[:200] if note else None),
                "completionState": "verifying",
                "verificationState": "pending",
                "totalBackupBytes": total_stored,
                "objectCount": len(manifest_objects),
            }
            atomic_write_json(stage_dir / "envelope.json", envelope_doc, mode=0o600)

            # Full integrity verification BEFORE publishing out of staging
            _write_state(stage_dir, backup_id, "verifying")
            ver_start = time.perf_counter()
            verify_result = verify_backup_set(
                stage_dir,
                key_spec=key_spec,
                pg_bins=pg_bins,
                buffer_size=copy_buf,
                allow_staging_state=True,
            )
            verify_ms = (time.perf_counter() - ver_start) * 1000.0

            completed_at = datetime.now(timezone.utc).isoformat()
            envelope_doc["completedAt"] = completed_at
            envelope_doc["completionState"] = "completed"
            envelope_doc["verificationState"] = "verified"
            atomic_write_json(stage_dir / "envelope.json", envelope_doc, mode=0o600)

            # Remove transient staging state marker before atomic publish
            (stage_dir / "state.json").unlink(missing_ok=True)
            fsync_dir(stage_dir)

            final_dir = dest.backups_dir / backup_id
            os.replace(stage_dir, final_dir)
            fsync_dir(dest.backups_dir)

            if test_fault_hook:
                test_fault_hook("after_publish_before_catalog")

            total_ms = (time.perf_counter() - total_start) * 1000.0
            catalog_entry = {
                "backupId": backup_id,
                "formatVersion": BACKUP_FORMAT_VERSION,
                "backupType": backup_type,
                "createdAt": created_at,
                "completedAt": completed_at,
                "location": backup_id,
                "alembicRevision": schema_doc["alembicRevision"],
                "encrypted": key_spec is not None,
                "keyId": key_id,
                "completionState": "completed",
                "verificationState": "verified",
                "lastVerifiedAt": completed_at,
                "restoreVerified": False,
                "lastRestoreVerifiedAt": None,
                "pinned": bool(pinned),
                "note": (note[:200] if note else None),
                "totalBackupBytes": total_stored,
                "objectCount": len(manifest_objects),
                "secondaryCopies": [],
                "failureCategory": None,
                "timingsMs": {
                    "maintenanceWindow": round(maintenance_ms, 2),
                    "snapshotTransaction": round(snapshot_tx_ms, 2),
                    "pgDump": round(pg_dump_ms, 2),
                    "objectsCapture": round(objects_ms, 2),
                    "encryption": round(encryption_ms, 2),
                    "verification": round(verify_ms, 2),
                    "total": round(total_ms, 2),
                },
            }
            record_backup_attempt_unlocked(
                dest,
                backup_id=backup_id,
                backup_type=backup_type,
                status="succeeded",
            )
            _upsert_catalog_entry_unlocked(dest, catalog_entry)
            return {
                **catalog_entry,
                "verification": verify_result,
                "totalPlaintextBytes": total_plaintext,
                "counts": manifest_doc["counts"],
            }
        except BaseException as exc:
            # Never expose partial backup in backups/; move failed staging to quarantine & record failed attempt
            cat = exc.category if isinstance(exc, BackupError) else type(exc).__name__
            try:
                record_backup_attempt_unlocked(
                    dest,
                    backup_id=backup_id,
                    backup_type=backup_type,
                    status="failed",
                    failure_category=cat,
                )
            except OSError:
                pass
            try:
                if stage_dir.exists():
                    for tmp_file in stage_dir.glob(".pgdump-*.tmp"):
                        tmp_file.unlink(missing_ok=True)
                    q_target = dest.quarantine_dir / f"failed-{backup_id}"
                    if q_target.exists():
                        q_target = dest.quarantine_dir / f"failed-{backup_id}-{secrets.token_hex(3)}"
                    _write_state(stage_dir, backup_id, "failed", failureCategory=cat)
                    shutil.move(str(stage_dir), str(q_target))
            except OSError:
                pass
            raise


def _walk_backup_files(backup_dir: Path) -> set[str]:
    """Walk backup directory rejecting symlinks, reparse points, and non-regular files."""
    found: set[str] = set()
    safe_component(backup_dir)
    for root_str, dirs, files in os.walk(backup_dir, followlinks=False):
        root_path = Path(root_str)
        for d in list(dirs):
            dpath = root_path / d
            st = safe_component(dpath)
            if not stat.S_ISDIR(st.st_mode):
                raise BackupIntegrityError(f"Unsafe non-directory component in backup set: {d}")
        for fname in files:
            fpath = root_path / fname
            st = safe_component(fpath)
            if not stat.S_ISREG(st.st_mode):
                raise BackupIntegrityError(f"Unsafe non-regular file in backup set: {fname}")
            rel = fpath.relative_to(backup_dir).as_posix()
            if ".." in Path(rel).parts or rel.startswith("/"):
                raise BackupIntegrityError("Unsafe relative path inside backup set.")
            found.add(rel)
    return found


def verify_backup_set(
    backup_dir: Path,
    *,
    key_spec: BackupKeySpec | None = None,
    pg_bins: PgBinaries | None = None,
    buffer_size: int = 1024 * 1024,
    allow_staging_state: bool = False,
    check_dump_catalog: bool = True,
) -> dict[str, Any]:
    """Authenticate, decrypt-verify, and hash-check every component of a backup directory."""
    import json

    if not backup_dir.is_dir():
        raise BackupIntegrityError("Backup directory does not exist.")
    actual_entries = _walk_backup_files(backup_dir)
    if "envelope.json" not in actual_entries:
        raise BackupIntegrityError("Backup set missing envelope.json.")

    try:
        envelope = json.loads((backup_dir / "envelope.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise BackupIntegrityError("Malformed backup envelope.json.") from exc
    if not isinstance(envelope, dict) or envelope.get("format") != "siriusos-server-backup":
        raise BackupIntegrityError("Unsupported backup format.")
    if envelope.get("formatVersion") != BACKUP_FORMAT_VERSION:
        raise BackupCompatibilityError(
            f"Unsupported backup format version: {envelope.get('formatVersion')!r}."
        )
    if not allow_staging_state and envelope.get("completionState") != "completed":
        raise BackupIntegrityError(
            f"Backup set is incomplete (state={envelope.get('completionState')!r})."
        )

    encrypted = bool(envelope.get("encrypted"))
    manifest_entry = str(envelope.get("manifestEntry") or ("manifest.senc" if encrypted else "manifest.json"))
    if manifest_entry not in actual_entries:
        raise BackupIntegrityError(f"Missing manifest file {manifest_entry!r} in backup set.")

    expected_entries: set[str] = {"envelope.json", manifest_entry}
    if allow_staging_state and "state.json" in actual_entries:
        expected_entries.add("state.json")

    if encrypted:
        if key_spec is None:
            raise BackupCryptoError("Encrypted backup requires decryption key or passphrase.")
        manifest_stored_sha, _ = _hash_existing_file(backup_dir / manifest_entry, buffer_size=buffer_size)
        if manifest_stored_sha != envelope.get("manifestStoredSha256"):
            raise BackupIntegrityError("Encrypted manifest file checksum differs from envelope.")
        raw_manifest, m_stats = decrypt_file_to_bytes(
            backup_dir / manifest_entry,
            key_spec=key_spec,
            expected_entry_name="manifest.json",
            expected_purpose="manifest",
        )
        if m_stats["plaintext_sha256"] != envelope.get("manifestPlaintextSha256"):
            raise BackupIntegrityError("Decrypted manifest digest differs from envelope.")
        manifest = json.loads(raw_manifest.decode("utf-8"))
    else:
        manifest_sha, _ = _hash_existing_file(backup_dir / manifest_entry, buffer_size=buffer_size)
        if manifest_sha != envelope.get("manifestStoredSha256") or manifest_sha != envelope.get("manifestPlaintextSha256"):
            raise BackupIntegrityError("Plaintext manifest.json checksum mismatch (modified manifest).")
        manifest = json.loads((backup_dir / manifest_entry).read_text(encoding="utf-8"))

    if not isinstance(manifest, dict) or manifest.get("backupId") != envelope.get("backupId"):
        raise BackupIntegrityError("Manifest backupId disagrees with envelope.")
    if manifest.get("encryption", {}).get("enabled") != encrypted:
        raise BackupIntegrityError("Manifest encryption flag disagrees with envelope.")
    if manifest.get("postgres", {}).get("alembicRevision") != envelope.get("alembicRevision"):
        raise BackupIntegrityError("Manifest Alembic revision disagrees with envelope.")

    # Verify all metadata entries
    loaded_metadata: dict[str, dict[str, Any]] = {}
    for logical_name, meta_info in manifest.get("metadataEntries", {}).items():
        rel = str(meta_info["entry"])
        expected_entries.add(rel)
        if rel not in actual_entries:
            raise BackupIntegrityError(f"Missing backup metadata file {rel!r}.")
        stored_sha, stored_len = _hash_existing_file(backup_dir / rel, buffer_size=buffer_size)
        if stored_sha != meta_info["storedSha256"] or stored_len != int(meta_info["storedBytes"]):
            raise BackupIntegrityError(f"Corrupted metadata file {rel!r}.")
        if encrypted:
            if key_spec is None:
                raise BackupCryptoError("Encryption key material is required to verify an encrypted backup.")
            raw_meta, dec_stats = decrypt_file_to_bytes(
                backup_dir / rel,
                key_spec=key_spec,
                expected_entry_name=logical_name,
                expected_purpose="metadata",
            )
            if dec_stats["plaintext_sha256"] != meta_info["plaintextSha256"] or dec_stats["plaintext_bytes"] != int(meta_info["plaintextBytes"]):
                raise BackupIntegrityError(f"Decrypted metadata mismatch for {logical_name!r}.")
            loaded_metadata[logical_name] = json.loads(raw_meta.decode("utf-8"))
        else:
            loaded_metadata[logical_name] = json.loads((backup_dir / rel).read_text(encoding="utf-8"))

    # Verify database dump
    db_info = manifest.get("database", {})
    dump_rel = str(db_info["entry"])
    expected_entries.add(dump_rel)
    if dump_rel not in actual_entries:
        raise BackupIntegrityError("Missing database dump artifact in backup set.")
    dump_stored_sha, dump_stored_len = _hash_existing_file(backup_dir / dump_rel, buffer_size=buffer_size)
    if dump_stored_sha != db_info["storedSha256"] or dump_stored_len != int(db_info["storedBytes"]):
        raise BackupIntegrityError("Database dump checksum or byte length mismatch.")

    dump_catalog_entries = 0
    if encrypted:
        if key_spec is None:
            raise BackupCryptoError("Encryption key material is required to verify an encrypted database dump.")
        if check_dump_catalog:
            pg = pg_bins or resolve_pg_binaries()
            with tempfile.TemporaryDirectory() as tmp_dir:
                tmp_dump = Path(tmp_dir) / "verify.dump"
                dec_db = decrypt_file(
                    backup_dir / dump_rel,
                    tmp_dump,
                    key_spec=key_spec,
                    expected_entry_name="database/workspace.dump",
                    expected_purpose="database-dump",
                )
                if dec_db["plaintext_sha256"] != db_info["plaintextSha256"] or dec_db["plaintext_bytes"] != int(db_info["plaintextBytes"]):
                    raise BackupIntegrityError("Decrypted database dump digest mismatch.")
                dump_catalog_entries = _verify_pg_dump_catalog(pg, tmp_dump)
        else:
            dec_db = decrypt_file(
                backup_dir / dump_rel,
                None,
                key_spec=key_spec,
                expected_entry_name="database/workspace.dump",
                expected_purpose="database-dump",
            )
            if dec_db["plaintext_sha256"] != db_info["plaintextSha256"] or dec_db["plaintext_bytes"] != int(db_info["plaintextBytes"]):
                raise BackupIntegrityError("Decrypted database dump digest mismatch.")
    elif check_dump_catalog:
        pg = pg_bins or resolve_pg_binaries()
        dump_catalog_entries = _verify_pg_dump_catalog(pg, backup_dir / dump_rel)

    # Verify every physical object byte-by-byte
    verified_objects = 0
    for obj_info in manifest.get("objects", []):
        sha = str(obj_info["contentHash"])
        expected_size = int(obj_info["byteSize"])
        storage_key = str(obj_info["storageKey"])
        if storage_key != canonical_storage_key(sha):
            raise BackupIntegrityError(f"Non-canonical storageKey in manifest for {sha[:12]}.")
        rel = str(obj_info["storedEntry"])
        expected_rel = f"objects/{sha[:2]}/{sha[2:4]}/{sha}.senc" if encrypted else storage_key
        if rel != expected_rel:
            raise BackupIntegrityError(f"Unexpected object path {rel!r} in manifest.")
        expected_entries.add(rel)
        if rel not in actual_entries:
            raise BackupIntegrityError(f"Missing physical backup object {rel!r}.")

        obj_path = backup_dir / rel
        if encrypted:
            if key_spec is None:
                raise BackupCryptoError("Encryption key material is required to verify encrypted vault objects.")
            dec_obj = decrypt_file(
                obj_path,
                None,
                key_spec=key_spec,
                expected_entry_name=storage_key,
                expected_purpose="vault-object",
            )
            if (
                dec_obj["ciphertext_sha256"] != obj_info["storedSha256"]
                or dec_obj["ciphertext_bytes"] != int(obj_info["storedBytes"])
                or dec_obj["plaintext_sha256"] != sha
                or dec_obj["plaintext_bytes"] != expected_size
            ):
                raise BackupIntegrityError(f"Object integrity mismatch in encrypted backup for {sha[:12]}.")
        else:
            plain_sha, plain_bytes = _hash_existing_file(obj_path, buffer_size=buffer_size)
            if (
                plain_sha != sha
                or plain_bytes != expected_size
                or plain_sha != obj_info["storedSha256"]
            ):
                raise BackupIntegrityError(f"Object byte/SHA-256 mismatch in backup for {sha[:12]}.")
        verified_objects += 1

    # Reject any unexpected untracked entries inside backup_dir
    unexpected = sorted(actual_entries - expected_entries)
    if unexpected:
        raise BackupIntegrityError(f"Unexpected untracked files inside backup set: {unexpected[:5]}")

    return {
        "ok": True,
        "backupId": manifest["backupId"],
        "encrypted": encrypted,
        "keyId": manifest["encryption"].get("keyId"),
        "alembicRevision": manifest["postgres"]["alembicRevision"],
        "verifiedObjects": verified_objects,
        "dumpCatalogEntries": dump_catalog_entries,
        "totalStoredBytes": manifest["totalStoredBytes"],
        "manifest": manifest,
        "metadata": loaded_metadata,
    }


def _copy_file_verified(src: Path, dst: Path, *, buffer_size: int) -> tuple[str, int]:
    dst.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    src_sha, src_bytes = _hash_existing_file(src, buffer_size=buffer_size)
    with src.open("rb") as s, dst.open("xb") as d:
        while chunk := s.read(buffer_size):
            d.write(chunk)
        d.flush()
        os.fsync(d.fileno())
    if os.name != "nt":
        os.chmod(dst, 0o600)
    dst_sha, dst_bytes = _hash_existing_file(dst, buffer_size=buffer_size)
    if dst_sha != src_sha or dst_bytes != src_bytes:
        raise BackupIntegrityError(f"Secondary transfer integrity verification failed for {dst.name}.")
    return dst_sha, dst_bytes


def transfer_to_secondary(
    *,
    backup_id: str,
    primary: ValidatedDestination,
    secondary: ValidatedDestination,
    key_spec: BackupKeySpec | None = None,
    require_encrypted: bool = True,
    buffer_size: int = 1024 * 1024,
    lock_timeout: float = 0.0,
) -> dict[str, Any]:
    """Copy a verified encrypted backup atomically to a secondary destination and re-verify it there."""
    import json

    # Strict deadlock-free lock ordering: primary (Level 1) before secondary (Level 2)
    with destination_lock(primary, timeout=lock_timeout, operation="secondary transfer read"):
        src_dir = primary.backups_dir / backup_id
        if not src_dir.is_dir():
            raise BackupPreflightError(f"Backup {backup_id!r} not found in primary destination.")
        env_doc = json.loads((src_dir / "envelope.json").read_text(encoding="utf-8"))
        if require_encrypted and not env_doc.get("encrypted"):
            raise BackupCryptoError(
                "Refusing to transfer unencrypted backup to secondary/off-site destination."
            )

        src_entries = _walk_backup_files(src_dir)
        if key_spec is not None:
            verify_backup_set(src_dir, key_spec=key_spec, buffer_size=buffer_size)

        needed_bytes = int(env_doc.get("totalBackupBytes", 0))
        if secondary.free_bytes < needed_bytes + (32 * 1024 * 1024):
            raise BackupDestinationError("Insufficient disk space on secondary backup destination.")

        with destination_lock(secondary, timeout=lock_timeout, operation="secondary transfer write"):
            reconcile_interrupted_staging_unlocked(secondary)
            target_final = secondary.backups_dir / backup_id
            if target_final.exists():
                # Verify existing copy on secondary before reporting idempotent success
                if key_spec is not None:
                    verify_backup_set(target_final, key_spec=key_spec, buffer_size=buffer_size)
                else:
                    for rel in sorted(src_entries):
                        s_sha, s_len = _hash_existing_file(src_dir / rel, buffer_size=buffer_size)
                        d_sha, d_len = _hash_existing_file(target_final / rel, buffer_size=buffer_size)
                        if s_sha != d_sha or s_len != d_len:
                            raise BackupIntegrityError("Existing secondary copy diverges from primary.")
                return {
                    "backupId": backup_id,
                    "status": "already_verified_on_secondary",
                    "secondaryDestinationId": secondary.destination_id,
                    "distinctDevice": primary.device_id != secondary.device_id,
                }

            stage_target = secondary.staging_dir / backup_id
            stage_target.mkdir(mode=0o700, parents=True, exist_ok=False)
            try:
                _write_state(stage_target, backup_id, "transferring")
                copied_hashes: dict[str, tuple[str, int]] = {}
                for rel in sorted(src_entries):
                    sha, nbytes = _copy_file_verified(src_dir / rel, stage_target / rel, buffer_size=buffer_size)
                    copied_hashes[rel] = (sha, nbytes)

                (stage_target / "state.json").unlink(missing_ok=True)
                if key_spec is not None:
                    verify_backup_set(stage_target, key_spec=key_spec, buffer_size=buffer_size)

                fsync_dir(stage_target)
                os.replace(stage_target, target_final)
                fsync_dir(secondary.backups_dir)
            except BaseException:
                if stage_target.exists():
                    q_target = secondary.quarantine_dir / f"failed-transfer-{backup_id}-{secrets.token_hex(3)}"
                    try:
                        shutil.move(str(stage_target), str(q_target))
                    except OSError:
                        pass
                raise

            _rebuild_catalog_unlocked(secondary)

        # Record verified secondary copy in primary catalog while still holding Level 1 primary lock
        catalog = _load_catalog_unlocked(primary)
        for item in catalog["backups"]:
            if item.get("backupId") == backup_id:
                copies = [c for c in item.get("secondaryCopies", []) if c.get("destinationId") != secondary.destination_id]
                copies.append(
                    {
                        "destinationId": secondary.destination_id,
                        "verified": True,
                        "verifiedAt": datetime.now(timezone.utc).isoformat(),
                        "distinctDevice": primary.device_id != secondary.device_id,
                    }
                )
                item["secondaryCopies"] = copies
                _upsert_catalog_entry_unlocked(primary, item)
                break

        return {
            "backupId": backup_id,
            "status": "transferred_and_verified",
            "secondaryDestinationId": secondary.destination_id,
            "distinctDevice": primary.device_id != secondary.device_id,
            "filesVerified": len(src_entries),
        }
