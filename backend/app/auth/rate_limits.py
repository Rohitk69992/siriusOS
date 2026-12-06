from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import math
import uuid

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session, sessionmaker

from app.auth.audit import record_security_event
from app.core.config import AppSecuritySettings
from app.core.logging import sanitize_log_text
from app.database.session import transaction_scope
from app.models.owner import AuthRateLimitBucket, LoginAttempt

GLOBAL_OWNER_BUCKET_KEY = "global:owner"


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int = 0
    throttled_scope: str | None = None


def ip_bucket_key(client_ip: str) -> str:
    clean_ip = sanitize_log_text(client_ip, max_length=64) or "unknown"
    return f"ip:{clean_ip}"


def _lock_ordered_buckets(
    db: Session,
    *,
    client_ip: str,
) -> dict[str, AuthRateLimitBucket]:
    specs = sorted(
        [(ip_bucket_key(client_ip), "ip"), (GLOBAL_OWNER_BUCKET_KEY, "global")],
        key=lambda item: item[0],
    )
    for b_key, b_scope in specs:
        stmt = (
            pg_insert(AuthRateLimitBucket)
            .values(bucket_key=b_key, scope=b_scope)
            .on_conflict_do_nothing(index_elements=["bucket_key"])
        )
        db.execute(stmt)

    keys = [item[0] for item in specs]
    rows = db.scalars(
        select(AuthRateLimitBucket)
        .where(AuthRateLimitBucket.bucket_key.in_(keys))
        .order_by(AuthRateLimitBucket.bucket_key)
        .with_for_update()
    ).all()
    return {row.bucket_key: row for row in rows}


def _threshold_for_scope(scope: str, settings: AppSecuritySettings) -> int:
    if scope == "ip":
        return settings.rate_limit_ip_max_failures
    return settings.rate_limit_global_max_failures


def acquire_verification_slot(
    session_factory: sessionmaker[Session],
    *,
    client_ip: str,
    request_id: str | None,
    settings: AppSecuritySettings,
    now: datetime | None = None,
) -> RateLimitDecision:
    """
    Atomically verify per-IP and owner-wide authentication rate limits and reserve
    an in-flight verification slot BEFORE expensive Argon2id verification executes.
    Releases row locks on transaction commit immediately prior to Argon2id.
    """
    ref_now = now or datetime.now(timezone.utc)
    window_delta = timedelta(seconds=settings.rate_limit_window_seconds)

    with transaction_scope(session_factory) as db:
        buckets = _lock_ordered_buckets(db, client_ip=client_ip)
        for key, bucket in buckets.items():
            threshold = _threshold_for_scope(bucket.scope, settings)

            # Self-heal any orphaned in-flight slot left by abrupt worker termination
            if bucket.pending_attempts > 0 and (ref_now - bucket.updated_at).total_seconds() > 60:
                bucket.pending_attempts = 0

            # Clear expired cooldown and restore a clean retry allowance after bounded backoff
            if bucket.locked_until is not None and ref_now >= bucket.locked_until:
                bucket.locked_until = None
                bucket.failure_count = max(0, threshold - 1)
                bucket.window_started_at = ref_now

            # Reset expired sliding window when not currently locked
            if bucket.locked_until is None and (ref_now - bucket.window_started_at) >= window_delta:
                bucket.failure_count = 0
                bucket.window_started_at = ref_now

        # Evaluate locks & concurrent capacity after normalizing windows
        for bucket in buckets.values():
            threshold = _threshold_for_scope(bucket.scope, settings)
            if bucket.locked_until is not None and ref_now < bucket.locked_until:
                retry_after = max(1, math.ceil((bucket.locked_until - ref_now).total_seconds()))
                bucket.total_throttles += 1
                record_security_event(
                    db,
                    event_type="login_rate_limited",
                    outcome="denied",
                    client_ip=client_ip,
                    request_id=request_id,
                    details={"scope": bucket.scope, "retry_after_seconds": retry_after},
                )
                return RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=retry_after,
                    throttled_scope=bucket.scope,
                )

            if (bucket.failure_count + bucket.pending_attempts) >= threshold:
                bucket.total_throttles += 1
                cooldown = min(
                    settings.rate_limit_base_cooldown_seconds,
                    settings.rate_limit_max_cooldown_seconds,
                )
                record_security_event(
                    db,
                    event_type="login_rate_limited",
                    outcome="denied",
                    client_ip=client_ip,
                    request_id=request_id,
                    details={
                        "scope": bucket.scope,
                        "reason": "concurrent_threshold_reached",
                        "retry_after_seconds": cooldown,
                    },
                )
                return RateLimitDecision(
                    allowed=False,
                    retry_after_seconds=cooldown,
                    throttled_scope=bucket.scope,
                )

        # Atomically reserve verification slot across both buckets before Argon2id runs
        for bucket in buckets.values():
            bucket.pending_attempts += 1

        return RateLimitDecision(allowed=True)


def release_verification_slot(
    session_factory: sessionmaker[Session],
    *,
    client_ip: str,
    user_agent: str | None,
    succeeded: bool,
    failure_reason: str | None,
    owner_id: uuid.UUID | None,
    request_id: str | None,
    settings: AppSecuritySettings,
    now: datetime | None = None,
) -> None:
    """
    Commit attempt audit record and update persistent rate-limit state in an isolated transaction.
    Failed login telemetry is never lost due to main auth transaction aborts.
    """
    ref_now = now or datetime.now(timezone.utc)
    clean_ip = sanitize_log_text(client_ip, max_length=64) or "unknown"
    clean_ua = sanitize_log_text(user_agent, max_length=512)
    clean_reason = sanitize_log_text(failure_reason, max_length=128) if not succeeded else None

    with transaction_scope(session_factory) as db:
        buckets = _lock_ordered_buckets(db, client_ip=clean_ip)
        for bucket in buckets.values():
            bucket.pending_attempts = max(0, bucket.pending_attempts - 1)
            if succeeded:
                bucket.failure_count = 0
                bucket.locked_until = None
                bucket.total_throttles = 0
                bucket.window_started_at = ref_now
            else:
                bucket.failure_count += 1
                threshold = _threshold_for_scope(bucket.scope, settings)
                if bucket.failure_count >= threshold:
                    exponent = min(6, max(0, bucket.total_throttles))
                    cooldown_seconds = min(
                        settings.rate_limit_max_cooldown_seconds,
                        settings.rate_limit_base_cooldown_seconds * (2**exponent),
                    )
                    bucket.locked_until = ref_now + timedelta(seconds=cooldown_seconds)
                    bucket.total_throttles += 1

        db.add(
            LoginAttempt(
                attempted_at=ref_now,
                ip_address=clean_ip,
                user_agent=clean_ua,
                succeeded=succeeded,
                failure_reason=clean_reason,
            )
        )
        if not succeeded:
            record_security_event(
                db,
                event_type="login_failed",
                outcome="failure",
                owner_id=owner_id,
                client_ip=clean_ip,
                request_id=request_id,
                details={"reason": clean_reason or "invalid_credentials"},
            )


def clear_rate_limit_buckets(db: Session) -> int:
    """Administrative recovery command clearing temporary login rate-limit lockouts."""
    return int(db.execute(delete(AuthRateLimitBucket)).rowcount or 0)
