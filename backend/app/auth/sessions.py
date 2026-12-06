from __future__ import annotations

from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.audit import record_security_event
from app.auth.csrf import compute_session_csrf_token
from app.core.config import AppSecuritySettings
from app.core.security import (
    generate_csrf_nonce,
    generate_session_token,
    hash_session_token,
    is_valid_token_format,
    sanitize_user_agent,
    summarize_device,
)
from app.models.owner import Owner, OwnerSession


def create_session_for_owner(
    db: Session,
    *,
    owner: Owner,
    client_ip: str | None,
    user_agent: str | None,
    request_id: str | None,
    settings: AppSecuritySettings,
    now: datetime | None = None,
) -> tuple[OwnerSession, str, str]:
    """
    Create a PostgreSQL-backed opaque session enforcing max active session ceiling
    by revoking oldest active sessions first. Never persists the raw session token.
    """
    ref_now = now or datetime.now(timezone.utc)
    clean_ua = sanitize_user_agent(user_agent)

    # Lock active session set for this owner to enforce ceiling atomically under concurrency
    active_sessions = list(
        db.scalars(
            select(OwnerSession)
            .where(
                OwnerSession.owner_id == owner.id,
                OwnerSession.revoked_at.is_(None),
                OwnerSession.expires_at > ref_now,
            )
            .order_by(OwnerSession.created_at.asc())
            .with_for_update()
        ).all()
    )

    excess = len(active_sessions) - settings.max_active_sessions + 1
    if excess > 0:
        for old_sess in active_sessions[:excess]:
            old_sess.revoked_at = ref_now
        record_security_event(
            db,
            event_type="session_evicted_limit",
            outcome="info",
            owner_id=owner.id,
            client_ip=client_ip,
            request_id=request_id,
            details={"evicted_count": excess, "max_active_sessions": settings.max_active_sessions},
        )

    raw_token = generate_session_token()
    csrf_nonce = generate_csrf_nonce()
    session_id = uuid.uuid4()
    session_obj = OwnerSession(
        id=session_id,
        owner_id=owner.id,
        token_hash=hash_session_token(raw_token),
        csrf_nonce=csrf_nonce,
        credential_version=owner.credential_version,
        user_agent=clean_ua,
        device_summary=summarize_device(clean_ua),
        ip_address=client_ip,
        created_at=ref_now,
        last_seen_at=ref_now,
        expires_at=ref_now + settings.absolute_lifetime_delta,
    )
    db.add(session_obj)
    csrf_token = compute_session_csrf_token(
        session_id=session_id,
        csrf_nonce=csrf_nonce,
        settings=settings,
    )
    return session_obj, raw_token, csrf_token


def validate_session_token(
    db: Session,
    *,
    raw_token: str | None,
    settings: AppSecuritySettings,
    now: datetime | None = None,
) -> tuple[Owner, OwnerSession] | None:
    """
    Verify an opaque cookie token against PostgreSQL session & owner state.
    Enforces existence, owner active flag, non-revocation, absolute lifetime,
    idle timeout, credential_version match, and atomic bounded last_seen_at refresh.
    """
    if raw_token is None or not is_valid_token_format(raw_token):
        return None

    ref_now = now or datetime.now(timezone.utc)
    digest = hash_session_token(raw_token)
    row = db.execute(
        select(OwnerSession, Owner)
        .join(Owner, Owner.id == OwnerSession.owner_id)
        .where(OwnerSession.token_hash == digest)
    ).first()
    if row is None:
        return None

    sess, owner = row[0], row[1]
    if not owner.is_active:
        return None
    if sess.revoked_at is not None:
        return None
    if ref_now >= sess.expires_at:
        return None
    if (ref_now - sess.last_seen_at) >= settings.idle_timeout_delta:
        return None
    if sess.credential_version != owner.credential_version:
        return None

    # Bounded last_seen_at update: avoid excessive DB writes on every request while preserving
    # exact idle timeout enforcement and ensuring concurrent revocation cannot be reversed.
    idle_seconds = max(1, int(settings.idle_timeout_delta.total_seconds()))
    effective_interval = (
        0
        if settings.session_touch_interval_seconds == 0
        else min(settings.session_touch_interval_seconds, max(1, idle_seconds // 4))
    )
    if (ref_now - sess.last_seen_at) >= timedelta(seconds=effective_interval):
        updated_id = db.scalar(
            update(OwnerSession)
            .where(
                OwnerSession.id == sess.id,
                OwnerSession.revoked_at.is_(None),
                OwnerSession.expires_at > ref_now,
                OwnerSession.credential_version == owner.credential_version,
            )
            .values(last_seen_at=ref_now)
            .returning(OwnerSession.id)
        )
        if updated_id is None:
            return None
        sess.last_seen_at = ref_now

    return owner, sess


def list_active_owner_sessions(
    db: Session,
    *,
    owner_id: uuid.UUID,
    settings: AppSecuritySettings,
    now: datetime | None = None,
) -> list[OwnerSession]:
    ref_now = now or datetime.now(timezone.utc)
    idle_cutoff = ref_now - settings.idle_timeout_delta
    return list(
        db.scalars(
            select(OwnerSession)
            .where(
                OwnerSession.owner_id == owner_id,
                OwnerSession.revoked_at.is_(None),
                OwnerSession.expires_at > ref_now,
                OwnerSession.last_seen_at > idle_cutoff,
            )
            .order_by(OwnerSession.last_seen_at.desc())
        ).all()
    )


def revoke_single_session(
    db: Session,
    *,
    owner_id: uuid.UUID,
    session_id: uuid.UUID,
    now: datetime | None = None,
) -> bool:
    ref_now = now or datetime.now(timezone.utc)
    revoked_id = db.scalar(
        update(OwnerSession)
        .where(
            OwnerSession.id == session_id,
            OwnerSession.owner_id == owner_id,
            OwnerSession.revoked_at.is_(None),
        )
        .values(revoked_at=ref_now)
        .returning(OwnerSession.id)
    )
    return revoked_id is not None


def revoke_all_owner_sessions(
    db: Session,
    *,
    owner_id: uuid.UUID,
    now: datetime | None = None,
) -> int:
    ref_now = now or datetime.now(timezone.utc)
    result = db.execute(
        update(OwnerSession)
        .where(
            OwnerSession.owner_id == owner_id,
            OwnerSession.revoked_at.is_(None),
        )
        .values(revoked_at=ref_now)
    )
    return int(result.rowcount or 0)
