"""Synthetic browser archive + encrypted, restored baseline + reviewed publication."""
from dataclasses import replace
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
import httpx
from types import SimpleNamespace

import pytest
from sqlalchemy import text

from app.auth.password import Argon2PasswordService
from app.auth.service import initialize_owner
from app.cli import personal_migration as migration
from app.cli.migration_archive import ArchiveError, read_verified_archive
from app.core.config import AppSecuritySettings, DatabaseSettings, ResolvedDbTarget
from app.domains.backup.crypto import generate_key_file, load_key_from_file
from app.domains.backup.destinations import init_backup_destination
from app.domains.backup.engine import create_backup
from app.domains.backup.restore import restore_backup
from app.domains.storage import Storage
from tests.test_backup_restore_and_dr_rehearsal import _DisposablePgCluster
from tests.test_migration_source import mixed_source


def browser(mode, vault, pw, snapshot, replacement=None, phase="original"):
    backend = Path(__file__).resolve().parents[1]
    env = dict(os.environ, SIRIUSOS_WORKSPACE_MODE=mode, SIRIUSOS_APPROVED_SNAPSHOT=snapshot,
               SIRIUSOS_STORAGE_ROOT=str(vault), SIRIUSOS_USE_TEST_DB="1", SIRIUSOS_ENVIRONMENT="test",
               SIRIUSOS_ALLOWED_ORIGINS=json.dumps(["http://127.0.0.1:4175"]))
    if replacement:
        env.update(SIRIUSOS_TEST_DB_HOST=replacement.host, SIRIUSOS_TEST_DB_PORT=str(replacement.port),
                   SIRIUSOS_TEST_DB_NAME=replacement.database, SIRIUSOS_TEST_DB_APP_PASSWORD=replacement.password,
                   SIRIUSOS_RECOVERY_STAGE=phase)
    proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--host",
                             "127.0.0.1", "--port", "8417", "--no-access-log"], cwd=backend, env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(150):
            assert proc.poll() is None, "isolated authority service stopped"
            try:
                if httpx.get("http://127.0.0.1:8417/api/v1/health", trust_env=False).is_success:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.2)
        else:
            pytest.fail("isolated service not ready")
        result = subprocess.run(["node", "tests/migration-authority.mjs"], cwd=backend.parent,
                                env=dict(env, SIRIUSOS_E2E_BACKEND="1", SIRIUSOS_SYNTHETIC_OWNER=pw),
                                capture_output=True, timeout=125)
        if result.returncode:
            import re
            line = re.findall(rb"migration-authority.mjs:(\d+)", result.stderr)
            pytest.fail(f"Chromium readback stopped in {mode}, lines {line}")
    finally:
        proc.terminate()
        proc.wait(timeout=20)


def test_reviewed_publication(clean_test_db, tmp_path, test_settings, app_engine,
                              app_session_factory, monkeypatch, capsys):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    if os.name == "nt":
        # Apply only to this new, empty test directory.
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
        acl = subprocess.run(["powershell","-NoProfile","-NonInteractive","-Command",cmd],
                       env=dict(os.environ, TEST_PRIVATE_ROOT=str(root)), capture_output=True)
        if acl.returncode:
            import re
            pytest.fail("ACL failure " + str(re.findall(rb"FullyQualifiedErrorId : ([a-zA-Z0-9,.]+)", acl.stderr)))
    migration.private(root)
    (root / "fixture.json").write_text(json.dumps(mixed_source()), encoding="utf8")
    subprocess.run(["node", "tests/migration-source.mjs"], cwd=Path(__file__).resolve().parents[2],
                   env=dict(os.environ, SIRIUSOS_MIGRATION_FIXTURE_DIR=str(root), SIRIUSOS_FREEZE_FIXTURE="1",
                            RUN_MIGRATION_256=os.getenv("RUN_AUTHORITY_256", "0")),
                   capture_output=True, check=True, timeout=120)
    archive = root / "synthetic.zip"
    if os.name != "nt":
        archive.chmod(0o600)
    import tracemalloc
    def measure(label, fn, *args):
        start = time.perf_counter()
        result = fn(*args)
        with capsys.disabled():
            print("authority-sample", label, round(time.perf_counter() - start, 3), flush=True)
        return result

    measure("hash", migration.archive_hash, archive)
    tracemalloc.start()
    try:
        manifest = measure("validate", read_verified_archive, archive)["manifest.json"]
        with capsys.disabled():
            print("authority-sample validation_heap", tracemalloc.get_traced_memory()[1], flush=True)
    finally:
        tracemalloc.stop()
    sec = AppSecuritySettings(environment="test", storage_root=root / "vault",
                              backup_key_file=root / "test.bkey", backup_root=root / "backup")
    store = Storage(sec)
    pw = secrets.token_urlsafe(30) + "aA4!"
    owner = initialize_owner(app_session_factory, username="owner", display_name="Synthetic",
                             password=pw, confirm_password=pw, password_service=Argon2PasswordService(),
                             settings=sec)
    generate_key_file(sec.backup_key_file)
    key = load_key_from_file(sec.backup_key_file)
    dest = init_backup_destination(sec.backup_root, role="primary", environment="test", cfg=sec)
    result = create_backup(db_target=test_settings.resolve_target(use_app_role=False, use_test_db=True),
                           store=store, dest=dest, sec_cfg=sec, key_spec=key,
                           backup_type="pre_personal_migration", pinned=True)
    bid = result["backupId"]
    from app.cli.readiness import assess
    before = {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    inventory = assess("test", sec, test_settings)
    assert inventory["ownerPresent"] and inventory["revision"] == "0006"
    assert inventory["backup"] == inventory["vault"] == inventory["key"] == "readable"
    assert before == {p: p.stat().st_mtime_ns for p in root.rglob("*")}
    args = SimpleNamespace(target="test", archive=archive, snapshot=manifest["snapshotId"],
                           origin=manifest["sourceOrigin"], backup=bid, action="preview")
    monkeypatch.setattr(migration, "get_security_settings", lambda: sec)
    with pytest.raises(ArchiveError, match="restore"):
        migration.run(args)
    mig, app = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    cluster = _DisposablePgCluster(tmp_path / "recovery", migrator_pw=mig, app_pw=app)
    cluster.start()
    try:
        def target(user, secret):
            return ResolvedDbTarget(host="127.0.0.1", port=cluster.port, database="review_recovery",
                                    user=user, password=secret, role_kind="test")
        assert restore_backup(backup_id=bid, dest=dest,
                              target_db_migrator=target("siriusos_migrator", mig),
                              target_db_app=target("siriusos_app", app),
                              target_storage_root=tmp_path / "recovered", target_environment="test",
                              dev_db_cfg=DatabaseSettings(), sec_cfg=sec, admin_user=cluster.admin_user,
                              admin_password=cluster.admin_pw, key_spec=key, create_target_db=True)["ok"]
    finally:
        cluster.stop()
    migration.run(args)
    approval = capsys.readouterr().out.split("Review digest ")[-1].strip()
    assert len(approval) == 64
    args.action = "import"
    monkeypatch.setattr(migration.sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr(migration.sys.stdout, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda _: "IMPORT " + approval)
    original = archive.read_bytes()
    archive.write_bytes(original + b"changed")
    with pytest.raises(ArchiveError, match="approval"):
        migration.run(args)
    archive.write_bytes(original)
    del original
    measure("publication", migration.run, args)
    with app_engine.begin() as conn:
        assert conn.scalar(text("SELECT id FROM owners")) == owner.id
        assert conn.scalar(text("SELECT COUNT(*) FROM workspace_import_logs WHERE notes LIKE 'completed/%'")) == 1
        assert conn.scalar(text("SELECT COUNT(*) FROM attachments")) > 0
    with pytest.raises(ArchiveError, match="occupied"):
        migration.run(args)

    migration.startup_authority(app_engine, store, "server-review", args.snapshot)
    with pytest.raises(ArchiveError):
        migration.startup_authority(app_engine, store, "server", args.snapshot)
    browser("server-review", store.root, pw, args.snapshot)
    subprocess.run(["node", "tests/migration-recheck.mjs"], cwd=Path(__file__).resolve().parents[2],
                   env=dict(os.environ, SIRIUSOS_MIGRATION_FIXTURE_DIR=str(root),
                            SIRIUSOS_FIXTURE_ORIGIN=args.origin), capture_output=True, check=True, timeout=90)
    args.recheck = root / "recheck.zip"
    if os.name != "nt":
        args.recheck.chmod(0o600)
    args.action = "review"
    measure("review", migration.run, args)
    digest = capsys.readouterr().out.split("Cutover digest ")[-1].strip()
    args.action = "activate"
    with pytest.raises(ArchiveError, match="refused"):
        migration.run(args)
    monkeypatch.setattr("builtins.input", lambda _: "ACTIVATE " + digest)
    migration.run(args)
    migration.startup_authority(app_engine, store, "server", args.snapshot)
    with pytest.raises(ArchiveError):
        migration.startup_authority(app_engine, store, "server-review", args.snapshot)

    browser("server", store.root, pw, args.snapshot)
    post = create_backup(db_target=test_settings.resolve_target(use_app_role=False, use_test_db=True),
                         store=store, dest=dest, sec_cfg=sec, key_spec=key, pinned=True)
    cluster = _DisposablePgCluster(tmp_path / "post-recovery", migrator_pw=mig, app_pw=app)
    cluster.start()
    try:
        assert restore_backup(backup_id=post["backupId"], dest=dest,
                              target_db_migrator=target("siriusos_migrator", mig),
                              target_db_app=target("siriusos_app", app),
                              target_storage_root=root / "post-recovered", target_environment="test",
                              dev_db_cfg=DatabaseSettings(), sec_cfg=sec, admin_user=cluster.admin_user,
                              admin_password=cluster.admin_pw, key_spec=key, create_target_db=True)["ok"]
        from app.cli import recovery_authority
        from app.database.session import create_postgres_engine
        replacement = target("siriusos_app", app)
        cfg = sec.model_copy(update={"storage_root": root / "post-recovered"})
        replacement_db = DatabaseSettings(test_db_host=replacement.host, test_db_port=cluster.port,
                                          test_db_name=replacement.database, test_db_app_password=app)
        engine = create_postgres_engine(replacement_db, use_app_role=True, use_test_db=True)
        vault = Storage(cfg)
        try:
            with pytest.raises(ArchiveError):
                migration.startup_authority(engine, vault, "server", args.snapshot)
            review = SimpleNamespace(target="test", backup=post["backupId"], snapshot=args.snapshot, action="review")
            approval = recovery_authority.run(review, cfg, replacement_db)
            review.action = "reassign"
            with pytest.raises(ArchiveError, match="refused"):
                recovery_authority.run(review, cfg, replacement_db)
            monkeypatch.setattr("builtins.input", lambda _: "FENCED REASSIGN " + approval)
            measure("reassign", recovery_authority.run, review, cfg, replacement_db)
            migration.startup_authority(engine, vault, "server", args.snapshot)
        finally:
            engine.dispose()
        browser("server", vault.root, pw, args.snapshot, replacement, "restored")
        cluster.restart()
        browser("server", vault.root, pw, args.snapshot, replacement, "restarted")
        renewed = create_backup(db_target=target("siriusos_migrator", mig), store=vault, dest=dest,
                                sec_cfg=cfg, key_spec=key, pinned=True)
        assert restore_backup(backup_id=renewed["backupId"], dest=dest,
                              target_db_migrator=replace(target("siriusos_migrator", mig), database="second_recovery"),
                              target_db_app=replace(replacement, database="second_recovery"),
                              target_storage_root=root / "second-recovered", target_environment="test",
                              dev_db_cfg=DatabaseSettings(), sec_cfg=cfg, admin_user=cluster.admin_user,
                              admin_password=cluster.admin_pw, key_spec=key, create_target_db=True)["ok"]
    finally:
        cluster.stop()
