from __future__ import annotations

import pytest
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError

from app.core.config import DatabaseSettings
from app.database.session import dispose_engine, verify_database_health


def test_migrator_health_check(migrator_engine: Engine) -> None:
    result = verify_database_health(migrator_engine)
    assert result["ok"] is True
    assert result["database"] == "siriusos_test"
    assert result["user"] == "siriusos_migrator"
    assert "PostgreSQL 18" in str(result["version"])
    assert result["timezone"] == "UTC"


def test_app_role_health_check(app_engine: Engine) -> None:
    result = verify_database_health(app_engine)
    assert result["ok"] is True
    assert result["database"] == "siriusos_test"
    assert result["user"] == "siriusos_app"


def test_safe_summary_and_error_masking_never_leak_secrets(test_settings: DatabaseSettings) -> None:
    target = test_settings.resolve_target(use_app_role=True, use_test_db=True)
    summary = target.safe_summary()
    assert target.password not in summary
    assert "***" in summary

    bogus_secret = "UltraSecretWrongPass999!"
    bad_url = f"postgresql+psycopg://{target.user}:{bogus_secret}@{target.host}:{target.port}/{target.database}"
    bad_engine = create_engine(bad_url, connect_args={"connect_timeout": 2})
    try:
        health = verify_database_health(bad_engine)
        assert health["ok"] is False
        assert bogus_secret not in str(health.get("detail", ""))
    finally:
        dispose_engine(bad_engine)


def test_app_role_cannot_execute_ddl_privileges(app_engine: Engine) -> None:
    with app_engine.connect() as conn:
        with pytest.raises(SQLAlchemyError):
            conn.execute(text("CREATE TABLE public.unauthorized_ddl_probe (id int)"))
            conn.commit()
        conn.rollback()

        with pytest.raises(SQLAlchemyError):
            conn.execute(text("DROP TABLE public.alembic_version"))
            conn.commit()
        conn.rollback()
