"""Focused regression coverage for authority-aware backup smoke verification and isolated replacement recovery."""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path
import secrets
import subprocess
from types import SimpleNamespace
import uuid
from uuid import NAMESPACE_URL, uuid5
import zipfile

import httpx
import pytest
from sqlalchemy import text

from app.cli import personal_migration as migration
from app.cli import recovery_authority
from app.cli.migration_archive import ArchiveError
from app.cli.migration_rehearsal import fingerprint
from app.core.config import AppSecuritySettings, DatabaseSettings, ResolvedDbTarget
from app.database.session import create_postgres_engine, dispose_engine
from app.domains.backup.crypto import generate_key_file, load_key_from_file
from app.domains.backup.destinations import init_backup_destination
from app.domains.backup.engine import create_backup
from app.domains.backup.exceptions import BackupRestoreError
from app.domains.backup.restore import (
    _scoped_workspace_env,
    restore_backup,
    verify_restored_replacement_app,
)
from app.domains.storage import Storage
from app.main import create_app
from tests.test_backup_engine_and_recovery import seed_rich_synthetic_workspace
from tests.test_backup_restore_and_dr_rehearsal import _DisposablePgCluster


def _lock_windows_test_dir(root: Path) -> None:
    if os.name != "nt":
        return
    cmd = """
    $ErrorActionPreference='Stop'
    $env:PSModulePath=Join-Path $PSHOME 'Modules'
    $me=[System.Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl=Get-Acl -LiteralPath $env:TEST_PRIVATE_ROOT
    $acl.SetOwner($me)
    $acl.SetAccessRuleProtection($true,$false)
    $acl.AddAccessRule([System.Security.AccessControl.FileSystemAccessRule]::new(
        $me,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    Set-Acl -LiteralPath $env:TEST_PRIVATE_ROOT -AclObject $acl
    """
    ps = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    subprocess.run(
        [str(ps), "-NoProfile", "-NonInteractive", "-Command", cmd],
        env={**os.environ, "TEST_PRIVATE_ROOT": str(root)},
        capture_output=True,
        check=True,
        timeout=20,
    )


def _upload_synthetic_zip(
    *,
    app_engine,
    test_settings: DatabaseSettings,
    vault_root: Path,
    owner_password: str,
) -> tuple[bytes, str, str]:
    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("authority-recovery/sample.txt", b"SiriusOS recovery zip payload" * 16)
    zip_bytes = zbuf.getvalue()
    zip_sha = hashlib.sha256(zip_bytes).hexdigest()

    sec = AppSecuritySettings(environment="test", storage_root=vault_root)
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    app.state.storage = Storage(sec)
    from fastapi.testclient import TestClient

    with _scoped_workspace_env(mode="legacy", approved_snapshot=None):
        with TestClient(app) as client:
            csrf_pre = client.get("/api/v1/auth/csrf").raise_for_status().json()["csrf_token"]
            unlock = client.post(
                "/api/v1/auth/unlock",
                json={"password": owner_password},
                headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf_pre},
            )
            assert unlock.status_code == 200
            hdrs = {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": unlock.json()["csrf_token"]}
            up = client.post(
                "/api/v1/attachments/upload",
                files={"file": ("dr-archive.zip", zip_bytes, "application/x-zip-compressed")},
                headers=hdrs,
            )
            assert up.status_code == 201
            att = up.json()
            assert att["contentHash"] == zip_sha
            return zip_bytes, zip_sha, str(att["id"])


@pytest.mark.anyio
async def test_activated_and_review_backups_fail_closed_before_reassignment_and_recover_cleanly(
    clean_test_db,
    tmp_path: Path,
    test_settings: DatabaseSettings,
    app_engine,
    migrator_engine,
    monkeypatch,
) -> None:
    """Verify server-review and permanently activated backup recovery stages & full replacement lifecycle."""
    priv_root = tmp_path / "dr-private"
    priv_root.mkdir(mode=0o700, parents=True, exist_ok=True)
    _lock_windows_test_dir(priv_root)

    orig_vault = priv_root / "orig-vault"
    backup_root = priv_root / "backup-dest"
    key_file = priv_root / "keys" / "test.bkey"
    owner_pw = "Synthetic-Activated-Recovery-2026!"

    seeded = await seed_rich_synthetic_workspace(app_engine, test_settings, orig_vault, owner_pw)
    zip_bytes, zip_sha, zip_att_id = _upload_synthetic_zip(
        app_engine=app_engine,
        test_settings=test_settings,
        vault_root=orig_vault,
        owner_password=owner_pw,
    )
    stale_cookie = str(seeded["sessionCookie"])

    sec_orig = AppSecuritySettings(
        environment="test",
        storage_root=orig_vault,
        backup_root=backup_root,
        backup_key_file=key_file,
    )
    orig_store = Storage(sec_orig)
    generate_key_file(key_file)
    key_spec = load_key_from_file(key_file)
    dest = init_backup_destination(backup_root, role="primary", environment="test", cfg=sec_orig)

    snap = hashlib.sha256(b"siriusos-synthetic-authority-snapshot-v1").hexdigest()
    run_id = uuid5(NAMESPACE_URL, "siriusos:migration:" + snap)

    # 1. Server-review backup MUST refuse legacy mode and refuse un-reassigned operational authority
    with app_engine.begin() as conn:
        review_receipt = migration.receipt(conn, orig_store, snap, "server-review")
        completed_fp = fingerprint(conn, orig_store)
        conn.execute(
            text(
                "INSERT INTO workspace_import_logs "
                "(id, source_format, source_name, imported_count, skipped_count, notes) "
                "VALUES (:id, 'zip_backup', :source_name, 10, 0, :notes)"
            ),
            {"id": run_id, "source_name": review_receipt, "notes": completed_fp},
        )
    migration.startup_authority(app_engine, orig_store, "server-review", snap)

    review_bkp = create_backup(
        db_target=test_settings.resolve_target(use_app_role=False, use_test_db=True),
        store=orig_store,
        dest=dest,
        sec_cfg=sec_orig,
        key_spec=key_spec,
        backup_type="manual",
        pinned=True,
    )

    rev_mig_pw = secrets.token_urlsafe(20)
    rev_app_pw = secrets.token_urlsafe(20)
    review_cluster = _DisposablePgCluster(priv_root / "rev-pg", migrator_pw=rev_mig_pw, app_pw=rev_app_pw)
    review_cluster.start()
    try:
        rev_res = restore_backup(
            backup_id=review_bkp["backupId"],
            dest=dest,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1",
                port=review_cluster.port,
                database="review_recovery",
                user="siriusos_migrator",
                password=rev_mig_pw,
                role_kind="test-migrator",
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1",
                port=review_cluster.port,
                database="review_recovery",
                user="siriusos_app",
                password=rev_app_pw,
                role_kind="test-app",
            ),
            target_storage_root=priv_root / "rev-vault",
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec_orig,
            admin_user=review_cluster.admin_user,
            admin_password=review_cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
            verify_app_smoke=True,
            smoke_owner_password=owner_pw,
            smoke_approved_snapshot=snap,
            stale_session_cookie=stale_cookie,
        )
        assert rev_res["ok"] is True
        assert rev_res["authorityState"]["authorityMode"] == "server-review"
        assert rev_res["appSmoke"]["stage"] == "awaiting_fenced_replacement_reassignment"
        assert rev_res["appSmoke"]["startupAttemptedInLegacyMode"] is False
        assert rev_res["appSmoke"]["legacyStartupRefused"] is True
        assert rev_res["appSmoke"]["originalReceiptRejected"] is True
        assert rev_res["appSmoke"]["applicationRecoveryVerified"] is False
        assert rev_res["appSmoke"]["healthOk"] is False
        assert rev_res["recoveryStages"]["replacementAuthorityIsolation"] is True
        assert rev_res["recoveryStages"]["applicationStartup"] is False
    finally:
        review_cluster.stop(destroy_data=True)

    # 2. Permanently activated workspace backup -> failover isolation -> fenced reassignment -> startup -> writes -> restart
    with app_engine.begin() as conn:
        active_receipt = migration.receipt(conn, orig_store, snap, "server")
        conn.execute(
            text("UPDATE workspace_import_logs SET source_name = :name WHERE id = :id"),
            {"name": active_receipt, "id": run_id},
        )
    migration.startup_authority(app_engine, orig_store, "server", snap)

    act_bkp = create_backup(
        db_target=test_settings.resolve_target(use_app_role=False, use_test_db=True),
        store=orig_store,
        dest=dest,
        sec_cfg=sec_orig,
        key_spec=key_spec,
        backup_type="manual",
        pinned=True,
    )

    repl_mig_pw = secrets.token_urlsafe(20)
    repl_app_pw = secrets.token_urlsafe(20)
    repl_cluster = _DisposablePgCluster(priv_root / "repl-pg", migrator_pw=repl_mig_pw, app_pw=repl_app_pw)
    repl_cluster.start()
    try:
        repl_vault = priv_root / "repl-vault"
        repl_mig_target = ResolvedDbTarget(
            host="127.0.0.1",
            port=repl_cluster.port,
            database="activated_recovery",
            user="siriusos_migrator",
            password=repl_mig_pw,
            role_kind="test-migrator",
        )
        repl_app_target = ResolvedDbTarget(
            host="127.0.0.1",
            port=repl_cluster.port,
            database="activated_recovery",
            user="siriusos_app",
            password=repl_app_pw,
            role_kind="test-app",
        )
        restore_res = restore_backup(
            backup_id=act_bkp["backupId"],
            dest=dest,
            target_db_migrator=repl_mig_target,
            target_db_app=repl_app_target,
            target_storage_root=repl_vault,
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec_orig,
            admin_user=repl_cluster.admin_user,
            admin_password=repl_cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
            revoke_restored_sessions=True,
            verify_app_smoke=True,
            smoke_owner_password=owner_pw,
            smoke_approved_snapshot=snap,
            stale_session_cookie=stale_cookie,
        )
        assert restore_res["ok"] is True
        assert restore_res["exactReconciliation"]["verifiedTables"] == 57
        assert restore_res["filesRestored"]["restoredObjects"] == 4
        assert restore_res["storageIntegrity"]["verified"] == 4
        assert restore_res["authorityState"]["authorityMode"] == "server"
        assert restore_res["authorityState"]["receiptKind"] == "operational"
        assert restore_res["appSmoke"]["stage"] == "awaiting_fenced_replacement_reassignment"
        assert restore_res["appSmoke"]["startupAttemptedInLegacyMode"] is False
        assert restore_res["appSmoke"]["legacyStartupRefused"] is True
        assert restore_res["appSmoke"]["originalReceiptRejected"] is True
        assert restore_res["appSmoke"]["replacementReassignmentRequired"] is True
        assert restore_res["appSmoke"]["applicationRecoveryVerified"] is False
        assert restore_res["appSmoke"]["healthOk"] is False
        assert restore_res["recoveryStages"]["replacementAuthorityIsolation"] is True
        assert restore_res["recoveryStages"]["replacementAuthorityReassignment"] is False
        assert restore_res["recoveryStages"]["applicationStartup"] is False

        repl_db_cfg = DatabaseSettings(
            test_db_host="127.0.0.1",
            test_db_port=repl_cluster.port,
            test_db_name="activated_recovery",
            test_db_migration_user="siriusos_migrator",
            test_db_migration_password=repl_mig_pw,
            test_db_app_user="siriusos_app",
            test_db_app_password=repl_app_pw,
        )
        repl_sec = sec_orig.model_copy(update={"storage_root": repl_vault})
        repl_store = Storage(repl_sec)
        repl_engine = create_postgres_engine(repl_db_cfg, use_app_role=True, use_test_db=True)
        try:
            # Before reassignment: original receipt & direct replacement startup MUST fail closed
            with pytest.raises(ArchiveError):
                migration.startup_authority(repl_engine, repl_store, "server", snap)
            with pytest.raises(BackupRestoreError, match="server/recovered/"):
                verify_restored_replacement_app(
                    db_settings=repl_db_cfg,
                    sec_cfg=repl_sec,
                    engine=repl_engine,
                    approved_snapshot=snap,
                    owner_password=owner_pw,
                )

            # Review -> reject invalid approval -> valid fenced reassignment in replacement DB ONLY
            ra_args = SimpleNamespace(target="test", backup=act_bkp["backupId"], snapshot=snap, action="review")
            approval_digest = recovery_authority.run(ra_args, repl_sec, repl_db_cfg)
            assert len(approval_digest) == 64

            ra_args.action = "reassign"
            monkeypatch.setattr(recovery_authority.sys.stdin, "isatty", lambda: True)
            monkeypatch.setattr(recovery_authority.sys.stdout, "isatty", lambda: True)
            monkeypatch.setattr("builtins.input", lambda _: "FENCED REASSIGN " + ("0" * 64))
            with pytest.raises(ArchiveError, match="refused"):
                recovery_authority.run(ra_args, repl_sec, repl_db_cfg)

            monkeypatch.setattr("builtins.input", lambda _: "FENCED REASSIGN " + approval_digest)
            assigned = recovery_authority.run(ra_args, repl_sec, repl_db_cfg)
            assert assigned == approval_digest

            # Confirm original synthetic operational source (5436) authority receipt stayed unchanged
            with app_engine.connect() as orig_conn:
                orig_after = orig_conn.execute(
                    text("SELECT source_name FROM workspace_import_logs WHERE id = :id"),
                    {"id": run_id},
                ).scalar_one()
                assert orig_after == active_receipt
                orig_note_count_before = orig_conn.scalar(text("SELECT COUNT(*) FROM notes"))

            # Verify replacement application startup, auth, record retrieval & PDF+ZIP SHA-256 readback
            smoke_after = verify_restored_replacement_app(
                db_settings=repl_db_cfg,
                sec_cfg=repl_sec,
                engine=repl_engine,
                approved_snapshot=snap,
                owner_password=owner_pw,
                stale_session_cookie=stale_cookie,
            )
            assert smoke_after["stage"] == "replacement_server_app_smoke_verified"
            assert smoke_after["applicationRecoveryVerified"] is True
            assert smoke_after["healthOk"] is True
            assert smoke_after["unauthenticatedRejected"] is True
            assert smoke_after["legacyWorkspaceHeaderRejected"] is True
            assert smoke_after["staleSessionRejected"] is True
            assert smoke_after["ownerUnlocked"] is True
            assert smoke_after["notesCount"] >= 1
            assert smoke_after["resourcesCount"] >= 1
            assert smoke_after["tasksCount"] >= 1
            assert smoke_after["attachmentsCount"] >= 3
            assert smoke_after["attachmentsVerifiedCount"] == smoke_after["attachmentsCount"]
            assert smoke_after["attachmentReadbackVerified"] is True

            # Verify isolated writes + edit + full replacement PG restart persistence
            created_title = "Replacement DR Created Note"
            edited_title = "Replacement DR Edited Note"
            from fastapi.testclient import TestClient

            with _scoped_workspace_env(mode="server", approved_snapshot=snap):
                repl_app = create_app(db_settings=repl_db_cfg, security_settings=repl_sec, engine=repl_engine)
                with TestClient(repl_app) as client:
                    client.headers.update({"X-Sirius-Workspace": "server"})
                    csrf_pre = client.get("/api/v1/auth/csrf").raise_for_status().json()["csrf_token"]
                    unlock = client.post(
                        "/api/v1/auth/unlock",
                        json={"password": owner_pw},
                        headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf_pre},
                    )
                    assert unlock.status_code == 200
                    hdrs = {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": unlock.json()["csrf_token"]}
                    created = client.post(
                        "/api/v1/notes",
                        json={"title": created_title, "contentHtml": "<p>Replacement Drill persisted note.</p>"},
                        headers=hdrs,
                    )
                    assert created.status_code == 201
                    note_id = created.json()["id"]
                    note_etag = created.headers.get("ETag") or f'"{created.json()["version"]}"'
                    patched = client.patch(
                        f"/api/v1/notes/{note_id}",
                        json={"title": edited_title},
                        headers={**hdrs, "If-Match": note_etag},
                    )
                    assert patched.status_code == 200 and patched.json()["title"] == edited_title
        finally:
            dispose_engine(repl_engine)

        # Restart disposable replacement PostgreSQL cluster and verify post-restart durability
        repl_cluster.restart()
        repl_engine_restarted = create_postgres_engine(repl_db_cfg, use_app_role=True, use_test_db=True)
        try:
            with _scoped_workspace_env(mode="server", approved_snapshot=snap):
                restarted_app = create_app(
                    db_settings=repl_db_cfg,
                    security_settings=repl_sec,
                    engine=repl_engine_restarted,
                )
                from fastapi.testclient import TestClient

                with TestClient(restarted_app) as client2:
                    client2.headers.update({"X-Sirius-Workspace": "server"})
                    assert client2.get("/api/v1/auth/me").status_code == 401
                    csrf2 = client2.get("/api/v1/auth/csrf").raise_for_status().json()["csrf_token"]
                    un2 = client2.post(
                        "/api/v1/auth/unlock",
                        json={"password": owner_pw},
                        headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf2},
                    )
                    assert un2.status_code == 200
                    fetched = client2.get(f"/api/v1/notes/{note_id}")
                    assert fetched.status_code == 200 and fetched.json()["title"] == edited_title
                    dl_zip = client2.get(f"/api/v1/attachments/{zip_att_id}/download")
                    assert dl_zip.status_code == 200
                    assert dl_zip.content == zip_bytes
                    assert hashlib.sha256(dl_zip.content).hexdigest() == zip_sha
        finally:
            dispose_engine(repl_engine_restarted)

        # Verify operational source database never received replacement synthetic writes
        with app_engine.connect() as orig_conn:
            assert orig_conn.scalar(text("SELECT COUNT(*) FROM notes")) == orig_note_count_before
    finally:
        repl_cluster.stop(destroy_data=True)
