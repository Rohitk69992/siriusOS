"""Targeted regression tests closing Defect A (shared PG snapshot), Defect B (verified retention), and Defect C (restore target authorization)."""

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
import uuid

import psycopg
import pytest
from sqlalchemy import text

from app.core.config import AppSecuritySettings, DatabaseSettings, ResolvedDbTarget
from app.database.session import create_postgres_engine, dispose_engine
from app.domains.backup.catalog import (
    apply_retention,
    attempt_state_path,
    evaluate_retention,
    load_catalog,
    mark_backup_verified,
    rebuild_catalog,
    set_backup_pinned,
)
from app.domains.backup.crypto import generate_key_file, key_spec_from_passphrase, load_key_from_file
from app.domains.backup.destinations import atomic_write_json, init_backup_destination
from app.domains.backup.engine import create_backup, transfer_to_secondary, verify_backup_set
from app.domains.backup.exceptions import (
    BackupCompatibilityError,
    BackupConflictError,
    BackupDatabaseError,
    BackupError,
    BackupPreflightError,
)
from app.domains.backup.inventory import collect_schema_and_roles
from app.domains.backup.restore import (
    disposable_targets_registry_path,
    preflight_restore,
    provision_disposable_recovery_database,
    restore_backup,
)
from app.domains.backup.scheduler import run_scheduled_backup
from app.domains.storage import Storage
from tests.test_backup_engine_and_recovery import seed_rich_synthetic_workspace
from tests.test_backup_restore_and_dr_rehearsal import _DisposablePgCluster


@pytest.mark.anyio
async def test_defect_a_shared_snapshot_concurrent_writes_and_failures(
    clean_test_db: None,
    app_engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    """Prove recovery inventory and pg_dump share one PG snapshot while concurrent workspace writes commit."""
    vault = tmp_path / "vault-src"
    owner_pw = "Synthetic-Snapshot-Owner-2026!"
    seeded = await seed_rich_synthetic_workspace(app_engine, test_settings, vault, owner_pw)

    sec = AppSecuritySettings(environment="test", storage_root=vault)
    store = Storage(sec)
    db_target = test_settings.resolve_target(use_app_role=False, use_test_db=True)
    app_target = test_settings.resolve_target(use_app_role=True, use_test_db=True)
    primary = init_backup_destination(tmp_path / "bk-primary", role="primary", environment="test", cfg=sec)

    key_path = tmp_path / "snap.bkey"
    generate_key_file(key_path)
    key_spec = load_key_from_file(key_path)

    # Record original workspace preference & entity state before capture
    note_id = uuid.UUID(str(seeded["noteId"]))
    task_id = uuid.UUID(str(seeded["task1Id"]))
    goal_id = uuid.UUID(str(seeded["goalId"]))
    res_id = uuid.UUID(str(seeded["resourceId"]))
    new_note_id = uuid.uuid4()
    new_rel_id = uuid.uuid4()

    with psycopg.connect(
        host=app_target.host,
        port=app_target.port,
        dbname=app_target.database,
        user=app_target.user,
        password=app_target.password,
    ) as check_conn:
        orig_note_title = check_conn.execute(
            "SELECT title FROM public.notes WHERE id = %s", (note_id,)
        ).fetchone()[0]
        orig_task_status = check_conn.execute(
            "SELECT status FROM public.tasks WHERE id = %s", (task_id,)
        ).fetchone()[0]
        orig_scratchpad = check_conn.execute(
            "SELECT quick_scratchpad FROM public.workspace_preferences LIMIT 1"
        ).fetchone()[0]

    mutation_applied = False

    def _concurrent_writer_barrier(stage: str) -> None:
        nonlocal mutation_applied
        if stage != "after_snapshot_before_pg_dump":
            return
        # Commit ordinary workspace mutations AFTER pg_export_snapshot() + recovery_inv capture
        # and strictly BEFORE pg_dump --snapshot=<id> runs!
        with psycopg.connect(
            host=app_target.host,
            port=app_target.port,
            dbname=app_target.database,
            user=app_target.user,
            password=app_target.password,
        ) as wconn:
            wconn.execute(
                "UPDATE public.notes SET title = 'CONCURRENT_MUTATED_AFTER_SNAPSHOT' WHERE id = %s",
                (note_id,),
            )
            wconn.execute(
                "INSERT INTO public.workspace_entities (id, entity_type) VALUES (%s, 'note')",
                (new_note_id,),
            )
            wconn.execute(
                "INSERT INTO public.notes (id, title, content_html, plain_text) "
                "VALUES (%s, 'Post-Snapshot Note', '<p>Later</p>', 'Later')",
                (new_note_id,),
            )
            wconn.execute(
                "UPDATE public.tasks SET status = 'done', title = 'Task Mutated Concurrent' WHERE id = %s",
                (task_id,),
            )
            wconn.execute(
                "UPDATE public.workspace_preferences SET quick_scratchpad = 'MODIFIED_AFTER_SNAPSHOT'"
            )
            wconn.execute(
                "INSERT INTO public.entity_relations (id, source_type, source_id, target_type, target_id, relation_kind) "
                "VALUES (%s, 'goal', %s, 'resource', %s, 'supports')",
                (new_rel_id, goal_id, res_id),
            )
            wconn.commit()
        mutation_applied = True

    bk = create_backup(
        db_target=db_target,
        store=store,
        dest=primary,
        sec_cfg=sec,
        key_spec=key_spec,
        require_encryption=True,
        test_fault_hook=_concurrent_writer_barrier,
    )
    assert mutation_applied is True
    bid = bk["backupId"]

    ver = verify_backup_set(primary.backups_dir / bid, key_spec=key_spec)
    assert ver["manifest"]["consistency"]["exportedSnapshotUsed"] is True
    assert ver["manifest"]["consistency"]["strategy"] == "postgresql-exported-snapshot-plus-deletion-hold"

    # Confirm all 4 concurrent mutations DID commit cleanly on the source database!
    with psycopg.connect(
        host=app_target.host,
        port=app_target.port,
        dbname=app_target.database,
        user=app_target.user,
        password=app_target.password,
    ) as src_after:
        assert src_after.execute("SELECT title FROM public.notes WHERE id = %s", (note_id,)).fetchone()[0] == "CONCURRENT_MUTATED_AFTER_SNAPSHOT"
        assert src_after.execute("SELECT 1 FROM public.notes WHERE id = %s", (new_note_id,)).fetchone() is not None
        assert src_after.execute("SELECT status FROM public.tasks WHERE id = %s", (task_id,)).fetchone()[0] == "done"
        assert src_after.execute("SELECT quick_scratchpad FROM public.workspace_preferences LIMIT 1").fetchone()[0] == "MODIFIED_AFTER_SNAPSHOT"
        assert src_after.execute("SELECT 1 FROM public.entity_relations WHERE id = %s", (new_rel_id,)).fetchone() is not None

    # Restore backup into fresh disposable cluster & prove 57-table reconciliation matches snapshot S!
    repl_mig_pw = secrets.token_urlsafe(24)
    repl_app_pw = secrets.token_urlsafe(24)
    repl_cluster = _DisposablePgCluster(tmp_path / "pg-repl-a", migrator_pw=repl_mig_pw, app_pw=repl_app_pw)
    repl_cluster.start()
    try:
        repl_vault = tmp_path / "vault-repl-a"
        rest_res = restore_backup(
            backup_id=bid,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1",
                port=repl_cluster.port,
                database="snap_restored",
                user="siriusos_migrator",
                password=repl_mig_pw,
                role_kind="test-migrator",
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1",
                port=repl_cluster.port,
                database="snap_restored",
                user="siriusos_app",
                password=repl_app_pw,
                role_kind="test-app",
            ),
            target_storage_root=repl_vault,
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec,
            admin_user=repl_cluster.admin_user,
            admin_password=repl_cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
            revoke_restored_sessions=True,
        )
        assert rest_res["exactReconciliation"]["ok"] is True
        assert rest_res["exactReconciliation"]["verifiedTables"] == 57
        assert rest_res["postNormalizationReconciliation"]["ok"] is True

        # Confirm restored database reflects ONLY snapshot S, NOT post-snapshot mutations!
        with psycopg.connect(
            host="127.0.0.1",
            port=repl_cluster.port,
            dbname="snap_restored",
            user="siriusos_app",
            password=repl_app_pw,
        ) as rconn:
            assert rconn.execute("SELECT title FROM public.notes WHERE id = %s", (note_id,)).fetchone()[0] == orig_note_title
            assert rconn.execute("SELECT 1 FROM public.notes WHERE id = %s", (new_note_id,)).fetchone() is None
            assert rconn.execute("SELECT status FROM public.tasks WHERE id = %s", (task_id,)).fetchone()[0] == orig_task_status
            assert rconn.execute("SELECT quick_scratchpad FROM public.workspace_preferences LIMIT 1").fetchone()[0] == orig_scratchpad
            assert rconn.execute("SELECT 1 FROM public.entity_relations WHERE id = %s", (new_rel_id,)).fetchone() is None
    finally:
        repl_cluster.stop(destroy_data=True)

    # Verify clean failure & lock/snapshot cleanup if exception occurs AFTER snapshot export or pg_dump fails
    def _fail_after_snap(stage: str) -> None:
        if stage == "after_snapshot_before_pg_dump":
            raise RuntimeError("Injected interruption while holding exported snapshot")

    with pytest.raises(RuntimeError, match="exported snapshot"):
        create_backup(
            db_target=db_target,
            store=store,
            dest=primary,
            sec_cfg=sec,
            key_spec=key_spec,
            test_fault_hook=_fail_after_snap,
        )
    assert not any(primary.staging_dir.iterdir())
    assert verify_backup_set(primary.backups_dir / bid, key_spec=key_spec)["ok"] is True

    # Simulate pg_dump failure after snapshot export
    def _break_pg_dump(stage: str) -> None:
        if stage == "before_pg_dump":
            raise BackupDatabaseError("Simulated pg_dump subprocess failure after snapshot export")

    with pytest.raises(BackupDatabaseError):
        create_backup(
            db_target=db_target,
            store=store,
            dest=primary,
            sec_cfg=sec,
            key_spec=key_spec,
            test_fault_hook=_break_pg_dump,
        )
    assert verify_backup_set(primary.backups_dir / bid, key_spec=key_spec)["ok"] is True

    # Subsequent healthy backup succeeds proving exporting txn & advisory locks released cleanly!
    bk_after = create_backup(
        db_target=db_target,
        store=store,
        dest=primary,
        sec_cfg=sec,
        key_spec=key_spec,
    )
    assert verify_backup_set(primary.backups_dir / bk_after["backupId"], key_spec=key_spec)["ok"] is True


@pytest.mark.anyio
async def test_defect_b_retention_integrity_and_failure_matrix(
    clean_test_db: None,
    app_engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    """Cover Scenarios A–G: corrupted latest, missing object, missing key, failed attempts, concurrency, rebuild, normal prune."""
    vault = tmp_path / "vault-ret"
    owner_pw = "Synthetic-Retention-Owner-2026!"
    await seed_rich_synthetic_workspace(app_engine, test_settings, vault, owner_pw)

    sec = AppSecuritySettings(environment="test", storage_root=vault)
    store = Storage(sec)
    db_target = test_settings.resolve_target(use_app_role=False, use_test_db=True)
    primary = init_backup_destination(tmp_path / "bk-primary", role="primary", environment="test", cfg=sec)
    secondary = init_backup_destination(tmp_path / "bk-secondary", role="secondary", environment="test", cfg=sec)

    key_path = tmp_path / "ret.bkey"
    wrong_key_path = tmp_path / "wrong.bkey"
    generate_key_file(key_path)
    generate_key_file(wrong_key_path)
    key_spec = load_key_from_file(key_path)
    wrong_spec = load_key_from_file(wrong_key_path)

    # Scenario A: Create real encrypted backup A -> restore-verify A -> create real encrypted backup B -> corrupt B
    bk_a = create_backup(db_target=db_target, store=store, dest=primary, sec_cfg=sec, key_spec=key_spec)
    bid_a = bk_a["backupId"]

    repl_mig_pw = secrets.token_urlsafe(24)
    repl_app_pw = secrets.token_urlsafe(24)
    cluster = _DisposablePgCluster(tmp_path / "pg-ret", migrator_pw=repl_mig_pw, app_pw=repl_app_pw)
    cluster.start()
    try:
        # Restore-verify A on isolated cluster
        rest_a = restore_backup(
            backup_id=bid_a,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_verify_a", user="siriusos_migrator", password=repl_mig_pw, role_kind="test"
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_verify_a", user="siriusos_app", password=repl_app_pw, role_kind="test"
            ),
            target_storage_root=tmp_path / "vault-ret-a",
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
        )
        assert rest_a["ok"] is True

        # Create newer backup B on same UTC day -> with daily=1, preview targets A for pruning if trusting B!
        bk_b = create_backup(db_target=db_target, store=store, dest=primary, sec_cfg=sec, key_spec=key_spec)
        bid_b = bk_b["backupId"]

        # Corrupt B's encrypted dump post-verification!
        b_dump = primary.backups_dir / bid_b / "database" / "workspace.dump.senc"
        orig_dump_bytes = b_dump.read_bytes()
        bad_dump = bytearray(orig_dump_bytes)
        bad_dump[-10] ^= 0xFF
        b_dump.write_bytes(bytes(bad_dump))

        with pytest.raises(BackupPreflightError, match="fresh integrity verification failed"):
            apply_retention(primary, daily=1, weekly=0, monthly=0, key_spec=key_spec, confirm_prune=True)

        # Backup A MUST remain intact & restorable with 57/57 reconciliation!
        assert (primary.backups_dir / bid_a).is_dir()
        cat_after = load_catalog(primary)
        b_entry = next(b for b in cat_after["backups"] if b["backupId"] == bid_b)
        assert b_entry["verificationState"] == "corrupted"
        rest_a2 = restore_backup(
            backup_id=bid_a,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_verify_a2", user="siriusos_migrator", password=repl_mig_pw, role_kind="test"
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_verify_a2", user="siriusos_app", password=repl_app_pw, role_kind="test"
            ),
            target_storage_root=tmp_path / "vault-ret-a2",
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
        )
        assert rest_a2["exactReconciliation"]["ok"] is True

        # Scenario B: Repair B's dump & re-verify, then delete one encrypted binary object from B -> pruning refused
        b_dump.write_bytes(orig_dump_bytes)
        mark_backup_verified(primary, bid_b, verified=True)
        b_objs = list((primary.backups_dir / bid_b / "objects").rglob("*.senc"))
        assert b_objs
        missing_obj = b_objs[0]
        saved_obj_bytes = missing_obj.read_bytes()
        missing_obj.unlink()
        with pytest.raises(BackupPreflightError, match="fresh integrity verification failed"):
            apply_retention(primary, daily=1, weekly=0, monthly=0, key_spec=key_spec, confirm_prune=True)
        assert (primary.backups_dir / bid_a).is_dir()

        # Restore object & re-verify B
        missing_obj.write_bytes(saved_obj_bytes)
        mark_backup_verified(primary, bid_b, verified=True)

        # Scenario C: Missing or wrong encryption key refuses destructive retention
        with pytest.raises(BackupPreflightError, match="fresh integrity verification failed"):
            apply_retention(primary, daily=1, weekly=0, monthly=0, key_spec=None, confirm_prune=True)
        with pytest.raises(BackupPreflightError, match="fresh integrity verification failed"):
            apply_retention(primary, daily=1, weekly=0, monthly=0, key_spec=wrong_spec, confirm_prune=True)
        assert (primary.backups_dir / bid_a).is_dir()

        # Scenario F: Delete catalog -> rebuild_catalog -> historical metadata MUST NOT bypass fresh/restore verification!
        cat_file = primary.catalog_dir / "backup-catalog.json"
        cat_file.unlink()
        rebuilt = rebuild_catalog(primary)
        assert all(item["verificationState"] == "pending" for item in rebuilt["backups"])
        assert all(item["restoreVerified"] is False for item in rebuilt["backups"])
        assert all(item["historicalVerificationState"] == "verified" for item in rebuilt["backups"])
        ret_rebuilt = apply_retention(primary, daily=1, weekly=0, monthly=0, key_spec=key_spec, confirm_prune=True)
        assert ret_rebuilt["prunedIds"] == []
        assert (primary.backups_dir / bid_a).is_dir()

        # Re-verify integrity only (no restore-verify yet): still refuses pruning without restore-verification floor!
        assert verify_backup_set(primary.backups_dir / bid_a, key_spec=key_spec)["ok"] is True
        mark_backup_verified(primary, bid_a, verified=True)
        assert verify_backup_set(primary.backups_dir / bid_b, key_spec=key_spec)["ok"] is True
        mark_backup_verified(primary, bid_b, verified=True)
        with pytest.raises(BackupPreflightError, match="restore-verification evidence"):
            apply_retention(primary, daily=1, weekly=0, monthly=0, key_spec=key_spec, confirm_prune=True)
        assert (primary.backups_dir / bid_a).is_dir()
        rest_b = restore_backup(
            backup_id=bid_b,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_verify_b", user="siriusos_migrator", password=repl_mig_pw, role_kind="test"
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_verify_b", user="siriusos_app", password=repl_app_pw, role_kind="test"
            ),
            target_storage_root=tmp_path / "vault-ret-b",
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
        )
        assert rest_b["ok"] is True

        # Scenario D: Forced backup failure blocks BOTH manual CLI retention AND scheduled retention!
        with pytest.raises(RuntimeError, match="manual backup boom"):
            create_backup(
                db_target=db_target,
                store=store,
                dest=primary,
                sec_cfg=sec,
                key_spec=key_spec,
                test_fault_hook=lambda s: (_ for _ in ()).throw(RuntimeError("manual backup boom")) if s == "after_pg_dump" else None,
            )
        assert attempt_state_path(primary).is_file()
        backend_dir = Path(__file__).resolve().parents[1]
        cli_env = dict(
            os.environ,
            SIRIUSOS_USE_TEST_DB="1",
            SIRIUSOS_ENVIRONMENT="test",
            SIRIUSOS_STORAGE_ROOT=str(vault),
            SIRIUSOS_BACKUP_ROOT=str(primary.root),
            SIRIUSOS_BACKUP_KEY_FILE=str(key_path),
        )
        cli_fail = subprocess.run(
            [
                sys.executable, "-m", "app.cli", "backup", "retention", "apply",
                "--daily", "1", "--weekly", "0", "--monthly", "0", "--confirm-prune",
            ],
            cwd=backend_dir,
            env=cli_env,
            capture_output=True,
            text=True,
            timeout=60,
        )
        assert cli_fail.returncode != 0
        assert (primary.backups_dir / bid_a).is_dir()

        # Scheduled failure (e.g. unreachable source DB) also leaves previous healthy backups intact!
        bad_sched_db = db_target.__class__(
            host="127.0.0.1", port=59997, database="missing", user=db_target.user, password=db_target.password, role_kind="test"
        )
        with pytest.raises(BackupDatabaseError):
            run_scheduled_backup(
                db_target=bad_sched_db,
                store=store,
                primary_dest=primary,
                sec_cfg=sec,
                key_spec=key_spec,
                apply_retention_prune=True,
            )
        assert (primary.backups_dir / bid_a).is_dir()
        assert (primary.backups_dir / bid_b).is_dir()

        # Scenario E: Concurrent restore vs retention / pinning rejects safely without corrupting or deleting active source
        hook_outcomes: dict[str, str] = {}

        def _restore_concurrency_hook(stage: str) -> None:
            if stage != "before_pg_restore":
                return
            with ThreadPoolExecutor(max_workers=2) as pool:
                f_ret = pool.submit(
                    lambda: apply_retention(
                        primary, daily=1, weekly=0, monthly=0, key_spec=key_spec, confirm_prune=True, lock_timeout=0.0
                    )
                )
                f_pin = pool.submit(
                    lambda: set_backup_pinned(primary, bid_b, pinned=True, lock_timeout=0.0)
                )
                for key_n, fut in (("ret", f_ret), ("pin", f_pin)):
                    try:
                        fut.result()
                        hook_outcomes[key_n] = "unexpected_ok"
                    except BackupConflictError:
                        hook_outcomes[key_n] = "conflict_blocked"

        restore_backup(
            backup_id=bid_b,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_conc_b", user="siriusos_migrator", password=repl_mig_pw, role_kind="test"
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_conc_b", user="siriusos_app", password=repl_app_pw, role_kind="test"
            ),
            target_storage_root=tmp_path / "vault-conc-b",
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
            test_fault_hook=_restore_concurrency_hook,
        )
        assert hook_outcomes == {"ret": "conflict_blocked", "pin": "conflict_blocked"}
        assert (primary.backups_dir / bid_a).is_dir()

        # Scenario G: Create a healthy backup C, transfer C to secondary, restore-verify C, and prune A cleanly!
        bk_c = create_backup(db_target=db_target, store=store, dest=primary, sec_cfg=sec, key_spec=key_spec)
        bid_c = bk_c["backupId"]
        set_backup_pinned(primary, bid_b, pinned=True)  # Protect B explicitly via pin; A should be pruned!
        transfer_to_secondary(backup_id=bid_c, primary=primary, secondary=secondary, key_spec=key_spec)
        transfer_to_secondary(backup_id=bid_b, primary=primary, secondary=secondary, key_spec=key_spec)
        restore_backup(
            backup_id=bid_c,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_verify_c", user="siriusos_migrator", password=repl_mig_pw, role_kind="test"
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1", port=cluster.port, database="ret_verify_c", user="siriusos_app", password=repl_app_pw, role_kind="test"
            ),
            target_storage_root=tmp_path / "vault-ret-c",
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
        )

        # Before A has a secondary copy, require_secondary_copy=True protects A from pruning!
        keep_no_sec = apply_retention(
            primary,
            daily=1,
            weekly=0,
            monthly=0,
            key_spec=key_spec,
            secondary_dest=secondary,
            require_secondary_copy=True,
            confirm_prune=True,
        )
        assert keep_no_sec["prunedIds"] == []
        assert (primary.backups_dir / bid_a).is_dir()

        # Once A is transferred to secondary, A becomes eligible for pruning — still MUST verify secondary live!
        transfer_to_secondary(backup_id=bid_a, primary=primary, secondary=secondary, key_spec=key_spec)
        with pytest.raises(BackupPreflightError, match="secondary_dest is required"):
            apply_retention(
                primary, daily=1, weekly=0, monthly=0, key_spec=key_spec, require_secondary_copy=True, confirm_prune=True
            )

        # A is eligible, and the retained secondary floor is still healthy.
        candidate = secondary.backups_dir / bid_a / "database" / "workspace.dump.senc"
        original = candidate.read_bytes()
        candidate.write_bytes(original[:100] + bytes([original[100] ^ 1]) + original[101:])
        with pytest.raises(BackupPreflightError, match="secondary copy verification failed"):
            apply_retention(primary, daily=1, weekly=0, monthly=0, key_spec=key_spec,
                            secondary_dest=secondary, require_secondary_copy=True, confirm_prune=True)
        assert (primary.backups_dir / bid_a).is_dir()
        candidate.write_bytes(original)

        # Corrupt secondary copy of kept floor C -> pruning refused even when historical metadata claimed verified!
        sec_c_dump = secondary.backups_dir / bid_c / "database" / "workspace.dump.senc"
        orig_sec_c = sec_c_dump.read_bytes()
        bad_sec_c = bytearray(orig_sec_c)
        bad_sec_c[100] ^= 0xFF
        sec_c_dump.write_bytes(bytes(bad_sec_c))
        with pytest.raises(BackupPreflightError, match="secondary copy verification failed"):
            apply_retention(
                primary,
                daily=1,
                weekly=0,
                monthly=0,
                key_spec=key_spec,
                secondary_dest=secondary,
                require_secondary_copy=True,
                confirm_prune=True,
            )
        assert (primary.backups_dir / bid_a).is_dir()
        sec_c_dump.write_bytes(orig_sec_c)

        # Real CLI prune with valid secondary copy & keyfile succeeds, deletes A, and keeps pinned B + floor C!
        cli_ok = subprocess.run(
            [
                sys.executable, "-m", "app.cli", "backup", "retention", "apply",
                "--daily", "1", "--weekly", "0", "--monthly", "0",
                "--require-secondary-copy", "--secondary-root", str(secondary.root),
                "--confirm-prune",
            ],
            cwd=backend_dir,
            env=cli_env,
            capture_output=True,
            text=True,
            check=True,
            timeout=60,
        )
        pruned_doc = json.loads(cli_ok.stdout)
        assert pruned_doc["applied"] is True
        assert bid_a in pruned_doc["prunedIds"]
        assert not (primary.backups_dir / bid_a).exists()
        assert (primary.backups_dir / bid_b).is_dir()
        assert (primary.backups_dir / bid_c).is_dir()
    finally:
        cluster.stop(destroy_data=True)


@pytest.mark.anyio
async def test_defect_c_restore_target_authorization_and_preflight(
    clean_test_db: None,
    app_engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    """Cover Scenarios A–G: unrelated occupied DB, dev bypass removal, alias mismatch, ordering, disposable target."""
    vault = tmp_path / "vault-c"
    owner_pw = "Synthetic-RestoreTarget-Owner-2026!"
    await seed_rich_synthetic_workspace(app_engine, test_settings, vault, owner_pw)

    sec = AppSecuritySettings(environment="test", storage_root=vault)
    store = Storage(sec)
    db_target = test_settings.resolve_target(use_app_role=False, use_test_db=True)
    primary = init_backup_destination(tmp_path / "bk-primary", role="primary", environment="test", cfg=sec)
    key_path = tmp_path / "target.bkey"
    generate_key_file(key_path)
    key_spec = load_key_from_file(key_path)

    bk = create_backup(db_target=db_target, store=store, dest=primary, sec_cfg=sec, key_spec=key_spec)
    bid = bk["backupId"]

    mig_pw = secrets.token_urlsafe(24)
    app_pw = secrets.token_urlsafe(24)
    cluster = _DisposablePgCluster(tmp_path / "pg-target-c", migrator_pw=mig_pw, app_pw=app_pw)
    cluster.start()
    try:
        # Prepare unrelated occupied database 'client_ledger' (no siriusos_ prefix), role, sentinel row, active connection
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="postgres", user=cluster.admin_user, password=cluster.admin_pw, autocommit=True
        ) as aconn:
            aconn.execute("CREATE DATABASE client_ledger ENCODING 'UTF8'")
            aconn.execute("CREATE ROLE ledger_reader WITH LOGIN PASSWORD 'irrelevant-synthetic-pw'")
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="client_ledger", user=cluster.admin_user, password=cluster.admin_pw, autocommit=True
        ) as lconn:
            lconn.execute("CREATE TABLE public.sentinel_records (id INTEGER PRIMARY KEY, label TEXT NOT NULL)")
            lconn.execute("INSERT INTO public.sentinel_records (id, label) VALUES (42, 'DO_NOT_OVERWRITE')")
            lconn.execute("GRANT SELECT ON public.sentinel_records TO ledger_reader")

        # Hold active connection against client_ledger
        active_conn = psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="client_ledger", user="ledger_reader", password="irrelevant-synthetic-pw"
        )
        try:
            assert active_conn.execute("SELECT label FROM public.sentinel_records WHERE id = 42").fetchone()[0] == "DO_NOT_OVERWRITE"

            # Scenario A: Attempt destructive restore onto unrelated occupied DB -> MUST refuse without dropping/terminating!
            with pytest.raises(BackupPreflightError, match="not present in SiriusOS disposable"):
                restore_backup(
                    backup_id=bid,
                    dest=primary,
                    target_db_migrator=ResolvedDbTarget(
                        host="127.0.0.1", port=cluster.port, database="client_ledger", user="siriusos_migrator", password=mig_pw, role_kind="test"
                    ),
                    target_db_app=ResolvedDbTarget(
                        host="127.0.0.1", port=cluster.port, database="client_ledger", user="siriusos_app", password=app_pw, role_kind="test"
                    ),
                    target_storage_root=tmp_path / "vault-fail-ledger",
                    target_environment="test",
                    dev_db_cfg=DatabaseSettings(),
                    sec_cfg=sec,
                    admin_user=cluster.admin_user,
                    admin_password=cluster.admin_pw,
                    key_spec=key_spec,
                    drop_existing_isolated_db=True,
                )

            # Verify DB exists, sentinel untouched, active_conn NOT terminated, roles/grants intact!
            assert active_conn.execute("SELECT label FROM public.sentinel_records WHERE id = 42").fetchone()[0] == "DO_NOT_OVERWRITE"
        finally:
            active_conn.close()

        # Scenario B: Known dev target AND operational bypass flags refused unconditionally + CLI rejects flags
        dev_cfg = DatabaseSettings(db_migration_password="placeholder-unused", db_app_password="placeholder-unused")
        with pytest.raises(BackupPreflightError, match="disabled during Phase 2.7"):
            restore_backup(
                backup_id=bid,
                dest=primary,
                target_db_migrator=ResolvedDbTarget(
                    host="127.0.0.1", port=cluster.port, database="iso_bypass", user="siriusos_migrator", password=mig_pw, role_kind="test"
                ),
                target_db_app=ResolvedDbTarget(
                    host="127.0.0.1", port=cluster.port, database="iso_bypass", user="siriusos_app", password=app_pw, role_kind="test"
                ),
                target_storage_root=tmp_path / "vault-fail-bypass",
                target_environment="test",
                dev_db_cfg=dev_cfg,
                sec_cfg=sec,
                key_spec=key_spec,
                allow_operational_target=True,
                confirm_target_db="iso_bypass",
            )

        backend_dir = Path(__file__).resolve().parents[1]
        cli_proc = subprocess.run(
            [
                sys.executable, "-m", "app.cli", "backup", "restore", bid,
                "--target-db-name", "client_ledger", "--target-storage-root", str(tmp_path / "vault-cli-bypass"),
                "--allow-operational-target",
            ],
            cwd=backend_dir,
            env=dict(os.environ, SIRIUSOS_ENVIRONMENT="test", SIRIUSOS_BACKUP_ROOT=str(primary.root)),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert cli_proc.returncode == 2

        # Scenario C: Alternate host alias ('localhost') & forged SQL marker without cryptographic registry refused!
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="postgres", user=cluster.admin_user, password=cluster.admin_pw, autocommit=True
        ) as aconn:
            aconn.execute("CREATE DATABASE siriusos_fake_alias ENCODING 'UTF8'")
            sys_id = aconn.execute("SELECT system_identifier::text FROM pg_control_system()").fetchone()[0]
        with psycopg.connect(
            host="localhost", port=cluster.port, dbname="siriusos_fake_alias", user=cluster.admin_user, password=cluster.admin_pw, autocommit=True
        ) as fconn:
            fconn.execute("CREATE SCHEMA _siriusos_recovery")
            fconn.execute(
                "CREATE TABLE _siriusos_recovery.disposable_target_marker ("
                "id INT PRIMARY KEY, marker_format TEXT, recovery_target_id TEXT, "
                "pg_system_identifier TEXT, database_name TEXT, target_environment TEXT, proof_sha256 TEXT)"
            )
            fconn.execute(
                "INSERT INTO _siriusos_recovery.disposable_target_marker VALUES (1, 'siriusos-disposable-target-v1', %s, %s, 'siriusos_fake_alias', 'test', %s)",
                (str(uuid.uuid4()), sys_id, "f" * 64),
            )
        with pytest.raises(BackupPreflightError, match="not present in SiriusOS disposable"):
            restore_backup(
                backup_id=bid,
                dest=primary,
                target_db_migrator=ResolvedDbTarget(
                    host="localhost", port=cluster.port, database="siriusos_fake_alias", user="siriusos_migrator", password=mig_pw, role_kind="test"
                ),
                target_db_app=ResolvedDbTarget(
                    host="localhost", port=cluster.port, database="siriusos_fake_alias", user="siriusos_app", password=app_pw, role_kind="test"
                ),
                target_storage_root=tmp_path / "vault-fake-alias",
                target_environment="test",
                dev_db_cfg=dev_cfg,
                sec_cfg=sec,
                admin_user=cluster.admin_user,
                admin_password=cluster.admin_pw,
                key_spec=key_spec,
                drop_existing_isolated_db=True,
            )

        # Scenario D: Incompatible target / version fails BEFORE creating roles or touching DB!
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="postgres", user=cluster.admin_user, password=cluster.admin_pw
        ) as pconn:
            assert pconn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'siriusos_uncreated_role'").fetchone() is None

        copy_incompat = tmp_path / "bk-incompat"
        shutil.copytree(primary.backups_dir / bid, copy_incompat)
        env_incomp = json.loads((copy_incompat / "envelope.json").read_text(encoding="utf-8"))
        env_incomp["alembicRevision"] = "9999"
        # Corrupt manifest extension requirement isn't altered cleanly without re-encrypting; test incompatible format check first
        env_incomp["formatVersion"] = 99
        (copy_incompat / "envelope.json").write_text(json.dumps(env_incomp), encoding="utf-8")
        with pytest.raises(BackupCompatibilityError):
            preflight_restore(
                backup_dir=copy_incompat,
                target_db=ResolvedDbTarget(
                    host="127.0.0.1", port=cluster.port, database="client_ledger", user="siriusos_uncreated_role", password=mig_pw, role_kind="test"
                ),
                target_storage_root=tmp_path / "vault-incompat",
                dev_db_cfg=dev_cfg,
                sec_cfg=sec,
                key_spec=key_spec,
                dest=primary,
                admin_user=cluster.admin_user,
                admin_password=cluster.admin_pw,
            )
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="postgres", user=cluster.admin_user, password=cluster.admin_pw
        ) as pconn:
            assert pconn.execute("SELECT 1 FROM pg_roles WHERE rolname = 'siriusos_uncreated_role'").fetchone() is None

        # Scenario E: Provision positively verified disposable target DB & confirm drop/re-restore works ONLY there!
        disp_mig = ResolvedDbTarget(
            host="127.0.0.1", port=cluster.port, database="iso_rehearsal", user="siriusos_migrator", password=mig_pw, role_kind="test"
        )
        disp_app = ResolvedDbTarget(
            host="127.0.0.1", port=cluster.port, database="iso_rehearsal", user="siriusos_app", password=app_pw, role_kind="test"
        )
        prov = provision_disposable_recovery_database(
            dest=primary,
            target_db=disp_mig,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            migrator_user="siriusos_migrator",
            migrator_password=mig_pw,
            app_user="siriusos_app",
            app_password=app_pw,
            dev_db_cfg=dev_cfg,
            sec_cfg=sec,
            target_environment="test",
        )
        assert prov["recoveryTargetId"]
        assert disposable_targets_registry_path(primary).is_file()

        # Populate iso_rehearsal with temporary scratch table, then drop & restore cleanly using alias 'localhost' too!
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="iso_rehearsal", user="siriusos_migrator", password=mig_pw, autocommit=True
        ) as dconn:
            dconn.execute("CREATE TABLE public.old_rehearsal_noise (id INT)")
        rest_disp = restore_backup(
            backup_id=bid,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="localhost", port=cluster.port, database="iso_rehearsal", user="siriusos_migrator", password=mig_pw, role_kind="test"
            ),
            target_db_app=disp_app,
            target_storage_root=tmp_path / "vault-disp-ok",
            target_environment="test",
            dev_db_cfg=dev_cfg,
            sec_cfg=sec,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            key_spec=key_spec,
            drop_existing_isolated_db=True,
        )
        assert rest_disp["exactReconciliation"]["ok"] is True

        # Unrelated client_ledger remains untouched!
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="client_ledger", user=cluster.admin_user, password=cluster.admin_pw
        ) as lcheck:
            assert lcheck.execute("SELECT label FROM public.sentinel_records WHERE id = 42").fetchone()[0] == "DO_NOT_OVERWRITE"

        # Scenario F: Overlap with backup repository, git repo, symlink/junction refused!
        repo_root = Path(__file__).resolve().parents[2]
        sym_escape_target = tmp_path / "sym-real-target"
        sym_escape_target.mkdir()
        sym_link = tmp_path / "sym-vault-link"
        try:
            os.symlink(sym_escape_target, sym_link)
            sym_candidates = (primary.root / "inside-backup", repo_root / "forbidden-restore", sym_link)
        except OSError:
            junc = subprocess.run(["cmd", "/c", "mklink", "/J", str(sym_link), str(sym_escape_target)], capture_output=True)
            sym_candidates = (
                (primary.root / "inside-backup", repo_root / "forbidden-restore", sym_link)
                if junc.returncode == 0
                else (primary.root / "inside-backup", repo_root / "forbidden-restore")
            )

        for bad_path in sym_candidates:
            with pytest.raises(BackupError):
                restore_backup(
                    backup_id=bid,
                    dest=primary,
                    target_db_migrator=ResolvedDbTarget(
                        host="127.0.0.1", port=cluster.port, database="iso_bad_path", user="siriusos_migrator", password=mig_pw, role_kind="test"
                    ),
                    target_db_app=disp_app,
                    target_storage_root=bad_path,
                    target_environment="test",
                    dev_db_cfg=dev_cfg,
                    sec_cfg=sec,
                    admin_user=cluster.admin_user,
                    admin_password=cluster.admin_pw,
                    key_spec=key_spec,
                    create_target_db=True,
                )

        # Scenario G: Interrupted restoration leaves partial DB blocked from silent reuse & preserves unrelated DBs
        int_vault = tmp_path / "vault-interrupted-g"
        with pytest.raises(RuntimeError, match="interrupted_restore_g"):
            restore_backup(
                backup_id=bid,
                dest=primary,
                target_db_migrator=ResolvedDbTarget(
                    host="127.0.0.1", port=cluster.port, database="iso_int_g", user="siriusos_migrator", password=mig_pw, role_kind="test"
                ),
                target_db_app=disp_app,
                target_storage_root=int_vault,
                target_environment="test",
                dev_db_cfg=dev_cfg,
                sec_cfg=sec,
                admin_user=cluster.admin_user,
                admin_password=cluster.admin_pw,
                key_spec=key_spec,
                create_target_db=True,
                test_fault_hook=lambda s: (_ for _ in ()).throw(RuntimeError("interrupted_restore_g")) if s == "during_object_restore" else None,
            )
        # Retrying without fresh clean target DB fails closed on occupied DB!
        with pytest.raises(BackupPreflightError, match="occupied database"):
            restore_backup(
                backup_id=bid,
                dest=primary,
                target_db_migrator=ResolvedDbTarget(
                    host="127.0.0.1", port=cluster.port, database="iso_int_g", user="siriusos_migrator", password=mig_pw, role_kind="test"
                ),
                target_db_app=disp_app,
                target_storage_root=tmp_path / "vault-int-retry-clean",
                target_environment="test",
                dev_db_cfg=dev_cfg,
                sec_cfg=sec,
                admin_user=cluster.admin_user,
                admin_password=cluster.admin_pw,
                key_spec=key_spec,
                create_target_db=False,
                drop_existing_isolated_db=False,
            )
    finally:
        cluster.stop(destroy_data=True)
