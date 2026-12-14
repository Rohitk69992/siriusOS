"""Destination validation, identity markers, disk capacity checks, and PostgreSQL tool discovery."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import uuid
from typing import Any, Iterator

from filelock import FileLock, Timeout

from app.domains.backup.exceptions import BackupCompatibilityError, BackupConflictError, BackupDestinationError
from app.domains.storage import Unavailable, safe_component

REPO_ROOT = Path(__file__).resolve().parents[4]
DEST_MARKER_NAME = ".siriusos-backup-dest.json"
DEST_MARKER_FORMAT = "siriusos-backup-destination-v1"
SUPPORTED_PG_MAJOR = 18

_CLOUD_SYNC_HINTS = (
    "onedrive",
    "dropbox",
    "google drive",
    "googledrive",
    "icloud",
    "box sync",
    "nextcloud",
    "owncloud",
)


@dataclass(frozen=True)
class PgBinaries:
    pg_dump: Path
    pg_restore: Path
    psql: Path
    initdb: Path | None
    pg_ctl: Path | None
    pg_isready: Path | None
    pg_dump_version: str
    pg_dump_major: int


@dataclass(frozen=True)
class ValidatedDestination:
    root: Path
    destination_id: str
    role: str  # "primary" or "secondary"
    environment: str
    device_id: int
    free_bytes: int
    total_bytes: int
    backups_dir: Path
    staging_dir: Path
    quarantine_dir: Path
    catalog_dir: Path
    runtime_dir: Path


def fsync_dir(directory: Path) -> None:
    if os.name == "posix":
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_write_bytes(path: Path, data: bytes, *, mode: int = 0o600) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    tmp_path = path.parent / f".{path.name}.{secrets.token_hex(6)}.tmp"
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    fd = os.open(tmp_path, flags, mode)
    try:
        view = memoryview(data)
        written = 0
        while written < len(view):
            written += os.write(fd, view[written:])
        os.fsync(fd)
    finally:
        os.close(fd)
    if os.name != "nt":
        os.chmod(tmp_path, mode)
    os.replace(tmp_path, path)
    fsync_dir(path.parent)


def atomic_write_json(path: Path, payload: Any, *, mode: int = 0o600) -> None:
    raw = json.dumps(payload, indent=2, sort_keys=True).encode("utf-8")
    atomic_write_bytes(path, raw, mode=mode)


def _parse_pg_version_output(raw: str) -> tuple[str, int]:
    match = re.search(r"(\d+)(?:\.(\d+))?", raw)
    if not match:
        raise BackupCompatibilityError(f"Unable to parse PostgreSQL utility version from: {raw!r}")
    return raw.strip(), int(match.group(1))


def resolve_pg_binaries(*, require_cluster_tools: bool = False) -> PgBinaries:
    """Locate PostgreSQL 18 CLI binaries without relying on hardcoded passwords or shell expansion."""
    candidates: list[Path] = []
    for name in ("pg_dump", "pg_restore", "psql"):
        found = shutil.which(name)
        if found:
            candidates.append(Path(found).parent)
    default_win = Path(r"C:\Program Files\PostgreSQL\18\bin")
    if default_win.is_dir():
        candidates.append(default_win)

    def _find(tool: str) -> Path | None:
        exe = f"{tool}.exe" if os.name == "nt" else tool
        which = shutil.which(tool)
        if which:
            return Path(which)
        for base in candidates:
            cand = base / exe
            if cand.is_file():
                return cand
        return None

    pg_dump = _find("pg_dump")
    pg_restore = _find("pg_restore")
    psql = _find("psql")
    if not pg_dump or not pg_restore or not psql:
        raise BackupCompatibilityError(
            "Required PostgreSQL CLI utilities (pg_dump, pg_restore, psql) were not found."
        )

    initdb = _find("initdb")
    pg_ctl = _find("pg_ctl")
    pg_isready = _find("pg_isready")
    if require_cluster_tools and (not initdb or not pg_ctl or not pg_isready):
        raise BackupCompatibilityError(
            "PostgreSQL cluster utilities (initdb, pg_ctl, pg_isready) were not found."
        )

    ver_proc = subprocess.run([str(pg_dump), "--version"], capture_output=True, text=True, timeout=15)
    if ver_proc.returncode != 0:
        raise BackupCompatibilityError("Unable to execute pg_dump --version.")
    ver_str, major = _parse_pg_version_output(ver_proc.stdout or ver_proc.stderr)
    if major < SUPPORTED_PG_MAJOR:
        raise BackupCompatibilityError(
            f"Unsupported pg_dump major version {major}; PostgreSQL {SUPPORTED_PG_MAJOR}+ is required."
        )

    return PgBinaries(
        pg_dump=pg_dump,
        pg_restore=pg_restore,
        psql=psql,
        initdb=initdb,
        pg_ctl=pg_ctl,
        pg_isready=pg_isready,
        pg_dump_version=ver_str,
        pg_dump_major=major,
    )


def validate_safe_external_path(
    path: Path,
    *,
    label: str,
    forbidden_roots: tuple[Path, ...] = (),
    allow_cloud_sync: bool = False,
) -> Path:
    """Validate absolute path outside repo/storage/postgres without symlinks or reparse points."""
    if not isinstance(path, Path):
        path = Path(path)
    if ".." in path.parts or not path.is_absolute() or path == path.parent:
        raise BackupDestinationError(f"{label} must be a non-root absolute path without '..' traversal.")

    resolved = path.resolve(strict=False)
    repo_resolved = REPO_ROOT.resolve()
    if resolved.is_relative_to(repo_resolved) or repo_resolved.is_relative_to(resolved):
        raise BackupDestinationError(f"{label} must reside outside the SiriusOS Git repository tree.")

    for froot in forbidden_roots:
        f_res = froot.resolve(strict=False)
        if resolved.is_relative_to(f_res) or f_res.is_relative_to(resolved):
            raise BackupDestinationError(
                f"{label} must not overlap with protected source storage or database directories."
            )

    if not allow_cloud_sync:
        lowered_parts = [part.lower() for part in path.parts]
        if any(hint in part for part in lowered_parts for hint in _CLOUD_SYNC_HINTS):
            raise BackupDestinationError(
                f"{label} appears inside a synchronized cloud folder; explicit approval is required."
            )

    for item in [*reversed(path.parents), path]:
        if item.exists() or item.is_symlink():
            try:
                safe_component(item)
            except (Unavailable, OSError) as exc:
                raise BackupDestinationError(
                    f"Unsafe symlink, junction, or inaccessible path component in {label}."
                ) from exc
    return path


def _forbidden_roots_from_cfg(cfg: Any) -> tuple[Path, ...]:
    roots: list[Path] = [
        REPO_ROOT / ".local" / "postgres-dev",
        REPO_ROOT / ".local" / "postgres-test",
    ]
    for attr in ("storage_root", "storage_staging_root", "storage_quarantine_root"):
        val = getattr(cfg, attr, None)
        if val is not None:
            roots.append(Path(val))
    return tuple(roots)


def init_backup_destination(
    root: Path,
    *,
    role: str,
    environment: str,
    cfg: Any = None,
    destination_id: str | None = None,
    allow_cloud_sync: bool = False,
) -> ValidatedDestination:
    """Explicitly initialize a new backup destination directory and write its identity marker.

    Refuses to hijack an unidentified non-empty directory or mismatch an existing marker.
    """
    if role not in {"primary", "secondary"}:
        raise BackupDestinationError("Destination role must be 'primary' or 'secondary'.")
    if environment not in {"development", "test", "production"}:
        raise BackupDestinationError("Unsupported environment name for backup destination.")

    forbidden = _forbidden_roots_from_cfg(cfg) if cfg is not None else ()
    validate_safe_external_path(
        root,
        label=f"{role} backup destination",
        forbidden_roots=forbidden,
        allow_cloud_sync=allow_cloud_sync,
    )

    if root.exists():
        st = safe_component(root)
        if not stat.S_ISDIR(st.st_mode):
            raise BackupDestinationError(f"{role} backup destination path is not a directory.")
        marker_path = root / DEST_MARKER_NAME
        if marker_path.exists():
            return open_validated_destination(
                root,
                expected_role=role,
                expected_environment=environment,
                expected_destination_id=destination_id,
                cfg=cfg,
                min_free_bytes=0,
                allow_cloud_sync=allow_cloud_sync,
            )
        if any(root.iterdir()):
            raise BackupDestinationError(
                f"Refusing to initialize non-empty unidentified {role} backup directory."
            )
    else:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)

    dest_id = destination_id or str(uuid.uuid4())
    for sub in ("backups", "staging", "quarantine", "catalog", "runtime"):
        sub_path = root / sub
        sub_path.mkdir(mode=0o700, exist_ok=True)
        if os.name != "nt":
            os.chmod(sub_path, 0o700)

    if os.name != "nt":
        os.chmod(root, 0o700)

    marker_payload = {
        "format": DEST_MARKER_FORMAT,
        "destinationId": dest_id,
        "role": role,
        "environment": environment,
        "createdAt": datetime.now(timezone.utc).isoformat(),
    }
    atomic_write_json(root / DEST_MARKER_NAME, marker_payload, mode=0o600)
    return open_validated_destination(
        root,
        expected_role=role,
        expected_environment=environment,
        expected_destination_id=dest_id,
        cfg=cfg,
        min_free_bytes=0,
        allow_cloud_sync=allow_cloud_sync,
    )


def open_validated_destination(
    root: Path,
    *,
    expected_role: str,
    expected_environment: str,
    expected_destination_id: str | None = None,
    cfg: Any = None,
    min_free_bytes: int = 0,
    allow_cloud_sync: bool = False,
    read_only: bool = False,
) -> ValidatedDestination:
    """Validate an existing initialized backup destination without auto-creating missing external drives."""
    forbidden = _forbidden_roots_from_cfg(cfg) if cfg is not None else ()
    validate_safe_external_path(
        root,
        label=f"{expected_role} backup destination",
        forbidden_roots=forbidden,
        allow_cloud_sync=allow_cloud_sync,
    )

    if not root.exists():
        raise BackupDestinationError(
            f"{expected_role.title()} backup destination does not exist or is disconnected."
        )
    try:
        root_st = safe_component(root)
    except (Unavailable, OSError) as exc:
        raise BackupDestinationError(f"Unsafe or inaccessible {expected_role} backup destination.") from exc
    if not stat.S_ISDIR(root_st.st_mode):
        raise BackupDestinationError(f"{expected_role.title()} backup destination is not a directory.")

    if os.name != "nt" and (root_st.st_mode & 0o077):
        raise BackupDestinationError(
            f"{expected_role.title()} backup destination must have owner-only (0700) permissions."
        )

    marker_path = root / DEST_MARKER_NAME
    if not marker_path.exists():
        raise BackupDestinationError(
            f"{expected_role.title()} backup destination is missing identity marker ({DEST_MARKER_NAME})."
        )
    try:
        marker_st = safe_component(marker_path)
        if not stat.S_ISREG(marker_st.st_mode):
            raise BackupDestinationError("Backup destination identity marker is not a regular file.")
        marker = json.loads(marker_path.read_text(encoding="utf-8"))
    except (Unavailable, OSError, json.JSONDecodeError) as exc:
        raise BackupDestinationError("Unreadable backup destination identity marker.") from exc

    if not isinstance(marker, dict) or marker.get("format") != DEST_MARKER_FORMAT:
        raise BackupDestinationError("Unsupported backup destination marker format.")
    if marker.get("role") != expected_role:
        raise BackupDestinationError(
            f"Backup destination role mismatch: expected {expected_role!r}, found {marker.get('role')!r}."
        )
    if marker.get("environment") != expected_environment:
        raise BackupDestinationError(
            f"Backup destination environment mismatch: expected {expected_environment!r}, found {marker.get('environment')!r}."
        )
    dest_id = marker.get("destinationId")
    if not isinstance(dest_id, str) or not dest_id.strip():
        raise BackupDestinationError("Backup destination marker missing destinationId.")
    if expected_destination_id is not None and dest_id != expected_destination_id:
        raise BackupDestinationError(
            "Secondary backup destination identity mismatch (possible wrong drive or mount point)."
        )

    subdirs: dict[str, Path] = {}
    for sub in ("backups", "staging", "quarantine", "catalog", "runtime"):
        sp = root / sub
        if not read_only:
            sp.mkdir(mode=0o700, exist_ok=True)
        try:
            sp_st = safe_component(sp)
        except (Unavailable, OSError) as exc:
            raise BackupDestinationError(f"Unsafe backup subdirectory {sub!r}.") from exc
        if not stat.S_ISDIR(sp_st.st_mode):
            raise BackupDestinationError(f"Backup subdirectory {sub!r} is not a directory.")
        if sub == "staging" and sp_st.st_dev != root_st.st_dev:
            raise BackupDestinationError("Backup staging directory must share filesystem device with backups.")
        subdirs[sub] = sp

    if not read_only:
        # Verify writability using an exclusive temporary file
        probe_path = subdirs["runtime"] / f".write-probe-{secrets.token_hex(6)}.tmp"
        try:
            fd = os.open(probe_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(fd)
        except OSError as exc:
            raise BackupDestinationError(f"{expected_role.title()} backup destination is not writable.") from exc
        finally:
            try:
                probe_path.unlink(missing_ok=True)
            except OSError:
                pass

    usage = shutil.disk_usage(root)
    if int(usage.free) < min_free_bytes:
        raise BackupDestinationError(
            f"Insufficient free disk space at {expected_role} backup destination "
            f"({usage.free} bytes free < {min_free_bytes} bytes required)."
        )

    return ValidatedDestination(
        root=root,
        destination_id=dest_id,
        role=expected_role,
        environment=expected_environment,
        device_id=int(root_st.st_dev),
        free_bytes=int(usage.free),
        total_bytes=int(usage.total),
        backups_dir=subdirs["backups"],
        staging_dir=subdirs["staging"],
        quarantine_dir=subdirs["quarantine"],
        catalog_dir=subdirs["catalog"],
        runtime_dir=subdirs["runtime"],
    )


def revalidate_destination(
    dest: ValidatedDestination,
    *,
    cfg: Any = None,
    min_free_bytes: int = 0,
) -> ValidatedDestination:
    """Re-verify an already validated destination root, identity marker, and free space."""
    return open_validated_destination(
        dest.root,
        expected_role=dest.role,
        expected_environment=dest.environment,
        expected_destination_id=dest.destination_id,
        cfg=cfg,
        min_free_bytes=min_free_bytes,
    )


@contextmanager
def destination_lock(
    dest: ValidatedDestination,
    *,
    timeout: float = 0.0,
    operation: str = "backup operation",
) -> Iterator[None]:
    """Acquire destination backup.lock non-reentrantly (Level 1 primary -> Level 2 secondary order)."""
    lock_path = dest.runtime_dir / "backup.lock"
    if lock_path.exists() or lock_path.is_symlink():
        try:
            safe_component(lock_path)
        except (Unavailable, OSError) as exc:
            raise BackupDestinationError("Unsafe symlink or inaccessible backup destination lock.") from exc
    lock = FileLock(lock_path, timeout=timeout, thread_local=False)
    try:
        lock.acquire()
    except Timeout as exc:
        raise BackupConflictError(
            f"Another backup operation is already in progress on {dest.role} destination during {operation}."
        ) from exc
    try:
        yield
    finally:
        lock.release()
