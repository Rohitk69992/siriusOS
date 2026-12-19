from __future__ import annotations

import os
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

# Strictly pin pytest execution to the isolated test cluster (127.0.0.1:5436, siriusos_test)
os.environ["SIRIUSOS_USE_TEST_DB"] = "1"

from app.core.config import DatabaseSettings, ResolvedDbTarget, get_database_settings
from app.database.base import Base
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine
import app.models  # noqa: F401

_REPO_ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def isolated_storage(tmp_path, monkeypatch):
    monkeypatch.setenv("SIRIUSOS_STORAGE_ROOT", str(tmp_path / "private-vault"))


@pytest.fixture(scope="session")
def test_settings() -> DatabaseSettings:
    get_database_settings.cache_clear()
    settings = get_database_settings()
    migrator_target: ResolvedDbTarget = settings.resolve_target(use_app_role=False, use_test_db=True)
    assert migrator_target.database == "siriusos_test"
    assert migrator_target.port == 5436
    if os.getenv("SIRIUSOS_DISPOSABLE_CLUSTER") == "1":
        assert os.name == "posix" and migrator_target.host == "127.0.0.1"
        assert settings.resolve_target(use_app_role=True).database == "siriusos_test"
        return settings
    manage_script = _REPO_ROOT / "infrastructure" / "manage_local_pg.ps1"
    proc = subprocess.run(
        [
            "powershell",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(manage_script),
            "-Action",
            "start",
            "-Mode",
            "test",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Failed starting test PostgreSQL cluster: {proc.stdout}\n{proc.stderr}"
    return settings


@pytest.fixture(scope="session")
def migrator_engine(test_settings: DatabaseSettings) -> Iterator[Engine]:
    engine = create_postgres_engine(test_settings, use_app_role=False, use_test_db=True)
    try:
        yield engine
    finally:
        dispose_engine(engine)


@pytest.fixture(scope="session")
def app_engine(test_settings: DatabaseSettings) -> Iterator[Engine]:
    engine = create_postgres_engine(test_settings, use_app_role=True, use_test_db=True)
    try:
        yield engine
    finally:
        dispose_engine(engine)


@pytest.fixture(scope="session")
def app_session_factory(app_engine: Engine) -> sessionmaker[Session]:
    return create_session_factory(app_engine)


def truncate_all_domain_tables(migrator_engine: Engine) -> None:
    """Reset all 52 domain tables cleanly while preserving alembic_version."""
    table_list = ", ".join(f'public."{name}"' for name in sorted(Base.metadata.tables.keys()))
    with migrator_engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {table_list} RESTART IDENTITY CASCADE"))


@pytest.fixture()
def clean_test_db(migrator_engine: Engine) -> Iterator[None]:
    """Guarantee an empty isolated test database before and after tests that mutate committed state."""
    truncate_all_domain_tables(migrator_engine)
    try:
        yield
    finally:
        truncate_all_domain_tables(migrator_engine)


@pytest.fixture()
def app_session(clean_test_db: None, app_session_factory: sessionmaker[Session]) -> Iterator[Session]:
    """Provide a real psycopg+SQLAlchemy Session connected as least-privilege siriusos_app."""
    session = app_session_factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()


@pytest.fixture()
def test_api_app(clean_test_db: None, app_engine: Engine, test_settings: DatabaseSettings):
    """Build a fresh isolated FastAPI app backed by test PostgreSQL (127.0.0.1:5436)."""
    from app.core.config import AppSecuritySettings
    from app.main import create_app

    sec = AppSecuritySettings(environment="test")
    app = create_app(db_settings=test_settings, security_settings=sec, engine=app_engine)
    return app, sec

