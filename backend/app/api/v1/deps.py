from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends, Header, Query, Request

from app.auth.dependencies import (
    AuthenticatedOwnerContext,
    get_session_factory_dep,
    get_settings_dep,
    require_authenticated_owner,
    require_csrf_protection,
)
from app.core.config import AppSecuritySettings
from app.core.exceptions import DomainValidationError, UnsupportedMediaTypeError

require_api_owner = require_authenticated_owner


def require_api_mutation(
    request: Request,
    ctx: AuthenticatedOwnerContext = Depends(require_csrf_protection),
) -> AuthenticatedOwnerContext:
    """
    Enforce authenticated owner session, valid Origin/Sec-Fetch-Site, valid session-bound CSRF token,
    and JSON media type on state-changing API requests.
    """
    raw_ct = request.headers.get("content-type", "")
    has_body = bool(getattr(request, "_body", b"")) or request.headers.get("content-length", "0") not in {"", "0"}
    if raw_ct:
        ct = raw_ct.split(";")[0].strip().lower()
        if ct != "application/json":
            raise UnsupportedMediaTypeError()
    elif has_body:
        raise UnsupportedMediaTypeError()
    return ctx


def get_if_match_version(
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> int | None:
    if if_match is None:
        return None
    cleaned = if_match.strip()
    if not cleaned:
        return None
    if cleaned.startswith("W/"):
        cleaned = cleaned[2:].strip()
    cleaned = cleaned.strip('"')
    if not cleaned.isdigit():
        raise DomainValidationError('Malformed If-Match ETag header; expected integer version e.g. `"2"`.')
    val = int(cleaned)
    if val < 1:
        raise DomainValidationError("If-Match version must be >= 1.")
    return val


def get_idempotency_key(
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> str | None:
    if idempotency_key is None:
        return None
    cleaned = idempotency_key.strip()
    if not cleaned:
        return None
    if len(cleaned) > 255:
        raise DomainValidationError("Idempotency-Key must not exceed 255 characters.")
    return cleaned


@dataclass(frozen=True)
class PaginationParams:
    limit: int
    offset: int


def get_pagination_params(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0, le=100_000),
    settings: AppSecuritySettings = Depends(get_settings_dep),
) -> PaginationParams:
    bounded_limit = min(limit, settings.api_max_page_size)
    return PaginationParams(limit=bounded_limit, offset=offset)


def format_etag(version: int) -> str:
    return f'"{version}"'


__all__ = [
    "AuthenticatedOwnerContext",
    "PaginationParams",
    "format_etag",
    "get_idempotency_key",
    "get_if_match_version",
    "get_pagination_params",
    "get_session_factory_dep",
    "get_settings_dep",
    "require_api_mutation",
    "require_api_owner",
]
