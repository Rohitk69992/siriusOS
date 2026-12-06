from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import time
import uuid

from app.core.config import AppSecuritySettings

_HEX_64_RE = re.compile(r"^[0-9a-f]{64}$")


def build_preauth_csrf_pair(settings: AppSecuritySettings) -> tuple[str, str]:
    """
    Create an HttpOnly signed pre-auth CSRF cookie value and its matching
    request header token to mitigate login CSRF before a session exists.
    """
    nonce = secrets.token_urlsafe(32)
    issued_at = int(time.time())
    key = settings.csrf_secret_bytes

    cookie_sig = hmac.new(key, f"preauth-cookie:{nonce}:{issued_at}".encode("utf-8"), hashlib.sha256).hexdigest()
    cookie_value = f"{nonce}.{issued_at}.{cookie_sig}"
    header_token = hmac.new(key, f"preauth-header:{nonce}".encode("utf-8"), hashlib.sha256).hexdigest()
    return cookie_value, header_token


def verify_preauth_csrf(
    *,
    cookie_value: str | None,
    header_token: str | None,
    settings: AppSecuritySettings,
    max_age_seconds: int = 1800,
) -> bool:
    if not cookie_value or not header_token or len(cookie_value) > 256 or not _HEX_64_RE.fullmatch(header_token):
        return False

    parts = cookie_value.split(".")
    if len(parts) != 3:
        return False
    nonce, issued_str, cookie_sig = parts
    if not (32 <= len(nonce) <= 64) or not _HEX_64_RE.fullmatch(cookie_sig):
        return False
    try:
        issued_at = int(issued_str)
    except ValueError:
        return False

    now_ts = int(time.time())
    if issued_at > now_ts + 30 or (now_ts - issued_at) > max_age_seconds:
        return False

    key = settings.csrf_secret_bytes
    expected_cookie_sig = hmac.new(
        key,
        f"preauth-cookie:{nonce}:{issued_at}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(cookie_sig, expected_cookie_sig):
        return False

    expected_header_token = hmac.new(
        key,
        f"preauth-header:{nonce}".encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(header_token, expected_header_token)


def compute_session_csrf_token(
    *,
    session_id: uuid.UUID,
    csrf_nonce: str,
    settings: AppSecuritySettings,
) -> str:
    """Derive a session-bound synchronizer CSRF token valid solely for this session and nonce."""
    payload = f"session:{session_id}:{csrf_nonce}".encode("utf-8")
    return hmac.new(settings.csrf_secret_bytes, payload, hashlib.sha256).hexdigest()


def verify_session_csrf(
    *,
    session_id: uuid.UUID,
    csrf_nonce: str,
    header_token: str | None,
    settings: AppSecuritySettings,
) -> bool:
    if not header_token or not _HEX_64_RE.fullmatch(header_token):
        return False
    expected = compute_session_csrf_token(
        session_id=session_id,
        csrf_nonce=csrf_nonce,
        settings=settings,
    )
    return hmac.compare_digest(header_token, expected)
