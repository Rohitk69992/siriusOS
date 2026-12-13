"""Durable filesystem backup catalog, staging recovery, pinning, and GFS retention management."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import stat
from typing import Any

from app.domains.backup.destinations import ValidatedDestination, atomic_write_json
from app.domains.backup.exceptions import BackupIntegrityError, BackupPreflightError
from app.domains.storage import Unavailable, safe_component

CATALOG_FORMAT_VERSION = 1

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


def _read_json_safe(path: Path) -> dict[str, Any] | None:
    try:
        st = safe_component(path)
        if not stat.S_ISREG(st.st_mode):
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (Unavailable, OSError, json.JSONDecodeError):
        return None


def load_catalog(dest: ValidatedDestination) -> dict[str, Any]:
    path = catalog_file_path(dest)
    if path.exists():
        doc = _read_json_safe(path)
        if doc is not None and doc.get("formatVersion") == CATALOG_FORMAT_VERSION and isinstance(doc.get("backups"), list):
            return doc
    return rebuild_catalog(dest)


def save_catalog(dest: ValidatedDestination, catalog: dict[str, Any]) -> None:
    atomic_write_json(catalog_file_path(dest), catalog, mode=0o600)


def reconcile_interrupted_staging(dest: ValidatedDestination) -> list[str]:
    """Quarantine orphaned staging directories left behind by interrupted backup runs."""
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
        interrupted_at = datetime.now().astimezone().isoformat()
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
            # Preserve unique quarantine suffix if repeated
            target_q = dest.quarantine_dir / f"interrupted-{entry.name}-{os.getpid()}"
        try:
            shutil.move(str(entry), str(target_q))
            interrupted_ids.append(backup_id)
        except OSError:
            pass
    return interrupted_ids


def _entry_from_envelope(env_doc: dict[str, Any], backup_dir: Path, existing: dict[str, Any] | None) -> dict[str, Any]:
    prev = existing or {}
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
        "verificationState": prev.get("verificationState") or str(env_doc.get("verificationState", "verified")),
        "lastVerifiedAt": prev.get("lastVerifiedAt") or env_doc.get("completedAt"),
        "restoreVerified": bool(prev.get("restoreVerified", False)),
        "lastRestoreVerifiedAt": prev.get("lastRestoreVerifiedAt"),
        "pinned": bool(env_doc.get("pinned", prev.get("pinned", False))),
        "note": env_doc.get("note") or prev.get("note"),
        "totalBackupBytes": int(env_doc.get("totalBackupBytes", 0)),
        "objectCount": int(env_doc.get("objectCount", 0)),
        "secondaryCopies": list(prev.get("secondaryCopies", [])),
        "failureCategory": prev.get("failureCategory"),
    }


def rebuild_catalog(dest: ValidatedDestination) -> dict[str, Any]:
    """Reconstruct the authoritative backup catalog solely from valid backup envelopes on disk."""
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
    catalog = {
        "formatVersion": CATALOG_FORMAT_VERSION,
        "destinationId": dest.destination_id,
        "role": dest.role,
        "environment": dest.environment,
        "rebuiltAt": datetime.now().astimezone().isoformat(),
        "backups": reconstructed,
    }
    save_catalog(dest, catalog)
    return catalog


def upsert_catalog_entry(dest: ValidatedDestination, entry: dict[str, Any]) -> dict[str, Any]:
    catalog = load_catalog(dest)
    backups = [b for b in catalog["backups"] if b.get("backupId") != entry["backupId"]]
    backups.append(entry)
    backups.sort(key=lambda e: str(e.get("createdAt", "")), reverse=True)
    catalog["backups"] = backups
    catalog["updatedAt"] = datetime.now().astimezone().isoformat()
    save_catalog(dest, catalog)
    return catalog


def get_catalog_entry(dest: ValidatedDestination, backup_id: str) -> dict[str, Any]:
    catalog = load_catalog(dest)
    for entry in catalog["backups"]:
        if entry.get("backupId") == backup_id:
            return entry
    raise BackupPreflightError(f"Backup {backup_id!r} not found in destination catalog.")


def set_backup_pinned(dest: ValidatedDestination, backup_id: str, *, pinned: bool) -> dict[str, Any]:
    entry = get_catalog_entry(dest, backup_id)
    backup_dir = dest.backups_dir / str(entry["location"])
    env_path = backup_dir / "envelope.json"
    env_doc = _read_json_safe(env_path)
    if env_doc is None:
        raise BackupIntegrityError(f"Missing or unreadable envelope.json for backup {backup_id!r}.")
    env_doc["pinned"] = bool(pinned)
    atomic_write_json(env_path, env_doc, mode=0o600)
    entry["pinned"] = bool(pinned)
    upsert_catalog_entry(dest, entry)
    return entry


def _is_usable_verified(entry: dict[str, Any]) -> bool:
    return (
        entry.get("completionState") == "completed"
        and entry.get("verificationState") == "verified"
    )


def evaluate_retention(
    dest: ValidatedDestination,
    *,
    daily: int = 7,
    weekly: int = 4,
    monthly: int = 6,
    require_secondary_copy: bool = False,
) -> dict[str, Any]:
    """Preview GFS daily/weekly/monthly retention without modifying disk state."""
    catalog = rebuild_catalog(dest)
    entries = sorted(catalog["backups"], key=lambda e: str(e.get("createdAt", "")), reverse=True)

    usable = [e for e in entries if _is_usable_verified(e)]
    keep_ids: dict[str, list[str]] = {}

    def _keep(bid: str, reason: str) -> None:
        keep_ids.setdefault(bid, []).append(reason)

    # Protect the single most recent usable verified recovery point unconditionally
    if usable:
        _keep(str(usable[0]["backupId"]), "latest_usable_verified")

    # Protect pinned backups and non-verified / failed / quarantined items from GFS auto-prune
    for e in entries:
        bid = str(e["backupId"])
        if e.get("pinned"):
            _keep(bid, "pinned")
        if not _is_usable_verified(e):
            _keep(bid, "non_verified_preserved_for_investigation")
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

    # Extra safety floor: never allow pruning that would leave 0 usable verified backups
    remaining_usable = sum(1 for e in usable if str(e["backupId"]) in keep_ids)
    if usable and remaining_usable < 1:
        raise BackupPreflightError("Retention invariant violation: cannot leave zero usable recovery points.")

    return {
        "policy": {
            "daily": daily,
            "weekly": weekly,
            "monthly": monthly,
            "requireSecondaryCopy": require_secondary_copy,
        },
        "totalCataloged": len(entries),
        "usableVerifiedCount": len(usable),
        "keptCount": len(kept),
        "pruneCount": len(prune_candidates),
        "reclaimableBytes": sum(p["totalBackupBytes"] for p in prune_candidates),
        "kept": kept,
        "pruneCandidates": prune_candidates,
    }


def apply_retention(
    dest: ValidatedDestination,
    *,
    daily: int = 7,
    weekly: int = 4,
    monthly: int = 6,
    require_secondary_copy: bool = False,
    confirm_prune: bool = False,
    last_backup_failed: bool = False,
) -> dict[str, Any]:
    """Safely prune retention-eligible backup sets when explicitly authorized and latest backup succeeded."""
    if last_backup_failed:
        raise BackupPreflightError(
            "Retention pruning aborted because the most recent backup attempt failed."
        )
    preview = evaluate_retention(
        dest,
        daily=daily,
        weekly=weekly,
        monthly=monthly,
        require_secondary_copy=require_secondary_copy,
    )
    if not confirm_prune:
        return {**preview, "applied": False, "prunedIds": []}

    pruned_ids: list[str] = []
    for cand in preview["pruneCandidates"]:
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
        shutil.rmtree(target)
        pruned_ids.append(bid)

    rebuild_catalog(dest)
    return {
        **preview,
        "applied": True,
        "prunedIds": pruned_ids,
    }
