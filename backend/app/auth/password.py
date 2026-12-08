from __future__ import annotations

import unicodedata

import anyio
from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.auth.password_blocklist import COMPROMISED_PASSWORD_BLOCKLIST, is_sequential_or_repetitive
from app.core.config import AppSecuritySettings, get_security_settings
from app.core.exceptions import PasswordPolicyError

_MIN_ARGON2_MEMORY_KIB = 19456
_MIN_ARGON2_TIME_COST = 2
_MIN_ARGON2_PARALLELISM = 1


def normalize_password(raw_password: str) -> str:
    """
    Apply deterministic Unicode NFKC normalization per NIST SP 800-63B-4
    without stripping meaningful whitespace, converting case, or truncating length.
    """
    if not isinstance(raw_password, str):
        raise PasswordPolicyError("Password must be a string.")
    if "\x00" in raw_password:
        raise PasswordPolicyError("Password contains invalid null bytes.")
    return unicodedata.normalize("NFKC", raw_password)


def validate_password_policy(
    raw_password: str,
    *,
    username: str | None = None,
    settings: AppSecuritySettings | None = None,
) -> str:
    """Validate normalized password against NIST SP 800-63B-4 and SiriusOS policy."""
    cfg = settings or get_security_settings()
    normalized = normalize_password(raw_password)

    if not normalized.strip():
        raise PasswordPolicyError("Password cannot be empty or contain only whitespace.")
    if len(normalized) < cfg.password_min_length:
        raise PasswordPolicyError(
            f"Password must be at least {cfg.password_min_length} characters long."
        )
    if len(normalized) > cfg.password_max_length:
        raise PasswordPolicyError(
            f"Password must not exceed {cfg.password_max_length} characters."
        )

    lowered = normalized.lower()
    lowered_stripped = lowered.strip()
    lowered_compact = "".join(lowered.split())

    if username and username.strip():
        uname = normalize_password(username).strip().lower()
        alpha_only = "".join(ch for ch in lowered_compact if ch.isalpha())
        if uname and (
            lowered_stripped == uname
            or alpha_only == uname
            or (uname in lowered_compact and (len(lowered_compact) - len(uname)) < 4)
        ):
            raise PasswordPolicyError("Password cannot closely match the owner username.")

    if (
        lowered_stripped in COMPROMISED_PASSWORD_BLOCKLIST
        or lowered_compact in COMPROMISED_PASSWORD_BLOCKLIST
    ):
        raise PasswordPolicyError("Password matches a commonly known or compromised credential.")

    if is_sequential_or_repetitive(normalized):
        raise PasswordPolicyError("Password is too repetitive or predictable.")

    return normalized


class Argon2PasswordService:
    """Bounded, thread-safe Argon2id password hasher and verifier."""

    def __init__(self, settings: AppSecuritySettings | None = None) -> None:
        cfg = settings or get_security_settings()
        memory_kib = max(cfg.argon2_memory_cost_kib, _MIN_ARGON2_MEMORY_KIB)
        time_cost = max(cfg.argon2_time_cost, _MIN_ARGON2_TIME_COST)
        parallelism = max(cfg.argon2_parallelism, _MIN_ARGON2_PARALLELISM)

        self._max_length = cfg.password_max_length
        self._hasher = PasswordHasher(
            time_cost=time_cost,
            memory_cost=memory_kib,
            parallelism=parallelism,
            hash_len=32,
            salt_len=16,
            type=Type.ID,
        )
        self._hash_workers = anyio.CapacityLimiter(cfg.argon2_max_concurrent_verifications)
        self._semaphore = anyio.Semaphore(cfg.argon2_max_concurrent_verifications)

    def hash_password(self, raw_password: str) -> str:
        normalized = normalize_password(raw_password)
        if len(normalized) > self._max_length:
            raise PasswordPolicyError(f"Password must not exceed {self._max_length} characters.")
        return self._hasher.hash(normalized)

    def verify_password(self, stored_hash: str, candidate_password: str) -> bool:
        if not stored_hash or not isinstance(stored_hash, str):
            return False
        if not stored_hash.startswith("$argon2id$"):
            return False
        try:
            normalized = normalize_password(candidate_password)
        except PasswordPolicyError:
            return False
        if not normalized or len(normalized) > self._max_length:
            return False
        try:
            return bool(self._hasher.verify(stored_hash, normalized))
        except (VerifyMismatchError, InvalidHashError, VerificationError, ValueError):
            return False

    def needs_rehash(self, stored_hash: str) -> bool:
        if not stored_hash or not stored_hash.startswith("$argon2id$"):
            return False
        try:
            return bool(self._hasher.check_needs_rehash(stored_hash))
        except (InvalidHashError, ValueError):
            return False

    async def verify_password_bounded(self, stored_hash: str, candidate_password: str) -> bool:
        async with self._semaphore:
            return await anyio.to_thread.run_sync(
                self.verify_password,
                stored_hash,
                candidate_password,
                limiter=self._hash_workers,
            )

    async def hash_password_bounded(self, raw_password: str) -> str:
        async with self._semaphore:
            return await anyio.to_thread.run_sync(self.hash_password, raw_password, limiter=self._hash_workers)
