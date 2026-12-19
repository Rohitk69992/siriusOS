from __future__ import annotations

from datetime import timedelta
from functools import lru_cache
import ipaddress
import os
from pathlib import Path
import secrets
from dataclasses import dataclass
from typing import Any, Literal
from urllib.parse import quote_plus, urlparse

from pydantic import Field, PrivateAttr, SecretStr, field_validator, model_validator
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
        hide_input_in_errors=True,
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


_PLACEHOLDER_PATTERNS = ("replace-with", "changeme", "default", "insecure", "placeholder")


def _parse_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        if raw.startswith("["):
            import json

            parsed = json.loads(raw)
            if not isinstance(parsed, list):
                raise ValueError("Expected JSON list of strings.")
            return [str(item).strip() for item in parsed if str(item).strip()]
        return [item.strip() for item in raw.split(",") if item.strip()]
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    raise ValueError("Invalid list setting format.")


class AppSecuritySettings(BaseSettings):
    """Environment-validated application & authentication security configuration."""

    model_config = SettingsConfigDict(
        hide_input_in_errors=True,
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

    _ephemeral_csrf_key: bytes = PrivateAttr(default_factory=lambda: secrets.token_bytes(32))

    environment: Literal["development", "test", "production"] = Field(default="development")
    app_title: str = Field(default="SiriusOS Authentication & Security Foundation")

    # Cookie & CSRF protection
    csrf_secret_key: SecretStr | None = Field(default=None)
    session_cookie_name: str | None = Field(default=None)
    preauth_csrf_cookie_name: str | None = Field(default=None)
    session_cookie_secure: bool | None = Field(default=None)
    session_cookie_samesite: Literal["strict", "lax"] = Field(default="strict")

    # Session lifecycle defaults
    session_idle_timeout_minutes: int = Field(default=60, ge=1, le=1440)
    session_idle_timeout_seconds: int | None = Field(default=None, ge=1, le=86400)
    session_absolute_lifetime_hours: int = Field(default=168, ge=1, le=720)
    session_absolute_lifetime_seconds: int | None = Field(default=None, ge=1, le=2592000)
    session_touch_interval_seconds: int = Field(default=60, ge=0, le=600)
    max_active_sessions: int = Field(default=10, ge=1, le=50)

    # NIST SP 800-63B-4 / OWASP aligned password & Argon2id policy
    password_min_length: int = Field(default=15, ge=15, le=64)
    password_max_length: int = Field(default=128, ge=64, le=256)
    argon2_memory_cost_kib: int = Field(default=65536, ge=19456, le=1048576)
    argon2_time_cost: int = Field(default=3, ge=2, le=20)
    argon2_parallelism: int = Field(default=1, ge=1, le=16)
    argon2_max_concurrent_verifications: int = Field(default=4, ge=1, le=32)

    # Persistent rate limiting & DoS guard
    rate_limit_window_seconds: int = Field(default=900, ge=5, le=86400)
    rate_limit_ip_max_failures: int = Field(default=5, ge=1, le=100)
    rate_limit_global_max_failures: int = Field(default=15, ge=2, le=500)
    rate_limit_setup_max_failures: int = Field(default=5, ge=1, le=50)
    rate_limit_password_change_max_failures: int = Field(default=5, ge=1, le=50)
    rate_limit_base_cooldown_seconds: int = Field(default=30, ge=1, le=3600)
    rate_limit_max_cooldown_seconds: int = Field(default=900, ge=5, le=86400)
    max_auth_request_bytes: int = Field(default=8192, ge=1024, le=65536)
    max_api_request_bytes: int = Field(default=2 * 1024 * 1024, ge=65536, le=16 * 1024 * 1024)
    max_import_request_bytes: int = Field(default=10 * 1024 * 1024, ge=65536, le=32 * 1024 * 1024)
    storage_root: Path | None = None
    storage_staging_root: Path | None = None
    storage_quarantine_root: Path | None = None
    storage_quota_bytes: int = Field(default=10 * 1024**3, gt=0)
    storage_free_bytes: int = Field(default=256 * 1024**2, ge=0)
    storage_max_file_bytes: int = Field(default=50 * 1024**2, gt=0, le=256 * 1024**2)
    storage_staging_max_bytes: int = Field(default=256 * 1024**2, gt=0)
    storage_quarantine_max_bytes: int = Field(default=128 * 1024**2, ge=0)
    storage_quarantine_retention_hours: int = Field(default=168, ge=1, le=2160)
    storage_quarantine_enabled: bool = True
    storage_verify_on_full_download: bool = True

    @field_validator("storage_verify_on_full_download")
    @classmethod
    def require_integrity(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Storage integrity verification cannot be disabled")
        return value
    storage_slots: int = Field(default=2, ge=1, le=16)
    storage_read_slots: int = Field(default=16, ge=1, le=128)
    storage_timeout_seconds: int = Field(default=120, ge=1, le=3600)
    storage_retention_hours: int = Field(default=24, ge=1)
    storage_reservation_ttl_seconds: int = Field(default=300, ge=30, le=3600)
    storage_max_multipart_fields: int = Field(default=6, ge=1, le=20)
    storage_types: str = "pdf,png,jpg,jpeg,txt,md,zip"
    max_upload_request_bytes: int = Field(
        default=51 * 1024 * 1024, ge=1024 * 1024, le=256 * 1024 * 1024
    )
    # Backup & Disaster Recovery (Phase 2.7)
    backup_root: Path | None = None
    backup_secondary_root: Path | None = None
    backup_secondary_marker_id: str | None = None
    backup_key_file: Path | None = None
    backup_require_encryption: bool = True
    backup_retention_daily: int = Field(default=7, ge=1, le=365)
    backup_retention_weekly: int = Field(default=4, ge=0, le=104)
    backup_retention_monthly: int = Field(default=6, ge=0, le=120)
    backup_min_free_bytes: int = Field(default=512 * 1024 * 1024, ge=0)
    backup_copy_buffer_bytes: int = Field(default=1024 * 1024, ge=65536, le=16 * 1024 * 1024)
    backup_pg_timeout_seconds: int = Field(default=300, ge=10, le=7200)
    max_json_nesting_depth: int = Field(default=32, ge=8, le=128)
    idempotency_ttl_hours: int = Field(default=24, ge=1, le=168)
    api_default_page_size: int = Field(default=50, ge=10, le=100)
    api_max_page_size: int = Field(default=200, ge=50, le=500)

    # First-time owner bootstrap authorization policy
    bootstrap_setup_enabled: bool | None = Field(default=None)
    bootstrap_production_explicitly_enabled: bool = Field(default=False)
    bootstrap_token_ttl_minutes: int = Field(default=15, ge=1, le=120)
    bootstrap_token_ttl_seconds: int | None = Field(default=None, ge=1, le=7200)
    bootstrap_allowed_cidrs: list[str] = Field(
        default_factory=lambda: ["127.0.0.1/32", "::1/128"]
    )

    # Network, Host, Origin, and Proxy trust boundaries
    allowed_origins: list[str] = Field(
        default_factory=lambda: [
            "http://127.0.0.1:5173",
            "http://localhost:5173",
            "http://127.0.0.1:8000",
            "http://localhost:8000",
        ]
    )
    trusted_hosts: list[str] = Field(default_factory=lambda: ["127.0.0.1", "localhost", "testserver"])
    trusted_proxy_cidrs: list[str] = Field(default_factory=list)

    # Security retention windows
    login_attempt_retention_days: int = Field(default=30, ge=1, le=3650)
    revoked_session_retention_days: int = Field(default=30, ge=1, le=3650)
    security_event_retention_days: int = Field(default=180, ge=7, le=3650)

    @field_validator(
        "allowed_origins",
        "trusted_hosts",
        "trusted_proxy_cidrs",
        "bootstrap_allowed_cidrs",
        mode="before",
    )
    @classmethod
    def _coerce_lists(cls, value: Any) -> list[str]:
        return _parse_str_list(value)

    @field_validator("allowed_origins")
    @classmethod
    def _validate_origins(cls, origins: list[str]) -> list[str]:
        cleaned: list[str] = []
        for origin in origins:
            if "*" in origin:
                raise ValueError("Wildcard CORS origins are strictly prohibited.")
            parsed = urlparse(origin)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError(f"Invalid origin format: {origin!r}")
            cleaned.append(f"{parsed.scheme}://{parsed.netloc}".lower())
        return cleaned

    @field_validator("trusted_hosts")
    @classmethod
    def _validate_hosts(cls, hosts: list[str]) -> list[str]:
        if not hosts:
            raise ValueError("At least one trusted host must be configured.")
        for host in hosts:
            if "*" in host:
                raise ValueError("Wildcard trusted hosts are prohibited.")
        return [h.lower() for h in hosts]

    @field_validator("trusted_proxy_cidrs", "bootstrap_allowed_cidrs")
    @classmethod
    def _validate_proxy_cidrs(cls, cidrs: list[str]) -> list[str]:
        for cidr in cidrs:
            net = ipaddress.ip_network(cidr, strict=False)
            if net.prefixlen == 0:
                raise ValueError("Unrestricted 0.0.0.0/0 or ::/0 CIDRs are strictly prohibited.")
        return cidrs

    @model_validator(mode="after")
    def _validate_environment_invariants(self) -> AppSecuritySettings:
        if self.password_max_length < self.password_min_length:
            raise ValueError("password_max_length must be >= password_min_length.")
        if self.rate_limit_max_cooldown_seconds < self.rate_limit_base_cooldown_seconds:
            raise ValueError("rate_limit_max_cooldown_seconds must be >= rate_limit_base_cooldown_seconds.")

        if self.environment == "production":
            if self.csrf_secret_key is None:
                raise ValueError("SIRIUSOS_CSRF_SECRET_KEY is mandatory in production.")
            raw_secret = self.csrf_secret_key.get_secret_value().strip()
            if len(raw_secret) < 32:
                raise ValueError("SIRIUSOS_CSRF_SECRET_KEY must be at least 32 characters in production.")
            if len(set(raw_secret)) < 10:
                raise ValueError(
                    "SIRIUSOS_CSRF_SECRET_KEY lacks sufficient entropy/character diversity in production."
                )
            lowered = raw_secret.lower()
            if any(pat in lowered for pat in _PLACEHOLDER_PATTERNS):
                raise ValueError("SIRIUSOS_CSRF_SECRET_KEY contains a disallowed placeholder string.")

            if self.session_cookie_secure is False:
                raise ValueError("Insecure session_cookie_secure=False is prohibited in production.")

            if not self.allowed_origins:
                raise ValueError("Production requires at least one explicit HTTPS allowed_origin.")
            for origin in self.allowed_origins:
                if not origin.startswith("https://"):
                    raise ValueError(f"Production allowed_origins must use HTTPS: {origin}")
                parsed_origin = urlparse(origin)
                if parsed_origin.hostname in {"0.0.0.0", None}:
                    raise ValueError(f"Unsafe production origin hostname: {origin}")

            for host in self.trusted_hosts:
                if host in {"testserver", "0.0.0.0"}:
                    raise ValueError(f"Development/test host {host!r} is prohibited in production trusted_hosts.")

            if self.session_idle_timeout_seconds is not None and self.session_idle_timeout_seconds < 60:
                raise ValueError("Production idle timeout must be >= 60 seconds.")

            if self.bootstrap_setup_enabled is True and not self.bootstrap_production_explicitly_enabled:
                raise ValueError(
                    "Enabling bootstrap setup in production requires bootstrap_production_explicitly_enabled=true."
                )
            if self.resolved_bootstrap_setup_enabled:
                for cidr in self.bootstrap_allowed_cidrs:
                    net = ipaddress.ip_network(cidr, strict=False)
                    if not (net.is_loopback or net.is_private):
                        raise ValueError(
                            f"Production bootstrap_allowed_cidrs must restrict access to loopback/private ranges: {cidr}"
                        )

        cookie_name = self.resolved_session_cookie_name
        if cookie_name.startswith("__Host-") and not self.resolved_cookie_secure:
            raise ValueError("__Host- cookies require Secure=True.")
        if self.resolved_preauth_cookie_name.startswith("__Host-") and not self.resolved_cookie_secure:
            raise ValueError("__Host- preauth CSRF cookie requires Secure=True.")

        supported_types = {"pdf", "png", "jpg", "jpeg", "txt", "md", "zip"}
        parsed_types = [t.strip().lower() for t in self.storage_types.split(",") if t.strip()]
        if not parsed_types:
            raise ValueError("storage_types must contain at least one allowed extension.")
        unsupported = sorted(set(parsed_types) - supported_types)
        if unsupported:
            raise ValueError(f"Unsupported storage_types entries: {', '.join(unsupported)}")

        repo_resolved = _REPO_ROOT.resolve()
        for field_name in (
            "storage_root",
            "storage_staging_root",
            "storage_quarantine_root",
            "backup_root",
            "backup_secondary_root",
            "backup_key_file",
        ):
            raw_path: Path | None = getattr(self, field_name)
            if raw_path is None:
                continue
            if ".." in raw_path.parts:
                raise ValueError(f"{field_name} must not contain parent-traversal ('..') segments.")
            if not raw_path.is_absolute():
                raise ValueError(f"{field_name} must be an absolute path outside the repository.")
            if raw_path.resolve(strict=False).is_relative_to(repo_resolved):
                raise ValueError(f"{field_name} must not reside inside the Git repository tree.")

        storage_paths = [
            p.resolve(strict=False)
            for p in (self.storage_root, self.storage_staging_root, self.storage_quarantine_root)
            if p is not None
        ]
        for backup_field in ("backup_root", "backup_secondary_root"):
            bpath: Path | None = getattr(self, backup_field)
            if bpath is None:
                continue
            b_resolved = bpath.resolve(strict=False)
            for spath in storage_paths:
                if b_resolved.is_relative_to(spath) or spath.is_relative_to(b_resolved):
                    raise ValueError(
                        f"{backup_field} must not overlap with private storage directories."
                    )
        if self.backup_root is not None and self.backup_secondary_root is not None:
            p_res = self.backup_root.resolve(strict=False)
            s_res = self.backup_secondary_root.resolve(strict=False)
            if p_res.is_relative_to(s_res) or s_res.is_relative_to(p_res):
                raise ValueError("backup_root and backup_secondary_root must not overlap.")

        if self.environment == "production":
            if self.storage_max_file_bytes > self.max_upload_request_bytes:
                raise ValueError("Production storage_max_file_bytes must be <= max_upload_request_bytes.")
            if self.storage_max_file_bytes > self.storage_quota_bytes:
                raise ValueError("Production storage_max_file_bytes must be <= storage_quota_bytes.")
            if self.storage_max_file_bytes > self.storage_staging_max_bytes:
                raise ValueError("Production storage_max_file_bytes must be <= storage_staging_max_bytes.")

        return self

    def validate_deployment(self, db: DatabaseSettings, mode: str) -> None:
        target = db.resolve_target(use_app_role=True)
        proxies = self.parsed_trusted_proxies
        if (mode not in {"server-review", "server"} or self.resolved_bootstrap_setup_enabled
                or self.environment != "production" or not self.resolved_cookie_secure
                or len(self.allowed_origins) != 1 or len(proxies) != 1
                or self.trusted_hosts != [urlparse(self.allowed_origins[0]).hostname]
                or not proxies[0].is_private or proxies[0].prefixlen != proxies[0].max_prefixlen
                or not self.storage_root or not self.backup_require_encryption
                or self.storage_max_file_bytes >= self.max_upload_request_bytes
                or self.max_upload_request_bytes > 51 * 1024**2
                or os.getenv("SIRIUSOS_USE_TEST_DB") != "0" or db.db_echo
                or (target.host, target.port, target.database, target.user)
                != ("db", 5432, "celestial_recovery", "siriusos_app")
                or len(set(target.password)) < 10 or len(target.password) < 32
                or target.password == self.csrf_secret_key.get_secret_value()):
            raise RuntimeError("Unsafe production deployment profile.")

    @property
    def allowed_storage_extensions(self) -> tuple[str, ...]:
        seen: list[str] = []
        for raw in self.storage_types.split(","):
            norm = raw.strip().lower().lstrip(".")
            if norm and norm not in seen:
                seen.append(norm)
        return tuple(seen)

    @property
    def resolved_cookie_secure(self) -> bool:
        if self.session_cookie_secure is not None:
            return self.session_cookie_secure
        return self.environment == "production"

    @property
    def resolved_session_cookie_name(self) -> str:
        if self.session_cookie_name:
            return self.session_cookie_name.strip()
        return "__Host-siriusos_session" if self.resolved_cookie_secure else "siriusos_session"

    @property
    def resolved_preauth_cookie_name(self) -> str:
        if self.preauth_csrf_cookie_name:
            return self.preauth_csrf_cookie_name.strip()
        return "__Host-siriusos_preauth_csrf" if self.resolved_cookie_secure else "siriusos_preauth_csrf"

    @property
    def csrf_secret_bytes(self) -> bytes:
        if self.csrf_secret_key is not None and self.csrf_secret_key.get_secret_value():
            return self.csrf_secret_key.get_secret_value().encode("utf-8")
        if self.environment == "production":
            raise RuntimeError("Missing CSRF secret in production.")
        return self._ephemeral_csrf_key

    @property
    def idle_timeout_delta(self) -> timedelta:
        if self.session_idle_timeout_seconds is not None:
            return timedelta(seconds=self.session_idle_timeout_seconds)
        return timedelta(minutes=self.session_idle_timeout_minutes)

    @property
    def absolute_lifetime_delta(self) -> timedelta:
        if self.session_absolute_lifetime_seconds is not None:
            return timedelta(seconds=self.session_absolute_lifetime_seconds)
        return timedelta(hours=self.session_absolute_lifetime_hours)

    @property
    def parsed_trusted_proxies(self) -> list[ipaddress._BaseNetwork]:
        return [ipaddress.ip_network(c, strict=False) for c in self.trusted_proxy_cidrs]

    @property
    def resolved_bootstrap_setup_enabled(self) -> bool:
        if self.bootstrap_setup_enabled is not None:
            return self.bootstrap_setup_enabled
        return self.environment != "production"

    @property
    def bootstrap_token_ttl_delta(self) -> timedelta:
        if self.bootstrap_token_ttl_seconds is not None:
            return timedelta(seconds=self.bootstrap_token_ttl_seconds)
        return timedelta(minutes=self.bootstrap_token_ttl_minutes)

    @property
    def parsed_bootstrap_allowed_networks(self) -> list[ipaddress._BaseNetwork]:
        return [ipaddress.ip_network(c, strict=False) for c in self.bootstrap_allowed_cidrs]

    def is_bootstrap_client_allowed(self, client_ip: str) -> bool:
        if not self.resolved_bootstrap_setup_enabled:
            return False
        try:
            addr = ipaddress.ip_address(client_ip)
        except ValueError:
            return False
        return any(addr in net for net in self.parsed_bootstrap_allowed_networks)


@lru_cache(maxsize=1)
def get_security_settings() -> AppSecuritySettings:
    return AppSecuritySettings()
