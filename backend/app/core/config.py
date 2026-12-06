from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from urllib.parse import quote_plus

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]


@dataclass(frozen=True)
class ResolvedDbTarget:
    host: str
    port: int
    database: str
    user: str
    password: str
    role_kind: str

    def to_sqlalchemy_url(self) -> str:
        u = quote_plus(self.user)
        p = quote_plus(self.password)
        return f"postgresql+psycopg://{u}:{p}@{self.host}:{self.port}/{self.database}"

    def safe_summary(self) -> str:
        return f"postgresql+psycopg://{self.user}:***@{self.host}:{self.port}/{self.database} [{self.role_kind}]"


class DatabaseSettings(BaseSettings):
    """Environment-validated PostgreSQL connection settings (never embeds hardcoded secrets)."""

    model_config = SettingsConfigDict(
        env_prefix="SIRIUSOS_",
        env_file=(
            str(_REPO_ROOT / ".local" / "siriusos.env"),
            str(_REPO_ROOT / ".env.local"),
            str(_REPO_ROOT / ".env"),
            ".env",
        ),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    db_host: str = Field(default="127.0.0.1")
    db_port: int = Field(default=5435, ge=1, le=65535)
    db_name: str = Field(default="siriusos")
    db_migration_user: str = Field(default="siriusos_migrator")
    db_migration_password: SecretStr | None = Field(default=None)
    db_app_user: str = Field(default="siriusos_app")
    db_app_password: SecretStr | None = Field(default=None)

    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_timeout: int = Field(default=30, ge=1, le=300)
    db_echo: bool = Field(default=False)

    # Isolated test cluster settings
    test_db_host: str = Field(default="127.0.0.1")
    test_db_port: int = Field(default=5436, ge=1, le=65535)
    test_db_name: str = Field(default="siriusos_test")
    test_db_migration_user: str = Field(default="siriusos_migrator")
    test_db_migration_password: SecretStr | None = Field(default=None)
    test_db_app_user: str = Field(default="siriusos_app")
    test_db_app_password: SecretStr | None = Field(default=None)

    @field_validator("db_name", "test_db_name", "db_migration_user", "db_app_user")
    @classmethod
    def validate_non_empty_identifier(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Database identifier cannot be empty.")
        return cleaned

    def resolve_target(self, *, use_app_role: bool = False, use_test_db: bool | None = None) -> ResolvedDbTarget:
        if use_test_db is None:
            use_test_db = os.environ.get("SIRIUSOS_USE_TEST_DB", "").strip().lower() in {"1", "true", "yes"}

        if use_test_db:
            host = self.test_db_host
            port = self.test_db_port
            db = self.test_db_name
            if use_app_role:
                pw = self.test_db_app_password
                user = self.test_db_app_user
                role_kind = "test-app"
            else:
                pw = self.test_db_migration_password
                user = self.test_db_migration_user
                role_kind = "test-migrator"
        else:
            host = self.db_host
            port = self.db_port
            db = self.db_name
            if use_app_role:
                pw = self.db_app_password
                user = self.db_app_user
                role_kind = "app"
            else:
                pw = self.db_migration_password
                user = self.db_migration_user
                role_kind = "migrator"

        if pw is None or not pw.get_secret_value():
            env_hint = (
                f"SIRIUSOS_{'TEST_' if use_test_db else ''}DB_"
                f"{'APP' if use_app_role else 'MIGRATION'}_PASSWORD"
            )
            raise RuntimeError(
                f"Missing required PostgreSQL password environment variable ({env_hint}) for role '{user}'."
            )

        return ResolvedDbTarget(
            host=host,
            port=port,
            database=db,
            user=user,
            password=pw.get_secret_value(),
            role_kind=role_kind,
        )


@lru_cache(maxsize=1)
def get_database_settings() -> DatabaseSettings:
    return DatabaseSettings()
