from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.auth.audit import record_security_event
from app.auth.csrf import build_preauth_csrf_pair, compute_session_csrf_token
from app.auth.dependencies import (
    AuthenticatedOwnerContext,
    PreBodyGuardedRoute,
    get_client_ip_dep,
    get_password_service_dep,
    get_session_factory_dep,
    get_settings_dep,
    require_authenticated_owner,
    require_csrf_protection,
    require_preauth_unlock_csrf,
    try_get_authenticated_owner,
)
from app.auth.password import Argon2PasswordService
from app.auth.schemas import (
    AuthenticatedMeResponse,
    AuthStatusResponse,
    ChangePasswordRequest,
    ChangePasswordResponse,
    CsrfTokenResponse,
    LogoutResponse,
    OwnerIdentitySummary,
    PasswordPolicySummary,
    ProtectedVerifyResponse,
    SecurityEventItem,
    SecurityEventsResponse,
    SessionListResponse,
    SessionSummaryItem,
    SetupOwnerRequest,
    SetupOwnerResponse,
    UnlockRequest,
    UnlockResponse,
)
from app.auth.service import change_owner_password, complete_bootstrap_owner_setup, unlock_workspace
from app.auth.sessions import (
    list_active_owner_sessions,
    revoke_all_owner_sessions,
    revoke_single_session,
)
from app.core.config import AppSecuritySettings
from app.core.exceptions import SessionNotFoundError
from app.core.security import sanitize_user_agent
from app.database.session import transaction_scope, verify_database_health
from app.models.owner import Owner, SecurityEvent

public_router = APIRouter(tags=["health-and-auth"])
protected_router = APIRouter(
    prefix="/api/v1/auth",
    tags=["auth-protected"],
    route_class=PreBodyGuardedRoute,
    dependencies=[Depends(require_authenticated_owner)],
)


def _set_session_cookie(
    response: Response,
    *,
    raw_token: str,
    settings: AppSecuritySettings,
) -> None:
    response.set_cookie(
        key=settings.resolved_session_cookie_name,
        value=raw_token,
        max_age=int(settings.absolute_lifetime_delta.total_seconds()),
        path="/",
        domain=None,
        secure=settings.resolved_cookie_secure,
        httponly=True,
        samesite=settings.session_cookie_samesite,
    )


def _clear_cookie(response: Response, *, cookie_name: str, settings: AppSecuritySettings) -> None:
    response.delete_cookie(
        key=cookie_name,
        path="/",
        domain=None,
        secure=settings.resolved_cookie_secure,
        httponly=True,
        samesite=settings.session_cookie_samesite,
    )


@public_router.get("/health", include_in_schema=True)
@public_router.get("/api/v1/health", include_in_schema=True)
def health_check(request: Request, response: Response) -> dict[str, str]:
    db_health = verify_database_health(request.app.state.engine)
    store = getattr(request.app.state, "storage", None)
    storage_health = store.check_readiness() if store is not None else {"ok": False, "reason": "uninitialized"}
    if not db_health.get("ok") or not storage_health.get("ok"):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        return {
            "status": "degraded",
            "database": "ok" if db_health.get("ok") else "unavailable",
            "storage": "ok" if storage_health.get("ok") else "unavailable",
        }
    return {"status": "ok", "database": "ok", "storage": "ok"}


@public_router.get("/api/v1/auth/status", response_model=AuthStatusResponse)
def get_auth_status(
    request: Request,
    response: Response,
    ctx: AuthenticatedOwnerContext | None = Depends(try_get_authenticated_owner),
    client_ip: str = Depends(get_client_ip_dep),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AuthStatusResponse:
    policy = PasswordPolicySummary(
        min_length=settings.password_min_length,
        max_length=settings.password_max_length,
    )
    if ctx is not None:
        return AuthStatusResponse(
            initialized=True,
            setup_available=False,
            authenticated=True,
            password_policy=policy,
            owner=OwnerIdentitySummary(
                id=ctx.owner_id,
                username=ctx.username,
                display_name=ctx.display_name,
                password_updated_at=ctx.password_updated_at,
            ),
            current_session_id=ctx.session_id,
            session_expires_at=ctx.session_expires_at,
            session_last_seen_at=ctx.session_last_seen_at,
            idle_timeout_seconds=int(settings.idle_timeout_delta.total_seconds()),
        )

    if request.cookies.get(settings.resolved_session_cookie_name):
        _clear_cookie(response, cookie_name=settings.resolved_session_cookie_name, settings=settings)

    with session_factory() as db:
        owner_exists = (db.scalar(select(func.count()).select_from(Owner)) or 0) > 0

    return AuthStatusResponse(
        initialized=owner_exists,
        setup_available=(not owner_exists) and settings.is_bootstrap_client_allowed(client_ip),
        authenticated=False,
        password_policy=policy,
    )


@public_router.post(
    "/api/v1/auth/setup",
    response_model=SetupOwnerResponse,
    dependencies=[Depends(require_preauth_unlock_csrf)],
)
async def setup_owner_endpoint(
    payload: SetupOwnerRequest,
    request: Request,
    response: Response,
    client_ip: str = Depends(get_client_ip_dep),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
    password_service: Argon2PasswordService = Depends(get_password_service_dep),
) -> SetupOwnerResponse:
    user_agent = sanitize_user_agent(request.headers.get("user-agent"))
    request_id = getattr(request.state, "request_id", None)

    await complete_bootstrap_owner_setup(
        session_factory,
        bootstrap_token=payload.bootstrap_token,
        display_name=payload.display_name,
        password=payload.password,
        confirm_password=payload.confirm_password,
        client_ip=client_ip,
        user_agent=user_agent,
        request_id=request_id,
        password_service=password_service,
        settings=settings,
    )

    _clear_cookie(response, cookie_name=settings.resolved_session_cookie_name, settings=settings)
    _clear_cookie(response, cookie_name=settings.resolved_preauth_cookie_name, settings=settings)

    return SetupOwnerResponse(
        initialized=True,
        setup_available=False,
        redirect_to_login=True,
    )


@public_router.get("/api/v1/auth/csrf", response_model=CsrfTokenResponse)
def get_csrf_token(
    response: Response,
    ctx: AuthenticatedOwnerContext | None = Depends(try_get_authenticated_owner),
    settings: AppSecuritySettings = Depends(get_settings_dep),
) -> CsrfTokenResponse:
    if ctx is not None:
        token = compute_session_csrf_token(
            session_id=ctx.session_id,
            csrf_nonce=ctx.csrf_nonce,
            settings=settings,
        )
        return CsrfTokenResponse(csrf_token=token, authenticated=True)

    cookie_val, header_token = build_preauth_csrf_pair(settings)
    response.set_cookie(
        key=settings.resolved_preauth_cookie_name,
        value=cookie_val,
        max_age=1800,
        path="/",
        domain=None,
        secure=settings.resolved_cookie_secure,
        httponly=True,
        samesite=settings.session_cookie_samesite,
    )
    return CsrfTokenResponse(csrf_token=header_token, authenticated=False)


@public_router.post(
    "/api/v1/auth/unlock",
    response_model=UnlockResponse,
    dependencies=[Depends(require_preauth_unlock_csrf)],
)
async def unlock_endpoint(
    payload: UnlockRequest,
    request: Request,
    response: Response,
    client_ip: str = Depends(get_client_ip_dep),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
    password_service: Argon2PasswordService = Depends(get_password_service_dep),
) -> UnlockResponse:
    user_agent = sanitize_user_agent(request.headers.get("user-agent"))
    request_id = getattr(request.state, "request_id", None)

    result = await unlock_workspace(
        session_factory,
        candidate_password=payload.password,
        client_ip=client_ip,
        user_agent=user_agent,
        request_id=request_id,
        password_service=password_service,
        settings=settings,
    )

    _set_session_cookie(response, raw_token=result.raw_token, settings=settings)
    _clear_cookie(response, cookie_name=settings.resolved_preauth_cookie_name, settings=settings)

    return UnlockResponse(
        authenticated=True,
        owner=OwnerIdentitySummary(
            id=result.owner_id,
            username=result.username,
            display_name=result.display_name,
            password_updated_at=result.password_updated_at,
        ),
        session_id=result.session_id,
        expires_at=result.expires_at,
        idle_timeout_seconds=int(settings.idle_timeout_delta.total_seconds()),
        csrf_token=result.csrf_token,
    )


@protected_router.get("/me", response_model=AuthenticatedMeResponse)
def auth_me(
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
) -> AuthenticatedMeResponse:
    return AuthenticatedMeResponse(
        authenticated=True,
        owner=OwnerIdentitySummary(
            id=ctx.owner_id,
            username=ctx.username,
            display_name=ctx.display_name,
            password_updated_at=ctx.password_updated_at,
        ),
        current_session_id=ctx.session_id,
        session_expires_at=ctx.session_expires_at,
        session_last_seen_at=ctx.session_last_seen_at,
    )


@protected_router.get("/verify", response_model=ProtectedVerifyResponse)
def protected_verify_probe(
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
) -> ProtectedVerifyResponse:
    """Minimal protected endpoint verifying server-side authorization boundary."""
    return ProtectedVerifyResponse(
        authorized=True,
        owner_id=ctx.owner_id,
        session_id=ctx.session_id,
        credential_version=ctx.credential_version,
    )


@protected_router.post(
    "/logout",
    response_model=LogoutResponse,
    dependencies=[Depends(require_csrf_protection)],
)
def logout_current_session(
    request: Request,
    response: Response,
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LogoutResponse:
    request_id = getattr(request.state, "request_id", None)
    with transaction_scope(session_factory) as db:
        revoked = revoke_single_session(db, owner_id=ctx.owner_id, session_id=ctx.session_id)
        record_security_event(
            db,
            event_type="logout",
            outcome="success",
            owner_id=ctx.owner_id,
            client_ip=ctx.client_ip,
            request_id=request_id,
            details={"session_id": str(ctx.session_id)},
        )
    _clear_cookie(response, cookie_name=settings.resolved_session_cookie_name, settings=settings)
    return LogoutResponse(authenticated=False, revoked_sessions=1 if revoked else 0)


@protected_router.post(
    "/logout-all",
    response_model=LogoutResponse,
    dependencies=[Depends(require_csrf_protection)],
)
def logout_all_sessions(
    request: Request,
    response: Response,
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LogoutResponse:
    request_id = getattr(request.state, "request_id", None)
    with transaction_scope(session_factory) as db:
        revoked_count = revoke_all_owner_sessions(db, owner_id=ctx.owner_id)
        record_security_event(
            db,
            event_type="logout_all",
            outcome="success",
            owner_id=ctx.owner_id,
            client_ip=ctx.client_ip,
            request_id=request_id,
            details={"revoked_sessions": revoked_count},
        )
    _clear_cookie(response, cookie_name=settings.resolved_session_cookie_name, settings=settings)
    return LogoutResponse(authenticated=False, revoked_sessions=revoked_count)


@protected_router.get("/sessions", response_model=SessionListResponse)
def get_active_sessions(
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> SessionListResponse:
    with transaction_scope(session_factory) as db:
        rows = list_active_owner_sessions(db, owner_id=ctx.owner_id, settings=settings)
        items = [
            SessionSummaryItem(
                id=s.id,
                created_at=s.created_at,
                last_seen_at=s.last_seen_at,
                expires_at=s.expires_at,
                device_summary=s.device_summary or "Unknown client",
                ip_address=s.ip_address,
                is_current=(s.id == ctx.session_id),
            )
            for s in rows
        ]
    return SessionListResponse(
        sessions=items,
        max_active_sessions=settings.max_active_sessions,
    )


@protected_router.delete(
    "/sessions/{session_id}",
    response_model=LogoutResponse,
    dependencies=[Depends(require_csrf_protection)],
)
def revoke_session_by_id(
    session_id: uuid.UUID,
    request: Request,
    response: Response,
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LogoutResponse:
    request_id = getattr(request.state, "request_id", None)
    with transaction_scope(session_factory) as db:
        revoked = revoke_single_session(db, owner_id=ctx.owner_id, session_id=session_id)
        if not revoked:
            raise SessionNotFoundError("Active session not found.")
        record_security_event(
            db,
            event_type="session_revoked",
            outcome="success",
            owner_id=ctx.owner_id,
            client_ip=ctx.client_ip,
            request_id=request_id,
            details={"revoked_session_id": str(session_id)},
        )

    is_current = session_id == ctx.session_id
    if is_current:
        _clear_cookie(response, cookie_name=settings.resolved_session_cookie_name, settings=settings)
    return LogoutResponse(authenticated=not is_current, revoked_sessions=1)


@protected_router.post(
    "/password",
    response_model=ChangePasswordResponse,
    dependencies=[Depends(require_csrf_protection)],
)
async def change_password_endpoint(
    payload: ChangePasswordRequest,
    request: Request,
    response: Response,
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
    password_service: Argon2PasswordService = Depends(get_password_service_dep),
) -> ChangePasswordResponse:
    request_id = getattr(request.state, "request_id", None)
    res = await change_owner_password(
        session_factory,
        owner_id=ctx.owner_id,
        session_id=ctx.session_id,
        current_password=payload.current_password,
        new_password=payload.new_password,
        confirm_password=payload.confirm_password,
        client_ip=ctx.client_ip,
        request_id=request_id,
        password_service=password_service,
        settings=settings,
    )
    _clear_cookie(response, cookie_name=settings.resolved_session_cookie_name, settings=settings)
    return ChangePasswordResponse(
        password_changed=True,
        revoked_sessions=res.revoked_sessions,
        reauthentication_required=True,
    )


@protected_router.get("/security-events", response_model=SecurityEventsResponse)
def get_security_events(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0, le=10000),
    ctx: AuthenticatedOwnerContext = Depends(require_authenticated_owner),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> SecurityEventsResponse:
    with transaction_scope(session_factory) as db:
        rows = list(
            db.scalars(
                select(SecurityEvent)
                .where((SecurityEvent.owner_id == ctx.owner_id) | (SecurityEvent.owner_id.is_(None)))
                .order_by(SecurityEvent.occurred_at.desc())
                .limit(limit)
                .offset(offset)
            ).all()
        )
        items = [
            SecurityEventItem(
                id=ev.id,
                event_type=ev.event_type,
                outcome=ev.outcome,
                client_ip=ev.client_ip,
                request_id=ev.request_id,
                details=ev.details or {},
                occurred_at=ev.occurred_at,
            )
            for ev in rows
        ]
    return SecurityEventsResponse(
        events=items,
        total_returned=len(items),
        limit=limit,
        offset=offset,
    )
