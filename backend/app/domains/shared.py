from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, time as dt_time, timedelta, timezone
import hashlib
import json
import re
from typing import Any, Callable, Iterable, TypeVar
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import AppSecuritySettings
from app.core.exceptions import (
    DomainConflictError,
    DomainValidationError,
    EntityNotFoundError,
    PreconditionRequiredError,
    VersionConflictError,
)
from app.models.workspace import ActivityRecord, ApiIdempotencyKey, VALID_ENTITY_TYPES, WorkspaceEntity

T = TypeVar("T")

DEFAULT_TIMEZONE = "Asia/Kolkata"

BLOCKED_URL_SCHEMES: tuple[str, ...] = (
    "javascript:",
    "data:",
    "vbscript:",
    "file:",
    "about:",
)

TRACKING_QUERY_PARAMS: frozenset[str] = frozenset(
    {
        "utm_source",
        "utm_medium",
        "utm_campaign",
        "utm_term",
        "utm_content",
        "utm_id",
        "fbclid",
        "gclid",
        "mc_cid",
        "mc_eid",
        "igshid",
    }
)

_BARE_DOMAIN_RE = re.compile(r"^[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}(/.*)?$")
_DATE_ONLY_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})$")
_TIME_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"'`)\]]+", re.IGNORECASE)


@dataclass(frozen=True)
class ValidatedUrlResult:
    valid: bool
    url: str | None = None
    normalized_url: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class PlatformDetectionResult:
    platform: str
    content_type: str
    suggested_title: str


def normalize_url_for_dedupe(raw_url: str) -> str:
    parsed = urlparse(raw_url)
    scheme = (parsed.scheme or "https").lower()
    host = (parsed.hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]

    port = parsed.port
    if (scheme == "http" and port == 80) or (scheme == "https" and port == 443):
        port = None
    netloc = f"{host}:{port}" if port else host

    path = parsed.path or "/"
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)

    # Collapse youtu.be/<id> into youtube.com/watch?v=<id>
    if host == "youtu.be":
        vid = path.strip("/").split("/")[0]
        if vid:
            netloc = "youtube.com"
            path = "/watch"
            filtered = [(k, v) for k, v in query_pairs if k != "si" and k != "v" and k not in TRACKING_QUERY_PARAMS]
            query_pairs = [("v", vid), *filtered]

    if len(path) > 1 and path.endswith("/"):
        path = path.rstrip("/")

    cleaned_query: list[tuple[str, str]] = []
    for k, v in query_pairs:
        kl = k.lower()
        if kl in TRACKING_QUERY_PARAMS:
            continue
        if kl == "si" and "youtube.com" in host:
            continue
        cleaned_query.append((k, v))
    cleaned_query.sort(key=lambda pair: (pair[0], pair[1]))

    fragment = parsed.fragment if parsed.fragment.startswith("/") else ""
    normalized_path = "" if path == "/" else path
    return urlunparse((scheme, netloc, normalized_path, "", urlencode(cleaned_query), fragment))


def validate_safe_url(raw_input: str) -> ValidatedUrlResult:
    trimmed = (raw_input or "").strip()
    if not trimmed:
        return ValidatedUrlResult(valid=False, error="URL cannot be empty.")

    lowered = trimmed.lower()
    if any(lowered.startswith(scheme) for scheme in BLOCKED_URL_SCHEMES):
        return ValidatedUrlResult(
            valid=False,
            error="Unsafe URL scheme detected. Only HTTP and HTTPS links are supported.",
        )

    candidate = f"https://{trimmed}" if _BARE_DOMAIN_RE.match(trimmed) else trimmed
    try:
        parsed = urlparse(candidate)
    except ValueError:
        return ValidatedUrlResult(valid=False, error="Please enter a valid web URL (https://...).")

    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        return ValidatedUrlResult(valid=False, error="Only http:// and https:// URLs are supported.")

    host = (parsed.hostname or "").lower()
    if not host or ("." not in host and host != "localhost"):
        return ValidatedUrlResult(valid=False, error="URL must include a valid domain name.")

    canonical_url = urlunparse(
        (
            scheme,
            parsed.netloc.lower() if parsed.netloc else host,
            parsed.path or "/",
            parsed.params,
            parsed.query,
            parsed.fragment,
        )
    )
    return ValidatedUrlResult(
        valid=True,
        url=canonical_url,
        normalized_url=normalize_url_for_dedupe(canonical_url),
    )


def detect_platform_and_type(raw_url: str) -> PlatformDetectionResult:
    parsed = urlparse(raw_url)
    host = (parsed.hostname or "").lower().removeprefix("www.")
    path = parsed.path or "/"
    path_lower = path.lower()
    segments = [seg for seg in path.split("/") if seg]

    if host in {"youtube.com", "m.youtube.com", "youtu.be"}:
        return PlatformDetectionResult("youtube", "youtube", "YouTube Video")
    if host == "linkedin.com" or host.endswith(".linkedin.com"):
        return PlatformDetectionResult("linkedin", "linkedin", "LinkedIn Resource")
    if host == "github.com" or host.endswith(".github.io"):
        title = "/".join(segments[:2]) if len(segments) >= 2 else (segments[0] if segments else "GitHub Repository")
        return PlatformDetectionResult("github", "github", title)
    if host == "arxiv.org":
        return PlatformDetectionResult(
            "arxiv",
            "paper",
            f"arXiv {segments[-1]}" if segments else "arXiv Paper",
        )
    if host == "medium.com" or host.endswith(".medium.com"):
        return PlatformDetectionResult("medium", "blog", "Medium Article")
    if host == "substack.com" or host.endswith(".substack.com"):
        return PlatformDetectionResult("substack", "blog", "Substack Essay")
    if path_lower.endswith(".pdf"):
        return PlatformDetectionResult("web", "pdf", segments[-1] if segments else host)
    if host.startswith("docs.") or host.startswith("developer.") or "/docs" in path_lower:
        return PlatformDetectionResult("docs", "documentation", f"{host} Documentation")
    return PlatformDetectionResult("web", "website", host or "Saved Link")


def extract_urls_from_text(text_input: str) -> list[str]:
    seen: set[str] = set()
    urls: list[str] = []
    for match in _URL_IN_TEXT_RE.findall(text_input or ""):
        cleaned = match.rstrip(".,;!?")
        res = validate_safe_url(cleaned)
        if res.valid and res.url and res.url not in seen:
            seen.add(res.url)
            urls.append(res.url)
    return urls


def get_today_date_key(tz_name: str | None = DEFAULT_TIMEZONE, now: datetime | None = None) -> str:
    ref = now or datetime.now(timezone.utc)
    try:
        tz = ZoneInfo(tz_name or DEFAULT_TIMEZONE)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo(DEFAULT_TIMEZONE)
    return ref.astimezone(tz).date().isoformat()


def parse_date_only(value: str | date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    raw = str(value).strip()
    m = _DATE_ONLY_RE.match(raw)
    if not m:
        raise DomainValidationError(f"Invalid date format {value!r}; expected YYYY-MM-DD.")
    year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
    try:
        return date(year, month, day)
    except ValueError as exc:
        raise DomainValidationError(f"Invalid calendar date {value!r}.") from exc


def parse_hhmm_time(value: str | dt_time | None) -> dt_time | None:
    if value is None:
        return None
    if isinstance(value, dt_time):
        return value
    raw = str(value).strip()
    m = _TIME_HHMM_RE.match(raw)
    if not m:
        raise DomainValidationError(f"Invalid time format {value!r}; expected HH:MM (24-hour).")
    return dt_time(hour=int(m.group(1)), minute=int(m.group(2)))


def format_hhmm_time(value: dt_time | None) -> str | None:
    if value is None:
        return None
    return value.strftime("%H:%M")


def require_date_only(value: str | date, field_name: str = "date") -> date:
    """Parse a required calendar date without leaving Optional types for mypy."""
    parsed = parse_date_only(value)
    if parsed is None:
        raise DomainValidationError(f"A valid {field_name} (YYYY-MM-DD) is required.")
    return parsed


def add_days_to_date_key(date_key: str | date, delta_days: int) -> str:
    d = require_date_only(date_key)
    return (d + timedelta(days=delta_days)).isoformat()


def add_months_to_date_key(date_key: str | date, delta_months: int) -> str:
    d = require_date_only(date_key)
    total_months = (d.year * 12 + (d.month - 1)) + delta_months
    target_year = total_months // 12
    target_month = (total_months % 12) + 1
    max_day = monthrange(target_year, target_month)[1]
    return date(target_year, target_month, min(d.day, max_day)).isoformat()


def compare_date_keys(a: str | date, b: str | date) -> int:
    da = a.isoformat() if isinstance(a, date) else a
    db_v = b.isoformat() if isinstance(b, date) else b
    if da < db_v:
        return -1
    if da > db_v:
        return 1
    return 0


def register_workspace_entity(
    db: Session,
    *,
    entity_type: str,
    entity_id: uuid.UUID | None = None,
) -> uuid.UUID:
    if entity_type not in VALID_ENTITY_TYPES:
        raise DomainValidationError(f"Unsupported entity type {entity_type!r}.")
    uid = entity_id or uuid.uuid4()
    db.add(WorkspaceEntity(id=uid, entity_type=entity_type))
    db.flush()
    return uid


def verify_registry_entity(
    db: Session,
    *,
    entity_id: uuid.UUID,
    expected_type: str | None = None,
) -> WorkspaceEntity:
    row = db.scalar(select(WorkspaceEntity).where(WorkspaceEntity.id == entity_id))
    if row is None:
        raise DomainValidationError(f"Referenced entity {entity_id} does not exist.")
    if expected_type is not None and row.entity_type != expected_type:
        raise DomainValidationError(
            f"Referenced entity {entity_id} has type '{row.entity_type}', expected '{expected_type}'."
        )
    return row


def purge_workspace_entity(
    db: Session,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
) -> None:
    res = db.execute(
        delete(WorkspaceEntity).where(
            WorkspaceEntity.id == entity_id,
            WorkspaceEntity.entity_type == entity_type,
        )
    )
    if (res.rowcount or 0) == 0:
        raise EntityNotFoundError(f"{entity_type.replace('_', ' ').title()} record not found.")


def acquire_domain_lock(db: Session, lock_key: str) -> None:
    db.execute(
        text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
        {"key": f"siriusos:{lock_key}"},
    )


def check_version_precondition(
    *,
    current_version: int,
    expected_version: int | None = None,
    if_match_version: int | None = None,
    required: bool = True,
) -> int:
    if (
        if_match_version is not None
        and expected_version is not None
        and if_match_version != expected_version
    ):
        raise DomainValidationError(
            "Conflicting optimistic concurrency preconditions: If-Match header and expectedVersion do not match."
        )
    if required and if_match_version is None and expected_version is None:
        raise PreconditionRequiredError(current_version=current_version)
    if if_match_version is not None and current_version != if_match_version:
        raise VersionConflictError(
            f"If-Match precondition failed: expected version {if_match_version}, current version is {current_version}.",
            current_version=current_version,
            via_if_match=True,
        )
    if expected_version is not None and current_version != expected_version:
        raise VersionConflictError(
            f"Optimistic concurrency conflict: expected version {expected_version}, current version is {current_version}.",
            current_version=current_version,
            via_if_match=False,
        )
    return current_version


def ensure_version_bumped(db: Session, row: Any, *, baseline_version: int) -> None:
    """
    Ensure PostgreSQL's BEFORE UPDATE trigger increments row.version and updated_at once
    when only child tables/relations changed in the active transaction.
    """
    db.flush()
    db.refresh(row)
    if getattr(row, "version", baseline_version) <= baseline_version:
        row.updated_at = datetime.now(timezone.utc)
        db.flush()
        db.refresh(row)


def record_activity(
    db: Session,
    *,
    action: str,
    entity_type: str,
    entity_id: uuid.UUID | str,
    entity_title: str,
    details: str | None = None,
) -> ActivityRecord:
    rec = ActivityRecord(
        action=action.strip(),
        entity_type=entity_type,
        entity_id=str(entity_id),
        entity_title=(entity_title.strip() or entity_type)[:300],
        details=details[:500] if details else None,
        occurred_at=datetime.now(timezone.utc),
    )
    db.add(rec)
    return rec


def dedupe_uuids(items: Iterable[uuid.UUID] | None) -> list[uuid.UUID]:
    if not items:
        return []
    seen: set[uuid.UUID] = set()
    out: list[uuid.UUID] = []
    for item in items:
        if item not in seen:
            seen.add(item)
            out.append(item)
    return out


def compute_request_digest(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def run_idempotent(
    db: Session,
    *,
    scope_key: str,
    idempotency_key: str | None,
    payload: Any,
    settings: AppSecuritySettings,
    work_fn: Callable[[Session], tuple[dict[str, Any], int]],
) -> tuple[dict[str, Any], int, bool]:
    """
    Execute an operation atomically inside the active DB transaction, honoring
    Idempotency-Key deduplication and payload-conflict detection when provided.
    Returns (response_dict, status_code, replayed).
    """
    if not idempotency_key:
        body, status_code = work_fn(db)
        return body, status_code, False

    clean_key = idempotency_key.strip()
    if not clean_key or len(clean_key) > 255:
        raise DomainValidationError("Idempotency-Key must be between 1 and 255 characters.")

    acquire_domain_lock(db, f"idemp:{scope_key}:{clean_key}")
    now = datetime.now(timezone.utc)
    req_hash = compute_request_digest(payload)

    existing = db.scalar(
        select(ApiIdempotencyKey).where(
            ApiIdempotencyKey.scope_key == scope_key,
            ApiIdempotencyKey.idempotency_key == clean_key,
        )
    )
    if existing is not None:
        if existing.expires_at > now:
            if existing.request_hash != req_hash:
                raise DomainConflictError(
                    "Idempotency-Key has already been used with a different request payload."
                )
            return existing.response_body, existing.response_status, True
        db.delete(existing)
        db.flush()

    body, status_code = work_fn(db)
    expires_at = now + timedelta(hours=settings.idempotency_ttl_hours)
    db.add(
        ApiIdempotencyKey(
            scope_key=scope_key,
            idempotency_key=clean_key,
            request_hash=req_hash,
            response_status=status_code,
            response_body=body,
            created_at=now,
            expires_at=expires_at,
        )
    )
    return body, status_code, False


def clamp_pct(value: float | int | None) -> int:
    if value is None:
        return 0
    return max(0, min(100, int(round(float(value)))))


def map_integrity_error(exc: IntegrityError, *, default_detail: str = "Database constraint violation.") -> Exception:
    orig_msg = str(getattr(exc, "orig", exc))
    lowered = orig_msg.lower()
    if "uq_resources_active_normalized_url" in lowered:
        return DomainConflictError("An active resource with this normalized URL already exists.")
    if "uq_tags_canonical_name" in lowered:
        return DomainConflictError("A tag with this name already exists.")
    if "uq_db_prop_key" in lowered:
        return DomainConflictError("Property key already exists in this custom database.")
    if "uq_db_view_key" in lowered:
        return DomainConflictError("View key already exists in this custom database.")
    if "uq_pinned_items_entity" in lowered:
        return DomainConflictError("Entity is already pinned.")
    if "cycle detected" in lowered or "circular" in lowered:
        return DomainValidationError("Operation would create a prohibited hierarchy or dependency cycle.")
    if "foreign key" in lowered or "violates foreign key constraint" in lowered:
        return DomainValidationError("Referenced related record does not exist.")
    if "violates check constraint" in lowered:
        return DomainValidationError(default_detail)
    if "unique constraint" in lowered or "duplicate key" in lowered:
        return DomainConflictError("Duplicate record conflict.")
    return DomainValidationError(default_detail)
