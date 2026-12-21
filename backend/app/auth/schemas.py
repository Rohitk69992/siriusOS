from __future__ import annotations

from datetime import datetime
from typing import Any
import uuid

from pydantic import BaseModel, ConfigDict, Field


class CsrfTokenResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    csrf_token: str
    authenticated: bool


class PasswordPolicySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_length: int
    max_length: int


class AuthStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    initialized: bool
    setup_available: bool
    authenticated: bool
    password_policy: PasswordPolicySummary
    owner: OwnerIdentitySummary | None = None
    current_session_id: uuid.UUID | None = None
    session_expires_at: datetime | None = None
    session_last_seen_at: datetime | None = None
    idle_timeout_seconds: int | None = None


class SetupOwnerRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bootstrap_token: str = Field(min_length=1, max_length=256)
    display_name: str = Field(default="", max_length=100)
    password: str = Field(min_length=1, max_length=512)
    confirm_password: str = Field(min_length=1, max_length=512)


class SetupOwnerResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    initialized: bool = True
    setup_available: bool = False
    redirect_to_login: bool = True


class UnlockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password: str = Field(min_length=1, max_length=512)


class OwnerIdentitySummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    username: str
    display_name: str
    password_updated_at: datetime | None = None


class UnlockResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authenticated: bool = True
    owner: OwnerIdentitySummary
    session_id: uuid.UUID
    expires_at: datetime
    idle_timeout_seconds: int
    csrf_token: str


class AuthenticatedMeResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authenticated: bool = True
    owner: OwnerIdentitySummary
    current_session_id: uuid.UUID
    session_expires_at: datetime
    session_last_seen_at: datetime


class SessionSummaryItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    device_summary: str
    ip_address: str | None = None
    is_current: bool


class SessionListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sessions: list[SessionSummaryItem]
    max_active_sessions: int


class LogoutResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authenticated: bool = False
    revoked_sessions: int


class ChangePasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    current_password: str = Field(min_length=1, max_length=512)
    new_password: str = Field(min_length=1, max_length=512)
    confirm_password: str = Field(min_length=1, max_length=512)


class ChangePasswordResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    password_changed: bool = True
    revoked_sessions: int
    reauthentication_required: bool = True


class SecurityEventItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: uuid.UUID
    event_type: str
    outcome: str
    client_ip: str | None = None
    request_id: str | None = None
    details: dict[str, Any]
    occurred_at: datetime


class SecurityEventsResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    events: list[SecurityEventItem]
    total_returned: int
    limit: int
    offset: int


class ProtectedVerifyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    authorized: bool = True
    owner_id: uuid.UUID
    session_id: uuid.UUID
    credential_version: int
