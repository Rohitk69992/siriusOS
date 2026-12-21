from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid

from sqlalchemy import delete, or_
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import AppSecuritySettings
from app.core.logging import get_security_logger, redact_mapping, sanitize_log_text
from app.database.session import transaction_scope
from app.models.owner import (
    AuthRateLimitBucket,
    LoginAttempt,
    OwnerBootstrapToken,
    OwnerSession,
    SecurityEvent,
)
from app.models.workspace import ApiIdempotencyKey

_logger = get_security_logger()


def record_security_event(
    db: Session,
    *,
    event_type: str,
    outcome: str,
    owner_id: uuid.UUID | None = None,
    client_ip: str | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> SecurityEvent:
    """Persist a sanitized security event in the supplied DB session and emit structured logs."""
    clean_ip = sanitize_log_text(client_ip, max_length=64)
    clean_req_id = sanitize_log_text(request_id, max_length=64)
    clean_event_type = sanitize_log_text(event_type, max_length=64) or "security_event"
    clean_outcome = outcome if outcome in {"success", "failure", "denied", "info"} else "info"
    clean_details = redact_mapping(details)

    event = SecurityEvent(
        owner_id=owner_id,
        event_type=clean_event_type,
        outcome=clean_outcome,
        client_ip=clean_ip,
        request_id=clean_req_id,
        details=clean_details,
    )
    db.add(event)
    _logger.info(
        clean_event_type,
        extra={
            "security_fields": {
                "event_type": clean_event_type,
                "outcome": clean_outcome,
                "owner_id": str(owner_id) if owner_id else None,
                "client_ip": clean_ip,
                "request_id": clean_req_id,
                **clean_details,
            }
        },
    )
    return event


def record_security_event_isolated(
    session_factory: sessionmaker[Session],
    *,
    event_type: str,
    outcome: str,
    owner_id: uuid.UUID | None = None,
    client_ip: str | None = None,
    request_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Persist a security event in its own committed transaction so denials survive outer rollbacks."""
    with transaction_scope(session_factory) as db:
        record_security_event(
            db,
            event_type=event_type,
            outcome=outcome,
            owner_id=owner_id,
            client_ip=client_ip,
            request_id=request_id,
            details=details,
        )


def cleanup_security_data(
    db: Session,
    *,
    settings: AppSecuritySettings,
    now: datetime | None = None,
    prune_security_events: bool = False,
) -> dict[str, int]:
    """
    Remove expired/stale security records cleanly without ever deleting active sessions
    or indiscriminately wiping recent security audit logs.
    """
    ref_now = now or datetime.now(timezone.utc)
    revoked_cutoff = ref_now - timedelta(days=settings.revoked_session_retention_days)
    attempt_cutoff = ref_now - timedelta(days=settings.login_attempt_retention_days)
    bucket_cutoff = ref_now - timedelta(seconds=settings.rate_limit_window_seconds * 2)

    deleted_sessions = db.execute(
        delete(OwnerSession).where(
            or_(
                OwnerSession.expires_at < ref_now,
                (OwnerSession.revoked_at.is_not(None)) & (OwnerSession.revoked_at < revoked_cutoff),
            )
        )
    ).rowcount or 0

    deleted_attempts = db.execute(
        delete(LoginAttempt).where(LoginAttempt.attempted_at < attempt_cutoff)
    ).rowcount or 0

    deleted_buckets = db.execute(
        delete(AuthRateLimitBucket).where(
            AuthRateLimitBucket.pending_attempts == 0,
            AuthRateLimitBucket.updated_at < bucket_cutoff,
            or_(
                AuthRateLimitBucket.locked_until.is_(None),
                AuthRateLimitBucket.locked_until < ref_now,
            ),
        )
    ).rowcount or 0

    deleted_bootstrap_tokens = db.execute(
        delete(OwnerBootstrapToken).where(
            or_(
                OwnerBootstrapToken.expires_at < ref_now,
                OwnerBootstrapToken.consumed_at < revoked_cutoff,
                OwnerBootstrapToken.revoked_at < revoked_cutoff,
            )
        )
    ).rowcount or 0

    deleted_events = 0
    if prune_security_events:
        event_cutoff = ref_now - timedelta(days=settings.security_event_retention_days)
        deleted_events = db.execute(
            delete(SecurityEvent).where(SecurityEvent.occurred_at < event_cutoff)
        ).rowcount or 0

    deleted_idempotency_keys = db.execute(
        delete(ApiIdempotencyKey).where(ApiIdempotencyKey.expires_at < ref_now)
    ).rowcount or 0

    return {
        "deleted_sessions": int(deleted_sessions),
        "deleted_login_attempts": int(deleted_attempts),
        "deleted_rate_limit_buckets": int(deleted_buckets),
        "deleted_bootstrap_tokens": int(deleted_bootstrap_tokens),
        "deleted_security_events": int(deleted_events),
        "deleted_idempotency_keys": int(deleted_idempotency_keys),
    }
