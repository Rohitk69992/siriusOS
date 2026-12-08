from __future__ import annotations

from dataclasses import dataclass
from functools import partial, wraps
import anyio
from datetime import datetime, timezone
import socket
import uuid

from sqlalchemy import func, select, text, update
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
    BootstrapTokenInvalidError,
    OwnerAlreadyExistsError,
    OwnerUninitializedError,
    PasswordPolicyError,
    RateLimitExceededError,
    SessionInvalidError,
    SetupForbiddenError,
)
from app.core.logging import sanitize_log_text
from app.core.security import generate_session_token, hash_session_token, is_valid_token_format
from app.database.session import transaction_scope
from app.models.owner import Owner, OwnerBootstrapToken, OwnerSession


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


@dataclass(frozen=True)
class BootstrapTokenResult:
    token_id: uuid.UUID
    raw_token: str
    expires_at: datetime
    ttl_seconds: int


def _acquire_bootstrap_xact_lock(db: Session) -> None:
    """Serialize owner-initialization & bootstrap-token mutations without table-lock inversion."""
    db.execute(text("SELECT pg_advisory_xact_lock(hashtext('siriusos_owner_bootstrap'))"))


def _revoke_active_bootstrap_tokens(
    db: Session,
    *,
    now: datetime,
    exclude_id: uuid.UUID | None = None,
) -> int:
    """Invalidate any remaining unconsumed/unrevoked bootstrap setup tokens once initialized or reset."""
    stmt = (
        update(OwnerBootstrapToken)
        .where(
            OwnerBootstrapToken.consumed_at.is_(None),
            OwnerBootstrapToken.revoked_at.is_(None),
        )
        .values(revoked_at=now)
    )
    if exclude_id is not None:
        stmt = stmt.where(OwnerBootstrapToken.id != exclude_id)
    res = db.execute(stmt)
    return int(res.rowcount or 0)


def _clean_display_name(raw_value: str | None) -> str:
    """Strip control characters and normalize inner whitespace while preserving optional empty names."""
    if not raw_value:
        return ""
    cleaned = "".join(ch for ch in raw_value if ord(ch) >= 32 and ch != "\x7f")
    return " ".join(cleaned.split())[:100]


def issue_bootstrap_setup_token(
    session_factory: sessionmaker[Session],
    *,
    settings: AppSecuritySettings,
) -> BootstrapTokenResult:
    """
    Generate a single-use, short-lived CSPRNG setup token and store only its SHA-256 digest.
    Refuses execution once an owner already exists or if bootstrap setup is disabled.
    """
    if not settings.resolved_bootstrap_setup_enabled:
        raise SetupForbiddenError("Bootstrap token generation is disabled by security configuration.")

    raw_token = generate_session_token()
    token_hash = hash_session_token(raw_token)
    now = datetime.now(timezone.utc)
    ttl_delta = settings.bootstrap_token_ttl_delta
    expires_at = now + ttl_delta
    issued_by_host = sanitize_log_text(socket.gethostname(), max_length=128)

    with transaction_scope(session_factory) as db:
        _acquire_bootstrap_xact_lock(db)
        existing_count = db.scalar(select(func.count()).select_from(Owner)) or 0
        if existing_count > 0:
            raise OwnerAlreadyExistsError(
                "Owner identity already initialized. Bootstrap setup is permanently disabled."
            )

        token_row = OwnerBootstrapToken(
            token_hash=token_hash,
            created_at=now,
            expires_at=expires_at,
            issued_by_host=issued_by_host,
        )
        db.add(token_row)
        db.flush()
        record_security_event(
            db,
            event_type="bootstrap_token_issued",
            outcome="success",
            details={
                "bootstrap_token_id": str(token_row.id),
                "expires_at": expires_at.isoformat(),
                "issued_by_host": issued_by_host,
            },
        )
        return BootstrapTokenResult(
            token_id=token_row.id,
            raw_token=raw_token,
            expires_at=expires_at,
            ttl_seconds=int(ttl_delta.total_seconds()),
        )


def _database_worker(fn):
    """Keep each synchronous transaction on one worker, including its rollback."""
    @wraps(fn)
    async def invoke(*args, **kwargs):
        return await anyio.to_thread.run_sync(partial(fn, *args, **kwargs))
    return invoke


@_database_worker
def complete_bootstrap_owner_setup(
    session_factory: sessionmaker[Session],
    *,
    bootstrap_token: str,
    display_name: str,
    password: str,
    confirm_password: str,
    client_ip: str,
    user_agent: str | None,
    request_id: str | None,
    password_service: Argon2PasswordService,
    settings: AppSecuritySettings,
) -> Owner:
    """
    Validate authorized local environment, setup rate limit, CSRF-protected single-use bootstrap token,
    owner-chosen password policy & confirmation, then atomically consume token and initialize sole owner.
    """
    if not settings.is_bootstrap_client_allowed(client_ip):
        record_security_event_isolated(
            session_factory,
            event_type="bootstrap_setup_denied",
            outcome="denied",
            client_ip=client_ip,
            request_id=request_id,
            details={"reason": "bootstrap_disabled_or_untrusted_ip"},
        )
        raise SetupForbiddenError()

    decision = acquire_verification_slot(
        session_factory,
        client_ip=client_ip,
        request_id=request_id,
        settings=settings,
        bucket_namespace="setup",
    )
    if not decision.allowed:
        raise RateLimitExceededError(decision.retry_after_seconds)

    slot_released = False
    clean_ip = sanitize_log_text(client_ip, max_length=64) or "unknown"
    try:
        raw_token = bootstrap_token.strip()
        with session_factory() as db:
            existing_count = db.scalar(select(func.count()).select_from(Owner)) or 0
            if existing_count > 0:
                release_verification_slot(
                    session_factory,
                    client_ip=client_ip,
                    user_agent=user_agent,
                    succeeded=False,
                    failure_reason="owner_already_exists",
                    owner_id=None,
                    request_id=request_id,
                    settings=settings,
                    bucket_namespace="setup",
                    count_failure=True,
                )
                slot_released = True
                raise OwnerAlreadyExistsError("Owner identity already exists.")

            if not is_valid_token_format(raw_token):
                release_verification_slot(
                    session_factory,
                    client_ip=client_ip,
                    user_agent=user_agent,
                    succeeded=False,
                    failure_reason="invalid_bootstrap_token",
                    owner_id=None,
                    request_id=request_id,
                    settings=settings,
                    bucket_namespace="setup",
                    count_failure=True,
                )
                slot_released = True
                raise BootstrapTokenInvalidError()

            candidate_hash = hash_session_token(raw_token)
            token_snap = db.execute(
                select(
                    OwnerBootstrapToken.id,
                    OwnerBootstrapToken.expires_at,
                    OwnerBootstrapToken.consumed_at,
                    OwnerBootstrapToken.revoked_at,
                ).where(OwnerBootstrapToken.token_hash == candidate_hash)
            ).first()
            now_check = datetime.now(timezone.utc)
            if (
                token_snap is None
                or token_snap.consumed_at is not None
                or token_snap.revoked_at is not None
                or token_snap.expires_at <= now_check
            ):
                release_verification_slot(
                    session_factory,
                    client_ip=client_ip,
                    user_agent=user_agent,
                    succeeded=False,
                    failure_reason="invalid_or_expired_bootstrap_token",
                    owner_id=None,
                    request_id=request_id,
                    settings=settings,
                    bucket_namespace="setup",
                    count_failure=True,
                )
                slot_released = True
                raise BootstrapTokenInvalidError()

        clean_name = _clean_display_name(display_name)
        try:
            if password != confirm_password:
                raise PasswordPolicyError("Password and confirmation do not match.")
            normalized_pw = validate_password_policy(
                password,
                username="owner",
                settings=settings,
            )
        except PasswordPolicyError:
            record_security_event_isolated(
                session_factory,
                event_type="bootstrap_setup_validation_failed",
                outcome="failure",
                client_ip=client_ip,
                request_id=request_id,
                details={"reason": "password_policy_violation"},
            )
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="password_policy_violation",
                owner_id=None,
                request_id=request_id,
                settings=settings,
                bucket_namespace="setup",
                count_failure=False,
                record_attempt=False,
            )
            slot_released = True
            raise

        hashed = anyio.from_thread.run(password_service.hash_password_bounded, normalized_pw)
        now = datetime.now(timezone.utc)

        try:
            with transaction_scope(session_factory) as db:
                _acquire_bootstrap_xact_lock(db)
                existing_owner = db.scalar(select(Owner.id).limit(1))
                if existing_owner is not None:
                    raise OwnerAlreadyExistsError("Owner identity already exists.")

                token_row = db.scalar(
                    select(OwnerBootstrapToken)
                    .where(OwnerBootstrapToken.token_hash == candidate_hash)
                    .with_for_update()
                )
                if (
                    token_row is None
                    or token_row.consumed_at is not None
                    or token_row.revoked_at is not None
                    or token_row.expires_at <= now
                ):
                    raise BootstrapTokenInvalidError()

                token_row.consumed_at = now
                token_row.consumed_by_ip = clean_ip

                owner = Owner(
                    username="owner",
                    display_name=clean_name,
                    password_hash=hashed,
                    is_singleton=True,
                    is_active=True,
                    credential_version=1,
                    password_updated_at=now,
                )
                db.add(owner)
                db.flush()

                revoked_extra = _revoke_active_bootstrap_tokens(
                    db,
                    now=now,
                    exclude_id=token_row.id,
                )
                record_security_event(
                    db,
                    event_type="owner_initialized",
                    outcome="success",
                    owner_id=owner.id,
                    client_ip=clean_ip,
                    request_id=request_id,
                    details={
                        "username": owner.username,
                        "method": "bootstrap_web_setup",
                        "bootstrap_token_id": str(token_row.id),
                        "revoked_extra_bootstrap_tokens": revoked_extra,
                    },
                )
                owner_id = owner.id
                db.expunge(owner)
        except IntegrityError as exc:
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="owner_already_exists",
                owner_id=None,
                request_id=request_id,
                settings=settings,
                bucket_namespace="setup",
                count_failure=True,
            )
            slot_released = True
            raise OwnerAlreadyExistsError("Owner identity already exists.") from exc
        except BootstrapTokenInvalidError:
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="invalid_or_expired_bootstrap_token",
                owner_id=None,
                request_id=request_id,
                settings=settings,
                bucket_namespace="setup",
                count_failure=True,
            )
            slot_released = True
            raise
        except OwnerAlreadyExistsError:
            release_verification_slot(
                session_factory,
                client_ip=client_ip,
                user_agent=user_agent,
                succeeded=False,
                failure_reason="owner_already_exists",
                owner_id=None,
                request_id=request_id,
                settings=settings,
                bucket_namespace="setup",
                count_failure=True,
            )
            slot_released = True
            raise

        release_verification_slot(
            session_factory,
            client_ip=client_ip,
            user_agent=user_agent,
            succeeded=True,
            failure_reason=None,
            owner_id=owner_id,
            request_id=request_id,
            settings=settings,
            bucket_namespace="setup",
            count_failure=False,
            record_attempt=True,
        )
        slot_released = True
        return owner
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
                bucket_namespace="setup",
                count_failure=False,
                record_attempt=False,
            )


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
            _acquire_bootstrap_xact_lock(db)
            existing_count = db.scalar(select(func.count()).select_from(Owner)) or 0
            if existing_count > 0:
                raise OwnerAlreadyExistsError("Owner identity already initialized.")

            owner = Owner(
                username=clean_username,
                display_name=_clean_display_name(display_name),
                password_hash=hashed,
                is_singleton=True,
                is_active=True,
                credential_version=1,
                password_updated_at=now,
            )
            db.add(owner)
            db.flush()
            revoked_tokens = _revoke_active_bootstrap_tokens(db, now=now)
            record_security_event(
                db,
                event_type="owner_initialized",
                outcome="success",
                owner_id=owner.id,
                details={
                    "username": clean_username,
                    "method": "cli_create_owner",
                    "revoked_extra_bootstrap_tokens": revoked_tokens,
                },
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
        revoked_tokens = _revoke_active_bootstrap_tokens(db, now=now)
        record_security_event(
            db,
            event_type="admin_password_reset",
            outcome="success",
            owner_id=owner.id,
            details={
                "revoked_sessions": revoked,
                "cleared_rate_limit_buckets": cleared_buckets,
                "revoked_bootstrap_tokens": revoked_tokens,
                "credential_version": owner.credential_version,
            },
        )
        return owner.id, revoked


@_database_worker
def unlock_workspace(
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

        verified = anyio.from_thread.run(password_service.verify_password_bounded, stored_hash, candidate_password)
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
            upgraded_hash = anyio.from_thread.run(password_service.hash_password_bounded, candidate_password)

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


@_database_worker
def change_owner_password(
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

    decision = acquire_verification_slot(
        session_factory,
        client_ip=client_ip,
        request_id=request_id,
        settings=settings,
        bucket_namespace="password_change",
    )
    if not decision.allowed:
        raise RateLimitExceededError(retry_after_seconds=decision.retry_after_seconds)

    succeeded = False
    failure_reason: str | None = "internal_abort"
    count_failure = False
    try:
        current_ok = anyio.from_thread.run(password_service.verify_password_bounded, stored_hash, current_password)
        if not current_ok:
            failure_reason = "invalid_current_password"
            count_failure = True
            raise AuthenticationFailedError("Current password is incorrect.")

        normalized_new = validate_password_policy(
            new_password,
            username=username,
            settings=settings,
        )
        new_hash = anyio.from_thread.run(password_service.hash_password_bounded, normalized_new)
        now = datetime.now(timezone.utc)

        with transaction_scope(session_factory) as db:
            owner = db.scalar(select(Owner).where(Owner.id == owner_id).with_for_update())
            if owner is None or not owner.is_active or owner.credential_version != captured_cv:
                failure_reason = "concurrent_credential_change"
                raise SessionInvalidError("Credentials changed concurrently; please re-authenticate.")

            sess = db.scalar(select(OwnerSession).where(OwnerSession.id == session_id).with_for_update())
            if sess is None or sess.revoked_at is not None or sess.credential_version != owner.credential_version:
                failure_reason = "session_invalidated"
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
            succeeded = True
            failure_reason = None
            return PasswordChangeResult(revoked_sessions=revoked_count)
    finally:
        release_verification_slot(
            session_factory,
            client_ip=client_ip,
            user_agent=None,
            succeeded=succeeded,
            failure_reason=failure_reason,
            owner_id=owner_id,
            request_id=request_id,
            settings=settings,
            bucket_namespace="password_change",
            count_failure=count_failure,
            record_attempt=False,
        )
