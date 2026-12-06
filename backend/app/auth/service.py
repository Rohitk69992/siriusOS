from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.auth.audit import record_security_event, record_security_event_isolated
from app.auth.password import Argon2PasswordService, validate_password_policy
from app.auth.rate_limits import (
    acquire_verification_slot,
    clear_rate_limit_buckets,
    release_verification_slot,
)
from app.auth.sessions import create_session_for_owner, revoke_all_owner_sessions
from app.core.config import AppSecuritySettings
from app.core.exceptions import (
    AuthenticationFailedError,
    OwnerAlreadyExistsError,
    OwnerUninitializedError,
    PasswordPolicyError,
    RateLimitExceededError,
    SessionInvalidError,
)
from app.database.session import transaction_scope
from app.models.owner import Owner, OwnerSession


@dataclass(frozen=True)
class UnlockResult:
    owner_id: uuid.UUID
    username: str
    display_name: str
    password_updated_at: datetime | None
    session_id: uuid.UUID
    raw_token: str
    csrf_token: str
    expires_at: datetime


@dataclass(frozen=True)
class PasswordChangeResult:
    revoked_sessions: int


def initialize_owner(
    session_factory: sessionmaker[Session],
    *,
    username: str,
    display_name: str,
    password: str,
    confirm_password: str,
    password_service: Argon2PasswordService,
    settings: AppSecuritySettings,
) -> Owner:
    """
    Create the single SiriusOS owner record via restricted CLI.
    Rejects empty/duplicate owners and relies on PostgreSQL unique singleton constraints
    so concurrent initializations fail cleanly.
    """
    clean_username = username.strip()
    if not clean_username:
        raise PasswordPolicyError("Username cannot be empty.")
    if password != confirm_password:
        raise PasswordPolicyError("Password and confirmation do not match.")

    with session_factory() as db:
        existing_count = db.scalar(select(func.count()).select_from(Owner)) or 0
        if existing_count > 0:
            raise OwnerAlreadyExistsError("Owner identity already initialized.")

    normalized_pw = validate_password_policy(
        password,
        username=clean_username,
        settings=settings,
    )
    hashed = password_service.hash_password(normalized_pw)
    now = datetime.now(timezone.utc)

    try:
        with transaction_scope(session_factory) as db:
            owner = Owner(
                username=clean_username,
                display_name=display_name.strip(),
                password_hash=hashed,
                is_singleton=True,
                is_active=True,
                credential_version=1,
                password_updated_at=now,
            )
            db.add(owner)
            db.flush()
            record_security_event(
                db,
                event_type="owner_initialized",
                outcome="success",
                owner_id=owner.id,
                details={"username": clean_username},
            )
            db.expunge(owner)
            return owner
    except IntegrityError as exc:
        raise OwnerAlreadyExistsError("Owner identity already exists.") from exc


def reset_owner_password_admin(
    session_factory: sessionmaker[Session],
    *,
    new_password: str,
    confirm_password: str,
    password_service: Argon2PasswordService,
    settings: AppSecuritySettings,
) -> tuple[uuid.UUID, int]:
    """
    Administrative password recovery executed locally by host administrator.
    Replaces Argon2id hash, bumps credential_version, revokes all active sessions,
    clears login throttles, and preserves all workspace records.
    """
    if new_password != confirm_password:
        raise PasswordPolicyError("New password and confirmation do not match.")

    with session_factory() as db:
        owner_row = db.execute(select(Owner.id, Owner.username, Owner.credential_version)).first()
        if owner_row is None:
            raise OwnerUninitializedError("No owner account exists yet. Run create-owner first.")
        owner_id, username, _cv = owner_row

    normalized_pw = validate_password_policy(
        new_password,
        username=username,
        settings=settings,
    )
    new_hash = password_service.hash_password(normalized_pw)
    now = datetime.now(timezone.utc)

    with transaction_scope(session_factory) as db:
        owner = db.scalar(select(Owner).where(Owner.id == owner_id).with_for_update())
        if owner is None:
            raise OwnerUninitializedError("Owner account missing.")
        owner.password_hash = new_hash
        owner.password_updated_at = now
        owner.credential_version += 1
        owner.is_active = True
        revoked = revoke_all_owner_sessions(db, owner_id=owner.id, now=now)
        cleared_buckets = clear_rate_limit_buckets(db)
        record_security_event(
            db,
            event_type="admin_password_reset",
            outcome="success",
            owner_id=owner.id,
            details={
                "revoked_sessions": revoked,
                "cleared_rate_limit_buckets": cleared_buckets,
                "credential_version": owner.credential_version,
            },
        )
        return owner.id, revoked


async def unlock_workspace(
    session_factory: sessionmaker[Session],
    *,
    candidate_password: str,
    client_ip: str,
    user_agent: str | None,
    request_id: str | None,
    password_service: Argon2PasswordService,
    settings: AppSecuritySettings,
) -> UnlockResult:
    """
    Execute rate-limited, bounded Argon2id password verification outside DB locks,
    revalidate credential_version under FOR UPDATE, persist session, and record events.
    """
    decision = acquire_verification_slot(
        session_factory,
        client_ip=client_ip,
        request_id=request_id,
        settings=settings,
    )
    if not decision.allowed:
        raise RateLimitExceededError(decision.retry_after_seconds)

    slot_released = False
    try:
        with session_factory() as db:
            snap = db.execute(
                select(
                    Owner.id,
                    Owner.username,
                    Owner.display_name,
                    Owner.password_hash,
                    Owner.credential_version,
                    Owner.is_active,
                    Owner.password_updated_at,
                )
            ).first()

        if snap is None:
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="owner_uninitialized",
                owner_id=None,
                request_id=request_id,
                settings=settings,
            )
            slot_released = True
            raise AuthenticationFailedError()

        owner_id, username, display_name, stored_hash, captured_cv, is_active, pw_updated_at = snap
        if not is_active:
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="owner_inactive",
                owner_id=owner_id,
                request_id=request_id,
                settings=settings,
            )
            slot_released = True
            raise AuthenticationFailedError()

        verified = await password_service.verify_password_bounded(stored_hash, candidate_password)
        if not verified:
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="invalid_password",
                owner_id=owner_id,
                request_id=request_id,
                settings=settings,
            )
            slot_released = True
            raise AuthenticationFailedError()

        upgraded_hash: str | None = None
        if password_service.needs_rehash(stored_hash):
            upgraded_hash = await password_service.hash_password_bounded(candidate_password)

        now = datetime.now(timezone.utc)
        concurrent_abort = False
        with transaction_scope(session_factory) as db:
            owner = db.scalar(select(Owner).where(Owner.id == owner_id).with_for_update())
            if owner is None or not owner.is_active or owner.credential_version != captured_cv:
                concurrent_abort = True
            else:
                if upgraded_hash is not None:
                    owner.password_hash = upgraded_hash

                sess, raw_token, csrf_token = create_session_for_owner(
                    db,
                    owner=owner,
                    client_ip=client_ip,
                    user_agent=user_agent,
                    request_id=request_id,
                    settings=settings,
                    now=now,
                )
                record_security_event(
                    db,
                    event_type="login_succeeded",
                    outcome="success",
                    owner_id=owner.id,
                    client_ip=client_ip,
                    request_id=request_id,
                    details={
                        "session_id": str(sess.id),
                        "rehash_performed": upgraded_hash is not None,
                    },
                )
                expires_at = sess.expires_at
                session_id = sess.id
                final_pw_updated = owner.password_updated_at or pw_updated_at

        if concurrent_abort:
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="concurrent_credential_change",
                owner_id=owner_id,
                request_id=request_id,
                settings=settings,
            )
            slot_released = True
            raise AuthenticationFailedError()

        release_verification_slot(
            session_factory,
            client_ip=client_ip,
            user_agent=user_agent,
            succeeded=True,
            failure_reason=None,
            owner_id=owner_id,
            request_id=request_id,
            settings=settings,
            now=now,
        )
        slot_released = True

        return UnlockResult(
            owner_id=owner_id,
            username=username,
            display_name=display_name,
            password_updated_at=final_pw_updated,
            session_id=session_id,
            raw_token=raw_token,
            csrf_token=csrf_token,
            expires_at=expires_at,
        )
    finally:
        if not slot_released:
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="internal_abort",
                owner_id=None,
                request_id=request_id,
                settings=settings,
            )


async def change_owner_password(
    session_factory: sessionmaker[Session],
    *,
    owner_id: uuid.UUID,
    session_id: uuid.UUID,
    current_password: str,
    new_password: str,
    confirm_password: str,
    client_ip: str,
    request_id: str | None,
    password_service: Argon2PasswordService,
    settings: AppSecuritySettings,
) -> PasswordChangeResult:
    if new_password != confirm_password:
        raise PasswordPolicyError("New password and confirmation do not match.")

    with session_factory() as db:
        snap = db.execute(
            select(Owner.username, Owner.password_hash, Owner.credential_version, Owner.is_active)
            .where(Owner.id == owner_id)
        ).first()
    if snap is None:
        raise SessionInvalidError()
    username, stored_hash, captured_cv, is_active = snap
    if not is_active:
        raise SessionInvalidError()

    current_ok = await password_service.verify_password_bounded(stored_hash, current_password)
    if not current_ok:
        record_security_event_isolated(
            session_factory,
            event_type="password_change_failed",
            outcome="failure",
            owner_id=owner_id,
            client_ip=client_ip,
            request_id=request_id,
            details={"reason": "invalid_current_password"},
        )
        raise AuthenticationFailedError("Current password is incorrect.")

    normalized_new = validate_password_policy(
        new_password,
        username=username,
        settings=settings,
    )
    new_hash = await password_service.hash_password_bounded(normalized_new)
    now = datetime.now(timezone.utc)

    with transaction_scope(session_factory) as db:
        owner = db.scalar(select(Owner).where(Owner.id == owner_id).with_for_update())
        if owner is None or not owner.is_active or owner.credential_version != captured_cv:
            raise SessionInvalidError("Credentials changed concurrently; please re-authenticate.")

        sess = db.scalar(select(OwnerSession).where(OwnerSession.id == session_id).with_for_update())
        if sess is None or sess.revoked_at is not None or sess.credential_version != owner.credential_version:
            raise SessionInvalidError("Current session is no longer valid.")

        owner.password_hash = new_hash
        owner.password_updated_at = now
        owner.credential_version += 1
        revoked_count = revoke_all_owner_sessions(db, owner_id=owner.id, now=now)
        record_security_event(
            db,
            event_type="password_changed",
            outcome="success",
            owner_id=owner.id,
            client_ip=client_ip,
            request_id=request_id,
            details={
                "revoked_sessions": revoked_count,
                "credential_version": owner.credential_version,
            },
        )
        return PasswordChangeResult(revoked_sessions=revoked_count)
