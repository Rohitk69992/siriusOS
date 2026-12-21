from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class Owner(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single active owner foundation for authentication (zero seeded default accounts)."""

    __tablename__ = "owners"
    __table_args__ = (
        CheckConstraint("char_length(trim(username)) > 0", name="username_nonempty"),
        CheckConstraint("is_singleton = true", name="single_owner_only"),
        CheckConstraint("credential_version >= 1", name="positive_credential_version"),
    )

    username: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    display_name: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    is_singleton: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        unique=True,
        default=True,
        server_default=text("true"),
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    credential_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    password_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OwnerSession(UUIDPrimaryKeyMixin, Base):
    """Opaque PostgreSQL-backed owner browser session with server-bound CSRF nonce and credential pinning."""

    __tablename__ = "owner_sessions"
    __table_args__ = (
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        CheckConstraint("credential_version >= 1", name="positive_credential_version"),
        CheckConstraint("char_length(csrf_nonce) >= 32", name="nonempty_csrf_nonce"),
        Index("ix_owner_sessions_owner_active", "owner_id", postgresql_where=text("revoked_at IS NULL")),
        Index("ix_owner_sessions_expires_at", "expires_at"),
    )

    owner_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("owners.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    csrf_nonce: Mapped[str] = mapped_column(Text, nullable=False)
    credential_version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    device_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ip_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LoginAttempt(UUIDPrimaryKeyMixin, Base):
    """Audit history for owner login attempts."""

    __tablename__ = "login_attempts"
    __table_args__ = (
        Index("ix_login_attempts_attempted_at_desc", text("attempted_at DESC")),
        Index("ix_login_attempts_ip_attempted_at", "ip_address", text("attempted_at DESC")),
    )

    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    ip_address: Mapped[str | None] = mapped_column(Text, nullable=True)
    user_agent: Mapped[str | None] = mapped_column(Text, nullable=True)
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(Text, nullable=True)


class SecurityEvent(UUIDPrimaryKeyMixin, Base):
    """Security audit trail recording authentication, session, CSRF, rate-limit, and recovery events."""

    __tablename__ = "security_events"
    __table_args__ = (
        CheckConstraint("outcome IN ('success', 'failure', 'denied', 'info')", name="valid_outcome"),
        Index("ix_security_events_occurred_at_desc", text("occurred_at DESC")),
        Index("ix_security_events_event_type_ts", "event_type", text("occurred_at DESC")),
    )

    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("owners.id", ondelete="SET NULL"),
        nullable=True,
    )
    event_type: Mapped[str] = mapped_column(Text, nullable=False)
    outcome: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="info",
        server_default=text("'info'"),
    )
    client_ip: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_id: Mapped[str | None] = mapped_column(Text, nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class AuthRateLimitBucket(Base):
    """Atomic PostgreSQL rate-limit bucket preventing concurrent brute-force bypass."""

    __tablename__ = "auth_rate_limit_buckets"
    __table_args__ = (
        CheckConstraint("char_length(trim(bucket_key)) > 0", name="bucket_key_nonempty"),
        CheckConstraint("scope IN ('ip', 'global')", name="valid_scope"),
        CheckConstraint("failure_count >= 0", name="nonnegative_failures"),
        CheckConstraint("pending_attempts >= 0", name="nonnegative_pending"),
        CheckConstraint("total_throttles >= 0", name="nonnegative_throttles"),
        Index("ix_auth_rate_limit_buckets_updated_at", "updated_at"),
    )

    bucket_key: Mapped[str] = mapped_column(Text, primary_key=True)
    scope: Mapped[str] = mapped_column(Text, nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    failure_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    pending_attempts: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    total_throttles: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class OwnerBootstrapToken(UUIDPrimaryKeyMixin, Base):
    """Short-lived, single-use CLI-issued token authorizing first-time owner password creation."""

    __tablename__ = "owner_bootstrap_tokens"
    __table_args__ = (
        CheckConstraint("char_length(token_hash) = 64", name="valid_token_hash_len"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        CheckConstraint("consumed_at IS NULL OR revoked_at IS NULL", name="not_consumed_and_revoked"),
        Index(
            "ix_owner_bootstrap_tokens_active",
            "expires_at",
            postgresql_where=text("consumed_at IS NULL AND revoked_at IS NULL"),
        ),
    )

    token_hash: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    issued_by_host: Mapped[str | None] = mapped_column(Text, nullable=True)
    consumed_by_ip: Mapped[str | None] = mapped_column(Text, nullable=True)
