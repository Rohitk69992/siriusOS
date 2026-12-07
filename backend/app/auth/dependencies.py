from __future__ import annotations

from collections.abc import Callable, Coroutine
from dataclasses import dataclass
from datetime import datetime
from typing import Any
import uuid

from fastapi import Depends, Request, Response
from fastapi.routing import APIRoute
from sqlalchemy.orm import Session, sessionmaker

from app.auth.audit import record_security_event_isolated
from app.auth.csrf import verify_preauth_csrf, verify_session_csrf
from app.auth.password import Argon2PasswordService
from app.auth.sessions import validate_session_token
from app.core.config import AppSecuritySettings
from app.core.exceptions import (
    CsrfValidationError,
    OriginRejectedError,
    SessionInvalidError,
    UnsupportedMediaTypeError,
)
from app.core.security import (
    extract_client_ip,
    is_origin_allowed,
    normalize_origin,
    sanitize_user_agent,
)
from app.database.session import transaction_scope


@dataclass(frozen=True)
class AuthenticatedOwnerContext:
    owner_id: uuid.UUID
    username: str
    display_name: str
    password_updated_at: datetime | None
    credential_version: int
    session_id: uuid.UUID
    session_created_at: datetime
    session_last_seen_at: datetime
    session_expires_at: datetime
    csrf_nonce: str
    client_ip: str
    user_agent: str | None


def get_settings_dep(request: Request) -> AppSecuritySettings:
    return request.app.state.security_settings


def get_session_factory_dep(request: Request) -> sessionmaker[Session]:
    return request.app.state.session_factory


def get_password_service_dep(request: Request) -> Argon2PasswordService:
    return request.app.state.password_service


def get_client_ip_dep(
    request: Request,
    settings: AppSecuritySettings = Depends(get_settings_dep),
) -> str:
    return extract_client_ip(request, settings.parsed_trusted_proxies)


def try_get_authenticated_owner(
    request: Request,
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AuthenticatedOwnerContext | None:
    raw_token = request.cookies.get(settings.resolved_session_cookie_name)
    if not raw_token:
        return None

    client_ip = extract_client_ip(request, settings.parsed_trusted_proxies)
    user_agent = sanitize_user_agent(request.headers.get("user-agent"))
    with transaction_scope(session_factory) as db:
        res = validate_session_token(db, raw_token=raw_token, settings=settings)
        if res is None:
            return None
        owner, sess = res
        return AuthenticatedOwnerContext(
            owner_id=owner.id,
            username=owner.username,
            display_name=owner.display_name,
            password_updated_at=owner.password_updated_at,
            credential_version=owner.credential_version,
            session_id=sess.id,
            session_created_at=sess.created_at,
            session_last_seen_at=sess.last_seen_at,
            session_expires_at=sess.expires_at,
            csrf_nonce=sess.csrf_nonce,
            client_ip=client_ip,
            user_agent=user_agent,
        )


def require_authenticated_owner(
    request: Request,
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AuthenticatedOwnerContext:
    cached = getattr(request.state, "authenticated_owner_ctx", None)
    if cached is not None:
        return cached
    raw_token = request.cookies.get(settings.resolved_session_cookie_name)
    client_ip = extract_client_ip(request, settings.parsed_trusted_proxies)
    request_id = getattr(request.state, "request_id", None)

    if not raw_token:
        raise SessionInvalidError("Authentication required.")

    ctx = try_get_authenticated_owner(
        request=request,
        settings=settings,
        session_factory=session_factory,
    )
    if ctx is None:
        record_security_event_isolated(
            session_factory,
            event_type="invalid_session_rejected",
            outcome="denied",
            client_ip=client_ip,
            request_id=request_id,
            details={"path": str(request.url.path)},
        )
        raise SessionInvalidError("Invalid or expired session.")

    request.state.authenticated_owner_ctx = ctx
    return ctx


def validate_mutation_media_type(request: Request) -> None:
    """Enforce JSON media type whenever a state-changing request carries a payload."""
    raw_ct = request.headers.get("content-type", "")
    has_body = (
        bool(getattr(request, "_body", b""))
        or request.headers.get("content-length", "0") not in {"", "0"}
        or "chunked" in request.headers.get("transfer-encoding", "").lower()
    )
    if raw_ct:
        ct = raw_ct.split(";")[0].strip().lower()
        if ct != "application/json":
            raise UnsupportedMediaTypeError()
    elif has_body:
        raise UnsupportedMediaTypeError()


class PreBodyGuardedRoute(APIRoute):
    """Enforce auth (401), CSRF/Origin (403), and media-type (415) BEFORE FastAPI reads/parses bodies."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original_route_handler = super().get_route_handler()

        async def guarded_handler(request: Request) -> Response:
            overrides = request.app.dependency_overrides
            settings = overrides.get(get_settings_dep, get_settings_dep)(request)
            session_factory = overrides.get(get_session_factory_dep, get_session_factory_dep)(request)

            ctx = require_authenticated_owner(
                request=request,
                settings=settings,
                session_factory=session_factory,
            )
            if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
                require_csrf_protection(
                    request=request,
                    ctx=ctx,
                    settings=settings,
                    session_factory=session_factory,
                )
                validate_mutation_media_type(request)

            return await original_route_handler(request)

        return guarded_handler


def _validate_request_origin(
    request: Request,
    settings: AppSecuritySettings,
    session_factory: sessionmaker[Session],
    *,
    owner_id: uuid.UUID | None,
    event_type: str,
) -> None:
    sec_fetch_site = request.headers.get("sec-fetch-site", "").strip().lower()
    if sec_fetch_site == "cross-site":
        client_ip = extract_client_ip(request, settings.parsed_trusted_proxies)
        record_security_event_isolated(
            session_factory,
            event_type=event_type,
            outcome="denied",
            owner_id=owner_id,
            client_ip=client_ip,
            request_id=getattr(request.state, "request_id", None),
            details={"reason": "cross_site_fetch_metadata", "path": str(request.url.path)},
        )
        raise OriginRejectedError("Cross-site requests are prohibited.")

    origin_hdr = request.headers.get("origin")
    referer_hdr = request.headers.get("referer")
    candidate = origin_hdr if origin_hdr is not None else referer_hdr
    if candidate is not None:
        normalized = normalize_origin(candidate)
        if not is_origin_allowed(normalized, settings.allowed_origins):
            client_ip = extract_client_ip(request, settings.parsed_trusted_proxies)
            record_security_event_isolated(
                session_factory,
                event_type=event_type,
                outcome="denied",
                owner_id=owner_id,
                client_ip=client_ip,
                request_id=getattr(request.state, "request_id", None),
                details={"reason": "untrusted_origin", "origin": normalized or "invalid"},
            )
            raise OriginRejectedError("Untrusted request origin.")


def require_csrf_protection(
    request: Request,
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AuthenticatedOwnerContext:
    """Enforce origin allowlist and session-bound synchronizer CSRF token on mutations."""
    _validate_request_origin(
        request,
        settings,
        session_factory,
        owner_id=ctx.owner_id,
        event_type="csrf_rejected",
    )
    header_token = request.headers.get("x-csrf-token")
    if not verify_session_csrf(
        session_id=ctx.session_id,
        csrf_nonce=ctx.csrf_nonce,
        header_token=header_token,
        settings=settings,
    ):
        record_security_event_isolated(
            session_factory,
            event_type="csrf_rejected",
            outcome="denied",
            owner_id=ctx.owner_id,
            client_ip=ctx.client_ip,
            request_id=getattr(request.state, "request_id", None),
            details={"reason": "invalid_or_missing_csrf_token", "path": str(request.url.path)},
        )
        raise CsrfValidationError("Missing or invalid CSRF token.")
    return ctx


def validate_mutation_media_type(request: Request) -> None:
    """Enforce JSON media type whenever a state-changing request carries a payload."""
    raw_ct = request.headers.get("content-type", "")
    has_body = (
        bool(getattr(request, "_body", b""))
        or request.headers.get("content-length", "0") not in {"", "0"}
        or "chunked" in request.headers.get("transfer-encoding", "").lower()
    )
    if raw_ct:
        ct = raw_ct.split(";")[0].strip().lower()
        if ct != "application/json":
            raise UnsupportedMediaTypeError()
    elif has_body:
        raise UnsupportedMediaTypeError()


class PreBodyGuardedRoute(APIRoute):
    """Enforce auth (401), CSRF/Origin (403), and media-type (415) BEFORE FastAPI reads/parses bodies."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        original_route_handler = super().get_route_handler()

        async def guarded_handler(request: Request) -> Response:
            overrides = request.app.dependency_overrides
            settings = overrides.get(get_settings_dep, get_settings_dep)(request)
            session_factory = overrides.get(get_session_factory_dep, get_session_factory_dep)(request)

            ctx = require_authenticated_owner(
                request=request,
                settings=settings,
                session_factory=session_factory,
            )
            if request.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}:
                require_csrf_protection(
                    request=request,
                    ctx=ctx,
                    settings=settings,
                    session_factory=session_factory,
                )
                validate_mutation_media_type(request)

            return await original_route_handler(request)

        return guarded_handler


def require_preauth_unlock_csrf(
    request: Request,
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> None:
    """Enforce JSON content-type, origin validation, and signed pre-auth CSRF verification."""
    content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
    if content_type != "application/json":
        client_ip = extract_client_ip(request, settings.parsed_trusted_proxies)
        record_security_event_isolated(
            session_factory,
            event_type="login_csrf_rejected",
            outcome="denied",
            client_ip=client_ip,
            request_id=getattr(request.state, "request_id", None),
            details={"reason": "unsupported_content_type"},
        )
        raise CsrfValidationError("Authentication requires application/json content type.")

    _validate_request_origin(
        request,
        settings,
        session_factory,
        owner_id=None,
        event_type="login_csrf_rejected",
    )

    cookie_val = request.cookies.get(settings.resolved_preauth_cookie_name)
    header_token = request.headers.get("x-csrf-token")
    if not verify_preauth_csrf(cookie_value=cookie_val, header_token=header_token, settings=settings):
        client_ip = extract_client_ip(request, settings.parsed_trusted_proxies)
        record_security_event_isolated(
            session_factory,
            event_type="login_csrf_rejected",
            outcome="denied",
            client_ip=client_ip,
            request_id=getattr(request.state, "request_id", None),
            details={"reason": "invalid_or_missing_preauth_csrf"},
        )
        raise CsrfValidationError("Missing or invalid login CSRF token.")
