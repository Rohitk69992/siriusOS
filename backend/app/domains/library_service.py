from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import DomainValidationError, EntityNotFoundError
from app.domains.relationships import fetch_tag_ids_map, sync_tag_links, validate_collection_active
from app.domains.shared import (
    check_version_precondition,
    ensure_version_bumped,
    map_integrity_error,
    record_activity,
)
from app.models.library import Attachment, AttachmentTag
from app.schemas.notes_library import (
    AttachmentMetadataUpdate,
    AttachmentRead,
    AttachmentStatsResponse,
)


def _hydrate_attachments(db: Session, rows: list[Attachment]) -> list[AttachmentRead]:
    if not rows:
        return []
    ids = [a.id for a in rows]
    tag_map = fetch_tag_ids_map(db, join_model=AttachmentTag, fk_column_name="attachment_id", entity_ids=ids)
    return [
        AttachmentRead(
            id=a.id,
            file_object_id=a.file_object_id,
            name=a.name,
            original_name=a.original_name,
            mime_type=a.mime_type,
            size_bytes=a.size_bytes,
            file_kind=a.file_kind,  # type: ignore[arg-type]
            content_hash=a.content_hash,
            collection_id=a.collection_id,
            tag_ids=tag_map.get(a.id, []),
            last_read_page=a.last_read_page,
            total_pages=a.total_pages,
            reading_progress_pct=float(a.reading_progress_pct) if a.reading_progress_pct is not None else None,
            extracted_text_snippet=a.extracted_text_snippet,
            favorite=a.favorite,
            last_opened_at=a.last_opened_at,
            version=a.version,
            archived_at=a.archived_at,
            deleted_at=a.deleted_at,
            created_at=a.created_at,
            updated_at=a.updated_at,
        )
        for a in rows
    ]


def list_attachments(
    db: Session,
    *,
    collection_id: uuid.UUID | None = None,
    tag_id: uuid.UUID | None = None,
    file_kind: str | None = None,
    favorite: bool | None = None,
    search: str | None = None,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AttachmentRead], int]:
    stmt = select(Attachment).where(Attachment.deleted_at.is_(None))
    if not include_archived:
        stmt = stmt.where(Attachment.archived_at.is_(None))
    if collection_id is not None:
        stmt = stmt.where(Attachment.collection_id == collection_id)
    if tag_id is not None:
        stmt = stmt.where(
            Attachment.id.in_(select(AttachmentTag.attachment_id).where(AttachmentTag.tag_id == tag_id))
        )
    if file_kind and file_kind != "all":
        stmt = stmt.where(Attachment.file_kind == file_kind)
    if favorite is not None:
        stmt = stmt.where(Attachment.favorite.is_(favorite))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Attachment.name.ilike(pat),
                Attachment.original_name.ilike(pat),
                Attachment.extracted_text_snippet.ilike(pat),
            )
        )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(Attachment.updated_at.desc(), Attachment.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return _hydrate_attachments(db, rows), int(total)


def get_attachment(db: Session, attachment_id: uuid.UUID) -> AttachmentRead:
    row = db.scalar(
        select(Attachment).where(Attachment.id == attachment_id, Attachment.deleted_at.is_(None))
    )
    if row is None:
        raise EntityNotFoundError("Attachment metadata record not found.")
    return _hydrate_attachments(db, [row])[0]


def update_attachment_metadata(
    db: Session,
    attachment_id: uuid.UUID,
    payload: AttachmentMetadataUpdate,
    *,
    if_match_version: int | None = None,
) -> AttachmentRead:
    row = db.scalar(
        select(Attachment).where(Attachment.id == attachment_id, Attachment.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Attachment metadata record not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise DomainValidationError("Attachment display name cannot be empty.")
        row.name = clean_name
    if "collection_id" in fields:
        validate_collection_active(db, payload.collection_id)
        row.collection_id = payload.collection_id
    if "last_read_page" in fields:
        row.last_read_page = payload.last_read_page
    if "total_pages" in fields:
        row.total_pages = payload.total_pages
    if row.last_read_page is not None and row.total_pages is not None and row.last_read_page > row.total_pages:
        raise DomainValidationError("lastReadPage cannot exceed totalPages.")

    if "reading_progress_pct" in fields:
        row.reading_progress_pct = (
            Decimal(str(round(payload.reading_progress_pct, 2)))
            if payload.reading_progress_pct is not None
            else None
        )
    elif ("last_read_page" in fields or "total_pages" in fields) and row.last_read_page and row.total_pages:
        pct = min(100.0, max(0.0, round((row.last_read_page / row.total_pages) * 100.0, 2)))
        row.reading_progress_pct = Decimal(str(pct))

    if "favorite" in fields and payload.favorite is not None:
        row.favorite = payload.favorite
    if "last_opened_at" in fields:
        row.last_opened_at = payload.last_opened_at
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    if "tag_ids" in fields and payload.tag_ids is not None:
        sync_tag_links(
            db,
            join_model=AttachmentTag,
            fk_column_name="attachment_id",
            entity_id=row.id,
            tag_ids=payload.tag_ids,
        )

    ensure_version_bumped(db, row, baseline_version=baseline_version)
    return _hydrate_attachments(db, [row])[0]


def soft_delete_attachment(
    db: Session,
    attachment_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> AttachmentRead:
    row = db.scalar(
        select(Attachment).where(Attachment.id == attachment_id, Attachment.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Attachment metadata record not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    row.deleted_at = datetime.now(timezone.utc)
    record_activity(db, action="Moved file to Trash", entity_type="attachment", entity_id=row.id, entity_title=row.name)
    db.flush()
    db.refresh(row)
    return _hydrate_attachments(db, [row])[0]


def get_attachment_stats(db: Session) -> AttachmentStatsResponse:
    active_count = db.scalar(
        select(func.count()).select_from(Attachment).where(Attachment.deleted_at.is_(None), Attachment.archived_at.is_(None))
    ) or 0
    archived_count = db.scalar(
        select(func.count()).select_from(Attachment).where(Attachment.deleted_at.is_(None), Attachment.archived_at.is_not(None))
    ) or 0
    trashed_count = db.scalar(
        select(func.count()).select_from(Attachment).where(Attachment.deleted_at.is_not(None))
    ) or 0
    total_bytes = db.scalar(
        select(func.coalesce(func.sum(Attachment.size_bytes), 0)).where(Attachment.deleted_at.is_(None))
    ) or 0
    kind_rows = db.execute(
        select(Attachment.file_kind, func.count())
        .where(Attachment.deleted_at.is_(None))
        .group_by(Attachment.file_kind)
    ).all()
    return AttachmentStatsResponse(
        total_active_files=int(active_count),
        total_archived_files=int(archived_count),
        total_trashed_files=int(trashed_count),
        total_size_bytes=int(total_bytes),
        counts_by_kind={str(k): int(v) for k, v in kind_rows},
    )
