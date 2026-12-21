from __future__ import annotations

import argparse
import getpass
import json
import sys

from sqlalchemy import func, select

from app.auth.audit import cleanup_security_data, record_security_event
from app.auth.password import Argon2PasswordService
from app.auth.rate_limits import clear_rate_limit_buckets
from app.auth.service import initialize_owner, issue_bootstrap_setup_token, reset_owner_password_admin
from app.core.config import get_database_settings, get_security_settings
from app.core.exceptions import (
    OwnerAlreadyExistsError,
    OwnerUninitializedError,
    PasswordPolicyError,
    SetupForbiddenError,
)
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine, transaction_scope
from app.models.owner import Owner


def _prompt_hidden_password_with_confirmation(prompt_label: str) -> tuple[str, str]:
    pw = getpass.getpass(f"{prompt_label}: ")
    confirm = getpass.getpass(f"Confirm {prompt_label.lower()}: ")
    return pw, confirm


def _cmd_create_owner(args: argparse.Namespace) -> int:
    db_settings = get_database_settings()
    sec_settings = get_security_settings()
    use_test_db = args.target == "test"
    engine = create_postgres_engine(db_settings, use_app_role=True, use_test_db=use_test_db)
    try:
        session_factory = create_session_factory(engine)
        with session_factory() as db:
            if (db.scalar(select(func.count()).select_from(Owner)) or 0) > 0:
                print("Error: An owner identity already exists. Multiple owner accounts are forbidden.", file=sys.stderr)
                return 1

        pw, confirm = _prompt_hidden_password_with_confirmation("New owner password")
        pw_service = Argon2PasswordService(sec_settings)
        owner = initialize_owner(
            session_factory,
            username=args.username,
            display_name=args.display_name,
            password=pw,
            confirm_password=confirm,
            password_service=pw_service,
            settings=sec_settings,
        )
        print(
            json.dumps(
                {
                    "status": "owner_created",
                    "owner_id": str(owner.id),
                    "username": owner.username,
                    "credential_version": owner.credential_version,
                },
                indent=2,
            )
        )
        return 0
    except (PasswordPolicyError, OwnerAlreadyExistsError) as exc:
        print(f"Error: {exc.detail}", file=sys.stderr)
        return 1
    finally:
        dispose_engine(engine)


def _cmd_reset_owner_password(args: argparse.Namespace) -> int:
    db_settings = get_database_settings()
    sec_settings = get_security_settings()
    use_test_db = args.target == "test"
    engine = create_postgres_engine(db_settings, use_app_role=True, use_test_db=use_test_db)
    try:
        session_factory = create_session_factory(engine)
        pw, confirm = _prompt_hidden_password_with_confirmation("Replacement owner password")
        pw_service = Argon2PasswordService(sec_settings)
        owner_id, revoked = reset_owner_password_admin(
            session_factory,
            new_password=pw,
            confirm_password=confirm,
            password_service=pw_service,
            settings=sec_settings,
        )
        print(
            json.dumps(
                {
                    "status": "owner_password_reset",
                    "owner_id": str(owner_id),
                    "revoked_sessions": revoked,
                    "workspace_data_preserved": True,
                },
                indent=2,
            )
        )
        return 0
    except (PasswordPolicyError, OwnerUninitializedError) as exc:
        print(f"Error: {exc.detail}", file=sys.stderr)
        return 1
    finally:
        dispose_engine(engine)


def _cmd_clear_rate_limits(args: argparse.Namespace) -> int:
    db_settings = get_database_settings()
    engine = create_postgres_engine(db_settings, use_app_role=True, use_test_db=(args.target == "test"))
    try:
        session_factory = create_session_factory(engine)
        with transaction_scope(session_factory) as db:
            cleared = clear_rate_limit_buckets(db)
            owner_id = db.scalar(select(Owner.id))
            record_security_event(
                db,
                event_type="rate_limit_cleared",
                outcome="info",
                owner_id=owner_id,
                details={"cleared_buckets": cleared},
            )
        print(json.dumps({"status": "rate_limits_cleared", "cleared_buckets": cleared}, indent=2))
        return 0
    finally:
        dispose_engine(engine)


def _cmd_cleanup_security_data(args: argparse.Namespace) -> int:
    db_settings = get_database_settings()
    sec_settings = get_security_settings()
    engine = create_postgres_engine(db_settings, use_app_role=True, use_test_db=(args.target == "test"))
    try:
        session_factory = create_session_factory(engine)
        with transaction_scope(session_factory) as db:
            counts = cleanup_security_data(
                db,
                settings=sec_settings,
                prune_security_events=bool(args.include_security_events),
            )
            owner_id = db.scalar(select(Owner.id))
            record_security_event(
                db,
                event_type="security_maintenance_cleanup",
                outcome="info",
                owner_id=owner_id,
                details=counts,
            )
        print(json.dumps({"status": "cleanup_complete", **counts}, indent=2))
        return 0
    finally:
        dispose_engine(engine)


def _cmd_generate_setup_token(args: argparse.Namespace) -> int:
    db_settings = get_database_settings()
    sec_settings = get_security_settings()
    engine = create_postgres_engine(db_settings, use_app_role=True, use_test_db=(args.target == "test"))
    try:
        session_factory = create_session_factory(engine)
        res = issue_bootstrap_setup_token(session_factory, settings=sec_settings)
        print(
            json.dumps(
                {
                    "status": "setup_token_issued",
                    "token_id": str(res.token_id),
                    "bootstrap_token": res.raw_token,
                    "expires_at": res.expires_at.isoformat(),
                    "ttl_seconds": res.ttl_seconds,
                    "setup_path": "/login",
                },
                indent=2,
            )
        )
        return 0
    except (OwnerAlreadyExistsError, SetupForbiddenError) as exc:
        print(f"Error: {exc.detail}", file=sys.stderr)
        return 1
    finally:
        dispose_engine(engine)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SiriusOS Restricted Owner & Security Administration CLI")
    parser.add_argument(
        "--target",
        choices=("dev", "test"),
        default="dev",
        help="Target PostgreSQL cluster (default: dev)",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_create = sub.add_parser("create-owner", help="Initialize the sole SiriusOS owner via hidden interactive input")
    p_create.add_argument("--username", default="owner", help="Single-owner identifier (default: owner)")
    p_create.add_argument("--display-name", default="", help="Optional owner display name")

    sub.add_parser(
        "generate-setup-token",
        help="Generate a short-lived single-use bootstrap token for first-time web owner setup",
    )
    sub.add_parser("reset-owner-password", help="Administratively reset owner password and revoke all sessions")
    sub.add_parser("clear-rate-limits", help="Clear temporary login rate-limit cooldown buckets")

    p_cleanup = sub.add_parser("cleanup-security-data", help="Prune expired sessions and stale login attempt records")
    p_cleanup.add_argument(
        "--include-security-events",
        action="store_true",
        help="Also prune security_events older than configured retention days",
    )

    args = parser.parse_args(argv)
    if args.command == "create-owner":
        return _cmd_create_owner(args)
    if args.command == "generate-setup-token":
        return _cmd_generate_setup_token(args)
    if args.command == "reset-owner-password":
        return _cmd_reset_owner_password(args)
    if args.command == "clear-rate-limits":
        return _cmd_clear_rate_limits(args)
    if args.command == "cleanup-security-data":
        return _cmd_cleanup_security_data(args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
