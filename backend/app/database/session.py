from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
import re

from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import DatabaseSettings, get_database_settings

_URL_SECRET_RE = re.compile(r"(://[^:/@\s]+:)[^@\s]+(@)")


def create_postgres_engine(
    settings: DatabaseSettings | None = None,
    *,
    use_app_role: bool = False,
    use_test_db: bool | None = None,
) -> Engine:
    cfg = settings or get_database_settings()
    target = cfg.resolve_target(use_app_role=use_app_role, use_test_db=use_test_db)
    return create_engine(
        target.to_sqlalchemy_url(),
        pool_size=cfg.db_pool_size,
        max_overflow=cfg.db_max_overflow,
        pool_timeout=cfg.db_pool_timeout,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
        echo=cfg.db_echo,
        hide_parameters=True,
    )


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(
        bind=engine,
        autoflush=False,
        autocommit=False,
        expire_on_commit=False,
    )


@contextmanager
def transaction_scope(session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Provides a transactional unit of work with guaranteed rollback on errors."""
    session = session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def verify_database_health(engine: Engine) -> dict[str, object]:
    """Executes a read-only PostgreSQL connectivity, version, and timezone sanity check."""
    try:
        with engine.connect() as conn:
            row = conn.execute(
                text("SELECT current_database(), current_user, version(), current_setting('TIMEZONE')")
            ).one()
            return {
                "ok": True,
                "database": row[0],
                "user": row[1],
                "version": row[2],
                "timezone": row[3],
            }
    except SQLAlchemyError as exc:
        # Never leak raw connection strings containing passwords in returned error summaries
        first_line = str(exc).split("\n")[0]
        sanitized = _URL_SECRET_RE.sub(r"\1***\2", first_line)
        return {
            "ok": False,
            "error": exc.__class__.__name__,
            "detail": sanitized,
        }


def verify_database_role_privileges(engine: Engine) -> dict[str, bool | str]:
    """Inspect active PostgreSQL role flags to enforce least-privilege runtime boundaries."""
    with engine.connect() as conn:
        row = conn.execute(
            text(
                "SELECT current_user, r.rolsuper, r.rolbypassrls, r.rolcreaterole, r.rolcreatedb, "
                "r.rolreplication OR EXISTS(SELECT FROM pg_auth_members WHERE member=r.oid) "
                "OR has_database_privilege(current_database(),'CREATE,TEMPORARY') "
                "OR EXISTS(SELECT FROM pg_namespace WHERE has_schema_privilege(oid,'CREATE')) "
                "OR EXISTS(SELECT FROM pg_class WHERE relowner=r.oid) "
                "FROM pg_roles r WHERE r.rolname = current_user"
            )
        ).one()
        return {
            "user": str(row[0]),
            "rolsuper": bool(row[1]),
            "rolbypassrls": bool(row[2]),
            "rolcreaterole": bool(row[3]),
            "rolcreatedb": bool(row[4]),
            "unsafe_grants": bool(row[5]),
        }


def dispose_engine(engine: Engine | None) -> None:
    if engine is not None:
        engine.dispose()
