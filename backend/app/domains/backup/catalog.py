"""Durable filesystem backup catalog, authoritative attempt ledger, staging recovery, pinning, and verified GFS retention."""

from __future__ import annotations

from contextlib import ExitStack
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import stat
from typing import Any

from app.domains.backup.crypto import BackupKeySpec
from app.domains.backup.destinations import (
    ValidatedDestination,
    atomic_write_json,
    destination_lock,
    revalidate_destination,
)
from app.domains.backup.exceptions import (
    BackupCryptoError,
    BackupError,
    BackupIntegrityError,
    BackupPreflightError,
)
from app.domains.storage import Unavailable, safe_component

CATALOG_FORMAT_VERSION = 1
ATTEMPTS_FORMAT_VERSION = 1

LIFECYCLE_STATES = frozenset(
    {
        "created",
        "preparing",
        "capturing_database",
        "capturing_objects",
        "generating_manifest",
        "encrypting",
        "verifying",
        "completed",
        "failed",
        "interrupted",
        "quarantined",
        "restore_verified",
        "expired",
    }
)


def catalog_file_path(dest: ValidatedDestination) -> Path:
    return dest.catalog_dir / "backup-catalog.json"


def attempt_state_path(dest: ValidatedDestination) -> Path:
    return dest.catalog_dir / "backup-attempts.json"


def _read_json_safe(path: Path) -> dict[str, Any] | None:
    try:
        st = safe_component(path)
        if not stat.S_ISREG(st.st_mode):
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (Unavailable, OSError, json.JSONDecodeError):
        return None


def _parse_iso(ts: Any) -> datetime | None:
    if not isinstance(ts, str) or not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def record_backup_attempt_unlocked(
    dest: ValidatedDestination,
    *,
    backup_id: str,
    backup_type: str,
    status: str,
    failure_category: str | None = None,
) -> dict[str, Any]:
    """Persist the authoritative latest backup attempt outcome (must hold destination_lock)."""
    now_iso = datetime.now(timezone.utc).isoformat()
    doc = _read_json_safe(attempt_state_path(dest)) or {"formatVersion": ATTEMPTS_FORMAT_VERSION}
    prev = doc.get("latestAttempt") if isinstance(doc.get("latestAttempt"), dict) else {}
    attempted_at = prev.get("attemptedAt") if status != "in_progress" and prev.get("backupId") == backup_id else now_iso
    payload = {
        "formatVersion": ATTEMPTS_FORMAT_VERSION,
        "latestAttempt": {
            "backupId": backup_id,
            "backupType": backup_type,
            "status": status,  # "in_progress", "succeeded", "failed", "interrupted"
            "attemptedAt": attempted_at or now_iso,
            "updatedAt": now_iso,
            "completedAt": now_iso if status == "succeeded" else None,
            "failureCategory": failure_category,
        },
        "lastSucceededAt": now_iso if status == "succeeded" else doc.get("lastSucceededAt"),
        "lastSucceededBackupId": backup_id if status == "succeeded" else doc.get("lastSucceededBackupId"),
    }
    atomic_write_json(attempt_state_path(dest), payload, mode=0o600)
    return payload


def inspect_latest_attempt_status_unlocked(dest: ValidatedDestination) -> tuple[bool, str | None, dict[str, Any] | None]:
    """Return (blocked_for_retention, reason, latest_attempt) across durable attempt, scheduler, and quarantine state."""
    attempts_doc = _read_json_safe(attempt_state_path(dest))
    latest_attempt = (
        attempts_doc.get("latestAttempt")
        if isinstance(attempts_doc, dict) and isinstance(attempts_doc.get("latestAttempt"), dict)
        else None
    )
    if latest_attempt is not None:
        st = str(latest_attempt.get("status") or "")
        if st in {"failed", "interrupted", "in_progress"}:
            return True, f"Latest backup attempt {latest_attempt.get('backupId')!r} ended with status {st!r}.", latest_attempt

    # Fallback / cross-check scheduler-state.json & quarantine timestamps
    sched_doc = _read_json_safe(dest.runtime_dir / "scheduler-state.json")
    catalog_raw = _read_json_safe(catalog_file_path(dest)) or {}
    latest_completed_dt: datetime | None = None
    for entry in catalog_raw.get("backups", []):
        if isinstance(entry, dict) and entry.get("completionState") == "completed":
            dt = _parse_iso(entry.get("completedAt") or entry.get("createdAt"))
            if dt is not None and (latest_completed_dt is None or dt > latest_completed_dt):
                latest_completed_dt = dt

    if isinstance(sched_doc, dict) and sched_doc.get("lastStatus") in {"failed", "interrupted", "running"}:
        sched_dt = _parse_iso(sched_doc.get("lastAttemptAt"))
        if latest_completed_dt is None or (sched_dt is not None and sched_dt >= latest_completed_dt):
            return (
                True,
                f"Latest scheduled attempt reported status {sched_doc.get('lastStatus')!r}.",
                latest_attempt,
            )

    if dest.quarantine_dir.is_dir():
        for qdir in dest.quarantine_dir.iterdir():
            if not (qdir.name.startswith("failed-") or qdir.name.startswith("interrupted-")):
                continue
            qstate = _read_json_safe(qdir / "state.json") or {}
            q_dt = _parse_iso(qstate.get("interruptedDetectedAt") or qstate.get("updatedAt"))
            if q_dt is not None and (latest_completed_dt is None or q_dt >= latest_completed_dt):
                return (
                    True,
                    f"Quarantined failed/interrupted attempt {qdir.name!r} occurred at or after latest backup.",
                    latest_attempt,
                )

    return False, None, latest_attempt


def _save_catalog_unlocked(dest: ValidatedDestination, catalog: dict[str, Any]) -> None:
    atomic_write_json(catalog_file_path(dest), catalog, mode=0o600)


def save_catalog(dest: ValidatedDestination, catalog: dict[str, Any]) -> None:
    with destination_lock(dest, timeout=5.0, operation="save catalog"):
        _save_catalog_unlocked(dest, catalog)


def reconcile_interrupted_staging_unlocked(dest: ValidatedDestination) -> list[str]:
    """Quarantine orphaned staging directories left behind by interrupted runs (caller holds dest lock)."""
    interrupted_ids: list[str] = []
    for entry in sorted(dest.staging_dir.iterdir()):
        try:
            st = safe_component(entry)
        except (Unavailable, OSError):
            continue
        if not stat.S_ISDIR(st.st_mode):
            continue
        state_file = entry / "state.json"
        state_doc = _read_json_safe(state_file) if state_file.exists() else {}
        backup_id = str((state_doc or {}).get("backupId") or entry.name)
        backup_type = str((state_doc or {}).get("backupType") or "unknown")
        interrupted_at = datetime.now(timezone.utc).isoformat()
        if state_doc is None:
            state_doc = {}
        state_doc["backupId"] = backup_id
        state_doc["state"] = "interrupted"
        state_doc["interruptedDetectedAt"] = interrupted_at
        try:
            atomic_write_json(state_file, state_doc, mode=0o600)
        except OSError:
            pass
        target_q = dest.quarantine_dir / f"interrupted-{entry.name}"
        if target_q.exists():
            target_q = dest.quarantine_dir / f"interrupted-{entry.name}-{os.getpid()}"
        try:
            shutil.move(str(entry), str(target_q))
            interrupted_ids.append(backup_id)
            record_backup_attempt_unlocked(
                dest,
                backup_id=backup_id,
                backup_type=backup_type,
                status="interrupted",
                failure_category="interrupted",
            )
        except OSError:
            pass
    return interrupted_ids


def reconcile_interrupted_staging(dest: ValidatedDestination, *, lock_timeout: float = 0.0) -> list[str]:
    with destination_lock(dest, timeout=lock_timeout, operation="reconcile interrupted staging"):
        return reconcile_interrupted_staging_unlocked(dest)


def _entry_from_envelope(env_doc: dict[str, Any], backup_dir: Path, existing: dict[str, Any] | None) -> dict[str, Any]:
    """Build catalog entry from envelope without ever trusting absent catalog history as fresh verification."""
    hist_ver = str(env_doc.get("verificationState", "unknown"))
    if existing is not None:
        verification_state = str(existing.get("verificationState") or "pending")
        last_verified_at = existing.get("lastVerifiedAt")
        restore_verified = bool(existing.get("restoreVerified", False))
        last_restore_at = existing.get("lastRestoreVerifiedAt")
        secondary_copies = list(existing.get("secondaryCopies", []))
        failure_category = existing.get("failureCategory")
    else:
        # Catalog was missing/deleted: envelope alone proves only historical claim, NOT current integrity.
        verification_state = "pending"
        last_verified_at = None
        restore_verified = False
        last_restore_at = None
        secondary_copies = []
        failure_category = None

    return {
        "backupId": str(env_doc["backupId"]),
        "formatVersion": int(env_doc.get("formatVersion", 1)),
        "backupType": str(env_doc.get("backupType", "manual")),
        "createdAt": str(env_doc["createdAt"]),
        "completedAt": env_doc.get("completedAt"),
        "location": str(backup_dir.name),
        "alembicRevision": str(env_doc.get("alembicRevision", "")),
        "encrypted": bool(env_doc.get("encrypted", False)),
        "keyId": env_doc.get("keyId"),
        "completionState": str(env_doc.get("completionState", "completed")),
        "historicalVerificationState": hist_ver,
        "verificationState": verification_state,
        "lastVerifiedAt": last_verified_at,
        "restoreVerified": restore_verified,
        "lastRestoreVerifiedAt": last_restore_at,
        "pinned": bool(env_doc.get("pinned", (existing or {}).get("pinned", False))),
        "note": env_doc.get("note") or (existing or {}).get("note"),
        "totalBackupBytes": int(env_doc.get("totalBackupBytes", 0)),
        "objectCount": int(env_doc.get("objectCount", 0)),
        "secondaryCopies": secondary_copies,
        "failureCategory": failure_category,
    }


def _rebuild_catalog_unlocked(dest: ValidatedDestination) -> dict[str, Any]:
    existing_raw = _read_json_safe(catalog_file_path(dest)) or {}
    existing_by_id = {
        str(item["backupId"]): item
        for item in existing_raw.get("backups", [])
        if isinstance(item, dict) and item.get("backupId")
    }

    reconstructed: list[dict[str, Any]] = []
    for item in sorted(dest.backups_dir.iterdir()):
        try:
            st = safe_component(item)
        except (Unavailable, OSError):
            continue
        if not stat.S_ISDIR(st.st_mode):
            continue
        env_path = item / "envelope.json"
        if not env_path.exists():
            continue
        env_doc = _read_json_safe(env_path)
        if not env_doc or not env_doc.get("backupId") or not env_doc.get("createdAt"):
            continue
        if env_doc.get("completionState") != "completed":
            continue
        bid = str(env_doc["backupId"])
        reconstructed.append(_entry_from_envelope(env_doc, item, existing_by_id.get(bid)))

    reconstructed.sort(key=lambda e: str(e.get("createdAt", "")), reverse=True)
    _, _, latest_attempt = inspect_latest_attempt_status_unlocked(dest)
    catalog = {
        "formatVersion": CATALOG_FORMAT_VERSION,
        "destinationId": dest.destination_id,
        "role": dest.role,
        "environment": dest.environment,
        "rebuiltAt": datetime.now(timezone.utc).isoformat(),
        "latestAttempt": latest_attempt,
        "backups": reconstructed,
    }
    _save_catalog_unlocked(dest, catalog)
    return catalog


def rebuild_catalog(dest: ValidatedDestination, *, lock_timeout: float = 5.0) -> dict[str, Any]:
    """Reconstruct the backup catalog from on-disk envelopes while isolating historical claims from fresh checks."""
    with destination_lock(dest, timeout=lock_timeout, operation="rebuild catalog"):
        return _rebuild_catalog_unlocked(dest)


def _load_catalog_unlocked(dest: ValidatedDestination) -> dict[str, Any]:
    path = catalog_file_path(dest)
    if path.exists():
        doc = _read_json_safe(path)
        if doc is not None and doc.get("formatVersion") == CATALOG_FORMAT_VERSION and isinstance(doc.get("backups"), list):
            return doc
    return _rebuild_catalog_unlocked(dest)


def load_catalog(dest: ValidatedDestination, *, read_only: bool = False) -> dict[str, Any]:
    path = catalog_file_path(dest)
    if path.exists():
        doc = _read_json_safe(path)
        if doc is not None and doc.get("formatVersion") == CATALOG_FORMAT_VERSION and isinstance(doc.get("backups"), list):
            return doc
    if read_only:
        return {"backups": []}
    return rebuild_catalog(dest)


def _upsert_catalog_entry_unlocked(dest: ValidatedDestination, entry: dict[str, Any]) -> dict[str, Any]:
    catalog = _load_catalog_unlocked(dest)
    backups = [b for b in catalog["backups"] if b.get("backupId") != entry["backupId"]]
    backups.append(entry)
    backups.sort(key=lambda e: str(e.get("createdAt", "")), reverse=True)
    catalog["backups"] = backups
    catalog["updatedAt"] = datetime.now(timezone.utc).isoformat()
    _, _, latest_attempt = inspect_latest_attempt_status_unlocked(dest)
    if latest_attempt is not None:
        catalog["latestAttempt"] = latest_attempt
    _save_catalog_unlocked(dest, catalog)
    return catalog


def upsert_catalog_entry(dest: ValidatedDestination, entry: dict[str, Any], *, lock_timeout: float = 5.0) -> dict[str, Any]:
    with destination_lock(dest, timeout=lock_timeout, operation="update catalog"):
        return _upsert_catalog_entry_unlocked(dest, entry)


def mark_backup_verified(
    dest: ValidatedDestination,
    backup_id: str,
    *,
    verified: bool,
    failure_category: str | None = None,
    lock_timeout: float = 5.0,
) -> dict[str, Any] | None:
    """Record current verification outcome under destination lock."""
    with destination_lock(dest, timeout=lock_timeout, operation="mark verification status"):
        catalog = _load_catalog_unlocked(dest)
        for item in catalog["backups"]:
            if item.get("backupId") == backup_id:
                if verified:
                    item["verificationState"] = "verified"
                    item["lastVerifiedAt"] = datetime.now(timezone.utc).isoformat()
                    item["failureCategory"] = None
                else:
                    item["verificationState"] = "corrupted"
                    item["failureCategory"] = failure_category or "integrity_failure"
                _upsert_catalog_entry_unlocked(dest, item)
                return item
        return None


def get_catalog_entry(dest: ValidatedDestination, backup_id: str) -> dict[str, Any]:
    catalog = load_catalog(dest)
    for entry in catalog["backups"]:
        if entry.get("backupId") == backup_id:
            return entry
    raise BackupPreflightError(f"Backup {backup_id!r} not found in destination catalog.")


def set_backup_pinned(
    dest: ValidatedDestination,
    backup_id: str,
    *,
    pinned: bool,
    lock_timeout: float = 0.0,
) -> dict[str, Any]:
    with destination_lock(dest, timeout=lock_timeout, operation="pin/unpin backup"):
        catalog = _load_catalog_unlocked(dest)
        target_entry: dict[str, Any] | None = None
        for item in catalog["backups"]:
            if item.get("backupId") == backup_id:
                target_entry = item
                break
        if target_entry is None:
            raise BackupPreflightError(f"Backup {backup_id!r} not found in destination catalog.")
        backup_dir = dest.backups_dir / str(target_entry["location"])
        env_path = backup_dir / "envelope.json"
        env_doc = _read_json_safe(env_path)
        if env_doc is None:
            raise BackupIntegrityError(f"Missing or unreadable envelope.json for backup {backup_id!r}.")
        env_doc["pinned"] = bool(pinned)
        atomic_write_json(env_path, env_doc, mode=0o600)
        target_entry["pinned"] = bool(pinned)
        _upsert_catalog_entry_unlocked(dest, target_entry)
        return target_entry


def _is_usable_verified(entry: dict[str, Any]) -> bool:
    return (
        entry.get("completionState") == "completed"
        and entry.get("verificationState") == "verified"
    )


def _evaluate_retention_unlocked(
    dest: ValidatedDestination,
    *,
    daily: int = 7,
    weekly: int = 4,
    monthly: int = 6,
    require_secondary_copy: bool = False,
) -> dict[str, Any]:
    catalog = _rebuild_catalog_unlocked(dest)
    entries = sorted(catalog["backups"], key=lambda e: str(e.get("createdAt", "")), reverse=True)

    usable = [e for e in entries if _is_usable_verified(e)]
    keep_ids: dict[str, list[str]] = {}

    def _keep(bid: str, reason: str) -> None:
        keep_ids.setdefault(bid, []).append(reason)

    if usable:
        _keep(str(usable[0]["backupId"]), "latest_usable_verified")

    for e in entries:
        bid = str(e["backupId"])
        if e.get("pinned"):
            _keep(bid, "pinned")
        if not _is_usable_verified(e):
            _keep(bid, "non_verified_or_pending_preserved")
        if require_secondary_copy and not any(
            isinstance(c, dict) and c.get("verified") is True for c in e.get("secondaryCopies", [])
        ):
            _keep(bid, "missing_verified_secondary_copy")

    seen_days: set[str] = set()
    seen_weeks: set[tuple[int, int]] = set()
    seen_months: set[tuple[int, int]] = set()

    for e in usable:
        bid = str(e["backupId"])
        dt = datetime.fromisoformat(str(e["createdAt"]))
        day_key = dt.date().isoformat()
        iso = dt.isocalendar()
        week_key = (iso.year, iso.week)
        month_key = (dt.year, dt.month)

        if day_key not in seen_days and len(seen_days) < daily:
            seen_days.add(day_key)
            _keep(bid, "daily")
        if week_key not in seen_weeks and len(seen_weeks) < weekly:
            seen_weeks.add(week_key)
            _keep(bid, "weekly")
        if month_key not in seen_months and len(seen_months) < monthly:
            seen_months.add(month_key)
            _keep(bid, "monthly")

    kept: list[dict[str, Any]] = []
    prune_candidates: list[dict[str, Any]] = []
    for e in entries:
        bid = str(e["backupId"])
        if bid in keep_ids:
            kept.append({"backupId": bid, "createdAt": e["createdAt"], "reasons": keep_ids[bid]})
        else:
            prune_candidates.append(
                {
                    "backupId": bid,
                    "createdAt": e["createdAt"],
                    "location": e["location"],
                    "totalBackupBytes": int(e.get("totalBackupBytes", 0)),
                }
            )

    remaining_usable = sum(1 for e in usable if str(e["backupId"]) in keep_ids)
    if usable and remaining_usable < 1:
        raise BackupPreflightError("Retention invariant violation: cannot leave zero usable recovery points.")

    attempt_blocked, attempt_reason, _ = inspect_latest_attempt_status_unlocked(dest)
    restore_verified_count = sum(1 for e in usable if str(e["backupId"]) in keep_ids and e.get("restoreVerified"))

    return {
        "policy": {
            "daily": daily,
            "weekly": weekly,
            "monthly": monthly,
            "requireSecondaryCopy": require_secondary_copy,
        },
        "totalCataloged": len(entries),
        "usableVerifiedCount": len(usable),
        "restoreVerifiedCount": restore_verified_count,
        "latestAttemptBlocked": attempt_blocked,
        "latestAttemptReason": attempt_reason,
        "keptCount": len(kept),
        "pruneCount": len(prune_candidates),
        "reclaimableBytes": sum(p["totalBackupBytes"] for p in prune_candidates),
        "kept": kept,
        "pruneCandidates": prune_candidates,
    }


def evaluate_retention(
    dest: ValidatedDestination,
    *,
    daily: int = 7,
    weekly: int = 4,
    monthly: int = 6,
    require_secondary_copy: bool = False,
    lock_timeout: float = 5.0,
) -> dict[str, Any]:
    """Preview GFS daily/weekly/monthly retention without modifying backup sets."""
    with destination_lock(dest, timeout=lock_timeout, operation="retention preview"):
        return _evaluate_retention_unlocked(
            dest,
            daily=daily,
            weekly=weekly,
            monthly=monthly,
            require_secondary_copy=require_secondary_copy,
        )


def apply_retention(
    dest: ValidatedDestination,
    *,
    daily: int = 7,
    weekly: int = 4,
    monthly: int = 6,
    key_spec: BackupKeySpec | None = None,
    secondary_dest: ValidatedDestination | None = None,
    require_secondary_copy: bool = False,
    confirm_prune: bool = False,
    last_backup_failed: bool = False,
    lock_timeout: float = 0.0,
) -> dict[str, Any]:
    """Safely prune retention-eligible backup sets after fresh verification and restore-floor checks.

    Strict lock ordering: acquires primary destination_lock first, then secondary destination_lock (if passed).
    Never deletes older backups when latest backup fails fresh verification or authoritative attempt checks.
    """
    from app.domains.backup.engine import verify_backup_set

    if daily < 1:
        raise BackupPreflightError("Retention policy requires daily >= 1.")

    with destination_lock(dest, timeout=lock_timeout, operation="retention prune"), ExitStack() as locks:
        dest = revalidate_destination(dest, min_free_bytes=0)

        # Authoritative attempt failure guard across manual, scheduled, and interrupted runs
        if last_backup_failed:
            raise BackupPreflightError("Retention pruning aborted because the most recent backup attempt failed.")
        attempt_blocked, attempt_reason, _ = inspect_latest_attempt_status_unlocked(dest)
        if attempt_blocked:
            raise BackupPreflightError(f"Retention pruning aborted: {attempt_reason}")

        preview = _evaluate_retention_unlocked(
            dest,
            daily=daily,
            weekly=weekly,
            monthly=monthly,
            require_secondary_copy=require_secondary_copy,
        )
        if not confirm_prune:
            return {**preview, "applied": False, "prunedIds": []}

        prune_candidates = list(preview["pruneCandidates"])
        if not prune_candidates:
            return {**preview, "applied": True, "prunedIds": [], "freshlyVerifiedKeptIds": []}

        catalog = _load_catalog_unlocked(dest)
        by_id = {str(e["backupId"]): e for e in catalog["backups"]}
        entries_newest_first = sorted(catalog["backups"], key=lambda e: str(e.get("createdAt", "")), reverse=True)

        # Identify backups requiring fresh cryptographic & byte-by-byte verification before deleting anything:
        # 1. The newest completed backup on disk MUST still be healthy & decryptable (prevent deleting healthy older
        #    points if the latest backup corrupted post-creation).
        # 2. Every usable backup inside the kept GFS floor MUST verify cleanly.
        kept_ids = [str(k["backupId"]) for k in preview["kept"]]
        verify_targets: list[str] = []
        if entries_newest_first:
            verify_targets.append(str(entries_newest_first[0]["backupId"]))
        for kid in kept_ids:
            entry = by_id.get(kid)
            if entry is not None and _is_usable_verified(entry) and kid not in verify_targets:
                verify_targets.append(kid)

        if not verify_targets:
            raise BackupPreflightError(
                "Refusing destructive retention: no freshly verified usable recovery floor exists "
                "(rebuild or re-verify recovery points first)."
            )

        freshly_verified_ids: list[str] = []
        fresh_now = datetime.now(timezone.utc).isoformat()
        for vbid in verify_targets:
            entry = by_id.get(vbid)
            if entry is None:
                continue
            bdir = dest.backups_dir / str(entry["location"])
            try:
                verify_backup_set(bdir, key_spec=key_spec)
            except BackupCryptoError as exc:
                entry["failureCategory"] = "verification_unavailable"
                _upsert_catalog_entry_unlocked(dest, entry)
                raise BackupPreflightError(
                    f"Retention pruning refused: fresh integrity verification failed for backup {vbid!r} "
                    f"(encryption credentials missing or invalid: {exc.detail})."
                ) from exc
            except BackupError as exc:
                entry["verificationState"] = "corrupted"
                entry["failureCategory"] = exc.category
                _upsert_catalog_entry_unlocked(dest, entry)
                raise BackupPreflightError(
                    f"Retention pruning refused: fresh integrity verification failed for backup {vbid!r} ({exc.detail})."
                ) from exc
            entry["verificationState"] = "verified"
            entry["lastVerifiedAt"] = fresh_now
            entry["failureCategory"] = None
            _upsert_catalog_entry_unlocked(dest, entry)
            freshly_verified_ids.append(vbid)

        # Require established restore-verification evidence on at least one surviving freshly verified backup
        kept_usable_fresh = [bid for bid in kept_ids if bid in freshly_verified_ids]
        restore_verified_kept = [
            bid for bid in kept_usable_fresh if bool((by_id.get(bid) or {}).get("restoreVerified"))
        ]
        if not restore_verified_kept:
            raise BackupPreflightError(
                "Retention pruning refused: at least one surviving freshly verified recovery point "
                "must have established restore-verification evidence before pruning older backups."
            )

        # Verify actual secondary destination identity and copies if require_secondary_copy=True
        if require_secondary_copy:
            if secondary_dest is None:
                raise BackupPreflightError(
                    "Retention pruning refused: secondary_dest is required to verify secondary copies when require_secondary_copy=True."
                )
            locks.enter_context(destination_lock(
                secondary_dest, timeout=lock_timeout, operation="secondary verification for retention"
            ))
            sec_valid = revalidate_destination(secondary_dest, min_free_bytes=0)
            if sec_valid.destination_id == dest.destination_id:
                raise BackupPreflightError("Retention requires a separate secondary destination.")
            # Validate the entire plan before the first deletion, under both destination locks.
            for bid in dict.fromkeys([*kept_usable_fresh, *(str(c["backupId"]) for c in prune_candidates)]):
                if not bid or "/" in bid or "\\" in bid or ".." in bid or by_id[bid]["location"] != bid:
                    raise BackupIntegrityError("Invalid backup identity in retention plan.")
                sec_bdir = sec_valid.backups_dir / bid
                if not sec_bdir.is_dir():
                    raise BackupPreflightError("Retention pruning refused: secondary copy missing.")
                try:
                    verified = verify_backup_set(sec_bdir, key_spec=key_spec)
                    primary = _read_json_safe(dest.backups_dir / bid / "envelope.json")
                    secondary = _read_json_safe(sec_bdir / "envelope.json")
                    if (not verified["encrypted"] or verified["backupId"] != bid
                            or not primary or not secondary or primary.get("backupId") != bid
                            or primary.get("manifestStoredSha256") != secondary.get("manifestStoredSha256")):
                        raise BackupIntegrityError("Secondary artifact does not match the primary backup.")
                except (BackupError, OSError, ValueError) as exc:
                    raise BackupPreflightError("Retention pruning refused: secondary copy verification failed.") from exc

        # Re-check invariant immediately prior to destructive removal & delete eligible sets safely
        pruned_ids: list[str] = []
        for cand in prune_candidates:
            bid = str(cand["backupId"])
            loc = str(cand["location"])
            if not loc or "/" in loc or "\\" in loc or ".." in loc or loc != bid:
                raise BackupIntegrityError(f"Refusing unexpected backup directory name {loc!r} during retention.")
            target = dest.backups_dir / loc
            if not target.exists():
                continue
            safe_component(target)
            env_doc = _read_json_safe(target / "envelope.json")
            if env_doc is None or env_doc.get("pinned"):
                continue
            if bid in kept_usable_fresh:
                continue
            if len(kept_usable_fresh) < 1 or len(restore_verified_kept) < 1:
                raise BackupPreflightError("Retention invariant violation: cannot delete last restore-verified recovery floor.")
            shutil.rmtree(target)
            pruned_ids.append(bid)

        _rebuild_catalog_unlocked(dest)
        return {
            **preview,
            "applied": True,
            "freshlyVerifiedKeptIds": freshly_verified_ids,
            "restoreVerifiedKeptIds": restore_verified_kept,
            "prunedIds": pruned_ids,
        }
