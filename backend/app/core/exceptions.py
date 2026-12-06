from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppSecurityError(Exception):
    status_code: int = status.HTTP_400_BAD_REQUEST
    error_code: str = "security_error"
    detail: str = "Request could not be processed."

    def __init__(self, detail: str | None = None, *, headers: dict[str, str] | None = None) -> None:
        super().__init__(detail or self.detail)
        if detail:
            self.detail = detail
        self.headers = headers or {}


class AuthenticationFailedError(AppSecurityError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "authentication_failed"
    detail = "Invalid credentials or inactive workspace access."


class SessionInvalidError(AppSecurityError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "session_invalid"
    detail = "Authentication required."


class CsrfValidationError(AppSecurityError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "csrf_validation_failed"
    detail = "CSRF verification failed."


class OriginRejectedError(AppSecurityError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "origin_rejected"
    detail = "Request origin is not permitted."


class RateLimitExceededError(AppSecurityError):
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    error_code = "rate_limit_exceeded"
    detail = "Too many authentication attempts. Please wait before retrying."

    def __init__(self, retry_after_seconds: int) -> None:
        self.retry_after_seconds = max(1, int(retry_after_seconds))
        super().__init__(
            detail=f"Too many authentication attempts. Retry after {self.retry_after_seconds} seconds.",
            headers={"Retry-After": str(self.retry_after_seconds)},
        )


class PasswordPolicyError(AppSecurityError):
    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    error_code = "password_policy_violation"
    detail = "Password does not satisfy security policy."


class OwnerAlreadyExistsError(AppSecurityError):
    status_code = status.HTTP_409_CONFLICT
    error_code = "owner_already_exists"
    detail = "An owner identity already exists."


class OwnerUninitializedError(AppSecurityError):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    error_code = "owner_uninitialized"
    detail = "Workspace owner has not been initialized."


class BootstrapTokenInvalidError(AppSecurityError):
    status_code = status.HTTP_401_UNAUTHORIZED
    error_code = "bootstrap_token_invalid"
    detail = "Invalid, expired, or already used setup authorization token."


class SetupForbiddenError(AppSecurityError):
    status_code = status.HTTP_403_FORBIDDEN
    error_code = "setup_forbidden"
    detail = "First-time workspace setup is not permitted from this environment or network."


class SessionNotFoundError(AppSecurityError):
    status_code = status.HTTP_404_NOT_FOUND
    error_code = "session_not_found"
    detail = "Session not found."


class PayloadTooLargeError(AppSecurityError):
    status_code = status.HTTP_413_CONTENT_TOO_LARGE
    error_code = "payload_too_large"
    detail = "Request payload exceeds maximum permitted size."


def _base_error_response(
    request: Request,
    *,
    status_code: int,
    code: str,
    detail: str,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    req_id = getattr(request.state, "request_id", None)
    resp_headers = {"Cache-Control": "no-store"}
    if headers:
        resp_headers.update(headers)
    return JSONResponse(
        status_code=status_code,
        content={"detail": detail, "code": code, "request_id": req_id},
        headers=resp_headers,
    )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppSecurityError)
    async def handle_app_security_error(request: Request, exc: AppSecurityError) -> JSONResponse:
        return _base_error_response(
            request,
            status_code=exc.status_code,
            code=exc.error_code,
            detail=exc.detail,
            headers=exc.headers,
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Deliberately omit Pydantic raw 'input' so malformed submitted passwords are never echoed back.
        sanitized_errors = [
            {
                "loc": [str(part) for part in err.get("loc", ())],
                "msg": str(err.get("msg", "Invalid field")),
                "type": str(err.get("type", "value_error")),
            }
            for err in exc.errors()
        ]
        req_id = getattr(request.state, "request_id", None)
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "detail": "Request validation failed.",
                "code": "validation_error",
                "errors": sanitized_errors,
                "request_id": req_id,
            },
            headers={"Cache-Control": "no-store"},
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        return _base_error_response(
            request,
            status_code=exc.status_code,
            code="http_error",
            detail=str(exc.detail) if exc.status_code < 500 else "Internal server error.",
            headers=dict(exc.headers) if exc.headers else None,
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        return _base_error_response(
            request,
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            code="internal_error",
            detail="An unexpected internal error occurred.",
        )
