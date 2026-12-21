"""Owner-authenticated read-only backup diagnostics status API."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1.deps import PreBodyGuardedRoute, get_settings_dep
from app.core.config import AppSecuritySettings
from app.domains.backup.scheduler import get_backup_diagnostics
from app.schemas.common import CamelResponseModel

router = APIRouter(prefix="/backup", tags=["backup"], route_class=PreBodyGuardedRoute)


class BackupDiagnosticsResponse(CamelResponseModel):
    configured: bool
    encryption_required: bool
    primary_destination_available: bool
    secondary_destination_available: bool
    distinct_secondary_device: bool
    last_attempt_at: str | None = None
    last_success_at: str | None = None
    last_backup_id: str | None = None
    last_backup_encrypted: bool | None = None
    last_backup_verified: bool | None = None
    last_restore_verified_at: str | None = None
    recovery_point_age_seconds: int | None = None
    latest_backup_bytes: int | None = None
    verified_recovery_points: int
    pinned_recovery_points: int
    restore_verified_points: int
    quarantined_artifacts: int
    last_status: str
    last_failure_category: str | None = None
    missed_schedule_detected: bool
    consecutive_failures: int


@router.get("/status", response_model=BackupDiagnosticsResponse, response_model_by_alias=True)
def get_backup_status_endpoint(
    settings: AppSecuritySettings = Depends(get_settings_dep),
) -> BackupDiagnosticsResponse:
    """Owner session required. Returns redacted backup catalog and scheduler health."""
    diag = get_backup_diagnostics(settings)
    return BackupDiagnosticsResponse(**diag)
