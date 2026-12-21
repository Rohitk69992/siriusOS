"""Phase 2.7 concurrency coordination, GFS retention, scheduling, CLI subprocess, and backup status API tests."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import sys
import threading

from filelock import FileLock
import httpx
import pytest
from sqlalchemy import Engine, select, text

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.core.config import AppSecuritySettings, DatabaseSettings
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine, transaction_scope
from app.domains.backup.catalog import (
    apply_retention,
    evaluate_retention,
    load_catalog,
    rebuild_catalog,
    set_backup_pinned,
)
from app.domains.backup.crypto import generate_key_file, load_key_from_file
from app.domains.backup.destinations import atomic_write_json, init_backup_destination
from app.domains.backup.engine import create_backup, verify_backup_set
from app.domains.backup.exceptions import (
    BackupConflictError,
    BackupDatabaseError,
    BackupIntegrityError,
    BackupPreflightError,
)
from app.domains.backup.scheduler import (
    inspect_schedule_health,
    load_scheduler_state,
    run_scheduled_backup,
    scheduler_state_path,
)
from app.domains.lifecycle_service import permanently_delete_entity
from app.domains.storage import Ingestion, Storage, Unavailable
from app.main import create_app
from app.models.library import Attachment, FileObject
from tests.test_backup_engine_and_recovery import seed_rich_synthetic_workspace


@pytest.mark.anyio
async def test_backup_concurrency_upload_deletion_migration_and_overlap(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    vault = tmp_path / "vault"
    owner_pw = "Synthetic-Concurrency-Owner-2026!"
    seeded = await seed_rich_synthetic_workspace(app_engine, test_settings, vault, owner_pw)

    sec = AppSecuritySettings(environment="test", storage_root=vault)
    store = Storage(sec)
    db_target = test_settings.resolve_target(use_app_role=False, use_test_db=True)
    primary = init_backup_destination(tmp_path / "bk-primary", role="primary", environment="test", cfg=sec)
    key_path = tmp_path / "key.bkey"
    generate_key_file(key_path)
    key_spec = load_key_from_file(key_path)

    # 1. Overlapping backup lock rejected immediately
    b_lock = FileLock(primary.runtime_dir / "backup.lock", timeout=0, thread_local=False)
    b_lock.acquire()
    try:
        with pytest.raises(BackupConflictError, match="already in progress"):
            create_backup(
                db_target=db_target,
                store=store,
                dest=primary,
                sec_cfg=sec,
                key_spec=key_spec,
            )
    finally:
        b_lock.release()

    # 2. Active migration worker advisory lock blocks backup cleanly
    mig_engine = create_postgres_engine(test_settings, use_app_role=False, use_test_db=True)
    try:
        with mig_engine.connect() as mig_conn:
            mig_conn = mig_conn.execution_options(isolation_level="AUTOCOMMIT")
            assert mig_conn.scalar(text("SELECT pg_try_advisory_lock(hashtext('siriusos:migration:worker'))"))
            try:
                with pytest.raises(BackupConflictError, match="Migration worker is active"):
                    create_backup(
                        db_target=db_target,
                        store=store,
                        dest=primary,
                        sec_cfg=sec,
                        key_spec=key_spec,
                    )
            finally:
                mig_conn.execute(text("SELECT pg_advisory_unlock(hashtext('siriusos:migration:worker'))"))
    finally:
        dispose_engine(mig_engine)

    # 3. Concurrent permanent deletion & storage maintenance & new upload while backup holds deletion_hold!
    sf = create_session_factory(app_engine)
    trashed_att_id = seeded["attTrashId"]
    # Find the file_object_id and SHA of the trashed attachment
    with sf() as db:
        att_row = db.get(Attachment, trashed_att_id)
        assert att_row is not None
        trashed_fo_id = att_row.file_object_id
        trashed_sha = att_row.content_hash
        trashed_ver = att_row.version
        assert store.path(trashed_sha).is_file()

    # Run backup and, inside `before_objects` (after pg_dump released publish.lock, while deletion_hold is held):
    # - attempt permanent deletion of trashed attachment -> logical Attachment deleted & FileObject marked pending_deletion,
    #   BUT physical file MUST NOT be deleted because backup:deletion_hold is active!
    # - attempt Storage.inspect(apply=True) -> MUST refuse with Unavailable!
    # - attempt new file upload (Storage.publish) -> succeeds without interfering with captured objects!
    concurrent_outcomes: dict[str, object] = {}

    def _concurrent_hook(stage: str) -> None:
        if stage != "before_objects":
            return
        # Permanent delete of trashed attachment while backup captures objects
        pending_ids = []
        with transaction_scope(sf) as db:
            permanently_delete_entity(
                db,
                entity_type="attachment",
                entity_id=trashed_att_id,
                version=trashed_ver,
                out_pending_deletions=pending_ids,
            )
        assert pending_ids == [trashed_fo_id]
        # finalize_pending_deletion defers cleanly while backup:deletion_hold is held!
        deleted_now = store.finalize_pending_deletion(sf, trashed_fo_id)
        concurrent_outcomes["finalizedDuringBackup"] = deleted_now
        concurrent_outcomes["fileExistsDuringBackup"] = store.path(trashed_sha).is_file()

        # Storage.inspect(apply=True) must raise Unavailable while backup holds deletion_hold!
        try:
            with transaction_scope(sf) as db:
                store.inspect(db, apply=True, actions={"retry_deletions"})
            concurrent_outcomes["inspectBlocked"] = False
        except Unavailable:
            concurrent_outcomes["inspectBlocked"] = True

        # Concurrent new upload during object capture succeeds cleanly
        boundary = "----SiriusConcurrentUpload"
        body = (
            f"--{boundary}\r\n"
            'Content-Disposition: form-data; name="file"; filename="concurrent.txt"\r\n'
            "Content-Type: text/plain\r\n\r\n"
            "concurrent upload payload\r\n"
            f"--{boundary}--\r\n"
        ).encode("utf-8")
        ing = Ingestion(store, boundary, session_factory=sf, declared_bytes=len(body))
        try:
            ing.feed(body)
            ing.finish()
            new_att = store.publish(sf, ing, None)
            concurrent_outcomes["concurrentUploadId"] = str(new_att.id)
        finally:
            ing.close()

    res = create_backup(
        db_target=db_target,
        store=store,
        dest=primary,
        sec_cfg=sec,
        key_spec=key_spec,
        test_fault_hook=_concurrent_hook,
    )
    assert concurrent_outcomes["finalizedDuringBackup"] is False
    assert concurrent_outcomes["fileExistsDuringBackup"] is True
    assert concurrent_outcomes["inspectBlocked"] is True
    assert concurrent_outcomes["concurrentUploadId"]
    assert verify_backup_set(primary.backups_dir / res["backupId"], key_spec=key_spec)["ok"] is True

    # Now that backup released deletion_hold, retry-deletions cleans up pending_deletion cleanly!
    with transaction_scope(sf) as db:
        rep = store.inspect(db, apply=True, actions={"retry_deletions"})
    assert rep["removed"] == 1
    assert not store.path(trashed_sha).exists()


def _create_synthetic_catalog_point(
    dest,
    *,
    backup_id: str,
    created_at: datetime,
    pinned: bool = False,
    verification_state: str = "verified",
    secondary_verified: bool = False,
) -> None:
    bdir = dest.backups_dir / backup_id
    bdir.mkdir(parents=True, exist_ok=True)
    iso = created_at.astimezone(timezone.utc).isoformat()
    env_doc = {
        "format": "siriusos-server-backup",
        "formatVersion": 1,
        "backupId": backup_id,
        "backupType": "scheduled",
        "environment": dest.environment,
        "alembicRevision": "0006",
        "createdAt": iso,
        "completedAt": iso,
        "encrypted": True,
        "keyId": "0123456789abcdef",
        "manifestEntry": "manifest.senc",
        "manifestPlaintextSha256": "0" * 64,
        "manifestStoredSha256": "0" * 64,
        "pinned": pinned,
        "completionState": "completed",
        "verificationState": verification_state,
        "totalBackupBytes": 4096,
        "objectCount": 1,
    }
    atomic_write_json(bdir / "envelope.json", env_doc, mode=0o600)
    from app.domains.backup.catalog import upsert_catalog_entry

    entry = {
        "backupId": backup_id,
        "formatVersion": 1,
        "backupType": "scheduled",
        "createdAt": iso,
        "completedAt": iso,
        "location": backup_id,
        "alembicRevision": "0006",
        "encrypted": True,
        "keyId": "0123456789abcdef",
        "completionState": "completed",
        "historicalVerificationState": verification_state,
        "verificationState": verification_state,
        "lastVerifiedAt": iso if verification_state == "verified" else None,
        "restoreVerified": False,
        "lastRestoreVerifiedAt": None,
        "pinned": pinned,
        "note": None,
        "totalBackupBytes": 4096,
        "objectCount": 1,
        "secondaryCopies": (
            [{"destinationId": "sec-1", "verified": True, "verifiedAt": iso}] if secondary_verified else []
        ),
        "failureCategory": None,
    }
    upsert_catalog_entry(dest, entry)


def test_gfs_retention_policy_and_safeguards(tmp_path: Path) -> None:
    sec = AppSecuritySettings(environment="test", storage_root=tmp_path / "vault")
    dest = init_backup_destination(tmp_path / "bk-ret", role="primary", environment="test", cfg=sec)

    base_dt = datetime(2026, 12, 13, 3, 0, tzinfo=timezone.utc)
    # Create deterministic history spanning 10 consecutive days, plus older weeks & months
    # Plus one pinned oldest backup, one non-verified point, and one unrecognized folder
    points: list[tuple[str, datetime, bool, str, bool]] = []
    for d in range(12):
        points.append((f"bkp-day-{d:02d}", base_dt - timedelta(days=d), False, "verified", True))
    # Two backups on same day (latest should win daily bucket)
    points.append(("bkp-day-00-earlier", base_dt - timedelta(hours=3), False, "verified", True))
    # Weekly points (weeks back: 3, 4, 5, 6)
    for w in range(3, 7):
        points.append((f"bkp-week-{w:02d}", base_dt - timedelta(weeks=w), False, "verified", True))
    # Monthly points (months back: 2..8)
    for m in range(2, 9):
        dt = datetime(2026 - (1 if m > 11 else 0), ((12 - m - 1) % 12) + 1, 15, 3, 0, tzinfo=timezone.utc)
        points.append((f"bkp-month-{m:02d}", dt, False, "verified", True))
    # Pinned very old point
    points.append(("bkp-pinned-old", datetime(2024, 1, 1, 3, 0, tzinfo=timezone.utc), True, "verified", True))
    # Non-verified point preserved for investigation
    points.append(("bkp-unverified", datetime(2024, 2, 1, 3, 0, tzinfo=timezone.utc), False, "failed", False))
    # Verified point missing secondary copy
    points.append(("bkp-no-sec", datetime(2024, 3, 1, 3, 0, tzinfo=timezone.utc), False, "verified", False))

    for bid, dt, pin_flag, ver_state, has_sec in points:
        _create_synthetic_catalog_point(
            dest,
            backup_id=bid,
            created_at=dt,
            pinned=pin_flag,
            verification_state=ver_state,
            secondary_verified=has_sec,
        )

    # Unrecognized directory in backups/ must never be touched
    unknown_dir = dest.backups_dir / "manual-external-notes"
    unknown_dir.mkdir()
    (unknown_dir / "keep.txt").write_text("untouched", encoding="utf-8")

    # Preview without secondary requirement
    prev = evaluate_retention(dest, daily=3, weekly=2, monthly=3, require_secondary_copy=False)
    kept_ids = {k["backupId"] for k in prev["kept"]}
    prune_ids = {p["backupId"] for p in prev["pruneCandidates"]}
    assert "bkp-pinned-old" in kept_ids
    assert "bkp-unverified" in kept_ids
    assert "bkp-day-00" in kept_ids
    assert "bkp-no-sec" in prune_ids

    # With require_secondary_copy=True, bkp-no-sec is protected!
    prev_sec = evaluate_retention(dest, daily=3, weekly=2, monthly=3, require_secondary_copy=True)
    assert "bkp-no-sec" in {k["backupId"] for k in prev_sec["kept"]}

    # Failed latest backup blocks retention pruning!
    with pytest.raises(BackupPreflightError, match="most recent backup attempt failed"):
        apply_retention(dest, daily=3, weekly=2, monthly=3, confirm_prune=True, last_backup_failed=True)

    # Envelope-only fake catalog entries MUST NOT pass fresh integrity verification during apply_retention!
    with pytest.raises((BackupPreflightError, BackupIntegrityError)):
        apply_retention(dest, daily=3, weekly=2, monthly=3, confirm_prune=True, last_backup_failed=False)
    assert (dest.backups_dir / "bkp-pinned-old").is_dir()
    assert (dest.backups_dir / "bkp-day-00").is_dir()
    assert (dest.backups_dir / "bkp-no-sec").is_dir()
    assert (dest.backups_dir / "manual-external-notes" / "keep.txt").is_file()

    # Even with extreme 0/0/0 (daily=1, weekly=0, monthly=0), last usable backup is NEVER deleted
    dest_single = init_backup_destination(tmp_path / "bk-single", role="primary", environment="test", cfg=sec)
    _create_synthetic_catalog_point(dest_single, backup_id="bkp-only", created_at=base_dt, pinned=False)
    res_single = apply_retention(dest_single, daily=1, weekly=0, monthly=0, confirm_prune=True)
    assert res_single["prunedIds"] == []
    assert (dest_single.backups_dir / "bkp-only").is_dir()


@pytest.mark.anyio
async def test_scheduler_status_api_cli_and_windows_task_lifecycle(
    clean_test_db: None,
    app_engine: Engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    vault = tmp_path / "vault"
    owner_pw = "Synthetic-Scheduler-Owner-2026!"
    await seed_rich_synthetic_workspace(app_engine, test_settings, vault, owner_pw)

    primary_root = tmp_path / "bk-primary"
    secondary_root = tmp_path / "bk-secondary"
    key_path = tmp_path / "sched.bkey"
    sec = AppSecuritySettings(
        environment="test",
        storage_root=vault,
        backup_root=primary_root,
        backup_secondary_root=secondary_root,
        backup_key_file=key_path,
    )
    store = Storage(sec)
    primary = init_backup_destination(primary_root, role="primary", environment="test", cfg=sec)
    secondary = init_backup_destination(secondary_root, role="secondary", environment="test", cfg=sec)
    generate_key_file(key_path)
    key_spec = load_key_from_file(key_path)
    db_target = test_settings.resolve_target(use_app_role=False, use_test_db=True)

    # 1. Detect simulated interrupted previous run + overdue schedule
    atomic_write_json(
        scheduler_state_path(primary),
        {
            "formatVersion": 1,
            "lastAttemptAt": (datetime.now(timezone.utc) - timedelta(hours=40)).isoformat(),
            "lastSuccessAt": (datetime.now(timezone.utc) - timedelta(hours=36)).isoformat(),
            "lastStatus": "running",
            "lastBackupId": None,
            "lastFailureCategory": None,
            "consecutiveFailures": 0,
            "missedRunsDetected": 0,
        },
        mode=0o600,
    )
    h = inspect_schedule_health(primary, expected_interval_hours=24)
    assert h["interruptedPreviousRun"] is True
    assert h["missedScheduleDetected"] is True

    # 2. Overlapping run returns skipped_locked without overwriting success
    lock = FileLock(primary.runtime_dir / "backup.lock", timeout=0, thread_local=False)
    lock.acquire()
    try:
        overlap = run_scheduled_backup(
            db_target=db_target,
            store=store,
            primary_dest=primary,
            sec_cfg=sec,
            key_spec=key_spec,
        )
        assert overlap["ok"] is False and overlap["status"] == "skipped_locked"
    finally:
        lock.release()

    # 3. Successful scheduled run creates primary + secondary copy and records state
    sched_ok = run_scheduled_backup(
        db_target=db_target,
        store=store,
        primary_dest=primary,
        sec_cfg=sec,
        key_spec=key_spec,
        secondary_dest=secondary,
        apply_retention_prune=True,
    )
    assert sched_ok["ok"] is True
    bid = sched_ok["backupId"]
    assert sched_ok["secondary"]["status"] == "transferred_and_verified"
    assert load_scheduler_state(primary)["lastStatus"] == "succeeded"
    assert load_scheduler_state(primary)["lastBackupId"] == bid

    # 4. Failed scheduled run preserves lastSuccessAt & lastBackupId and records failure
    bad_db = db_target.__class__(
        host="127.0.0.1", port=59998, database="missing", user=db_target.user, password=db_target.password, role_kind="test"
    )
    with pytest.raises(BackupDatabaseError):
        run_scheduled_backup(
            db_target=bad_db,
            store=store,
            primary_dest=primary,
            sec_cfg=sec,
            key_spec=key_spec,
        )
    failed_state = load_scheduler_state(primary)
    assert failed_state["lastStatus"] == "failed"
    assert failed_state["lastFailureCategory"] == "database_error"
    assert failed_state["lastBackupId"] == bid  # Last valid backup preserved!
    assert failed_state["consecutiveFailures"] == 1

    # 5. Authenticated /api/v1/backup/status endpoint vs 401 fail-closed & 501 deferred endpoints
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        unauth = await client.get("/api/v1/backup/status")
        assert unauth.status_code == 401

        csrf_pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
        login = await client.post(
            "/api/v1/auth/unlock",
            json={"password": owner_pw},
            headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf_pre},
        )
        csrf = login.json()["csrf_token"]
        diag = (await client.get("/api/v1/backup/status")).raise_for_status().json()
        assert diag["configured"] is True
        assert diag["primaryDestinationAvailable"] is True
        assert diag["secondaryDestinationAvailable"] is True
        assert diag["lastBackupId"] == bid
        assert diag["lastBackupEncrypted"] is True
        assert diag["lastStatus"] == "failed"
        assert str(primary_root) not in json.dumps(diag)
        assert str(key_path) not in json.dumps(diag)

        # Deferred endpoints still return 501 as tested in Phase 2.3
        assert (
            await client.post("/api/v1/backup/export", headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf})
        ).status_code == 501

    # 6. CLI subprocess roundtrip (`python -m app.cli backup ...`)
    backend_dir = Path(__file__).resolve().parents[1]
    cli_env = dict(
        os.environ,
        SIRIUSOS_USE_TEST_DB="1",
        SIRIUSOS_ENVIRONMENT="test",
        SIRIUSOS_STORAGE_ROOT=str(vault),
        SIRIUSOS_BACKUP_ROOT=str(primary_root),
        SIRIUSOS_BACKUP_SECONDARY_ROOT=str(secondary_root),
        SIRIUSOS_BACKUP_KEY_FILE=str(key_path),
    )

    def run_cli(*args: str) -> dict:
        proc = subprocess.run(
            [sys.executable, "-m", "app.cli", "backup", *args],
            cwd=backend_dir,
            env=cli_env,
            capture_output=True,
            text=True,
            check=True,
            timeout=90,
        )
        return json.loads(proc.stdout)

    assert run_cli("status")["lastBackupId"] == bid
    assert run_cli("verify", bid)["verifiedCount"] == 1
    assert run_cli("pin", bid)["pinned"] is True
    assert run_cli("retention", "preview")["keptCount"] >= 1
    assert len(run_cli("list", "--rebuild-catalog")["backups"]) == 1

    # 7. Windows Task Scheduler integration using disposable temporary task name (always removed)
    repo_root = backend_dir.parent
    sched_script = repo_root / "scripts" / "backup_scheduler.ps1"
    tmp_task = f"SiriusOS-Backup-Test-{secrets.token_hex(4)}"
    try:
        subprocess.run(
            [
                "powershell", "-ExecutionPolicy", "Bypass", "-File", str(sched_script),
                "-Action", "install", "-TaskName", tmp_task, "-Target", "test", "-At", "04:15", "-ConfirmInstall",
            ],
            capture_output=True,
            check=True,
            timeout=30,
        )
        st_out = subprocess.run(
            ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(sched_script), "-Action", "status", "-TaskName", tmp_task],
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        st_json = json.loads(st_out.stdout)
        assert st_json["installed"] is True and st_json["taskName"] == tmp_task

        subprocess.run(
            ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(sched_script), "-Action", "disable", "-TaskName", tmp_task],
            capture_output=True,
            check=True,
            timeout=30,
        )
        st_disabled = json.loads(
            subprocess.run(
                ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(sched_script), "-Action", "status", "-TaskName", tmp_task],
                capture_output=True,
                text=True,
                check=True,
                timeout=30,
            ).stdout
        )
        assert st_disabled["state"] == "Disabled"
    finally:
        subprocess.run(
            ["powershell", "-ExecutionPolicy", "Bypass", "-File", str(sched_script), "-Action", "remove", "-TaskName", tmp_task],
            capture_output=True,
            timeout=30,
        )
