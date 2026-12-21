"""Offline file storage administration, integrity verification, and reconciliation CLI."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid

from app.core.config import get_database_settings, get_security_settings
from app.database.session import (
    create_postgres_engine,
    create_session_factory,
    dispose_engine,
    transaction_scope,
)
from app.domains import library_service
from app.domains.storage import Storage

_ACTIONS = (
    "config",
    "readiness",
    "usage",
    "verify",
    "reconcile",
    "clean-staging",
    "clean-quarantine",
    "retry-publications",
    "retry-deletions",
)
_MUTATING_ACTIONS = {
    "reconcile",
    "clean-staging",
    "clean-quarantine",
    "retry-publications",
    "retry-deletions",
}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.cli.storage",
        description=__doc__,
    )
    parser.add_argument("action", choices=_ACTIONS)
    parser.add_argument(
        "--target",
        choices=("dev", "test"),
        default=None,
        help="Target PostgreSQL cluster (defaults to SIRIUSOS_USE_TEST_DB env selection)",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Apply state transitions/cleanups (default is dry-run inspection)",
    )
    parser.add_argument("--limit", type=int, default=None, help="Bounded verify batch limit")
    parser.add_argument("--offset", type=int, default=0, help="Bounded verify batch offset")
    parser.add_argument("--object-id", type=uuid.UUID, default=None, help="Specific FileObject UUID to verify")
    args = parser.parse_args(argv)

    cfg = get_security_settings()
    env_is_test = os.environ.get("SIRIUSOS_USE_TEST_DB", "").lower() in {"1", "yes", "true"}
    target_mode = args.target or ("test" if env_is_test else "dev")
    use_test_db = target_mode == "test"

    if use_test_db != (cfg.environment == "test") or use_test_db != env_is_test:
        parser.error("Match --target, SIRIUSOS_USE_TEST_DB, and SIRIUSOS_ENVIRONMENT.")

    if args.apply and args.action not in _MUTATING_ACTIONS:
        parser.error(f"Action {args.action!r} is read-only and does not accept --apply.")

    if args.action == "config":
        summary = {
            "environment": cfg.environment,
            "target": target_mode,
            "storageRootConfigured": cfg.storage_root is not None,
            "stagingRootConfigured": cfg.storage_staging_root is not None,
            "quarantineRootConfigured": cfg.storage_quarantine_root is not None,
            "quotaBytes": cfg.storage_quota_bytes,
            "freeBytesReserve": cfg.storage_free_bytes,
            "maxFileBytes": cfg.storage_max_file_bytes,
            "stagingMaxBytes": cfg.storage_staging_max_bytes,
            "quarantineMaxBytes": cfg.storage_quarantine_max_bytes,
            "quarantineEnabled": cfg.storage_quarantine_enabled,
            "quarantineRetentionHours": cfg.storage_quarantine_retention_hours,
            "verifyOnFullDownload": cfg.storage_verify_on_full_download,
            "uploadSlots": cfg.storage_slots,
            "readSlots": cfg.storage_read_slots,
            "retentionHours": cfg.storage_retention_hours,
            "allowedTypes": list(cfg.allowed_storage_extensions),
        }
        print(json.dumps(summary))
        return 0

    if not cfg.storage_root or not cfg.storage_root.is_dir():
        parser.error("Specify an existing private SIRIUSOS_STORAGE_ROOT directory.")

    if args.action == "readiness":
        try:
            store = Storage(cfg)
            probe = store.check_readiness()
            print(json.dumps(probe))
            return 0 if probe.get("ok") else 2
        except Exception:
            print(json.dumps({"ok": False, "reason": "initialization_failed"}))
            return 2

    db_cfg = get_database_settings()
    resolved = db_cfg.resolve_target(use_app_role=True, use_test_db=use_test_db)
    if use_test_db and (resolved.host, resolved.port, resolved.database) != ("127.0.0.1", 5436, "siriusos_test"):
        parser.error("Unexpected test PostgreSQL target.")

    engine = create_postgres_engine(db_cfg, use_app_role=True, use_test_db=use_test_db)
    try:
        store = Storage(cfg)
        session_factory = create_session_factory(engine)
        with transaction_scope(session_factory) as db:
            if args.action == "usage":
                usage_data = library_service.get_storage_usage(db, store=store).model_dump(by_alias=True)
                print(json.dumps(usage_data))
                return 0

            if args.action == "verify":
                if args.limit is not None or args.object_id is not None or args.offset:
                    bounded = store.verify_integrity(
                        db,
                        file_object_id=args.object_id,
                        limit=args.limit or 100,
                        offset=args.offset,
                    )
                    bounded["physicalBytes"] = store.published_bytes()
                    print(json.dumps(bounded))
                    return int(bool(bounded["missing"] or bounded["corrupted"]))
                report = store.inspect(db, apply=False, actions={"verify"})
                print(json.dumps(report))
                return int(bool(report["unhealthy"] or report["untracked"]))

            action_map = {
                "reconcile": None,
                "clean-staging": {"clean_staging"},
                "clean-quarantine": {"clean_quarantine"},
                "retry-publications": {"retry_publications"},
                "retry-deletions": {"retry_deletions"},
            }
            report = store.inspect(db, apply=args.apply, actions=action_map[args.action])
            print(json.dumps(report))
            return int(bool(report["unhealthy"] or report["untracked"]))
    except Exception:
        parser.exit(
            2,
            "Maintenance failed. Check storage access, active uploads, and database availability.\n",
        )
    finally:
        dispose_engine(engine)


if __name__ == "__main__":
    raise SystemExit(main())
