from __future__ import annotations

from contextlib import asynccontextmanager
import os
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine, text
from starlette.datastructures import MutableHeaders
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import ClientDisconnect
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.v1.router import api_v1_router
from app.auth.password import Argon2PasswordService
from app.auth.router import protected_router, public_router
from app.core.config import (
    AppSecuritySettings,
    DatabaseSettings,
    get_database_settings,
    get_security_settings,
)
from app.core.exceptions import (
    PayloadTooLargeHttpError,
    build_error_json_response,
    register_exception_handlers,
)
from app.core.logging import get_api_logger, sanitize_log_text
from app.core.security import extract_request_scheme
from app.database.session import (
    create_postgres_engine,
    create_session_factory,
    dispose_engine,
    verify_database_role_privileges,
)

_api_logger = get_api_logger()

_PUBLIC_API_PATHS: frozenset[str] = frozenset(
    {
        "/health",
        "/api/v1/health",
        "/api/v1/auth/status",
        "/api/v1/auth/setup",
        "/api/v1/auth/csrf",
        "/api/v1/auth/unlock",
    }
)


def _max_request_bytes_for_path(path: str, cfg: AppSecuritySettings) -> int:
    if path.startswith("/api/v1/auth"):
        return cfg.max_auth_request_bytes
    if cfg.environment == "test" and path in {"/api/v1/imports/migration/preview", "/api/v1/imports/migration/execute"}:
        return 240 * 1024 ** 2
    if path.startswith("/api/v1/imports"):
        return cfg.max_import_request_bytes
    if path == "/api/v1/attachments/upload":
        return cfg.max_upload_request_bytes
    return cfg.max_api_request_bytes


def _apply_security_headers_to_headers(
    headers: MutableHeaders,
    *,
    request: Request,
    status_code: int,
    cfg_sec: AppSecuritySettings,
) -> None:
    req_id = getattr(request.state, "request_id", None)
    if req_id:
        headers["X-Request-ID"] = req_id
    headers["X-Content-Type-Options"] = "nosniff"
    headers["X-Frame-Options"] = "DENY"
    headers["Referrer-Policy"] = "no-referrer"
    headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

    content_type = headers.get("content-type", "")
    if "application/json" in content_type.lower():
        headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"

    if str(request.url.path).startswith("/api/v1") or status_code >= 400:
        existing_cc = headers.get("cache-control", "")
        if "no-store" not in existing_cc.lower():
            headers["Cache-Control"] = "no-store"
        headers["Pragma"] = "no-cache"

    if (
        cfg_sec.environment == "production"
        and extract_request_scheme(request, cfg_sec.parsed_trusted_proxies) == "https"
    ):
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"


class SecurityHeadersAndBodyLimitMiddleware:
    """
    Pure-ASGI middleware applying strict HTTP security headers, request IDs, and
    incremental byte-counted streaming request limits without buffering request payloads.
    """

    def __init__(self, app: ASGIApp, *, cfg_sec: AppSecuritySettings) -> None:
        self.app = app
        self.cfg_sec = cfg_sec

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        req_id = (request.headers.get("x-request-id") or uuid.uuid4().hex)[:64]
        scope.setdefault("state", {})["request_id"] = req_id
        path = str(scope.get("path", ""))
        method = str(scope.get("method", "GET")).upper()
        started = time.perf_counter()

        response_started = False
        status_code = 500

        async def wrapped_send(message: Message) -> None:
            nonlocal response_started, status_code
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message["status"])
                _apply_security_headers_to_headers(
                    MutableHeaders(scope=message),
                    request=request,
                    status_code=status_code,
                    cfg_sec=self.cfg_sec,
                )
            await send(message)

        async def send_error(status: int, code: str, detail: str) -> None:
            resp = build_error_json_response(
                request,
                status_code=status,
                code=code,
                detail=detail,
            )
            await resp(scope, receive, wrapped_send)

        workspace_mode = request.headers.get("x-sirius-workspace")
        authority = getattr(request.app.state, "workspace_authority", None)
        if authority and request.url.path.startswith("/api/v1/"):
            if workspace_mode != authority and request.url.path != "/api/v1/health":
                await send_error(403, "workspace_mismatch", "Workspace authority mismatch.")
                return
            if (authority == "server-review" and request.method not in {"GET", "HEAD", "OPTIONS"}
                    and request.url.path not in {"/api/v1/auth/unlock", "/api/v1/auth/logout", "/api/v1/auth/lock"}):
                await send_error(403, "read_only", "Readback only. Cutover has not been approved.")
                return
        elif workspace_mode is not None:
            engine = getattr(request.app.state, "engine", None)
            if (workspace_mode != "server-test" or self.cfg_sec.environment != "test" or engine is None
                    or engine.url.database != "siriusos_test" or engine.url.port != 5436
                    or engine.url.host != "127.0.0.1" or engine.url.username != "siriusos_app"):
                await send_error(403, "workspace_mismatch", "Workspace target mismatch.")
                return

        active_receive = receive
        if method in {"POST", "PUT", "PATCH"}:
            max_bytes = _max_request_bytes_for_path(path, self.cfg_sec)
            cl_header = request.headers.get("content-length")
            if cl_header is not None:
                try:
                    content_length = int(cl_header)
                except ValueError:
                    await send_error(400, "bad_request", "Invalid Content-Length header.")
                    return
                if content_length > max_bytes or content_length < 0:
                    await send_error(
                        413,
                        "payload_too_large",
                        "Request payload exceeds maximum permitted size.",
                    )
                    return

            bytes_received = 0

            async def bounded_receive() -> Message:
                nonlocal bytes_received
                message = await receive()
                if message["type"] == "http.request":
                    chunk = message.get("body", b"")
                    if chunk:
                        bytes_received += len(chunk)
                        if bytes_received > max_bytes:
                            raise PayloadTooLargeHttpError()
                return message

            active_receive = bounded_receive

        try:
            await self.app(scope, active_receive, wrapped_send)
        except PayloadTooLargeHttpError as exc:
            if not response_started:
                await send_error(413, "payload_too_large", str(exc.detail))
        except ClientDisconnect:
            if not response_started:
                await send_error(
                    400,
                    "client_disconnected",
                    "Client disconnected before request body completed.",
                )
        finally:
            if path.startswith("/api/") and response_started:
                duration_ms = round((time.perf_counter() - started) * 1000.0, 2)
                _api_logger.info(
                    "api_request",
                    extra={
                        "security_fields": {
                            "method": method,
                            "path": sanitize_log_text(getattr(scope.get("route"), "path", "unmatched"), max_length=160),
                            "status": status_code,
                            "duration_ms": duration_ms,
                            "request_id": req_id,
                        }
                    },
                )


def _require_unassigned_workspace(engine):
    with engine.begin() as conn:
        if conn.scalar(text("SELECT to_regclass('public.workspace_import_logs')")):
            assigned = conn.scalar(text("""
                SELECT EXISTS(SELECT 1 FROM workspace_import_logs
                WHERE source_name LIKE 'server/%' OR source_name LIKE 'server-review/%')
            """))
            if assigned:
                raise RuntimeError("This workspace requires its approved authority profile.")


def create_app(
    *,
    db_settings: DatabaseSettings | None = None,
    security_settings: AppSecuritySettings | None = None,
    engine: Engine | None = None,
) -> FastAPI:
    cfg_db = db_settings or get_database_settings()
    cfg_sec = security_settings or get_security_settings()
    if cfg_sec.environment == "production" and cfg_db.db_echo:
        raise RuntimeError(
            "SIRIUSOS_DB_ECHO=true is prohibited in production to prevent logging SQL parameters."
        )
    owns_engine = engine is None

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        from app.domains.storage import Storage
        from starlette.concurrency import run_in_threadpool
        active_engine = engine or create_postgres_engine(cfg_db, use_app_role=True)
        if cfg_sec.environment == "production":
            privs = await run_in_threadpool(verify_database_role_privileges,active_engine)
            if privs["user"] != "siriusos_app" or any(v for k, v in privs.items() if k != "user"):
                if owns_engine:
                    await run_in_threadpool(dispose_engine,active_engine)
                raise RuntimeError(
                    f"Production database role {privs['user']!r} violates runtime privilege policy (superuser or unsafe grants)."
                )
        try:
            application.state.storage = await run_in_threadpool(Storage, cfg_sec)
            mode = os.environ.get("SIRIUSOS_WORKSPACE_MODE", "legacy")
            if cfg_sec.environment == "production":
                cfg_sec.validate_deployment(cfg_db, mode)
            if mode in {"server-review", "server"}:
                from app.cli.personal_migration import startup_authority
                await run_in_threadpool(startup_authority, active_engine, application.state.storage,
                                        mode, os.environ.get("SIRIUSOS_APPROVED_SNAPSHOT", ""))
                application.state.workspace_authority = mode
            elif mode != "legacy" and not (mode == "server-test" and cfg_sec.environment == "test"):
                raise RuntimeError("Invalid workspace configuration.")
            else:
                await run_in_threadpool(_require_unassigned_workspace, active_engine)
        except BaseException:
            if owns_engine:
                await run_in_threadpool(dispose_engine, active_engine)
            raise
        application.state.engine = active_engine
        application.state.session_factory = create_session_factory(active_engine)
        application.state.security_settings = cfg_sec
        application.state.password_service = Argon2PasswordService(cfg_sec)
        try:
            yield
        finally:
            if owns_engine:
                await run_in_threadpool(dispose_engine,active_engine)

    app = FastAPI(
        title=cfg_sec.app_title,
        version="0.4.0",
        docs_url="/docs" if cfg_sec.environment != "production" else None,
        redoc_url="/redoc" if cfg_sec.environment != "production" else None,
        openapi_url="/openapi.json" if cfg_sec.environment != "production" else None,
        redirect_slashes=False,
        lifespan=lifespan,
    )

    # Pre-seed app.state for synchronous unit-test / inspection paths before lifespan enters
    app.state.security_settings = cfg_sec
    app.state.password_service = Argon2PasswordService(cfg_sec)
    if engine is not None:
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)

    register_exception_handlers(app)

    # Middleware ordering (last registered is outermost):
    # TrustedHostMiddleware -> CORSMiddleware -> SecurityHeadersAndBodyLimitMiddleware -> Routes
    app.add_middleware(SecurityHeadersAndBodyLimitMiddleware, cfg_sec=cfg_sec)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg_sec.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Content-Type",
            "X-CSRF-Token",
            "X-Requested-With",
            "Idempotency-Key",
            "If-Match", "If-None-Match", "If-Range", "Range",
        ],
        expose_headers=["ETag", "Content-Range", "Accept-Ranges", "Content-Disposition", "X-Request-ID", "Retry-After"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg_sec.trusted_hosts)

    app.include_router(public_router)
    app.include_router(protected_router)
    app.include_router(api_v1_router)
    return app


app = create_app()
