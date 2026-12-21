"""Private, immutable content-addressed file storage, verification, quarantine, and recovery."""

from __future__ import annotations

import codecs
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import struct
import tempfile
import threading
import time
import unicodedata
import uuid
import zipfile
from typing import Any

from filelock import FileLock, Timeout
from multipart import MultipartSegment, PushMultipartParser
from PIL import Image
from pypdf import PdfReader
from pypdf.errors import PdfReadError, PdfStreamError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.exceptions import (
    AppSecurityError,
    DomainConflictError,
    DomainValidationError,
    PayloadTooLargeError,
    UnsupportedMediaTypeError,
)
from app.core.logging import sanitize_log_text
from app.database.session import transaction_scope
from app.domains import library_service
from app.domains.relationships import sync_tag_links, validate_collection_active
from app.domains.shared import (
    acquire_domain_lock,
    compute_request_digest,
    record_activity,
    register_workspace_entity,
    run_idempotent,
)
from app.models.library import (
    Attachment,
    AttachmentTag,
    FileObject,
    StorageQuarantineRecord,
    StorageUploadReservation,
)
from app.models.workspace import ApiIdempotencyKey

security_logger = logging.getLogger("siriusos.security")

BLOCK = 65536
LOCK = "library:publication"
RESERVATION_LOCK = "library:reservation"
TYPES: dict[str, str] = {
    "pdf": "application/pdf",
    "txt": "text/plain",
    "md": "text/markdown",
    "jpg": "image/jpeg",
    "jpeg": "image/jpeg",
    "png": "image/png",
    "zip": "application/zip",
}
MIME_ALIASES: dict[str, frozenset[str]] = {
    "zip": frozenset({"application/zip", "application/x-zip-compressed"}),
}
_CANONICAL_MIME_BY_VALUE: dict[str, str] = {
    alias: canonical
    for ext, canonical in TYPES.items()
    for alias in MIME_ALIASES.get(ext, frozenset({canonical}))
}
_EXT_TO_KIND: dict[str, str] = {
    "pdf": "pdf",
    "txt": "text",
    "md": "markdown",
    "jpg": "image",
    "jpeg": "image",
    "png": "image",
    "zip": "other",
}
_MAX_ZIP_ENTRIES = 100_000
_ZIP_SIGNATURES = (b"PK\x03\x04", b"PK\x05\x06")
_ZIP_LOCAL_HEADER_SIG = b"PK\x03\x04"
_FORBIDDEN_TEXT_SIGNATURES: tuple[bytes, ...] = (
    b"%PDF-",
    b"MZ",
    b"\x7fELF",
    b"\x89PNG\r\n\x1a\n",
    b"\xff\xd8\xff",
    b"PK\x03\x04",
    b"PK\x05\x06",
)


def accepted_mimes_for(ext: str) -> frozenset[str]:
    """Return every accepted normalized MIME type for a supported file extension."""
    canonical = TYPES.get(ext)
    if canonical is None:
        return frozenset()
    return MIME_ALIASES.get(ext, frozenset({canonical}))


def canonical_mime_for(mime: str | None) -> str:
    """Normalize accepted MIME aliases (e.g., application/x-zip-compressed) to canonical MIME."""
    norm = (mime or "").split(";", 1)[0].strip().lower()
    return _CANONICAL_MIME_BY_VALUE.get(norm, norm)


def validate_attachment_policy(
    original_name: str,
    mime_type: str | None,
    file_kind: str,
    *,
    allowed_extensions: set[str] | frozenset[str] | tuple[str, ...] | None = None,
) -> tuple[str, str]:
    """Validate extension, declared MIME, and fileKind against the storage security policy."""
    allowed = set(TYPES) if allowed_extensions is None else (set(allowed_extensions) & set(TYPES))
    clean_name = filename(original_name)
    ext = clean_name.rsplit(".", 1)[1].lower()
    if ext not in allowed:
        raise UnsupportedMediaTypeError(f"Unsupported file extension .{ext}.")
    norm_mime = (mime_type or "").split(";", 1)[0].strip().lower()
    allowed_mimes = accepted_mimes_for(ext)
    if norm_mime not in allowed_mimes:
        raise UnsupportedMediaTypeError(f"Unsupported or mismatched MIME type for .{ext}.")
    expected_kind = _EXT_TO_KIND[ext]
    if file_kind != expected_kind:
        raise DomainValidationError(f"Attachment fileKind {file_kind!r} does not match .{ext}.")
    return ext, norm_mime
_DANGEROUS_PDF_KEYS = frozenset(
    {
        "/JavaScript",
        "/JS",
        "/Launch",
        "/SubmitForm",
        "/ImportData",
        "/RichMedia",
        "/XFA",
    }
)
_DANGEROUS_PDF_ACTIONS = frozenset(
    {
        "/JavaScript",
        "/Launch",
        "/SubmitForm",
        "/ImportData",
        "/RichMedia",
    }
)
_METADATA_FIELD_NAMES = frozenset({"file", "name", "collectionId", "tagIds"})


class Busy(AppSecurityError):
    status_code = 429
    error_code = "upload_busy"


class Capacity(AppSecurityError):
    status_code = 507
    error_code = "storage_capacity"


class Unavailable(AppSecurityError):
    status_code = 503
    error_code = "object_unavailable"
    detail = "File unavailable or integrity verification failed."


def is_backup_hold_active(db: Any) -> bool:
    """Return True if a backup worker currently holds the physical-deletion guard lock."""
    return not bool(
        db.scalar(select(func.pg_try_advisory_xact_lock_shared(func.hashtext("siriusos:backup:deletion_hold"))))
    )


def guard_physical_cleanup(db: Any) -> None:
    # Prepared objects can still have no logical attachment until the import commits,
    # and backup capture requires immutable physical objects to remain on disk.
    if not db.scalar(select(func.pg_try_advisory_xact_lock_shared(func.hashtext("siriusos:migration:worker")))):
        raise Unavailable("Migration in progress. Retry storage maintenance later.")
    if is_backup_hold_active(db):
        raise Unavailable("Backup capture in progress. Retry storage maintenance later.")


def safe_component(path: Path) -> os.stat_result:
    """Stat a single filesystem node without following symlinks or Windows reparse points."""
    info = path.lstat()
    if (
        stat.S_ISLNK(info.st_mode)
        or (getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0))
    ):
        raise Unavailable()
    return info


def _verify_path_chain(path: Path, *, repo_root: Path) -> None:
    """Validate path structure and reject symlinks, reparse points, and repo-local paths."""
    if not path.is_absolute() or path == path.parent or ".." in path.parts:
        raise RuntimeError("Invalid private storage path.")
    if path.resolve(strict=False).is_relative_to(repo_root.resolve()):
        raise RuntimeError("Private storage path must reside outside the repository tree.")
    for item in [*reversed(path.parents), path]:
        if item.exists() or item.is_symlink():
            try:
                safe_component(item)
            except Unavailable as exc:
                raise RuntimeError("Unsafe symlink or reparse point in private storage path.") from exc


def filename(value: str | None) -> str:
    """Validate and NFC-normalize a user filename, preventing traversal and control-char injection."""
    name = unicodedata.normalize("NFC", value or "")
    if (
        not name
        or len(name.encode("utf-8")) > 200
        or name.startswith((".", " "))
        or name.endswith((".", " "))
        or any(unicodedata.category(c).startswith("C") or c in '<>:"/\\|?*%' for c in name)
        or re.match(r"(?i)^(con|nul|prn|aux|com\d|lpt\d)(\s*\..*|$)", name)
        or ".." in name
        or "." not in name
    ):
        raise DomainValidationError("Invalid filename.")
    return name


def ascii_fallback_filename(name: str) -> str:
    """Derive a safe ASCII quoted-string filename for RFC 6266 Content-Disposition fallbacks."""
    cleaned = "".join(ch if (32 <= ord(ch) < 127 and ch not in {'"', "\\", ";"}) else "_" for ch in name).strip()
    return cleaned or "document.bin"


def canonical_storage_key(digest: str) -> str:
    return f"objects/{digest[:2]}/{digest[2:4]}/{digest}"


def _fsync_directory(directory: Path) -> None:
    if os.name == "posix":
        fd = os.open(directory, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def verify(path: Path, digest: str, size: int) -> Any:
    """Verify file identity, size, and SHA-256 content digest, returning a rewinded open stream."""
    st = safe_component(path)
    if not stat.S_ISREG(st.st_mode) or st.st_size != size:
        raise Unavailable()
    stream = path.open("rb")
    try:
        if (
            not os.path.samestat(st, os.fstat(stream.fileno()))
            or hashlib.file_digest(stream, "sha256").hexdigest() != digest
        ):
            raise Unavailable()
        stream.seek(0)
        return stream
    except BaseException:
        stream.close()
        raise


def _check_pdf_active_content(reader: PdfReader) -> int:
    """Verify PDF page structure and reject active scripts, Launch actions, XFA, or embedded forms."""
    if reader.is_encrypted:
        raise DomainValidationError("Encrypted or password-protected PDF files are not allowed.")
    page_count = len(reader.pages)
    if page_count < 1:
        raise DomainValidationError("PDF document must contain at least one page.")
    for idx in range(min(page_count, 50)):
        _ = reader.pages[idx].mediabox

    root_ref = reader.trailer.get("/Root")
    if root_ref is None:
        raise DomainValidationError("Invalid PDF document catalog.")

    stack: list[tuple[Any, int]] = [(root_ref, 0)]
    visited_ids: set[int] = set()
    inspected = 0
    while stack:
        node, depth = stack.pop()
        if depth > 64:
            raise DomainValidationError("PDF object nesting exceeds maximum safe inspection depth.")
        inspected += 1
        if inspected > 5000:
            break
        indirect = getattr(node, "indirect_reference", None)
        if indirect is not None and hasattr(indirect, "idnum"):
            if indirect.idnum in visited_ids:
                continue
            visited_ids.add(indirect.idnum)
        try:
            obj = node.get_object() if hasattr(node, "get_object") else node
        except Exception as exc:
            raise DomainValidationError("Malformed internal PDF object stream.") from exc

        if isinstance(obj, dict):
            for key, value in obj.items():
                key_str = str(key)
                if key_str in _DANGEROUS_PDF_KEYS:
                    raise DomainValidationError(f"Active or executable PDF feature {key_str} is disallowed.")
                if key_str == "/S" and str(value) in _DANGEROUS_PDF_ACTIONS:
                    raise DomainValidationError(f"Executable PDF action {value} is disallowed.")
                stack.append((value, depth + 1))
        elif isinstance(obj, list):
            for item in obj:
                stack.append((item, depth + 1))

    return page_count


def _validate_zip_file(path: Path, size: int) -> None:
    """Verify ZIP container signature, EOCD, and entry headers without extracting contents."""
    if size < 22:
        raise DomainValidationError("Invalid or truncated ZIP archive.")
    with path.open("rb") as stream:
        head = stream.read(4)
        if head not in _ZIP_SIGNATURES:
            raise DomainValidationError("Invalid ZIP file signature.")
        stream.seek(0)
        try:
            with zipfile.ZipFile(stream, mode="r") as archive:
                infos = archive.infolist()
                if len(infos) > _MAX_ZIP_ENTRIES:
                    raise DomainValidationError("ZIP archive entry count exceeds safety limit.")
                if not infos and head != b"PK\x05\x06":
                    raise DomainValidationError("Invalid empty ZIP archive header.")
                for info in infos:
                    if info.volume != 0 or info.header_offset < 0 or info.compress_size < 0:
                        raise DomainValidationError("Unsupported or corrupted ZIP entry metadata.")
                    if info.header_offset + 30 + info.compress_size > size:
                        raise DomainValidationError("ZIP entry offset or size exceeds archive length.")
                    stream.seek(info.header_offset)
                    if stream.read(4) != _ZIP_LOCAL_HEADER_SIG:
                        raise DomainValidationError("Corrupted ZIP local file header.")
        except DomainValidationError:
            raise
        except (zipfile.BadZipFile, struct.error, ValueError, EOFError, OSError) as exc:
            raise DomainValidationError("Invalid or corrupted ZIP archive.") from exc


class Storage:
    """Manages private content-addressed files, staging, quarantine, locks, and lifecycle recovery."""

    def __init__(self, cfg: Any) -> None:
        self.cfg = cfg
        repo_root = Path(__file__).resolve().parents[3]
        root = cfg.storage_root
        if root is None:
            if cfg.environment == "production":
                raise RuntimeError("SIRIUSOS_STORAGE_ROOT is mandatory in production.")
            folder = "storage-test" if cfg.environment == "test" else "storage"
            root = Path.home() / ".siriusos" / folder

        self.types = set(cfg.allowed_storage_extensions)
        if not self.types <= TYPES.keys():
            raise RuntimeError("Invalid private storage file type policy.")

        _verify_path_chain(root, repo_root=repo_root)
        if cfg.environment == "production" and not root.is_dir():
            raise RuntimeError("Production storage root directory must exist before startup.")

        self.root = root
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.device = safe_component(root).st_dev

        marker = root / ".siriusos-v1"
        if not marker.exists():
            if any(root.iterdir()):
                raise RuntimeError("Refusing an unidentified nonempty storage directory.")
            with marker.open("x", encoding="ascii") as handle:
                handle.write(cfg.environment)
        if not stat.S_ISREG(safe_component(marker).st_mode) or marker.read_text(encoding="ascii") != cfg.environment:
            raise RuntimeError("Storage environment mismatch.")

        self.objects = self.directory(root / "objects")
        self.runtime = self.directory(root / "runtime")
        self.maintenance = self.directory(root / "maintenance")

        if cfg.storage_staging_root is not None:
            _verify_path_chain(cfg.storage_staging_root, repo_root=repo_root)
            cfg.storage_staging_root.mkdir(mode=0o700, parents=True, exist_ok=True)
            staging_info = safe_component(cfg.storage_staging_root)
            if not stat.S_ISDIR(staging_info.st_mode) or staging_info.st_dev != self.device:
                raise RuntimeError(
                    "Configured SIRIUSOS_STORAGE_STAGING_ROOT must reside on the same filesystem device as objects."
                )
            self.staging = cfg.storage_staging_root
        else:
            self.staging = self.directory(root / "staging")

        if cfg.storage_quarantine_root is not None:
            _verify_path_chain(cfg.storage_quarantine_root, repo_root=repo_root)
            cfg.storage_quarantine_root.mkdir(mode=0o700, parents=True, exist_ok=True)
            q_info = safe_component(cfg.storage_quarantine_root)
            if not stat.S_ISDIR(q_info.st_mode):
                raise RuntimeError("Configured SIRIUSOS_STORAGE_QUARANTINE_ROOT must be a directory.")
            self.quarantine = cfg.storage_quarantine_root
        else:
            self.quarantine = self.directory(root / "quarantine")

        for path in (self.root, self.objects, self.staging, self.quarantine, self.runtime, self.maintenance):
            if os.name != "nt" and path.stat().st_mode & 0o077:
                raise RuntimeError("Private storage directories require owner-only (0700) permissions.")
            with tempfile.TemporaryFile(dir=path):
                pass

        self._read_semaphore = threading.BoundedSemaphore(cfg.storage_read_slots)
        self.check_space()

    def directory(self, path: Path) -> Path:
        safe_component(self.root)
        path.mkdir(mode=0o700, exist_ok=True)
        info = safe_component(path)
        if not stat.S_ISDIR(info.st_mode) or info.st_dev != self.device:
            raise Unavailable()
        return path

    def _dir_for_name(self, name: str) -> Path:
        if name == "staging":
            safe_component(self.staging)
            return self.staging
        if name == "quarantine":
            safe_component(self.quarantine)
            return self.quarantine
        if name == "runtime":
            return self.directory(self.runtime)
        if name == "maintenance":
            return self.directory(self.maintenance)
        return self.directory(self.root / name)

    def usage(self, name: str) -> int:
        directory = self._dir_for_name(name)
        total = 0
        for item in directory.iterdir():
            st = safe_component(item)
            if stat.S_ISREG(st.st_mode):
                total += st.st_size
        return total

    def disk_usage(self) -> tuple[int, int]:
        stats = shutil.disk_usage(self.root)
        return int(stats.total), int(stats.free)

    def check_space(self, *, additional_reserved: int = 0) -> None:
        _, free = self.disk_usage()
        required = self.cfg.storage_free_bytes + max(additional_reserved, 0)
        if additional_reserved == 0:
            required += min(
                self.cfg.storage_slots * self.cfg.storage_max_file_bytes,
                self.cfg.storage_quota_bytes,
            )
        if free < required:
            raise Capacity("Insufficient free disk space for safe storage operations.")

    def check_readiness(self) -> dict[str, Any]:
        """Fast readiness probe without exposing sensitive OS directory paths."""
        try:
            safe_component(self.root)
            marker = self.root / ".siriusos-v1"
            if not stat.S_ISREG(safe_component(marker).st_mode):
                return {"ok": False, "reason": "marker_invalid"}
            if marker.read_text(encoding="ascii") != self.cfg.environment:
                return {"ok": False, "reason": "environment_mismatch"}
            for path in (self.objects, self.staging, self.quarantine, self.runtime, self.maintenance):
                info = safe_component(path)
                if not stat.S_ISDIR(info.st_mode):
                    return {"ok": False, "reason": "directory_missing"}
            with tempfile.TemporaryFile(dir=self.runtime):
                pass
            _, free = self.disk_usage()
            if free < self.cfg.storage_free_bytes:
                return {"ok": False, "reason": "low_disk_space"}
            return {"ok": True, "reason": None}
        except (Unavailable, OSError):
            return {"ok": False, "reason": "storage_unavailable"}

    def slot(self, *, migration_bytes: int | None = None) -> FileLock:
        self.check_space()
        max_staging = min(
            self.cfg.storage_staging_max_bytes,
            max((self.cfg.storage_slots - 1) * self.cfg.storage_max_file_bytes, self.cfg.storage_max_file_bytes),
        )
        if migration_bytes is not None:
            # A retry may share staging with an archive and interrupted parts.
            # The serialized reservation below also accounts for other writers.
            if not 0 < migration_bytes <= self.cfg.storage_max_file_bytes:
                raise Capacity("Invalid migration object size.")
            max_staging = self.cfg.storage_staging_max_bytes - migration_bytes
        if self.usage("staging") > max_staging and (migration_bytes is not None or self.cfg.storage_slots > 1):
            raise Capacity("Staging limit reached.")
        if self.cfg.storage_slots == 1 and self.usage("staging") >= self.cfg.storage_staging_max_bytes:
            raise Capacity("Staging limit reached.")
        self.directory(self.runtime)
        safe_component(self.staging)
        for i in range(self.cfg.storage_slots):
            path = self.runtime / f"slot-{i}.lock"
            if path.exists() or path.is_symlink():
                safe_component(path)
            lock = FileLock(path, timeout=0, thread_local=False)
            try:
                lock.acquire()
                return lock
            except Timeout:
                continue
        raise Busy("Upload capacity reached. Retry later.")

    def acquire_read_slot(self, timeout: float = 5.0) -> None:
        if not self._read_semaphore.acquire(timeout=timeout):
            raise Busy("Document streaming concurrency limit reached. Retry shortly.")

    def release_read_slot(self) -> None:
        try:
            self._read_semaphore.release()
        except ValueError:
            pass

    def acquire_upload_reservation(
        self,
        factory: Any,
        *,
        declared_bytes: int,
        staging_key: str,
    ) -> tuple[uuid.UUID, str]:
        owner_token = secrets.token_urlsafe(16)
        reserve_bytes = (
            min(declared_bytes, self.cfg.storage_staging_max_bytes)
            if declared_bytes > 0
            else min(self.cfg.storage_max_file_bytes, self.cfg.storage_quota_bytes)
        )
        now = datetime.now(timezone.utc)
        expires = now + timedelta(seconds=self.cfg.storage_reservation_ttl_seconds)

        with transaction_scope(factory) as db:
            acquire_domain_lock(db, RESERVATION_LOCK)
            db.execute(
                update(StorageUploadReservation)
                .where(
                    StorageUploadReservation.status == "active",
                    StorageUploadReservation.expires_at < now,
                )
                .values(status="expired", released_at=now)
            )
            active_reserved = int(
                db.scalar(
                    select(func.coalesce(func.sum(StorageUploadReservation.reserved_bytes), 0)).where(
                        StorageUploadReservation.status == "active"
                    )
                )
                or 0
            )
            staging_used = self.usage("staging")
            if max(staging_used, active_reserved) + reserve_bytes > self.cfg.storage_staging_max_bytes:
                raise Capacity("Concurrent staging reservation capacity exceeded.")
            self.check_space(additional_reserved=active_reserved + reserve_bytes)

            row = StorageUploadReservation(
                status="active",
                declared_bytes=max(declared_bytes, 0),
                reserved_bytes=reserve_bytes,
                staging_key=staging_key,
                owner_token=owner_token,
                expires_at=expires,
            )
            db.add(row)
            db.flush()
            return row.id, owner_token

    def release_upload_reservation(
        self,
        factory: Any,
        reservation_id: uuid.UUID,
        *,
        status: str = "released",
    ) -> None:
        if status not in {"released", "committed", "expired"}:
            status = "released"
        now = datetime.now(timezone.utc)
        with transaction_scope(factory) as db:
            row = db.get(StorageUploadReservation, reservation_id)
            if row is not None and row.status == "active":
                row.status = status
                row.released_at = now

    def path(self, digest: str, *, create: bool = False) -> Path:
        if not re.fullmatch("[0-9a-f]{64}", digest):
            raise Unavailable()
        parent = self.directory(self.objects)
        for part in (digest[:2], digest[2:4]):
            parent = parent / part
            if create:
                self.directory(parent)
            elif parent.exists() or parent.is_symlink():
                if not stat.S_ISDIR(safe_component(parent).st_mode):
                    raise Unavailable()
        return parent / digest

    def _mark_object_unhealthy(
        self,
        factory: Any | None,
        obj_id: uuid.UUID,
        *,
        missing: bool,
        reason: str,
    ) -> None:
        status_val = "missing" if missing else "corrupted"
        security_logger.error(
            "Storage object integrity check failed.",
            extra={
                "security_fields": {
                    "event": "storage_integrity_failure",
                    "file_object_id": str(obj_id),
                    "status": status_val,
                    "reason": sanitize_log_text(reason, max_length=64),
                }
            },
        )
        if factory is None:
            return
        try:
            with transaction_scope(factory) as db:
                row = db.get(FileObject, obj_id, with_for_update=True)
                if row is not None and row.upload_status == "ready":
                    row.upload_status = status_val
                    row.integrity_status = status_val
                    row.integrity_error = reason
        except Exception:
            security_logger.warning("integrity_status_update_failed")

    def verified(
        self,
        obj: FileObject | None,
        *,
        factory: Any | None = None,
    ) -> Any:
        if obj is None or obj.upload_status != "ready":
            raise Unavailable()
        path = self.path(obj.content_hash)
        if obj.storage_key != canonical_storage_key(obj.content_hash):
            self._mark_object_unhealthy(factory, obj.id, missing=False, reason="storage_key_mismatch")
            raise Unavailable()
        try:
            return verify(path, obj.content_hash, obj.byte_size)
        except FileNotFoundError as exc:
            self._mark_object_unhealthy(factory, obj.id, missing=True, reason="missing_physical_file")
            raise Unavailable() from exc
        except (Unavailable, OSError) as exc:
            self._mark_object_unhealthy(factory, obj.id, missing=False, reason="hash_or_size_mismatch")
            raise Unavailable() from exc

    def quarantine_staged_file(
        self,
        factory: Any | None,
        *,
        staged_path: Path,
        original_name: str,
        claimed_mime: str,
        detected_kind: str | None,
        content_hash: str | None,
        byte_size: int,
        reason_code: str,
        reason_detail: str,
    ) -> uuid.UUID | None:
        if not self.cfg.storage_quarantine_enabled or not staged_path.exists():
            return None

        qid = uuid.uuid4()
        qkey = f"quarantine/{qid}.quarantine"
        qpath = self.quarantine / f"{qid}.quarantine"

        current_usage = self.usage("quarantine")
        if current_usage + byte_size > self.cfg.storage_quarantine_max_bytes:
            # Purge oldest expired quarantine artifacts before dropping
            cutoff = datetime.now(timezone.utc)
            if factory is not None:
                try:
                    with transaction_scope(factory) as db:
                        expired = list(
                            db.scalars(
                                select(StorageQuarantineRecord).where(
                                    StorageQuarantineRecord.status == "quarantined",
                                    StorageQuarantineRecord.expires_at < cutoff,
                                )
                            ).all()
                        )
                        for rec in expired:
                            old_path = self.quarantine / Path(rec.quarantine_key).name
                            if old_path.exists():
                                old_path.unlink(missing_ok=True)
                            rec.status = "purged"
                            rec.purged_at = cutoff
                except Exception:
                    security_logger.warning("quarantine_expiration_failed")
            current_usage = self.usage("quarantine")
            if current_usage + byte_size > self.cfg.storage_quarantine_max_bytes:
                security_logger.warning(
                    "Quarantine quota reached; dropping invalid staged payload.",
                    extra={
                        "security_fields": {
                            "event": "storage_quarantine_quota_drop",
                            "reason_code": reason_code,
                            "byte_size": byte_size,
                        }
                    },
                )
                return None

        try:
            shutil.move(str(staged_path), str(qpath))
            if os.name != "nt":
                os.chmod(qpath, 0o600)
        except OSError:
            return None

        expires = datetime.now(timezone.utc) + timedelta(hours=self.cfg.storage_quarantine_retention_hours)
        if factory is not None:
            with transaction_scope(factory) as db:
                rec = StorageQuarantineRecord(
                    id=qid,
                    quarantine_key=qkey,
                    original_name=sanitize_log_text(original_name, max_length=200),
                    claimed_mime_type=sanitize_log_text(claimed_mime, max_length=120),
                    detected_kind=detected_kind,
                    content_hash=content_hash,
                    byte_size=byte_size,
                    reason_code=reason_code,
                    reason_detail=sanitize_log_text(reason_detail, max_length=240),
                    status="quarantined",
                    expires_at=expires,
                )
                db.add(rec)
        security_logger.warning(
            "Quarantined rejected upload payload.",
            extra={
                "security_fields": {
                    "event": "storage_quarantined_file",
                    "quarantine_id": str(qid),
                    "reason_code": reason_code,
                    "byte_size": byte_size,
                }
            },
        )
        return qid

    def published_bytes(self) -> int:
        def total(directory: Path, depth: int) -> int:
            size = 0
            for child in directory.iterdir():
                st = safe_component(child)
                if stat.S_ISDIR(st.st_mode) and depth:
                    size += total(child, depth - 1)
                elif stat.S_ISREG(st.st_mode):
                    size += st.st_size
                else:
                    raise Unavailable()
            return size

        return total(self.directory(self.objects), 2)

    def publish(self, factory: Any, upload: Ingestion, key: str | None, *, prepare_object_only: bool = False) -> Any:
        digest = upload.sha.hexdigest()
        rel_key = canonical_storage_key(digest)
        publish_lock_path = self.directory(self.runtime) / "publish.lock"
        if publish_lock_path.exists() or publish_lock_path.is_symlink():
            safe_component(publish_lock_path)

        with FileLock(publish_lock_path, timeout=self.cfg.storage_timeout_seconds, thread_local=False):
            path = self.path(digest, create=True)
            resolved_name = upload.display_name or upload.name

            # Check replay or existing object & create durable pending marker first (Tx 1)
            need_link = False
            created_pending_obj_id: uuid.UUID | None = None
            idempotency_payload: dict[str, Any] = {"sha256": digest, "name": resolved_name}
            if upload.collection_id is not None:
                idempotency_payload["collectionId"] = str(upload.collection_id)
            if upload.tag_ids is not None:
                idempotency_payload["tagIds"] = [str(tid) for tid in upload.tag_ids]

            def _complete_metadata(db: Any, obj_row: FileObject) -> Any:
                if prepare_object_only:
                    # A migration binds its logical attachments in a later atomic workspace transaction.
                    # Unreferenced prepared objects remain visible to ordinary reconciliation.
                    referenced = db.scalar(select(Attachment.id).where(
                        Attachment.file_object_id == obj_row.id).limit(1))
                    if referenced is None:
                        obj_row.orphaned_at = datetime.now(timezone.utc)
                    if upload.reservation_id is not None:
                        reservation = db.get(StorageUploadReservation, upload.reservation_id)
                        if reservation is not None and reservation.status == "active":
                            reservation.status = "committed"
                            reservation.released_at = datetime.now(timezone.utc)
                    return obj_row.id

                def create_att(tx_db: Any) -> tuple[dict[str, str], int]:
                    validate_collection_active(tx_db, upload.collection_id)
                    uid = register_workspace_entity(tx_db, entity_type="attachment")
                    att = Attachment(
                        id=uid,
                        file_object_id=obj_row.id,
                        original_name=upload.name,
                        name=resolved_name,
                        size_bytes=upload.size,
                        content_hash=digest,
                        mime_type=obj_row.mime_type,
                        file_kind=upload.kind,
                        collection_id=upload.collection_id,
                        total_pages=obj_row.verified_page_count,
                    )
                    tx_db.add(att)
                    tx_db.flush()
                    if upload.tag_ids:
                        sync_tag_links(
                            tx_db,
                            join_model=AttachmentTag,
                            fk_column_name="attachment_id",
                            entity_id=uid,
                            tag_ids=upload.tag_ids,
                        )
                        tx_db.flush()
                    record_activity(
                        tx_db,
                        action="Uploaded file",
                        entity_type="attachment",
                        entity_id=uid,
                        entity_title=resolved_name,
                    )
                    return {"id": str(uid)}, 201

                result, _, _ = run_idempotent(
                    db,
                    scope_key="attachment_upload",
                    idempotency_key=key,
                    payload=idempotency_payload,
                    settings=self.cfg,
                    work_fn=create_att,
                )
                if upload.reservation_id is not None:
                    res = db.get(StorageUploadReservation, upload.reservation_id)
                    if res is not None and res.status == "active":
                        res.status = "committed"
                        res.released_at = datetime.now(timezone.utc)
                return library_service.get_attachment(db, uuid.UUID(result["id"]))

            with transaction_scope(factory) as db:
                acquire_domain_lock(db, LOCK)
                if key:
                    clean_key = key.strip()
                    if not clean_key or len(clean_key) > 255:
                        raise DomainValidationError("Idempotency-Key must be between 1 and 255 characters.")
                    existing_idem = db.scalar(
                        select(ApiIdempotencyKey).where(
                            ApiIdempotencyKey.scope_key == "attachment_upload",
                            ApiIdempotencyKey.idempotency_key == clean_key,
                        )
                    )
                    if existing_idem is not None and existing_idem.expires_at > datetime.now(timezone.utc):
                        if existing_idem.request_hash != compute_request_digest(idempotency_payload):
                            raise DomainConflictError(
                                "Idempotency-Key has already been used with a different request payload."
                            )
                        item = library_service.get_attachment(
                            db, uuid.UUID(existing_idem.response_body["id"])
                        )
                        with self.verified(
                            db.get(FileObject, item.file_object_id), factory=factory
                        ):
                            pass
                        if upload.reservation_id is not None:
                            res = db.get(StorageUploadReservation, upload.reservation_id)
                            if res is not None and res.status == "active":
                                res.status = "committed"
                                res.released_at = datetime.now(timezone.utc)
                        return item

                validate_collection_active(db, upload.collection_id)

                obj = db.scalar(
                    select(FileObject).where(FileObject.content_hash == digest).with_for_update()
                )
                if obj is None:
                    used = (
                        db.scalar(
                            select(func.coalesce(func.sum(FileObject.byte_size), 0)).where(
                                FileObject.upload_status != "quarantined"
                            )
                        )
                        or 0
                    )
                    additional = 0 if path.exists() else upload.size
                    if (
                        max(int(used) + upload.size, self.published_bytes() + additional)
                        > self.cfg.storage_quota_bytes
                    ):
                        raise Capacity("Physical storage quota exceeded.")
                    obj = FileObject(
                        content_hash=digest,
                        byte_size=upload.size,
                        mime_type=upload.mime,
                        storage_key=rel_key,
                        upload_status="pending",
                        integrity_status="unknown",
                        verified_page_count=upload.verified_page_count,
                    )
                    db.add(obj)
                    db.flush()
                    created_pending_obj_id = obj.id
                    need_link = True
                else:
                    if obj.byte_size != upload.size or canonical_mime_for(obj.mime_type) != canonical_mime_for(
                        upload.mime
                    ):
                        raise DomainConflictError("Content identity or type mismatch.")
                    if obj.upload_status in {"missing", "corrupted", "quarantined"}:
                        raise Unavailable("Stored object is in an unhealthy state requiring maintenance.")
                    if obj.upload_status == "pending" and not path.exists():
                        need_link = True
                        created_pending_obj_id = obj.id
                    else:
                        if not path.exists():
                            raise Unavailable("Existing object bytes are unavailable; verify storage before retry.")
                        with verify(path, digest, upload.size):
                            pass
                        obj.upload_status = "ready"
                        obj.integrity_status = "verified"
                        obj.integrity_error = None
                        obj.orphaned_at = None
                        if obj.verified_page_count is None and upload.verified_page_count is not None:
                            obj.verified_page_count = upload.verified_page_count
                        obj.verified_at = datetime.now(timezone.utc)
                        return _complete_metadata(db, obj)

            # Filesystem link & verify phase outside DB transaction; compensated if link fails
            linked_new_file = False
            try:
                if need_link:
                    try:
                        os.link(upload.path, path)
                        linked_new_file = True
                    except FileExistsError:
                        pass
                    with verify(path, digest, upload.size):
                        pass
                    _fsync_directory(path.parent)
            except BaseException:
                if created_pending_obj_id is not None and not path.exists():
                    try:
                        with transaction_scope(factory) as rollback_db:
                            acquire_domain_lock(rollback_db, LOCK)
                            stale_obj = rollback_db.get(FileObject, created_pending_obj_id, with_for_update=True)
                            if (
                                stale_obj is not None
                                and stale_obj.upload_status == "pending"
                                and not rollback_db.scalar(
                                    select(Attachment.id).where(Attachment.file_object_id == stale_obj.id).limit(1)
                                )
                            ):
                                rollback_db.delete(stale_obj)
                    except Exception:
                        security_logger.warning("pending_publication_cleanup_failed")
                raise

            # Tx 2: promote pending FileObject -> ready and create Attachment atomically
            try:
                with transaction_scope(factory) as db:
                    acquire_domain_lock(db, LOCK)
                    obj = db.get(FileObject, created_pending_obj_id, with_for_update=True)
                    if obj is None:
                        raise Unavailable("Pending file object disappeared during publication.")
                    obj.upload_status = "ready"
                    obj.integrity_status = "verified"
                    obj.integrity_error = None
                    obj.orphaned_at = None
                    obj.verified_at = datetime.now(timezone.utc)
                    if obj.verified_page_count is None and upload.verified_page_count is not None:
                        obj.verified_page_count = upload.verified_page_count
                    return _complete_metadata(db, obj)
            except BaseException:
                # If linked_new_file succeeded and Tx 2 failed (e.g., injected DB/entity failure),
                # FileObject remains durably persisted in upload_status='pending' for reconciliation.
                raise

    def finalize_pending_deletion(self, factory: Any, file_object_id: uuid.UUID) -> bool:
        """Phase 2 of two-phase deletion: unlink physical file safely and delete DB FileObject row."""
        publish_lock_path = self.directory(self.runtime) / "publish.lock"
        if publish_lock_path.exists() or publish_lock_path.is_symlink():
            safe_component(publish_lock_path)

        with FileLock(publish_lock_path, timeout=self.cfg.storage_timeout_seconds, thread_local=False):
            with transaction_scope(factory) as db:
                if is_backup_hold_active(db):
                    obj = db.get(FileObject, file_object_id, with_for_update=True)
                    if obj is not None and obj.upload_status in {"orphaned", "pending_deletion"}:
                        obj.upload_status = "pending_deletion"
                    security_logger.info(
                        "Physical binary deletion deferred while backup capture holds deletion guard.",
                        extra={
                            "security_fields": {
                                "event": "pending_deletion_deferred_backup",
                                "file_object_id": str(file_object_id),
                            }
                        },
                    )
                    return False
                guard_physical_cleanup(db)
                acquire_domain_lock(db, LOCK)
                obj = db.get(FileObject, file_object_id, with_for_update=True)
                if obj is None:
                    return True
                if obj.upload_status not in {"pending_deletion", "orphaned"}:
                    return False
                has_ref = db.scalar(
                    select(Attachment.id).where(Attachment.file_object_id == obj.id).limit(1)
                )
                if has_ref is not None:
                    obj.upload_status = "ready"
                    obj.orphaned_at = None
                    return False

                path = self.path(obj.content_hash)
                if obj.storage_key != canonical_storage_key(obj.content_hash):
                    raise DomainConflictError("Unmanaged attachment physical storage key.")
                try:
                    path.unlink(missing_ok=True)
                except OSError as exc:
                    security_logger.warning(
                        "Physical binary deletion deferred due to filesystem lock or error.",
                        extra={
                            "security_fields": {
                                "event": "pending_deletion_deferred",
                                "file_object_id": str(obj.id),
                            }
                        },
                    )
                    obj.upload_status = "pending_deletion"
                    return False

                db.delete(obj)
                return True

    def verify_integrity(
        self,
        db: Session,
        *,
        attachment_id: uuid.UUID | None = None,
        file_object_id: uuid.UUID | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> dict[str, Any]:
        stmt = select(FileObject)
        if attachment_id is not None:
            att = db.scalar(select(Attachment).where(Attachment.id == attachment_id))
            if att is None or att.file_object_id is None:
                return {"checked": 0, "verified": 0, "missing": 0, "corrupted": 0, "details": []}
            stmt = stmt.where(FileObject.id == att.file_object_id)
        elif file_object_id is not None:
            stmt = stmt.where(FileObject.id == file_object_id)
        else:
            stmt = stmt.order_by(FileObject.verified_at.asc().nulls_first(), FileObject.id.asc()).limit(limit).offset(offset)

        rows = list(db.scalars(stmt).all())
        checked = verified = missing = corrupted = 0
        details: list[dict[str, str]] = []
        now = datetime.now(timezone.utc)
        for obj in rows:
            checked += 1
            path = self.path(obj.content_hash)
            try:
                if obj.storage_key != canonical_storage_key(obj.content_hash):
                    raise Unavailable("storage_key_mismatch")
                with verify(path, obj.content_hash, obj.byte_size):
                    pass
                obj.integrity_status = "verified"
                obj.integrity_error = None
                obj.verified_at = now
                if obj.upload_status in {"missing", "corrupted"}:
                    obj.upload_status = "ready"
                verified += 1
                details.append(
                    {
                        "fileObjectId": str(obj.id),
                        "storageKey": obj.storage_key,
                        "status": "verified",
                    }
                )
            except FileNotFoundError:
                obj.upload_status = "missing"
                obj.integrity_status = "missing"
                obj.integrity_error = "missing_physical_file"
                missing += 1
                details.append(
                    {
                        "fileObjectId": str(obj.id),
                        "storageKey": obj.storage_key,
                        "status": "missing",
                    }
                )
            except (Unavailable, OSError):
                obj.upload_status = "corrupted"
                obj.integrity_status = "corrupted"
                obj.integrity_error = "hash_or_size_mismatch"
                corrupted += 1
                details.append(
                    {
                        "fileObjectId": str(obj.id),
                        "storageKey": obj.storage_key,
                        "status": "corrupted",
                    }
                )
        db.flush()
        return {
            "checked": checked,
            "verified": verified,
            "missing": missing,
            "corrupted": corrupted,
            "details": details,
        }

    def inspect(
        self,
        db: Any,
        apply: bool = False,
        *,
        actions: set[str] | None = None,
    ) -> dict[str, int]:
        """Serialize with publishers & writers. Unknown physical files are never deleted."""
        selected = actions or {
            "verify",
            "clean_staging",
            "clean_quarantine",
            "retry_publications",
            "retry_deletions",
        }
        if apply:
            guard_physical_cleanup(db)
        acquire_domain_lock(db, LOCK)
        if apply:
            with ExitStack() as locks:
                runtime_dir = self.directory(self.runtime)
                for i in range(self.cfg.storage_slots):
                    slot_path = runtime_dir / f"slot-{i}.lock"
                    if slot_path.exists() or slot_path.is_symlink():
                        safe_component(slot_path)
                    locks.enter_context(FileLock(slot_path, timeout=0, thread_local=False))
                pub_path = runtime_dir / "publish.lock"
                if pub_path.exists() or pub_path.is_symlink():
                    safe_component(pub_path)
                locks.enter_context(FileLock(pub_path, timeout=0, thread_local=False))
                return self._inspect(db, apply=True, selected=selected)
        return self._inspect(db, apply=False, selected=selected)

    def _inspect(self, db: Any, *, apply: bool, selected: set[str]) -> dict[str, int]:
        self.directory(self.objects)
        safe_component(self.staging)
        safe_component(self.quarantine)

        now_dt = datetime.now(timezone.utc)
        now_ts = time.time()
        stats = {
            "physicalBytes": 0,
            "objects": 0,
            "unhealthy": 0,
            "untracked": 0,
            "unreferenced": 0,
            "pendingPublications": 0,
            "pendingDeletions": 0,
            "staleParts": 0,
            "expiredReservations": 0,
            "expiredQuarantine": 0,
            "quarantineBytes": 0,
            "removed": 0,
            "reconciled": 0,
            "quotaBytes": self.cfg.storage_quota_bytes,
        }

        known: set[str] = set()
        for obj in db.scalars(select(FileObject)):
            known.add(obj.content_hash)
            stats["objects"] += 1
            stats["physicalBytes"] += obj.byte_size
            has_ref = db.scalar(select(Attachment.id).where(Attachment.file_object_id == obj.id).limit(1)) is not None
            if not has_ref:
                stats["unreferenced"] += 1

            path = self.path(obj.content_hash)
            if obj.upload_status == "pending":
                stats["pendingPublications"] += 1
                if "retry_publications" in selected and apply:
                    if path.exists():
                        try:
                            with verify(path, obj.content_hash, obj.byte_size):
                                pass
                            if has_ref:
                                obj.upload_status = "ready"
                                obj.integrity_status = "verified"
                                obj.integrity_error = None
                                obj.verified_at = now_dt
                                stats["reconciled"] += 1
                            elif (now_dt - obj.created_at).total_seconds() > self.cfg.storage_retention_hours * 3600:
                                path.unlink(missing_ok=True)
                                db.delete(obj)
                                stats["removed"] += 1
                        except (Unavailable, OSError):
                            stats["unhealthy"] += 1
                    elif not has_ref:
                        db.delete(obj)
                        stats["removed"] += 1
                continue

            if not has_ref and obj.upload_status in {"orphaned", "pending_deletion"}:
                stats["pendingDeletions"] += 1
                if "retry_deletions" in selected and apply:
                    if obj.storage_key != canonical_storage_key(obj.content_hash):
                        stats["unhealthy"] += 1
                        continue
                    try:
                        path.unlink(missing_ok=True)
                        db.delete(obj)
                        stats["removed"] += 1
                    except OSError:
                        stats["unhealthy"] += 1
                continue

            if "verify" in selected:
                try:
                    if obj.storage_key != canonical_storage_key(obj.content_hash):
                        raise Unavailable()
                    with verify(path, obj.content_hash, obj.byte_size):
                        pass
                    if apply:
                        obj.integrity_status = "verified"
                        obj.integrity_error = None
                        obj.verified_at = now_dt
                        if obj.upload_status in {"missing", "corrupted"}:
                            obj.upload_status = "ready"
                except FileNotFoundError:
                    stats["unhealthy"] += 1
                    if apply:
                        obj.upload_status = "missing"
                        obj.integrity_status = "missing"
                        obj.integrity_error = "missing_physical_file"
                except (Unavailable, OSError):
                    stats["unhealthy"] += 1
                    if apply:
                        obj.upload_status = "corrupted"
                        obj.integrity_status = "corrupted"
                        obj.integrity_error = "hash_or_size_mismatch"

        # Untracked file audit (read-only; never auto-delete unknown blobs)
        for a in self.objects.iterdir():
            if not stat.S_ISDIR(safe_component(a).st_mode):
                stats["untracked"] += 1
            else:
                for b in a.iterdir():
                    if not stat.S_ISDIR(safe_component(b).st_mode):
                        stats["untracked"] += 1
                    else:
                        for f in b.iterdir():
                            safe_component(f)
                            if f.name not in known or f != self.path(f.name):
                                stats["untracked"] += 1

        # Staging parts & upload reservations
        cutoff_ts = now_ts - self.cfg.storage_retention_hours * 3600
        for part_path in self.staging.glob("*.part"):
            if safe_component(part_path).st_mtime < cutoff_ts:
                stats["staleParts"] += 1
                if "clean_staging" in selected and apply:
                    try:
                        part_path.unlink()
                        stats["removed"] += 1
                    except OSError:
                        pass

        expired_res = list(
            db.scalars(
                select(StorageUploadReservation).where(
                    StorageUploadReservation.status == "active",
                    StorageUploadReservation.expires_at < now_dt,
                )
            ).all()
        )
        stats["expiredReservations"] = len(expired_res)
        if "clean_staging" in selected and apply and expired_res:
            for r in expired_res:
                r.status = "expired"
                r.released_at = now_dt
                stats["reconciled"] += 1

        # Quarantine retention
        stats["quarantineBytes"] = self.usage("quarantine")
        expired_q = list(
            db.scalars(
                select(StorageQuarantineRecord).where(
                    StorageQuarantineRecord.status == "quarantined",
                    StorageQuarantineRecord.expires_at < now_dt,
                )
            ).all()
        )
        q_cutoff_ts = now_ts - self.cfg.storage_quarantine_retention_hours * 3600
        tracked_q_names = {
            Path(rec.quarantine_key).name
            for rec in db.scalars(
                select(StorageQuarantineRecord).where(StorageQuarantineRecord.status == "quarantined")
            )
        }
        stats["expiredQuarantine"] = len(expired_q)
        if "clean_quarantine" in selected and apply:
            for rec in expired_q:
                qfile = self.quarantine / Path(rec.quarantine_key).name
                try:
                    if qfile.exists():
                        qfile.unlink()
                        stats["removed"] += 1
                    rec.status = "purged"
                    rec.purged_at = now_dt
                except OSError:
                    pass
            for qfile in self.quarantine.glob("*.quarantine"):
                if qfile.name not in tracked_q_names and safe_component(qfile).st_mtime < q_cutoff_ts:
                    try:
                        qfile.unlink()
                        stats["removed"] += 1
                    except OSError:
                        pass

        db.flush()
        return stats


class Ingestion:
    """Streaming multipart parser, SHA-256 hasher, structural validator, and quarantine dispatcher."""

    def __init__(
        self,
        store: Storage,
        boundary: str,
        *,
        session_factory: Any | None = None,
        declared_bytes: int = 0,
        migration: bool = False,
    ) -> None:
        self.store = store
        self.factory = session_factory
        self.sha = hashlib.sha256()
        self.parser = PushMultipartParser(
            boundary,
            max_segment_count=store.cfg.storage_max_multipart_fields,
            max_header_count=4,
            max_header_size=2048,
            strict=True,
        )
        self.size = 0
        self.name: str | None = None
        self.display_name: str | None = None
        self.collection_id: uuid.UUID | None = None
        self.tag_ids: list[uuid.UUID] | None = None
        self.verified_page_count: int | None = None
        self.ext: str = ""
        self.mime: str = "application/octet-stream"
        self.kind: str = "other"
        self._current_field: str | None = None
        self._field_buf = bytearray()
        self._raw_fields: dict[str, str] = {}
        self.reservation_id: uuid.UUID | None = None

        if migration and session_factory is None:
            raise Unavailable("Migration requires a durable reservation.")
        self.lock = store.slot(migration_bytes=declared_bytes) if migration else store.slot()
        self.file = None
        try:
            self.file = tempfile.NamedTemporaryFile(dir=store.staging, suffix=".part", delete=False)
            self.path = Path(self.file.name)
            if session_factory is not None:
                self.reservation_id, _ = store.acquire_upload_reservation(
                    session_factory,
                    declared_bytes=declared_bytes,
                    staging_key=f"staging/{self.path.name}",
                )
        except BaseException:
            if self.file is not None:
                try:
                    self.file.close()
                    self.path.unlink(missing_ok=True)
                except OSError:
                    pass
            self.lock.release()
            raise

    def feed(self, data: bytes) -> None:
        for event in self.parser.parse(data):
            if isinstance(event, MultipartSegment):
                field_name = event.name
                if field_name not in _METADATA_FIELD_NAMES:
                    raise DomainValidationError(f"Unsupported multipart field {field_name!r}.")
                if field_name == "file":
                    if self.name is not None or "\\" in event.header("Content-Disposition", ""):
                        raise DomainValidationError("Expected one file part.")
                    self.name = filename(event.filename)
                    ext = self.name.rsplit(".", 1)[1].lower()
                    raw_ct = (event.content_type or "").split(";", 1)[0].strip().lower() or None
                    allowed_mimes = accepted_mimes_for(ext)
                    if ext not in self.store.types or raw_ct not in (
                        None,
                        "application/octet-stream",
                        *allowed_mimes,
                    ):
                        raise UnsupportedMediaTypeError("Unsupported file or conflicting MIME type.")
                    self.ext = ext
                    self.mime = raw_ct if raw_ct in allowed_mimes else TYPES[ext]
                    self.kind = _EXT_TO_KIND.get(ext, "other")
                self._current_field = field_name
                self._field_buf.clear()
            elif event is None:
                if self._current_field and self._current_field != "file":
                    self._raw_fields[self._current_field] = self._field_buf.decode("utf-8")
                self._current_field = None
                self._field_buf.clear()
            else:
                if self._current_field == "file":
                    self.size += len(event)
                    if self.size > self.store.cfg.storage_max_file_bytes:
                        raise PayloadTooLargeError()
                    self.sha.update(event)
                    self.file.write(event)
                else:
                    if len(self._field_buf) + len(event) > 4096:
                        raise PayloadTooLargeError("Multipart metadata field exceeds maximum allowed length.")
                    self._field_buf.extend(event)

    def _quarantine_and_raise(self, reason_code: str, message: str) -> None:
        digest = self.sha.hexdigest()
        self.store.quarantine_staged_file(
            self.factory,
            staged_path=self.path,
            original_name=self.name or "unknown",
            claimed_mime=self.mime,
            detected_kind=self.kind,
            content_hash=digest,
            byte_size=self.size,
            reason_code=reason_code,
            reason_detail=message,
        )
        raise DomainValidationError(message)

    def finish(self) -> None:
        self.parser.close()
        if self._current_field and self._current_field != "file":
            self._raw_fields[self._current_field] = self._field_buf.decode("utf-8")
        if "name" in self._raw_fields and self._raw_fields["name"].strip():
            clean_name = unicodedata.normalize("NFC", self._raw_fields["name"].strip())
            if len(clean_name) > 300 or any(unicodedata.category(c).startswith("C") for c in clean_name):
                raise DomainValidationError("Invalid attachment display name.")
            self.display_name = clean_name
        if "collectionId" in self._raw_fields and self._raw_fields["collectionId"].strip():
            try:
                self.collection_id = uuid.UUID(self._raw_fields["collectionId"].strip())
            except ValueError as exc:
                raise DomainValidationError("Invalid collectionId UUID.") from exc
        if "tagIds" in self._raw_fields and self._raw_fields["tagIds"].strip():
            raw_tags = self._raw_fields["tagIds"].strip()
            try:
                parsed = json.loads(raw_tags) if raw_tags.startswith("[") else [t.strip() for t in raw_tags.split(",") if t.strip()]
                if not isinstance(parsed, list) or len(parsed) > 100:
                    raise ValueError()
                self.tag_ids = [uuid.UUID(str(x)) for x in parsed]
            except (json.JSONDecodeError, ValueError) as exc:
                raise DomainValidationError("Invalid tagIds list.") from exc

        if not self.size or not self.name:
            raise DomainValidationError("A nonempty file is required.")

        self.file.flush()
        os.fsync(self.file.fileno())
        self.file.close()

        if self.kind == "pdf":
            pdf_error: tuple[str, str] | None = None
            with self.path.open("rb") as stream:
                header = stream.read(16)
                stream.seek(max(0, self.size - 2048))
                tail = stream.read(2048)
                if not re.match(rb"%PDF-(1\.[0-7]|2\.0)[\r\n]", header):
                    pdf_error = ("invalid_pdf_header", "Invalid PDF envelope header.")
                elif b"%%EOF" not in tail:
                    pdf_error = ("invalid_pdf_eof", "Missing PDF %%EOF trailer marker.")
                else:
                    stream.seek(0)
                    try:
                        reader = PdfReader(stream, strict=False)
                        self.verified_page_count = _check_pdf_active_content(reader)
                    except DomainValidationError as exc:
                        reason = (
                            "encrypted_pdf_rejected"
                            if "Encrypted" in exc.detail
                            else "active_pdf_content_rejected"
                        )
                        pdf_error = (reason, exc.detail)
                    except (PdfReadError, PdfStreamError, ValueError, RecursionError, IndexError, OSError):
                        pdf_error = ("malformed_pdf", "Invalid or corrupted PDF structure.")
            if pdf_error is not None:
                self._quarantine_and_raise(*pdf_error)
        elif self.kind == "image":
            img_error: tuple[str, str] | None = None
            prev_max = Image.MAX_IMAGE_PIXELS
            Image.MAX_IMAGE_PIXELS = 16_000_000
            try:
                with self.path.open("rb") as stream:
                    head = stream.read(12)
                    if self.mime == "image/png" and not head.startswith(b"\x89PNG\r\n\x1a\n"):
                        img_error = ("invalid_png_magic", "Invalid PNG signature.")
                    elif self.mime == "image/jpeg" and not head.startswith(b"\xff\xd8\xff"):
                        img_error = ("invalid_jpeg_magic", "Invalid JPEG signature.")
                    else:
                        stream.seek(0)
                        with Image.open(stream, formats=["JPEG", "PNG"]) as image:
                            if (
                                image.width * image.height > 16_000_000
                                or Image.MIME.get(image.format) != self.mime
                            ):
                                raise ValueError("Image dimension or format mismatch.")
                            image.verify()
                if img_error is None:
                    with Image.open(self.path, formats=["JPEG", "PNG"]) as image:
                        image.load()
            except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
                img_error = ("invalid_image", "Invalid or malformed image payload.")
            finally:
                Image.MAX_IMAGE_PIXELS = prev_max
            if img_error is not None:
                self._quarantine_and_raise(*img_error)
        elif self.ext == "zip":
            try:
                _validate_zip_file(self.path, self.size)
            except DomainValidationError as exc:
                self._quarantine_and_raise("invalid_zip", exc.detail)
        elif self.kind in {"text", "markdown"}:
            decoder = codecs.getincrementaldecoder("utf-8")()
            try:
                with self.path.open("rb") as stream:
                    first = True
                    while chunk := stream.read(BLOCK):
                        if re.search(rb"[\x00-\x08\x0b\x0c\x0e-\x1f]", chunk):
                            raise ValueError("Binary control characters found in UTF-8 text document.")
                        if first and chunk.startswith(_FORBIDDEN_TEXT_SIGNATURES):
                            raise ValueError("Binary signature disguised as plain text/markdown.")
                        first = False
                        decoder.decode(chunk)
                    decoder.decode(b"", final=True)
            except (UnicodeDecodeError, ValueError):
                self._quarantine_and_raise("invalid_text_or_polyglot", "Invalid UTF-8 text or disguised binary.")
        else:
            self._quarantine_and_raise(
                "unsupported_file_validation",
                "Unsupported file format for content validation.",
            )

    def close(self) -> None:
        try:
            if self.file is not None:
                try:
                    self.file.close()
                except OSError:
                    pass
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass
            if self.factory is not None and self.reservation_id is not None:
                try:
                    self.store.release_upload_reservation(
                        self.factory,
                        self.reservation_id,
                        status="released",
                    )
                except Exception:
                    security_logger.warning("upload_reservation_release_failed")
        finally:
            self.lock.release()
