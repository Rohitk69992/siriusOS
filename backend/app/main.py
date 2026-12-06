from __future__ import annotations

from contextlib import asynccontextmanager
import uuid

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import Engine
from starlette.middleware.trustedhost import TrustedHostMiddleware

from app.auth.password import Argon2PasswordService
from app.auth.router import protected_router, public_router
from app.core.config import (
    AppSecuritySettings,
    DatabaseSettings,
    get_database_settings,
    get_security_settings,
)
from app.core.exceptions import register_exception_handlers
from app.core.security import extract_request_scheme
from app.database.session import create_postgres_engine, create_session_factory, dispose_engine


def create_app(
    *,
    db_settings: DatabaseSettings | None = None,
    security_settings: AppSecuritySettings | None = None,
    engine: Engine | None = None,
) -> FastAPI:
    cfg_db = db_settings or get_database_settings()
    cfg_sec = security_settings or get_security_settings()
    owns_engine = engine is None

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        active_engine = engine or create_postgres_engine(cfg_db, use_app_role=True)
        application.state.engine = active_engine
        application.state.session_factory = create_session_factory(active_engine)
        application.state.security_settings = cfg_sec
        application.state.password_service = Argon2PasswordService(cfg_sec)
        try:
            yield
        finally:
            if owns_engine:
                dispose_engine(active_engine)

    app = FastAPI(
        title=cfg_sec.app_title,
        version="0.2.0",
        docs_url="/docs" if cfg_sec.environment != "production" else None,
        redoc_url="/redoc" if cfg_sec.environment != "production" else None,
        openapi_url="/openapi.json" if cfg_sec.environment != "production" else None,
        lifespan=lifespan,
    )

    # Pre-seed app.state for synchronous unit-test / inspection paths before lifespan enters
    app.state.security_settings = cfg_sec
    app.state.password_service = Argon2PasswordService(cfg_sec)
    if engine is not None:
        app.state.engine = engine
        app.state.session_factory = create_session_factory(engine)

    register_exception_handlers(app)

    def _apply_security_headers(response: Response, request: Request) -> Response:
        req_id = getattr(request.state, "request_id", None)
        if req_id:
            response.headers["X-Request-ID"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"

        content_type = response.headers.get("content-type", "")
        if "application/json" in content_type.lower():
            response.headers["Content-Security-Policy"] = "default-src 'none'; frame-ancestors 'none'"

        if str(request.url.path).startswith("/api/v1/auth") or response.status_code >= 400:
            response.headers["Cache-Control"] = "no-store"
            response.headers["Pragma"] = "no-cache"

        if (
            cfg_sec.environment == "production"
            and extract_request_scheme(request, cfg_sec.parsed_trusted_proxies) == "https"
        ):
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        return response

    @app.middleware("http")
    async def security_headers_and_body_guard(request: Request, call_next) -> Response:
        req_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        request.state.request_id = req_id[:64]

        # Enforce hard streaming body-size ceiling BEFORE JSON parsing or cryptographic work
        if request.method in {"POST", "PUT", "PATCH"}:
            max_bytes = cfg_sec.max_auth_request_bytes
            cl_header = request.headers.get("content-length")
            if cl_header is not None:
                try:
                    content_length = int(cl_header)
                except ValueError:
                    return _apply_security_headers(
                        Response(
                            status_code=400,
                            content='{"detail":"Invalid Content-Length header.","code":"bad_request"}',
                            media_type="application/json",
                        ),
                        request,
                    )
                if content_length > max_bytes or content_length < 0:
                    return _apply_security_headers(
                        Response(
                            status_code=413,
                            content='{"detail":"Request payload exceeds maximum permitted size.","code":"payload_too_large"}',
                            media_type="application/json",
                        ),
                        request,
                    )

            chunks: list[bytes] = []
            total = 0
            async for chunk in request.stream():
                total += len(chunk)
                if total > max_bytes:
                    return _apply_security_headers(
                        Response(
                            status_code=413,
                            content='{"detail":"Request payload exceeds maximum permitted size.","code":"payload_too_large"}',
                            media_type="application/json",
                        ),
                        request,
                    )
                chunks.append(chunk)
            request._body = b"".join(chunks)

        response: Response = await call_next(request)
        return _apply_security_headers(response, request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cfg_sec.allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Requested-With"],
    )
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=cfg_sec.trusted_hosts)

    app.include_router(public_router)
    app.include_router(protected_router)
    return app


app = create_app()
