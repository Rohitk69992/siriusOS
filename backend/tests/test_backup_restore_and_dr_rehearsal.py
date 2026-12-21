"""Phase 2.7 isolated restoration, preflight protection, schema compatibility, reconciliation, selective export, and full E2E disaster recovery rehearsal."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import sys
import time
import uuid
import zipfile
import io

from argon2 import PasswordHasher
import httpx
import psycopg
from psycopg import sql
import pytest
from sqlalchemy import text

from app.core.config import AppSecuritySettings, DatabaseSettings, ResolvedDbTarget
from app.database.session import create_postgres_engine, dispose_engine
from app.domains.backup.catalog import load_catalog
from app.domains.backup.crypto import generate_key_file, load_key_from_file
from app.domains.backup.destinations import init_backup_destination, resolve_pg_binaries
from app.domains.backup.engine import create_backup, transfer_to_secondary, verify_backup_set
from app.domains.backup.exceptions import (
    BackupCompatibilityError,
    BackupIntegrityError,
    BackupPreflightError,
    BackupReconciliationError,
    BackupRestoreError,
)
from app.domains.backup.inventory import collect_recovery_inventory, collect_schema_and_roles, reconcile_restored_database
from app.domains.backup.restore import restore_backup, selective_export
from app.domains.storage import Storage
from app.main import create_app
from tests.test_backup_engine_and_recovery import seed_rich_synthetic_workspace


class _DisposablePgCluster:
    """Self-contained ephemeral PostgreSQL 18 cluster in tmp_path (zero impact on dev 5435 or test 5436)."""

    def __init__(self, root: Path, *, migrator_pw: str, app_pw: str) -> None:
        self.root = root
        self.data = root / "pgdata"
        self.migrator_pw = migrator_pw
        self.app_pw = app_pw
        self.admin_user = "dr_bootstrap"
        self.admin_pw = secrets.token_hex(24)
        self.bins = resolve_pg_binaries(require_cluster_tools=True)
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = int(s.getsockname()[1])
        self.proc: subprocess.Popen[bytes] | None = None

    def start(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        pwfile = self.root / ".initdb.pw"
        pwfile.write_text(self.admin_pw, encoding="ascii")
        try:
            subprocess.run(
                [
                    str(self.bins.initdb),
                    "-D",
                    str(self.data),
                    "-U",
                    self.admin_user,
                    "-A",
                    "scram-sha-256",
                    "--pwfile",
                    str(pwfile),
                    "--encoding=UTF8",
                    "--locale=C",
                ],
                capture_output=True,
                check=True,
                timeout=60,
            )
        finally:
            pwfile.unlink(missing_ok=True)

        (self.data / "postgresql.conf").write_text(
            (self.data / "postgresql.conf").read_text(encoding="utf-8")
            + f"\nlisten_addresses = '127.0.0.1'\nport = {self.port}\ntimezone = 'UTC'\n",
            encoding="utf-8",
        )
        pg_bin_dir = self.bins.pg_dump.parent
        postgres_exe = pg_bin_dir / ("postgres.exe" if os.name == "nt" else "postgres")
        self.proc = subprocess.Popen(
            [str(postgres_exe), "-D", str(self.data), "-h", "127.0.0.1", "-p", str(self.port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            if self.proc.poll() is not None:
                raise RuntimeError("Disposable PostgreSQL server exited prematurely.")
            try:
                with psycopg.connect(
                    host="127.0.0.1",
                    port=self.port,
                    dbname="postgres",
                    user=self.admin_user,
                    password=self.admin_pw,
                    connect_timeout=2,
                ) as conn:
                    conn.autocommit = True
                    conn.execute(
                        sql.SQL(
                            "CREATE ROLE siriusos_migrator WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
                        ).format(sql.Literal(self.migrator_pw))
                    )
                    conn.execute(
                        sql.SQL(
                            "CREATE ROLE siriusos_app WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE"
                        ).format(sql.Literal(self.app_pw))
                    )
                    return
            except psycopg.OperationalError:
                time.sleep(0.1)
        raise RuntimeError("Timed out waiting for disposable PostgreSQL startup.")

    def create_sirius_db(self, dbname: str = "siriusos_iso") -> None:
        with psycopg.connect(
            host="127.0.0.1",
            port=self.port,
            dbname="postgres",
            user=self.admin_user,
            password=self.admin_pw,
            autocommit=True,
        ) as conn:
            conn.execute(
                sql.SQL("CREATE DATABASE {} OWNER siriusos_migrator ENCODING 'UTF8'").format(
                    sql.Identifier(dbname)
                )
            )
        with psycopg.connect(
            host="127.0.0.1",
            port=self.port,
            dbname=dbname,
            user=self.admin_user,
            password=self.admin_pw,
            autocommit=True,
        ) as conn:
            conn.execute("ALTER SCHEMA public OWNER TO siriusos_migrator")
            conn.execute("GRANT USAGE ON SCHEMA public TO siriusos_app")
            conn.execute(
                "ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public "
                "GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO siriusos_app"
            )
            conn.execute(
                "ALTER DEFAULT PRIVILEGES FOR ROLE siriusos_migrator IN SCHEMA public "
                "GRANT USAGE, SELECT ON SEQUENCES TO siriusos_app"
            )

    def run_alembic(self, dbname: str, *args: str) -> None:
        backend_dir = Path(__file__).resolve().parents[1]
        env = dict(
            os.environ,
            SIRIUSOS_USE_TEST_DB="1",
            SIRIUSOS_TEST_DB_HOST="127.0.0.1",
            SIRIUSOS_TEST_DB_PORT=str(self.port),
            SIRIUSOS_TEST_DB_NAME=dbname,
            SIRIUSOS_TEST_DB_MIGRATION_USER="siriusos_migrator",
            SIRIUSOS_TEST_DB_MIGRATION_PASSWORD=self.migrator_pw,
            SIRIUSOS_TEST_DB_APP_USER="siriusos_app",
            SIRIUSOS_TEST_DB_APP_PASSWORD=self.app_pw,
        )
        subprocess.run(
            [sys.executable, "-m", "alembic", "-x", "target=test", *args],
            cwd=backend_dir,
            env=env,
            capture_output=True,
            check=True,
            timeout=90,
        )

    def restart(self) -> None:
        self.stop(destroy_data=False)
        postgres_exe = self.bins.pg_dump.parent / ("postgres.exe" if os.name == "nt" else "postgres")
        self.proc = subprocess.Popen(
            [str(postgres_exe), "-D", str(self.data), "-h", "127.0.0.1", "-p", str(self.port)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(100):
            try:
                with psycopg.connect(
                    host="127.0.0.1",
                    port=self.port,
                    dbname="postgres",
                    user=self.admin_user,
                    password=self.admin_pw,
                    connect_timeout=2,
                ):
                    return
            except psycopg.OperationalError:
                time.sleep(0.1)
        raise RuntimeError("Disposable PostgreSQL failed to restart.")

    def stop(self, *, destroy_data: bool = True) -> None:
        if self.proc is not None and self.proc.poll() is None:
            subprocess.run(
                [str(self.bins.pg_ctl), "-D", str(self.data), "stop", "-m", "fast", "-w"],
                capture_output=True,
                timeout=45,
            )
            self.proc.wait(timeout=15)
        if destroy_data and self.data.exists():
            shutil.rmtree(self.data, ignore_errors=True)


@pytest.mark.anyio
async def test_full_end_to_end_disaster_recovery_rehearsal(tmp_path: Path) -> None:
    """Section 33 genuine end-to-end DR drill across two independent disposable PostgreSQL 18 clusters."""
    orig_mig_pw = secrets.token_urlsafe(24)
    orig_app_pw = secrets.token_urlsafe(24)
    orig_cluster = _DisposablePgCluster(tmp_path / "orig-cluster", migrator_pw=orig_mig_pw, app_pw=orig_app_pw)
    orig_cluster.start()

    repl_mig_pw = secrets.token_urlsafe(24)
    repl_app_pw = secrets.token_urlsafe(24)
    repl_cluster = _DisposablePgCluster(tmp_path / "repl-cluster", migrator_pw=repl_mig_pw, app_pw=repl_app_pw)

    try:
        orig_cluster.create_sirius_db("siriusos_orig")
        orig_cluster.run_alembic("siriusos_orig", "upgrade", "head")

        orig_db_cfg = DatabaseSettings(
            test_db_host="127.0.0.1",
            test_db_port=orig_cluster.port,
            test_db_name="siriusos_orig",
            test_db_migration_user="siriusos_migrator",
            test_db_migration_password=orig_mig_pw,
            test_db_app_user="siriusos_app",
            test_db_app_password=orig_app_pw,
        )
        orig_vault = tmp_path / "orig-vault"
        orig_app_engine = create_postgres_engine(orig_db_cfg, use_app_role=True, use_test_db=True)
        owner_pw = "Genuine-Synthetic-DR-Passphrase-2026!"
        try:
            seeded = await seed_rich_synthetic_workspace(orig_app_engine, orig_db_cfg, orig_vault, owner_pw)
        finally:
            dispose_engine(orig_app_engine)

        orig_sec = AppSecuritySettings(environment="test", storage_root=orig_vault)
        orig_store = Storage(orig_sec)

        # Initialize primary & secondary backup destinations + keyfile outside repository
        primary_bk = init_backup_destination(tmp_path / "bk-primary", role="primary", environment="test", cfg=orig_sec)
        secondary_bk = init_backup_destination(tmp_path / "bk-secondary", role="secondary", environment="test", cfg=orig_sec)
        key_path = tmp_path / "offline-key" / "recovery.bkey"
        generate_key_file(key_path)
        key_spec = load_key_from_file(key_path)

        # Create encrypted backup + verify + transfer to secondary + verify secondary
        orig_mig_target = orig_db_cfg.resolve_target(use_app_role=False, use_test_db=True)
        bk_res = create_backup(
            db_target=orig_mig_target,
            store=orig_store,
            dest=primary_bk,
            sec_cfg=orig_sec,
            key_spec=key_spec,
            require_encryption=True,
            backup_type="manual",
            pinned=True,
        )
        bid = bk_res["backupId"]
        transfer_to_secondary(
            backup_id=bid,
            primary=primary_bk,
            secondary=secondary_bk,
            key_spec=key_spec,
            require_encrypted=True,
        )
        assert verify_backup_set(secondary_bk.backups_dir / bid, key_spec=key_spec)["ok"] is True

        # Simulate total loss of original device database & vault
        orig_cluster.stop(destroy_data=True)
        shutil.rmtree(orig_vault)
        assert not orig_vault.exists()

        # Reconstruct fresh replacement PostgreSQL 18 cluster & vault from secondary backup copy!
        repl_cluster.start()
        repl_vault = tmp_path / "repl-vault"
        repl_mig_target = ResolvedDbTarget(
            host="127.0.0.1",
            port=repl_cluster.port,
            database="siriusos_restored",
            user="siriusos_migrator",
            password=repl_mig_pw,
            role_kind="test-migrator",
        )
        repl_app_target = ResolvedDbTarget(
            host="127.0.0.1",
            port=repl_cluster.port,
            database="siriusos_restored",
            user="siriusos_app",
            password=repl_app_pw,
            role_kind="test-app",
        )

        restore_report = restore_backup(
            backup_id=bid,
            dest=secondary_bk,
            target_db_migrator=repl_mig_target,
            target_db_app=repl_app_target,
            target_storage_root=repl_vault,
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=AppSecuritySettings(environment="test"),
            admin_user=repl_cluster.admin_user,
            admin_password=repl_cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
            revoke_restored_sessions=True,
            verify_app_smoke=True,
            smoke_owner_password=owner_pw,
            stale_session_cookie=str(seeded["sessionCookie"]),
        )
        assert restore_report["ok"] is True
        assert restore_report["exactReconciliation"]["verifiedTables"] == 57
        assert restore_report["securityNormalization"]["revokedSessions"] >= 1
        assert restore_report["appSmoke"]["staleSessionRejected"] is True
        assert restore_report["appSmoke"]["ownerUnlocked"] is True
        assert restore_report["appSmoke"]["attachmentReadbackVerified"] is True
        assert load_catalog(secondary_bk)["backups"][0]["restoreVerified"] is True

        # Verify least-privilege app role, math markup, custom DB values, duplicate attachments & trashed attachment
        repl_db_cfg = DatabaseSettings(
            test_db_host="127.0.0.1",
            test_db_port=repl_cluster.port,
            test_db_name="siriusos_restored",
            test_db_migration_user="siriusos_migrator",
            test_db_migration_password=repl_mig_pw,
            test_db_app_user="siriusos_app",
            test_db_app_password=repl_app_pw,
        )
        repl_sec = AppSecuritySettings(environment="test", storage_root=repl_vault)
        repl_engine = create_postgres_engine(repl_db_cfg, use_app_role=True, use_test_db=True)
        try:
            with repl_engine.connect() as conn:
                assert not conn.execute(text("SELECT has_schema_privilege('siriusos_app', 'public', 'CREATE')")).scalar_one()

            # Restart PostgreSQL & app and verify persistence + domain readback + post-recovery backup creation
            repl_cluster.restart()
            dispose_engine(repl_engine)
            repl_engine = create_postgres_engine(repl_db_cfg, use_app_role=True, use_test_db=True)

            app = create_app(db_settings=repl_db_cfg, security_settings=repl_sec, engine=repl_engine)
            app.state.storage = Storage(repl_sec)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
                csrf = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
                login = await client.post(
                    "/api/v1/auth/unlock",
                    json={"password": owner_pw},
                    headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": csrf},
                )
                assert login.status_code == 200
                note_data = (await client.get(f"/api/v1/notes/{seeded['noteId']}")).raise_for_status().json()
                assert note_data["contentHtml"] == seeded["noteMathHtml"]
                assert len(note_data["revisions"]) == 1

                db_data = (await client.get(f"/api/v1/databases/{seeded['customDbId']}")).raise_for_status().json()
                assert len(db_data["records"]) == 1
                vals = db_data["records"][0]["values"]
                assert vals["p_rto"] == 1.5 and vals["p_ok"] is True and vals["p_ref"] == seeded["noteId"]

                # Both duplicate logical attachments read identical verified bytes
                b1 = (await client.get(f"/api/v1/attachments/{seeded['att1Id']}/content")).raise_for_status().content
                b2 = (await client.get(f"/api/v1/attachments/{seeded['att2DupId']}/content")).raise_for_status().content
                assert b1 == b2 == seeded["pdfABytes"]

                # Trashed attachment still visible in Trash and restorable from preserved bytes
                trash_items = (await client.get("/api/v1/trash")).raise_for_status().json()["items"]
                assert any(it["id"] == seeded["attTrashId"] for it in trash_items)

            # Verify creating a new backup works on the restored environment!
            post_bk_dest = init_backup_destination(
                tmp_path / "bk-post-recovery", role="primary", environment="test", cfg=repl_sec
            )
            post_bk = create_backup(
                db_target=repl_mig_target,
                store=Storage(repl_sec),
                dest=post_bk_dest,
                sec_cfg=repl_sec,
                key_spec=key_spec,
                require_encryption=True,
            )
            assert verify_backup_set(post_bk_dest.backups_dir / post_bk["backupId"], key_spec=key_spec)["ok"] is True
        finally:
            dispose_engine(repl_engine)
    finally:
        orig_cluster.stop(destroy_data=True)
        repl_cluster.stop(destroy_data=True)


def test_restore_preflight_protects_dev_occupied_and_corrupted_targets(
    clean_test_db: None,
    migrator_engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    vault = tmp_path / "vault"
    sec = AppSecuritySettings(environment="test", storage_root=vault)
    store = Storage(sec)
    db_target = test_settings.resolve_target(use_app_role=False, use_test_db=True)
    primary = init_backup_destination(tmp_path / "bk-primary", role="primary", environment="test", cfg=sec)
    key_path = tmp_path / "key.bkey"
    generate_key_file(key_path)
    key_spec = load_key_from_file(key_path)

    res = create_backup(
        db_target=db_target,
        store=store,
        dest=primary,
        sec_cfg=sec,
        key_spec=key_spec,
        require_encryption=True,
    )
    bid = res["backupId"]

    # 1. Refuses operational dev target (port 5435 / siriusos)
    dev_cfg = DatabaseSettings(db_migration_password="placeholder-unused", db_app_password="placeholder-unused")
    dev_target = ResolvedDbTarget(
        host="127.0.0.1", port=5435, database="siriusos", user="siriusos_migrator", password="x", role_kind="migrator"
    )
    with pytest.raises(BackupPreflightError, match="development database"):
        restore_backup(
            backup_id=bid,
            dest=primary,
            target_db_migrator=dev_target,
            target_db_app=dev_target,
            target_storage_root=tmp_path / "iso-vault-1",
            target_environment="test",
            dev_db_cfg=dev_cfg,
            sec_cfg=sec,
            key_spec=key_spec,
        )

    # 2. Refuses active storage root
    with pytest.raises(BackupPreflightError, match="active operational storage"):
        restore_backup(
            backup_id=bid,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1", port=5436, database="iso_tmp", user="siriusos_migrator", password="x", role_kind="test"
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1", port=5436, database="iso_tmp", user="siriusos_app", password="x", role_kind="test"
            ),
            target_storage_root=vault,
            target_environment="test",
            dev_db_cfg=dev_cfg,
            sec_cfg=sec,
            key_spec=key_spec,
        )

    # 3. Refuses occupied target database (siriusos_test already has 57 tables)
    app_target = test_settings.resolve_target(use_app_role=True, use_test_db=True)
    with pytest.raises(BackupPreflightError, match="occupied database"):
        restore_backup(
            backup_id=bid,
            dest=primary,
            target_db_migrator=db_target,
            target_db_app=app_target,
            target_storage_root=tmp_path / "iso-vault-2",
            target_environment="test",
            dev_db_cfg=dev_cfg,
            sec_cfg=sec,
            key_spec=key_spec,
            create_target_db=False,
        )

    # 4. Refuses non-empty target storage directory
    nonempty_vault = tmp_path / "nonempty-vault"
    nonempty_vault.mkdir()
    (nonempty_vault / "existing.txt").write_text("do not overwrite", encoding="utf-8")
    with pytest.raises(BackupPreflightError, match="non-empty target storage"):
        restore_backup(
            backup_id=bid,
            dest=primary,
            target_db_migrator=ResolvedDbTarget(
                host="127.0.0.1", port=5436, database="iso_empty_check", user="siriusos_migrator", password="x", role_kind="test"
            ),
            target_db_app=ResolvedDbTarget(
                host="127.0.0.1", port=5436, database="iso_empty_check", user="siriusos_app", password="x", role_kind="test"
            ),
            target_storage_root=nonempty_vault,
            target_environment="test",
            dev_db_cfg=dev_cfg,
            sec_cfg=sec,
            key_spec=key_spec,
        )


def test_historical_0004_restore_and_selective_recovery_and_reconciliation_mismatch(tmp_path: Path) -> None:
    """Verify historical 0004 -> 0006 compatibility, selective record export, and reconciliation tampering checks."""
    mig_pw = secrets.token_urlsafe(24)
    app_pw = secrets.token_urlsafe(24)
    cluster = _DisposablePgCluster(tmp_path / "hist-cluster", migrator_pw=mig_pw, app_pw=app_pw)
    cluster.start()
    try:
        # 1. Create historical 0004 DB with owner + session + attachment metadata
        cluster.create_sirius_db("hist_0004")
        cluster.run_alembic("hist_0004", "upgrade", "0004")
        hist_pw = "Historical-Owner-0004-Passphrase!"
        hashed = PasswordHasher().hash(hist_pw)
        hist_vault = tmp_path / "hist-vault"
        hist_sec = AppSecuritySettings(environment="test", storage_root=hist_vault)
        hist_store = Storage(hist_sec)

        raw_txt = b"Historical 0004 note payload"
        sha = hashlib.sha256(raw_txt).hexdigest()
        obj_path = hist_store.path(sha, create=True)
        obj_path.write_bytes(raw_txt)

        note_uuid = uuid.uuid4()
        att_uuid = uuid.uuid4()
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="hist_0004", user="siriusos_app", password=app_pw
        ) as conn:
            owner_id = conn.execute(
                "INSERT INTO owners (username, password_hash) VALUES ('owner', %s) RETURNING id",
                (hashed,),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO owner_sessions (owner_id, token_hash, csrf_nonce, expires_at) VALUES (%s, %s, %s, now()+interval '1 day')",
                (owner_id, secrets.token_hex(32), secrets.token_hex(24)),
            )
            conn.execute("INSERT INTO workspace_entities (id, entity_type) VALUES (%s, 'note')", (note_uuid,))
            conn.execute(
                "INSERT INTO notes (id, title, content_html, plain_text) VALUES (%s, 'Archive Note', '<p>Keep me</p>', 'Keep me')",
                (note_uuid,),
            )
            conn.execute(
                "INSERT INTO workspace_entities (id, entity_type) VALUES (%s, 'attachment')", (att_uuid,)
            )
            fobj_id = conn.execute(
                "INSERT INTO file_objects (content_hash, byte_size, mime_type, storage_key, upload_status) "
                "VALUES (%s, %s, 'text/plain', %s, 'ready') RETURNING id",
                (sha, len(raw_txt), f"objects/{sha[:2]}/{sha[2:4]}/{sha}"),
            ).fetchone()[0]
            conn.execute(
                "INSERT INTO attachments (id, file_object_id, name, original_name, mime_type, size_bytes, file_kind, content_hash) "
                "VALUES (%s, %s, 'hist.txt', 'hist.txt', 'text/plain', %s, 'text', %s)",
                (att_uuid, fobj_id, len(raw_txt), sha),
            )
            conn.commit()

        # Verify pg_dump -Fc capture + restore at 0004 via pg_dump/pg_restore + upgrade to 0006
        bins = resolve_pg_binaries()
        dump_0004 = tmp_path / "hist-0004.dump"
        subprocess.run(
            [str(bins.pg_dump), "-h", "127.0.0.1", "-p", str(cluster.port), "-U", "siriusos_migrator", "-d", "hist_0004", "-Fc", "-f", str(dump_0004)],
            env=dict(os.environ, PGPASSWORD=mig_pw),
            capture_output=True,
            check=True,
        )
        cluster.create_sirius_db("hist_0004_restored")
        subprocess.run(
            [str(bins.pg_restore), "--exit-on-error", "--single-transaction", "--no-owner", "--no-privileges", "-h", "127.0.0.1", "-p", str(cluster.port), "-U", "siriusos_migrator", "-d", "hist_0004_restored", str(dump_0004)],
            env=dict(os.environ, PGPASSWORD=mig_pw),
            capture_output=True,
            check=True,
        )
        with psycopg.connect(
            host="127.0.0.1", port=cluster.port, dbname="hist_0004_restored", user="siriusos_migrator", password=mig_pw
        ) as conn:
            assert conn.execute("SELECT version_num FROM alembic_version").fetchone()[0] == "0004"
        cluster.run_alembic("hist_0004_restored", "upgrade", "head")
        cluster.run_alembic("hist_0004_restored", "check")

        # Now take an encrypted 0006 backup of hist_0004_restored & test selective export + reconciliation tampering
        dest = init_backup_destination(tmp_path / "hist-bk", role="primary", environment="test", cfg=hist_sec)
        key_path = tmp_path / "hist.bkey"
        generate_key_file(key_path)
        key_spec = load_key_from_file(key_path)

        mig_0006 = ResolvedDbTarget(
            host="127.0.0.1", port=cluster.port, database="hist_0004_restored", user="siriusos_migrator", password=mig_pw, role_kind="test-migrator"
        )
        app_0006 = ResolvedDbTarget(
            host="127.0.0.1", port=cluster.port, database="hist_0004_restored", user="siriusos_app", password=app_pw, role_kind="test-app"
        )
        bk = create_backup(
            db_target=mig_0006,
            store=hist_store,
            dest=dest,
            sec_cfg=hist_sec,
            key_spec=key_spec,
            require_encryption=True,
        )
        bid = bk["backupId"]

        # Selective recovery of note & attachment
        sel_note_dir = tmp_path / "sel-note"
        sel_note = selective_export(
            backup_id=bid,
            dest=dest,
            entity_type="note",
            entity_id=note_uuid,
            out_dir=sel_note_dir,
            admin_host="127.0.0.1",
            admin_port=cluster.port,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            migrator_user="siriusos_migrator",
            migrator_password=mig_pw,
            app_user="siriusos_app",
            app_password=app_pw,
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=hist_sec,
            key_spec=key_spec,
        )
        assert sel_note["ok"] is True
        sel_note_doc = json.loads((sel_note_dir / "selective-record.json").read_text(encoding="utf-8"))
        assert sel_note_doc["record"]["title"] == "Archive Note"

        sel_att_dir = tmp_path / "sel-att"
        sel_att = selective_export(
            backup_id=bid,
            dest=dest,
            entity_type="attachment",
            entity_id=att_uuid,
            out_dir=sel_att_dir,
            admin_host="127.0.0.1",
            admin_port=cluster.port,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            migrator_user="siriusos_migrator",
            migrator_password=mig_pw,
            app_user="siriusos_app",
            app_password=app_pw,
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=hist_sec,
            key_spec=key_spec,
        )
        assert sel_att["exportedFiles"] == 1
        assert (sel_att_dir / "files" / sha).read_bytes() == raw_txt

        # Test interrupted object restoration fails cleanly
        with pytest.raises(RuntimeError, match="injected restore interruption"):
            def _fail_obj(stage: str) -> None:
                if stage == "during_object_restore":
                    raise RuntimeError("injected restore interruption")

            restore_backup(
                backup_id=bid,
                dest=dest,
                target_db_migrator=ResolvedDbTarget(
                    host="127.0.0.1", port=cluster.port, database="iso_int", user="siriusos_migrator", password=mig_pw, role_kind="test-migrator"
                ),
                target_db_app=ResolvedDbTarget(
                    host="127.0.0.1", port=cluster.port, database="iso_int", user="siriusos_app", password=app_pw, role_kind="test-app"
                ),
                target_storage_root=tmp_path / "iso-int-vault",
                target_environment="test",
                dev_db_cfg=DatabaseSettings(),
                sec_cfg=hist_sec,
                admin_user=cluster.admin_user,
                admin_password=cluster.admin_pw,
                key_spec=key_spec,
                create_target_db=True,
                test_fault_hook=_fail_obj,
            )

        # Test reconciliation failure detection when restored row is missing/modified
        ver = verify_backup_set(dest.backups_dir / bid, key_spec=key_spec)
        expected_schema = ver["metadata"]["metadata/schema.json"]
        expected_inv = ver["metadata"]["metadata/recovery-inventory.json"]
        engine_check = create_postgres_engine(
            DatabaseSettings(
                test_db_host="127.0.0.1",
                test_db_port=cluster.port,
                test_db_name="hist_0004_restored",
                test_db_migration_user="siriusos_migrator",
                test_db_migration_password=mig_pw,
                test_db_app_user="siriusos_app",
                test_db_app_password=app_pw,
            ),
            use_app_role=True,
            use_test_db=True,
        )
        try:
            with engine_check.begin() as conn:
                conn.execute(text("UPDATE public.notes SET title = 'Silently Altered' WHERE id = :id"), {"id": note_uuid})
                with pytest.raises(BackupReconciliationError, match="Table notes mismatch"):
                    reconcile_restored_database(
                        conn,
                        expected_schema=expected_schema,
                        expected_inventory=expected_inv,
                        allow_normalized_auth_delta=False,
                    )
        finally:
            dispose_engine(engine_check)
    finally:
        cluster.stop(destroy_data=True)


@pytest.mark.anyio
async def test_zip_attachment_encrypted_backup_and_isolated_restore_recovery(
    clean_test_db: None,
    app_engine,
    test_settings: DatabaseSettings,
    tmp_path: Path,
) -> None:
    from app.auth.password import Argon2PasswordService
    from app.auth.service import initialize_owner
    from app.database.session import create_session_factory
    from app.models.library import Attachment, FileObject

    src_vault = tmp_path / "src-vault"
    backup_root = tmp_path / "backups"
    key_file = tmp_path / "keys" / "backup.bkey"
    rec_vault = tmp_path / "restored-vault"

    sec = AppSecuritySettings(
        environment="test",
        storage_root=src_vault,
        backup_root=backup_root,
        backup_key_file=key_file,
    )
    owner_pw = "Synthetic-Zip-Backup-Pass-2026!"
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    store = app.state.storage = Storage(sec)
    initialize_owner(
        create_session_factory(app_engine),
        username="owner",
        display_name="Zip Backup Owner",
        password=owner_pw,
        confirm_password=owner_pw,
        password_service=Argon2PasswordService(),
        settings=sec,
    )

    zbuf = io.BytesIO()
    with zipfile.ZipFile(zbuf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("archive/data.txt", b"Synthetic zip recovery payload" * 10)
    zip_bytes = zbuf.getvalue()
    zip_sha = hashlib.sha256(zip_bytes).hexdigest()

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1") as client:
        pre = (await client.get("/api/v1/auth/csrf")).json()["csrf_token"]
        unlock = await client.post(
            "/api/v1/auth/unlock",
            json={"password": owner_pw},
            headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": pre},
        )
        assert unlock.status_code == 200
        hdrs = {"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": unlock.json()["csrf_token"]}
        up = await client.post(
            "/api/v1/attachments/upload",
            files={"file": ("recover-me.zip", zip_bytes, "application/x-zip-compressed")},
            headers=hdrs,
        )
        assert up.status_code == 201
        att = up.json()
        assert att["contentHash"] == zip_sha and att["fileKind"] == "other"
        assert att["mimeType"] == "application/x-zip-compressed"

    generate_key_file(key_file)
    key_spec = load_key_from_file(key_file)
    dest = init_backup_destination(backup_root, role="primary", environment="test", cfg=sec)
    bkp = create_backup(
        db_target=test_settings.resolve_target(use_app_role=False, use_test_db=True),
        store=store,
        dest=dest,
        sec_cfg=sec,
        key_spec=key_spec,
        backup_type="manual",
        pinned=True,
    )
    assert verify_backup_set(dest.backups_dir / bkp["backupId"], key_spec=key_spec)["ok"] is True

    mig_pw = secrets.token_urlsafe(24)
    app_pw = secrets.token_urlsafe(24)
    cluster = _DisposablePgCluster(tmp_path / "zip-pg", migrator_pw=mig_pw, app_pw=app_pw)
    cluster.start()
    try:
        target_mig = ResolvedDbTarget(
            host="127.0.0.1",
            port=cluster.port,
            database="zip_restored",
            user="siriusos_migrator",
            password=mig_pw,
            role_kind="test-migrator",
        )
        target_app = ResolvedDbTarget(
            host="127.0.0.1",
            port=cluster.port,
            database="zip_restored",
            user="siriusos_app",
            password=app_pw,
            role_kind="test-app",
        )
        res = restore_backup(
            backup_id=bkp["backupId"],
            dest=dest,
            target_db_migrator=target_mig,
            target_db_app=target_app,
            target_storage_root=rec_vault,
            target_environment="test",
            dev_db_cfg=DatabaseSettings(),
            sec_cfg=sec,
            admin_user=cluster.admin_user,
            admin_password=cluster.admin_pw,
            key_spec=key_spec,
            create_target_db=True,
            verify_app_smoke=True,
        )
        assert res["ok"] is True

        rec_db = DatabaseSettings(
            test_db_host="127.0.0.1",
            test_db_port=cluster.port,
            test_db_name="zip_restored",
            test_db_migration_user="siriusos_migrator",
            test_db_migration_password=mig_pw,
            test_db_app_user="siriusos_app",
            test_db_app_password=app_pw,
        )
        rec_sec = AppSecuritySettings(environment="test", storage_root=rec_vault)
        rec_engine = create_postgres_engine(rec_db, use_app_role=True, use_test_db=True)
        try:
            rec_store = Storage(rec_sec)
            with rec_engine.connect() as conn:
                row = conn.execute(
                    text(
                        "SELECT a.file_kind, a.mime_type, f.content_hash, f.byte_size "
                        "FROM attachments a JOIN file_objects f ON a.file_object_id = f.id WHERE a.id = :id"
                    ),
                    {"id": uuid.UUID(att["id"])},
                ).one()
                assert tuple(row) == ("other", "application/x-zip-compressed", zip_sha, len(zip_bytes))
            rec_app = create_app(db_settings=rec_db, security_settings=rec_sec, engine=rec_engine)
            rec_app.state.storage = rec_store
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=rec_app), base_url="http://127.0.0.1"
            ) as rec_client:
                pre2 = (await rec_client.get("/api/v1/auth/csrf")).json()["csrf_token"]
                un2 = await rec_client.post(
                    "/api/v1/auth/unlock",
                    json={"password": owner_pw},
                    headers={"Origin": "http://127.0.0.1:5173", "X-CSRF-Token": pre2},
                )
                assert un2.status_code == 200
                dl = await rec_client.get(f"/api/v1/attachments/{att['id']}/download")
                assert dl.status_code == 200 and dl.content == zip_bytes
                assert dl.headers["content-type"].startswith("application/x-zip-compressed")
                assert dl.headers["content-disposition"].startswith("attachment; filename=")
        finally:
            dispose_engine(rec_engine)
    finally:
        cluster.stop(destroy_data=True)
