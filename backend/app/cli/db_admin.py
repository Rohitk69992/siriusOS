from __future__ import annotations

import argparse
import json
import sys

from sqlalchemy import func, inspect, select, table, text

from app.core.config import get_database_settings
from app.database.base import Base
from app.database.session import create_postgres_engine, dispose_engine, verify_database_health
import app.models  # noqa: F401  Ensure all ORM tables register on Base.metadata


def _cmd_health(target_name: str, role: str) -> int:
    settings = get_database_settings()
    use_test_db = target_name == "test"
    use_app_role = role == "app"
    target = settings.resolve_target(use_app_role=use_app_role, use_test_db=use_test_db)
    engine = create_postgres_engine(settings, use_app_role=use_app_role, use_test_db=use_test_db)
    try:
        health = verify_database_health(engine)
        payload: dict[str, object] = {"target": target.safe_summary(), **health}
        if health.get("ok"):
            inspector = inspect(engine)
            tables = set(inspector.get_table_names(schema="public"))
            if "alembic_version" in tables:
                with engine.connect() as conn:
                    rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one_or_none()
                payload["alembic_version"] = rev
            else:
                payload["alembic_version"] = None
            payload["public_table_count"] = len(tables - {"alembic_version"})
        print(json.dumps(payload, indent=2))
        return 0 if health.get("ok") else 1
    finally:
        dispose_engine(engine)


def _cmd_inspect_schema(target_name: str, role: str) -> int:
    settings = get_database_settings()
    use_test_db = target_name == "test"
    use_app_role = role == "app"
    target = settings.resolve_target(use_app_role=use_app_role, use_test_db=use_test_db)
    engine = create_postgres_engine(settings, use_app_role=use_app_role, use_test_db=use_test_db)
    try:
        inspector = inspect(engine)
        db_tables = sorted(set(inspector.get_table_names(schema="public")) - {"alembic_version"})
        orm_tables = sorted(Base.metadata.tables.keys())
        table_details: list[dict[str, object]] = []
        for table_name in db_tables:
            cols = inspector.get_columns(table_name, schema="public")
            fks = inspector.get_foreign_keys(table_name, schema="public")
            indexes = inspector.get_indexes(table_name, schema="public")
            table_details.append(
                {
                    "table": table_name,
                    "columns": len(cols),
                    "foreign_keys": len(fks),
                    "indexes": len(indexes),
                }
            )
        missing_in_db = sorted(set(orm_tables) - set(db_tables))
        extra_in_db = sorted(set(db_tables) - set(orm_tables))
        result = {
            "target": target.safe_summary(),
            "orm_table_count": len(orm_tables),
            "db_table_count": len(db_tables),
            "missing_in_db": missing_in_db,
            "extra_in_db": extra_in_db,
            "tables": table_details,
        }
        print(json.dumps(result, indent=2))
        return 0 if not missing_in_db and not extra_in_db else 1
    finally:
        dispose_engine(engine)


def _cmd_verify_empty(target_name: str, role: str) -> int:
    settings = get_database_settings()
    use_test_db = target_name == "test"
    use_app_role = role == "app"
    target = settings.resolve_target(use_app_role=use_app_role, use_test_db=use_test_db)
    engine = create_postgres_engine(settings, use_app_role=use_app_role, use_test_db=use_test_db)
    try:
        inspector = inspect(engine)
        db_tables = sorted(set(inspector.get_table_names(schema="public")) - {"alembic_version"})
        non_empty: dict[str, int] = {}
        with engine.connect() as conn:
            for table_name in db_tables:
                tbl = table(table_name, schema="public")
                count = conn.execute(select(func.count()).select_from(tbl)).scalar_one()
                if count != 0:
                    non_empty[table_name] = int(count)
        result = {
            "target": target.safe_summary(),
            "checked_tables": len(db_tables),
            "is_empty": len(non_empty) == 0 and len(db_tables) == len(Base.metadata.tables),
            "non_empty_tables": non_empty,
        }
        print(json.dumps(result, indent=2))
        return 0 if result["is_empty"] else 1
    finally:
        dispose_engine(engine)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="SiriusOS PostgreSQL database inspection & verification CLI")
    parser.add_argument(
        "--target",
        choices=("dev", "test"),
        default="dev",
        help="Target PostgreSQL database cluster (default: dev)",
    )
    parser.add_argument(
        "--role",
        choices=("migrator", "app"),
        default="migrator",
        help="Database role to connect with (default: migrator)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("health", help="Check PostgreSQL connectivity, version, timezone, and migration state")
    sub.add_parser("inspect-schema", help="Inspect public tables, columns, FKs, and indexes against ORM metadata")
    sub.add_parser("verify-empty", help="Confirm all domain tables exist and contain zero pre-seeded records")

    args = parser.parse_args(argv)
    if args.command == "health":
        return _cmd_health(args.target, args.role)
    if args.command == "inspect-schema":
        return _cmd_inspect_schema(args.target, args.role)
    if args.command == "verify-empty":
        return _cmd_verify_empty(args.target, args.role)
    return 2


if __name__ == "__main__":
    sys.exit(main())
