"""SiriusOS Phase 2.7 Backup, Verification, Retention, Scheduling & Disaster Recovery CLI."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid
from typing import Any

from app.core.config import (
    AppSecuritySettings,
    DatabaseSettings,
    ResolvedDbTarget,
    get_database_settings,
    get_security_settings,
)
from app.domains.backup.catalog import (
    apply_retention,
    evaluate_retention,
    load_catalog,
    mark_backup_verified,
    rebuild_catalog,
    set_backup_pinned,
)
from app.domains.backup.crypto import (
    BackupKeySpec,
    generate_key_file,
    key_spec_from_passphrase,
    load_key_from_file,
)
from app.domains.backup.destinations import (
    atomic_write_json,
    init_backup_destination,
    open_validated_destination,
)
from app.domains.backup.engine import create_backup, transfer_to_secondary, verify_backup_set
from app.domains.backup.exceptions import BackupConfigurationError, BackupError
from app.domains.backup.restore import restore_backup, selective_export
from app.domains.backup.scheduler import get_backup_diagnostics, run_scheduled_backup
from app.domains.storage import Storage

REPO_ROOT = Path(__file__).resolve().parents[3]


def _resolve_target_mode(target_arg: str | None, cfg: AppSecuritySettings) -> bool:
    env_is_test = os.environ.get("SIRIUSOS_USE_TEST_DB", "").strip().lower() in {"1", "yes", "true"}
    mode = target_arg or ("test" if env_is_test else "dev")
    use_test = mode == "test"
    if target_arg is not None and use_test != (cfg.environment == "test"):
        raise BackupConfigurationError(
            "Match --target with SIRIUSOS_ENVIRONMENT ('test' for test target, 'development'/'production' for dev)."
        )
    if use_test != env_is_test and target_arg is not None:
        raise BackupConfigurationError("Match --target and SIRIUSOS_USE_TEST_DB.")
    return use_test


def _resolve_key_spec(args: argparse.Namespace, cfg: AppSecuritySettings) -> BackupKeySpec | None:
    if getattr(args, "unencrypted", False):
        return None
    key_file = getattr(args, "key_file", None) or cfg.backup_key_file
    pass_env = getattr(args, "passphrase_env", None)
    prompt_pw = getattr(args, "prompt_passphrase", False)

    if key_file is not None and (pass_env or prompt_pw):
        raise BackupConfigurationError("Specify either --key-file or passphrase credentials, not both.")
    if key_file is not None:
        return load_key_from_file(Path(key_file))
    if pass_env:
        pw = os.environ.get(pass_env, "")
        if not pw:
            raise BackupConfigurationError(f"Passphrase environment variable {pass_env!r} is empty or unset.")
        return key_spec_from_passphrase(pw)
    if prompt_pw:
        pw = getpass.getpass("Backup encryption passphrase: ")
        return key_spec_from_passphrase(pw)
    return None


def _override_cfg(cfg: AppSecuritySettings, args: argparse.Namespace) -> AppSecuritySettings:
    updates: dict[str, Any] = {}
    if getattr(args, "storage_root", None) is not None:
        updates["storage_root"] = Path(args.storage_root)
    if getattr(args, "backup_root", None) is not None:
        updates["backup_root"] = Path(args.backup_root)
    if getattr(args, "secondary_root", None) is not None:
        updates["backup_secondary_root"] = Path(args.secondary_root)
    if getattr(args, "secondary_marker_id", None) is not None:
        updates["backup_secondary_marker_id"] = str(args.secondary_marker_id)
    if getattr(args, "environment", None) is not None:
        updates["environment"] = str(args.environment)
    if updates:
        return cfg.model_copy(update=updates)
    return cfg


def _cmd_generate_key(args: argparse.Namespace) -> int:
    res = generate_key_file(Path(args.out_file), overwrite=bool(args.force))
    print(json.dumps({"status": "key_generated", **res}, indent=2))
    return 0


def _cmd_init_destination(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    env = args.environment or cfg.environment
    dest = init_backup_destination(
        Path(args.root),
        role=args.role,
        environment=env,
        cfg=cfg,
        allow_cloud_sync=bool(args.allow_cloud_sync),
    )
    print(
        json.dumps(
            {
                "status": "destination_initialized",
                "destinationId": dest.destination_id,
                "role": dest.role,
                "environment": dest.environment,
                "freeBytes": dest.free_bytes,
            },
            indent=2,
        )
    )
    return 0


def _cmd_create(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    use_test = _resolve_target_mode(args.target, cfg)
    db_cfg = get_database_settings()
    db_target = db_cfg.resolve_target(use_app_role=False, use_test_db=use_test)
    if cfg.backup_root is None:
        raise BackupConfigurationError("Configure SIRIUSOS_BACKUP_ROOT or pass --backup-root.")
    dest = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=cfg.backup_min_free_bytes,
    )
    store = Storage(cfg)
    key_spec = _resolve_key_spec(args, cfg)
    require_enc = False if args.unencrypted else cfg.backup_require_encryption
    result = create_backup(
        db_target=db_target,
        store=store,
        dest=dest,
        sec_cfg=cfg,
        key_spec=key_spec,
        require_encryption=require_enc,
        backup_type=args.type,
        pinned=bool(args.pin),
        note=args.note,
    )
    print(json.dumps(result, indent=2))
    return 0


def _cmd_verify(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    if cfg.backup_root is None:
        raise BackupConfigurationError("Configure SIRIUSOS_BACKUP_ROOT or pass --backup-root.")
    dest = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=0,
    )
    key_spec = _resolve_key_spec(args, cfg)
    catalog = load_catalog(dest)
    targets: list[str]
    if args.all:
        targets = [str(b["backupId"]) for b in catalog["backups"]]
    elif args.backup_id:
        targets = [args.backup_id]
    else:
        raise BackupConfigurationError("Specify a backup_id or pass --all.")

    reports: list[dict[str, Any]] = []
    for bid in targets:
        bdir = dest.backups_dir / bid
        res = verify_backup_set(bdir, key_spec=key_spec, buffer_size=cfg.backup_copy_buffer_bytes)
        mark_backup_verified(dest, bid, verified=True)
        reports.append(
            {
                "backupId": bid,
                "ok": res["ok"],
                "encrypted": res["encrypted"],
                "keyId": res["keyId"],
                "verifiedObjects": res["verifiedObjects"],
                "alembicRevision": res["alembicRevision"],
            }
        )
    print(json.dumps({"verifiedCount": len(reports), "results": reports}, indent=2))
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    if cfg.backup_root is None:
        raise BackupConfigurationError("Configure SIRIUSOS_BACKUP_ROOT or pass --backup-root.")
    dest = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=0,
    )
    cat = rebuild_catalog(dest) if args.rebuild_catalog else load_catalog(dest)
    print(json.dumps(cat, indent=2))
    return 0


def _cmd_status(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    diag = get_backup_diagnostics(
        cfg,
        primary_root=cfg.backup_root,
        secondary_root=cfg.backup_secondary_root,
    )
    print(json.dumps(diag, indent=2))
    return 0


def _cmd_pin(args: argparse.Namespace, *, pinned: bool) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    if cfg.backup_root is None:
        raise BackupConfigurationError("Configure SIRIUSOS_BACKUP_ROOT or pass --backup-root.")
    dest = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=0,
    )
    entry = set_backup_pinned(dest, args.backup_id, pinned=pinned)
    print(json.dumps({"backupId": entry["backupId"], "pinned": entry["pinned"]}, indent=2))
    return 0


def _cmd_transfer(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    if cfg.backup_root is None or cfg.backup_secondary_root is None:
        raise BackupConfigurationError("Both primary (--backup-root) and secondary (--secondary-root) destinations are required.")
    primary = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=0,
    )
    secondary = open_validated_destination(
        cfg.backup_secondary_root,
        expected_role="secondary",
        expected_environment=cfg.environment,
        expected_destination_id=cfg.backup_secondary_marker_id,
        cfg=cfg,
        min_free_bytes=0,
    )
    key_spec = _resolve_key_spec(args, cfg)
    res = transfer_to_secondary(
        backup_id=args.backup_id,
        primary=primary,
        secondary=secondary,
        key_spec=key_spec,
        require_encrypted=not bool(args.allow_unencrypted_secondary),
        buffer_size=cfg.backup_copy_buffer_bytes,
    )
    print(json.dumps(res, indent=2))
    return 0


def _cmd_retention(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    if cfg.backup_root is None:
        raise BackupConfigurationError("Configure SIRIUSOS_BACKUP_ROOT or pass --backup-root.")
    dest = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=0,
    )
    daily = args.daily if args.daily is not None else cfg.backup_retention_daily
    weekly = args.weekly if args.weekly is not None else cfg.backup_retention_weekly
    monthly = args.monthly if args.monthly is not None else cfg.backup_retention_monthly
    if args.retention_action == "preview":
        res = evaluate_retention(
            dest,
            daily=daily,
            weekly=weekly,
            monthly=monthly,
            require_secondary_copy=bool(args.require_secondary_copy),
        )
    else:
        if not args.confirm_prune:
            raise BackupConfigurationError("Retention apply requires --confirm-prune.")
        key_spec = _resolve_key_spec(args, cfg)
        secondary = None
        sec_root = getattr(args, "secondary_root", None) or cfg.backup_secondary_root
        if args.require_secondary_copy or sec_root is not None:
            if sec_root is None:
                raise BackupConfigurationError(
                    "Secondary destination (--secondary-root / SIRIUSOS_BACKUP_SECONDARY_ROOT) required when --require-secondary-copy is set."
                )
            secondary = open_validated_destination(
                sec_root,
                expected_role="secondary",
                expected_environment=cfg.environment,
                expected_destination_id=getattr(args, "secondary_marker_id", None) or cfg.backup_secondary_marker_id,
                cfg=cfg,
                min_free_bytes=0,
            )
        res = apply_retention(
            dest,
            daily=daily,
            weekly=weekly,
            monthly=monthly,
            key_spec=key_spec,
            secondary_dest=secondary,
            require_secondary_copy=bool(args.require_secondary_copy),
            confirm_prune=True,
        )
    print(json.dumps(res, indent=2))
    return 0


def _resolve_restore_targets(
    args: argparse.Namespace, db_cfg: DatabaseSettings
) -> tuple[ResolvedDbTarget, ResolvedDbTarget, str, str]:
    host = args.target_db_host or db_cfg.test_db_host
    port = int(args.target_db_port or db_cfg.test_db_port)
    db_name = args.target_db_name
    mig_user = args.target_migrator_user or db_cfg.test_db_migration_user
    app_user = args.target_app_user or db_cfg.test_db_app_user
    admin_user = args.admin_user or mig_user

    mig_pw = os.environ.get("SIRIUSOS_RESTORE_MIGRATION_PASSWORD") or (
        db_cfg.test_db_migration_password.get_secret_value()
        if db_cfg.test_db_migration_password and port == db_cfg.test_db_port
        else ""
    )
    app_pw = os.environ.get("SIRIUSOS_RESTORE_APP_PASSWORD") or (
        db_cfg.test_db_app_password.get_secret_value()
        if db_cfg.test_db_app_password and port == db_cfg.test_db_port
        else ""
    )
    admin_pw = os.environ.get("SIRIUSOS_RESTORE_ADMIN_PASSWORD") or mig_pw

    if not mig_pw or not app_pw:
        raise BackupConfigurationError(
            "Set SIRIUSOS_RESTORE_MIGRATION_PASSWORD and SIRIUSOS_RESTORE_APP_PASSWORD for target restoration."
        )

    mig_target = ResolvedDbTarget(
        host=host,
        port=port,
        database=db_name,
        user=mig_user,
        password=mig_pw,
        role_kind="restore-migrator",
    )
    app_target = ResolvedDbTarget(
        host=host,
        port=port,
        database=db_name,
        user=app_user,
        password=app_pw,
        role_kind="restore-app",
    )
    return mig_target, app_target, admin_user, admin_pw


def _cmd_verify_replacement_smoke(args: argparse.Namespace) -> int:
    from app.database.session import create_postgres_engine, dispose_engine
    from app.domains.backup.restore import verify_restored_replacement_app

    cfg = _override_cfg(get_security_settings(), args)
    db_cfg = get_database_settings()
    mig_target, app_target, _admin_user, _admin_pw = _resolve_restore_targets(args, db_cfg)
    target_db_settings = DatabaseSettings(
        test_db_host=mig_target.host,
        test_db_port=mig_target.port,
        test_db_name=mig_target.database,
        test_db_migration_user=mig_target.user,
        test_db_migration_password=mig_target.password,
        test_db_app_user=app_target.user,
        test_db_app_password=app_target.password,
    )
    target_sec_cfg = AppSecuritySettings(
        environment=args.target_env or cfg.environment,
        storage_root=Path(args.target_storage_root),
        allowed_origins=cfg.allowed_origins,
        trusted_hosts=cfg.trusted_hosts,
    )
    engine = create_postgres_engine(target_db_settings, use_app_role=True, use_test_db=True)
    try:
        res = verify_restored_replacement_app(
            db_settings=target_db_settings,
            sec_cfg=target_sec_cfg,
            engine=engine,
            approved_snapshot=args.approved_snapshot,
        )
    finally:
        dispose_engine(engine)
    print(json.dumps(res, indent=2))
    return 0


def _cmd_restore(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    db_cfg = get_database_settings()
    if cfg.backup_root is None:
        raise BackupConfigurationError("Configure SIRIUSOS_BACKUP_ROOT or pass --backup-root.")
    dest = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=0,
    )
    mig_target, app_target, admin_user, admin_pw = _resolve_restore_targets(args, db_cfg)
    key_spec = _resolve_key_spec(args, cfg)
    res = restore_backup(
        backup_id=args.backup_id,
        dest=dest,
        target_db_migrator=mig_target,
        target_db_app=app_target,
        target_storage_root=Path(args.target_storage_root),
        target_environment=args.target_env or cfg.environment,
        dev_db_cfg=db_cfg,
        sec_cfg=cfg,
        admin_user=admin_user,
        admin_password=admin_pw,
        key_spec=key_spec,
        create_target_db=bool(args.create_target_db),
        drop_existing_isolated_db=bool(args.drop_existing_isolated_db),
        register_disposable_target=bool(args.register_disposable_target),
        revoke_restored_sessions=not bool(args.no_revoke_sessions),
        upgrade_to_head=bool(args.upgrade_to_head),
        verify_app_smoke=bool(args.verify_app_smoke),
        smoke_approved_snapshot=args.approved_snapshot,
    )
    if args.report_out:
        atomic_write_json(Path(args.report_out), res, mode=0o600)
    print(json.dumps(res, indent=2))
    return 0


def _cmd_selective_export(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    db_cfg = get_database_settings()
    if cfg.backup_root is None:
        raise BackupConfigurationError("Configure SIRIUSOS_BACKUP_ROOT or pass --backup-root.")
    dest = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=0,
    )
    mig_pw = os.environ.get("SIRIUSOS_RESTORE_MIGRATION_PASSWORD") or (
        db_cfg.test_db_migration_password.get_secret_value()
        if db_cfg.test_db_migration_password
        else ""
    )
    app_pw = os.environ.get("SIRIUSOS_RESTORE_APP_PASSWORD") or (
        db_cfg.test_db_app_password.get_secret_value()
        if db_cfg.test_db_app_password
        else ""
    )
    admin_pw = os.environ.get("SIRIUSOS_RESTORE_ADMIN_PASSWORD") or mig_pw
    if not mig_pw or not app_pw:
        raise BackupConfigurationError("Missing PostgreSQL credentials for ephemeral isolated recovery.")

    key_spec = _resolve_key_spec(args, cfg)
    res = selective_export(
        backup_id=args.backup_id,
        dest=dest,
        entity_type=args.entity_type,
        entity_id=uuid.UUID(args.entity_id),
        out_dir=Path(args.out_dir),
        admin_host=args.target_db_host or db_cfg.test_db_host,
        admin_port=int(args.target_db_port or db_cfg.test_db_port),
        admin_user=args.admin_user or db_cfg.test_db_migration_user,
        admin_password=admin_pw,
        migrator_user=db_cfg.test_db_migration_user,
        migrator_password=mig_pw,
        app_user=db_cfg.test_db_app_user,
        app_password=app_pw,
        dev_db_cfg=db_cfg,
        sec_cfg=cfg,
        key_spec=key_spec,
    )
    print(json.dumps(res, indent=2))
    return 0


def _cmd_scheduled_run(args: argparse.Namespace) -> int:
    cfg = _override_cfg(get_security_settings(), args)
    use_test = _resolve_target_mode(args.target, cfg)
    db_cfg = get_database_settings()
    db_target = db_cfg.resolve_target(use_app_role=False, use_test_db=use_test)
    if cfg.backup_root is None:
        raise BackupConfigurationError("Configure SIRIUSOS_BACKUP_ROOT or pass --backup-root.")
    primary = open_validated_destination(
        cfg.backup_root,
        expected_role="primary",
        expected_environment=cfg.environment,
        cfg=cfg,
        min_free_bytes=cfg.backup_min_free_bytes,
    )
    secondary = None
    if cfg.backup_secondary_root is not None:
        secondary = open_validated_destination(
            cfg.backup_secondary_root,
            expected_role="secondary",
            expected_environment=cfg.environment,
            expected_destination_id=cfg.backup_secondary_marker_id,
            cfg=cfg,
            min_free_bytes=0,
        )
    store = Storage(cfg)
    key_spec = _resolve_key_spec(args, cfg)
    require_enc = False if args.unencrypted else cfg.backup_require_encryption
    res = run_scheduled_backup(
        db_target=db_target,
        store=store,
        primary_dest=primary,
        sec_cfg=cfg,
        key_spec=key_spec,
        secondary_dest=secondary,
        apply_retention_prune=bool(args.apply_retention),
        expected_interval_hours=int(args.interval_hours),
        require_encryption=require_enc,
    )
    print(json.dumps(res, indent=2))
    return 0 if res.get("ok") else 2


def _cmd_schedule(args: argparse.Namespace) -> int:
    script = REPO_ROOT / "scripts" / "backup_scheduler.ps1"
    ps_args = [
        "powershell",
        "-ExecutionPolicy",
        "Bypass",
        "-File",
        str(script),
        "-Action",
        args.schedule_action,
        "-TaskName",
        args.task_name,
        "-Target",
        args.target,
        "-At",
        args.at,
    ]
    if args.confirm_install:
        ps_args.append("-ConfirmInstall")
    if args.apply_retention:
        ps_args.append("-ApplyRetention")
    proc = subprocess.run(ps_args, text=True)
    return proc.returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.backup",
        description=__doc__,
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_gk = sub.add_parser("generate-key", help="Generate a 256-bit backup encryption key file outside Git")
    p_gk.add_argument("--out-file", required=True, type=Path)
    p_gk.add_argument("--force", action="store_true")

    p_init = sub.add_parser("init-destination", help="Initialize and mark a primary or secondary backup destination")
    p_init.add_argument("--root", required=True, type=Path)
    p_init.add_argument("--role", choices=("primary", "secondary"), default="primary")
    p_init.add_argument("--environment", choices=("development", "test", "production"), default=None)
    p_init.add_argument("--allow-cloud-sync", action="store_true")

    def _add_common_dest(p: argparse.ArgumentParser) -> None:
        p.add_argument("--backup-root", type=Path, default=None)
        p.add_argument("--environment", choices=("development", "test", "production"), default=None)

    def _add_common_crypto(p: argparse.ArgumentParser) -> None:
        p.add_argument("--key-file", type=Path, default=None)
        p.add_argument("--passphrase-env", default=None)
        p.add_argument("--prompt-passphrase", action="store_true")
        p.add_argument("--unencrypted", action="store_true")

    p_create = sub.add_parser("create", help="Create a consistent PostgreSQL + File Vault backup recovery point")
    p_create.add_argument("--target", choices=("dev", "test"), default=None)
    p_create.add_argument(
        "--type",
        choices=("manual", "pre_migration", "pre_upgrade", "pre_personal_migration", "scheduled"),
        default="manual",
    )
    p_create.add_argument("--pin", action="store_true")
    p_create.add_argument("--note", default=None)
    p_create.add_argument("--storage-root", type=Path, default=None)
    _add_common_dest(p_create)
    _add_common_crypto(p_create)

    p_ver = sub.add_parser("verify", help="Verify manifest, database dump catalog, and every file object")
    p_ver.add_argument("backup_id", nargs="?")
    p_ver.add_argument("--all", action="store_true")
    _add_common_dest(p_ver)
    _add_common_crypto(p_ver)

    p_list = sub.add_parser("list", help="List or rebuild backup catalog from on-disk envelopes")
    p_list.add_argument("--rebuild-catalog", action="store_true")
    _add_common_dest(p_list)

    p_stat = sub.add_parser("status", help="Display redacted backup health, age, and scheduler diagnostics")
    _add_common_dest(p_stat)
    p_stat.add_argument("--secondary-root", type=Path, default=None)
    p_stat.add_argument("--secondary-marker-id", default=None)

    p_pin = sub.add_parser("pin", help="Pin a backup to protect it from automated retention pruning")
    p_pin.add_argument("backup_id")
    _add_common_dest(p_pin)

    p_unpin = sub.add_parser("unpin", help="Unpin a backup")
    p_unpin.add_argument("backup_id")
    _add_common_dest(p_unpin)

    p_tr = sub.add_parser("transfer", help="Copy and verify an encrypted backup on a secondary destination")
    p_tr.add_argument("backup_id")
    _add_common_dest(p_tr)
    p_tr.add_argument("--secondary-root", type=Path, default=None)
    p_tr.add_argument("--secondary-marker-id", default=None)
    p_tr.add_argument("--allow-unencrypted-secondary", action="store_true")
    _add_common_crypto(p_tr)

    p_ret = sub.add_parser("retention", help="Preview or safely prune expired backup points")
    p_ret.add_argument("retention_action", choices=("preview", "apply"))
    p_ret.add_argument("--daily", type=int, default=None)
    p_ret.add_argument("--weekly", type=int, default=None)
    p_ret.add_argument("--monthly", type=int, default=None)
    p_ret.add_argument("--require-secondary-copy", action="store_true")
    p_ret.add_argument("--secondary-root", type=Path, default=None)
    p_ret.add_argument("--secondary-marker-id", default=None)
    p_ret.add_argument("--confirm-prune", action="store_true")
    _add_common_dest(p_ret)
    _add_common_crypto(p_ret)

    p_rest = sub.add_parser("restore", help="Non-destructive restoration into a new or empty isolated database and vault")
    p_rest.add_argument("backup_id")
    _add_common_dest(p_rest)
    _add_common_crypto(p_rest)
    p_rest.add_argument("--target-db-host", default=None)
    p_rest.add_argument("--target-db-port", type=int, default=None)
    p_rest.add_argument("--target-db-name", required=True)
    p_rest.add_argument("--target-migrator-user", default=None)
    p_rest.add_argument("--target-app-user", default=None)
    p_rest.add_argument("--admin-user", default=None)
    p_rest.add_argument("--target-storage-root", required=True, type=Path)
    p_rest.add_argument("--target-env", choices=("development", "test", "production"), default="test")
    p_rest.add_argument("--create-target-db", action="store_true")
    p_rest.add_argument(
        "--register-disposable-target",
        action="store_true",
        help="Register a newly created test recovery DB with a verifiable disposable provenance marker",
    )
    p_rest.add_argument(
        "--drop-existing-isolated-db",
        action="store_true",
        help="Drop an existing DB ONLY if positively verified as a SiriusOS-registered disposable recovery target",
    )
    p_rest.add_argument("--no-revoke-sessions", action="store_true")
    p_rest.add_argument("--upgrade-to-head", action="store_true")
    p_rest.add_argument("--verify-app-smoke", action="store_true")
    p_rest.add_argument("--approved-snapshot", default=None)
    p_rest.add_argument("--report-out", type=Path, default=None)

    p_repl = sub.add_parser(
        "verify-replacement-smoke",
        help="Verify server-mode application startup AFTER fenced replacement authority reassignment",
    )
    p_repl.add_argument("--target-db-host", default=None)
    p_repl.add_argument("--target-db-port", type=int, required=True)
    p_repl.add_argument("--target-db-name", required=True)
    p_repl.add_argument("--target-migrator-user", default=None)
    p_repl.add_argument("--target-app-user", default=None)
    p_repl.add_argument("--admin-user", default=None)
    p_repl.add_argument("--target-storage-root", required=True, type=Path)
    p_repl.add_argument("--target-env", choices=("development", "test", "production"), default="test")
    p_repl.add_argument("--approved-snapshot", required=True)

    p_sel = sub.add_parser("selective-export", help="Restore into an ephemeral environment and export one selected record")
    p_sel.add_argument("backup_id")
    p_sel.add_argument("--entity-type", choices=("note", "resource", "task", "project", "attachment"), required=True)
    p_sel.add_argument("--entity-id", required=True)
    p_sel.add_argument("--out-dir", required=True, type=Path)
    p_sel.add_argument("--target-db-host", default=None)
    p_sel.add_argument("--target-db-port", type=int, default=None)
    p_sel.add_argument("--admin-user", default=None)
    _add_common_dest(p_sel)
    _add_common_crypto(p_sel)

    p_sr = sub.add_parser("scheduled-run", help="Run scheduled backup with overlap guard and durable status tracking")
    p_sr.add_argument("--target", choices=("dev", "test"), default=None)
    p_sr.add_argument("--storage-root", type=Path, default=None)
    p_sr.add_argument("--secondary-root", type=Path, default=None)
    p_sr.add_argument("--secondary-marker-id", default=None)
    p_sr.add_argument("--apply-retention", action="store_true")
    p_sr.add_argument("--interval-hours", type=int, default=24)
    _add_common_dest(p_sr)
    _add_common_crypto(p_sr)

    p_sched = sub.add_parser("schedule", help="Inspect, generate commands for, or manage Windows Task Scheduler jobs")
    p_sched.add_argument(
        "schedule_action",
        choices=("show-commands", "status", "install", "enable", "disable", "remove"),
    )
    p_sched.add_argument("--task-name", default="SiriusOS-Backup-Daily")
    p_sched.add_argument("--target", choices=("dev", "test"), default="dev")
    p_sched.add_argument("--at", default="03:00")
    p_sched.add_argument("--apply-retention", action="store_true")
    p_sched.add_argument("--confirm-install", action="store_true")

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "generate-key":
            return _cmd_generate_key(args)
        if args.command == "init-destination":
            return _cmd_init_destination(args)
        if args.command == "create":
            return _cmd_create(args)
        if args.command == "verify":
            return _cmd_verify(args)
        if args.command == "list":
            return _cmd_list(args)
        if args.command == "status":
            return _cmd_status(args)
        if args.command == "pin":
            return _cmd_pin(args, pinned=True)
        if args.command == "unpin":
            return _cmd_pin(args, pinned=False)
        if args.command == "transfer":
            return _cmd_transfer(args)
        if args.command == "retention":
            return _cmd_retention(args)
        if args.command == "restore":
            return _cmd_restore(args)
        if args.command == "verify-replacement-smoke":
            return _cmd_verify_replacement_smoke(args)
        if args.command == "selective-export":
            return _cmd_selective_export(args)
        if args.command == "scheduled-run":
            return _cmd_scheduled_run(args)
        if args.command == "schedule":
            return _cmd_schedule(args)
        return 2
    except BackupError as exc:
        print(json.dumps({"ok": False, "category": exc.category, "error": exc.detail}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
