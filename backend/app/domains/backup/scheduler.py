"""Automated backup scheduling runner, missed-run/interruption detection, and redacted diagnostics."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from filelock import FileLock, Timeout

from app.core.config import AppSecuritySettings, ResolvedDbTarget
from app.domains.backup.catalog import (
    apply_retention,
    load_catalog,
    reconcile_interrupted_staging_unlocked,
)
from app.domains.backup.crypto import BackupKeySpec
from app.domains.backup.destinations import ValidatedDestination, atomic_write_json, open_validated_destination
from app.domains.backup.engine import create_backup, transfer_to_secondary
from app.domains.backup.exceptions import BackupConflictError, BackupCryptoError, BackupError, BackupIntegrityError, BackupPreflightError
from app.domains.storage import Storage

DEFAULT_TASK_NAME = "SiriusOS-Backup-Daily"
DEFAULT_INTERVAL_HOURS = 24


def scheduler_state_path(dest: ValidatedDestination) -> Path:
    return dest.runtime_dir / "scheduler-state.json"


def load_scheduler_state(dest: ValidatedDestination) -> dict[str, Any]:
    path = scheduler_state_path(dest)
    if path.is_file():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                return data
        except (OSError, json.JSONDecodeError):
            pass
    return {
        "formatVersion": 1,
        "lastAttemptAt": None,
        "lastSuccessAt": None,
        "lastStatus": "never_run",
        "lastBackupId": None,
        "lastFailureCategory": None,
        "consecutiveFailures": 0,
        "missedRunsDetected": 0,
        "expectedIntervalHours": DEFAULT_INTERVAL_HOURS,
        "lastDurationMs": None,
        "lastRetentionPrunedCount": 0,
    }


def _save_scheduler_state(dest: ValidatedDestination, state: dict[str, Any]) -> None:
    atomic_write_json(scheduler_state_path(dest), state, mode=0o600)


def inspect_schedule_health(
    dest: ValidatedDestination,
    *,
    expected_interval_hours: int = DEFAULT_INTERVAL_HOURS,
    now: datetime | None = None,
    read_only: bool = False,
) -> dict[str, Any]:
    """Detect missed or interrupted scheduled runs from durable disk state without faking success."""
    ref_now = now or datetime.now(timezone.utc)
    state = load_scheduler_state(dest)

    interrupted_previous = False
    if not read_only and state.get("lastStatus") == "running":
        lock = FileLock(dest.runtime_dir / "backup.lock", timeout=0, thread_local=False)
        try:
            lock.acquire()
            lock.release()
            interrupted_previous = True
        except Timeout:
            interrupted_previous = False

    last_success_raw = state.get("lastSuccessAt")
    missed = False
    age_seconds: int | None = None
    if isinstance(last_success_raw, str) and last_success_raw:
        last_dt = datetime.fromisoformat(last_success_raw)
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        age_seconds = max(0, int((ref_now - last_dt).total_seconds()))
        threshold = int(expected_interval_hours * 3600 * 1.25)
        if age_seconds > threshold:
            missed = True

    return {
        "lastStatus": "interrupted" if interrupted_previous else state.get("lastStatus", "never_run"),
        "interruptedPreviousRun": interrupted_previous,
        "missedScheduleDetected": missed,
        "recoveryPointAgeSeconds": age_seconds,
        "expectedIntervalHours": expected_interval_hours,
        "consecutiveFailures": int(state.get("consecutiveFailures", 0)),
        "lastAttemptAt": state.get("lastAttemptAt"),
        "lastSuccessAt": state.get("lastSuccessAt"),
        "lastBackupId": state.get("lastBackupId"),
        "lastFailureCategory": state.get("lastFailureCategory"),
    }


def run_scheduled_backup(
    *,
    db_target: ResolvedDbTarget,
    store: Storage,
    primary_dest: ValidatedDestination,
    sec_cfg: AppSecuritySettings,
    key_spec: BackupKeySpec | None,
    secondary_dest: ValidatedDestination | None = None,
    apply_retention_prune: bool = False,
    require_secondary_copy: bool = False,
    expected_interval_hours: int = DEFAULT_INTERVAL_HOURS,
    require_encryption: bool = True,
) -> dict[str, Any]:
    """Execute a scheduled backup run with overlap guard, missed-run audit, secondary copy, and safe retention."""
    health = inspect_schedule_health(primary_dest, expected_interval_hours=expected_interval_hours)
    state = load_scheduler_state(primary_dest)
    now_iso = datetime.now(timezone.utc).isoformat()

    if health["interruptedPreviousRun"]:
        state["lastStatus"] = "interrupted"
        state["lastFailureCategory"] = "scheduler_interrupted"
        state["consecutiveFailures"] = int(state.get("consecutiveFailures", 0)) + 1
    if health["missedScheduleDetected"]:
        state["missedRunsDetected"] = int(state.get("missedRunsDetected", 0)) + 1

    # Overlap prevention probe before transitioning scheduler-state.json to running
    probe_lock = FileLock(primary_dest.runtime_dir / "backup.lock", timeout=0, thread_local=False)
    try:
        probe_lock.acquire()
    except Timeout:
        state["lastAttemptAt"] = now_iso
        state["lastStatus"] = "skipped_locked"
        state["lastFailureCategory"] = "concurrency_conflict"
        _save_scheduler_state(primary_dest, state)
        return {
            "ok": False,
            "status": "skipped_locked",
            "category": "concurrency_conflict",
            "interruptedPreviousRun": health["interruptedPreviousRun"],
            "missedScheduleDetected": health["missedScheduleDetected"],
        }
    else:
        # Check staging safely while holding lock, then release before create_backup acquires it
        reconcile_interrupted_staging_unlocked(primary_dest)
        probe_lock.release()

    state["lastAttemptAt"] = now_iso
    state["lastStatus"] = "running"
    state["expectedIntervalHours"] = expected_interval_hours
    _save_scheduler_state(primary_dest, state)

    try:
        result = create_backup(
            db_target=db_target,
            store=store,
            dest=primary_dest,
            sec_cfg=sec_cfg,
            key_spec=key_spec,
            require_encryption=require_encryption,
            backup_type="scheduled",
        )
        backup_id = str(result["backupId"])

        secondary_res = None
        if secondary_dest is not None:
            secondary_res = transfer_to_secondary(
                backup_id=backup_id,
                primary=primary_dest,
                secondary=secondary_dest,
                key_spec=key_spec,
                require_encrypted=require_encryption,
                buffer_size=sec_cfg.backup_copy_buffer_bytes,
            )

        retention_res = None
        retention_refused_reason: str | None = None
        if apply_retention_prune:
            try:
                retention_res = apply_retention(
                    primary_dest,
                    daily=sec_cfg.backup_retention_daily,
                    weekly=sec_cfg.backup_retention_weekly,
                    monthly=sec_cfg.backup_retention_monthly,
                    key_spec=key_spec,
                    secondary_dest=secondary_dest,
                    require_secondary_copy=require_secondary_copy,
                    confirm_prune=True,
                )
            except (BackupPreflightError, BackupIntegrityError, BackupCryptoError) as ret_exc:
                # Primary recovery point succeeded cleanly; do not record a fake backup failure if pruning
                # safely refused due to missing restore-verification floor or retained-set policy checks.
                retention_refused_reason = ret_exc.detail
                retention_res = {
                    "applied": False,
                    "refused": True,
                    "reason": ret_exc.detail,
                    "prunedIds": [],
                }

        completed_iso = datetime.now(timezone.utc).isoformat()
        state["lastSuccessAt"] = completed_iso
        state["lastStatus"] = "succeeded"
        state["lastBackupId"] = backup_id
        state["lastFailureCategory"] = None
        state["consecutiveFailures"] = 0
        state["lastDurationMs"] = result["timingsMs"]["total"]
        state["lastRetentionPrunedCount"] = len(retention_res.get("prunedIds", [])) if retention_res else 0
        state["lastRetentionRefusedReason"] = retention_refused_reason
        _save_scheduler_state(primary_dest, state)

        return {
            "ok": True,
            "status": "succeeded",
            "backupId": backup_id,
            "interruptedPreviousRun": health["interruptedPreviousRun"],
            "missedScheduleDetected": health["missedScheduleDetected"],
            "secondary": secondary_res,
            "retention": retention_res,
            "timingsMs": result["timingsMs"],
        }
    except Exception as exc:
        cat = exc.category if isinstance(exc, BackupError) else type(exc).__name__
        if isinstance(exc, BackupConflictError):
            state["lastStatus"] = "skipped_locked"
        else:
            state["lastStatus"] = "failed"
            state["consecutiveFailures"] = int(state.get("consecutiveFailures", 0)) + 1
        state["lastFailureCategory"] = cat
        _save_scheduler_state(primary_dest, state)
        raise


def get_backup_diagnostics(
    sec_cfg: AppSecuritySettings,
    *,
    primary_root: Path | None = None,
    secondary_root: Path | None = None,
) -> dict[str, Any]:
    """Return redacted backup and disaster-recovery diagnostics without exposing host paths or secrets."""
    eff_primary = primary_root or sec_cfg.backup_root
    eff_secondary = secondary_root or sec_cfg.backup_secondary_root

    if eff_primary is None:
        return {
            "configured": False,
            "encryptionRequired": sec_cfg.backup_require_encryption,
            "primaryDestinationAvailable": False,
            "secondaryDestinationAvailable": False,
            "distinctSecondaryDevice": False,
            "lastAttemptAt": None,
            "lastSuccessAt": None,
            "lastBackupId": None,
            "lastBackupEncrypted": None,
            "lastBackupVerified": None,
            "lastRestoreVerifiedAt": None,
            "recoveryPointAgeSeconds": None,
            "latestBackupBytes": None,
            "verifiedRecoveryPoints": 0,
            "pinnedRecoveryPoints": 0,
            "restoreVerifiedPoints": 0,
            "quarantinedArtifacts": 0,
            "lastStatus": "unconfigured",
            "lastFailureCategory": None,
            "missedScheduleDetected": False,
            "consecutiveFailures": 0,
        }

    read_only = sec_cfg.environment == "production" and not sec_cfg.backup_key_file
    primary_dest: ValidatedDestination | None = None
    primary_err: str | None = None
    try:
        primary_dest = open_validated_destination(
            eff_primary,
            expected_role="primary",
            expected_environment=sec_cfg.environment,
            cfg=sec_cfg,
            read_only=read_only,
            min_free_bytes=0,
        )
    except BackupError as exc:
        primary_err = exc.category

    secondary_dest: ValidatedDestination | None = None
    if eff_secondary is not None:
        try:
            secondary_dest = open_validated_destination(
                eff_secondary,
                expected_role="secondary",
                expected_environment=sec_cfg.environment,
                expected_destination_id=sec_cfg.backup_secondary_marker_id,
                cfg=sec_cfg,
                min_free_bytes=0,
            )
        except BackupError:
            secondary_dest = None

    if primary_dest is None:
        return {
            "configured": True,
            "encryptionRequired": sec_cfg.backup_require_encryption,
            "primaryDestinationAvailable": False,
            "secondaryDestinationAvailable": secondary_dest is not None,
            "distinctSecondaryDevice": False,
            "lastAttemptAt": None,
            "lastSuccessAt": None,
            "lastBackupId": None,
            "lastBackupEncrypted": None,
            "lastBackupVerified": None,
            "lastRestoreVerifiedAt": None,
            "recoveryPointAgeSeconds": None,
            "latestBackupBytes": None,
            "verifiedRecoveryPoints": 0,
            "pinnedRecoveryPoints": 0,
            "restoreVerifiedPoints": 0,
            "quarantinedArtifacts": 0,
            "lastStatus": "destination_unavailable",
            "lastFailureCategory": primary_err,
            "missedScheduleDetected": False,
            "consecutiveFailures": 0,
        }

    catalog = load_catalog(primary_dest, read_only=read_only)
    backups = catalog.get("backups", [])
    verified = [
        b for b in backups if b.get("completionState") == "completed" and b.get("verificationState") == "verified"
    ]
    latest = verified[0] if verified else (backups[0] if backups else None)
    restore_verified = [b for b in backups if b.get("restoreVerified")]
    last_restore_at = restore_verified[0].get("lastRestoreVerifiedAt") if restore_verified else None

    sched_health = inspect_schedule_health(primary_dest, read_only=read_only)
    age_seconds = sched_health["recoveryPointAgeSeconds"]
    if age_seconds is None and latest and latest.get("completedAt"):
        last_dt = datetime.fromisoformat(str(latest["completedAt"]))
        if last_dt.tzinfo is None:
            last_dt = last_dt.replace(tzinfo=timezone.utc)
        age_seconds = max(0, int((datetime.now(timezone.utc) - last_dt).total_seconds()))

    q_count = sum(1 for _ in primary_dest.quarantine_dir.iterdir())
    distinct_dev = (
        secondary_dest is not None and primary_dest.device_id != secondary_dest.device_id
    )

    return {
        "configured": True,
        "encryptionRequired": sec_cfg.backup_require_encryption,
        "primaryDestinationAvailable": True,
        "secondaryDestinationAvailable": secondary_dest is not None,
        "distinctSecondaryDevice": distinct_dev,
        "lastAttemptAt": sched_health["lastAttemptAt"],
        "lastSuccessAt": sched_health["lastSuccessAt"] or (latest.get("completedAt") if latest else None),
        "lastBackupId": (latest.get("backupId") if latest else sched_health["lastBackupId"]),
        "lastBackupEncrypted": (bool(latest.get("encrypted")) if latest else None),
        "lastBackupVerified": (latest.get("verificationState") == "verified" if latest else None),
        "lastRestoreVerifiedAt": last_restore_at,
        "recoveryPointAgeSeconds": age_seconds,
        "latestBackupBytes": (int(latest.get("totalBackupBytes", 0)) if latest else None),
        "verifiedRecoveryPoints": len(verified),
        "pinnedRecoveryPoints": sum(1 for b in backups if b.get("pinned")),
        "restoreVerifiedPoints": len(restore_verified),
        "quarantinedArtifacts": q_count,
        "lastStatus": sched_health["lastStatus"],
        "lastFailureCategory": sched_health["lastFailureCategory"],
        "missedScheduleDetected": sched_health["missedScheduleDetected"],
        "consecutiveFailures": sched_health["consecutiveFailures"],
    }
