from __future__ import annotations

import csv
from datetime import datetime, timezone
import html
import io
from typing import Any
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import AppSecuritySettings
from app.core.exceptions import DomainConflictError, DomainValidationError, EntityNotFoundError
from app.domains import (
    database_service,
    execution_service,
    knowledge_service,
    learning_service,
    library_service,
    notes_service,
    planning_service,
)
from app.domains.html_sanitizer import sanitize_rich_html, strip_html_to_text
from app.domains.shared import (
    acquire_domain_lock,
    check_version_precondition,
    detect_platform_and_type,
    get_today_date_key,
    normalize_url_for_dedupe,
    purge_workspace_entity,
    record_activity,
    register_workspace_entity,
    run_idempotent,
    validate_safe_url,
)
from app.domains.relationships import sync_tag_links, validate_collection_active
from app.domains.workspace_service import _to_activity_read, _to_saved_view_read, ensure_preferences_row
from app.models.databases import CustomDatabase
from app.models.execution import Project, Task
from app.models.knowledge import Collection, InboxItem, Resource, ResourceTag, Tag
from app.models.learning import LearningSession, LearningTopic, LearningTrack
from app.models.library import Attachment, FileObject
from app.models.notes import Note
from app.models.owner import Owner
from app.models.planning import CalendarEvent, FocusSession, Goal
from app.models.workspace import PinnedItem, ActivityRecord, SavedCustomView, WorkspaceImportLog
from app.schemas.knowledge import TagCreate
from app.schemas.workspace_lifecycle import (
    BatchResult, NoteBatch, ResourceBatch,
    BoundedSnapshotResponse,
    EmptyTrashResponse,
    MarkdownImportExecuteResponse,
    MarkdownImportPreviewItem,
    MarkdownImportRequest,
    PermanentDeleteResponse,
    ResourceImportExecuteRequest,
    ResourceImportExecuteResponse,
    ResourceImportPreviewRequest,
    ResourceImportPreviewResponse,
    ResourceImportRowRead,
    RestoreEntityResponse,
    TrashEntryRead,
    WorkspaceMetaResponse,
)

SOFT_DELETABLE_MODELS: dict[str, tuple[type[Any], str]] = {
    "resource": (Resource, "title"),
    "note": (Note, "title"),
    "task": (Task, "title"),
    "project": (Project, "name"),
    "collection": (Collection, "name"),
    "attachment": (Attachment, "name"),
    "inbox": (InboxItem, "title"),
    "goal": (Goal, "title"),
    "database": (CustomDatabase, "name"),
    "calendar_event": (CalendarEvent, "title"),
    "learning_track": (LearningTrack, "name"),
}


# ---------------------------------------------------------------------------
# Trash, Restoration & Safe Non-Binary Permanent Deletion
# ---------------------------------------------------------------------------
def list_trash(
    db: Session,
    *,
    entity_type: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[TrashEntryRead], int]:
    if entity_type is not None and entity_type not in SOFT_DELETABLE_MODELS:
        raise DomainValidationError(f"Unsupported trashed entityType {entity_type!r}.")

    entries: list[TrashEntryRead] = []
    for et, (model_cls, title_attr) in SOFT_DELETABLE_MODELS.items():
        if entity_type is not None and et != entity_type:
            continue
        title_col = getattr(model_cls, title_attr)
        rows = db.execute(
            select(model_cls.id, title_col, model_cls.deleted_at, model_cls.version).where(model_cls.deleted_at.is_not(None))
        ).all()
        for eid, tval, del_at, version in rows:
            if del_at is None:
                continue
            entries.append(
                TrashEntryRead(
                    entity_type=et,
                    id=eid,
                    title=str(tval or et),
                    deleted_at=del_at,
                    version=version,
                    purge_supported=(et != "attachment" or db.get(Attachment, eid).file_object_id is not None),
                )
            )
    entries.sort(key=lambda e: e.deleted_at, reverse=True)
    return entries[offset : offset + limit], len(entries)


def check_attachment(row, version):
    if not row.file_object_id:
        raise DomainConflictError("Unmanaged attachment.")
    check_version_precondition(current_version=row.version, if_match_version=version)


def restore_entity(
    db: Session,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    version: int | None = None,
    storage: Any = None,
    session_factory: Any = None,
) -> RestoreEntityResponse:
    spec = SOFT_DELETABLE_MODELS.get(entity_type)
    if spec is None:
        raise DomainValidationError(f"Unsupported entityType {entity_type!r} for Trash restore.")
    model_cls, title_attr = spec

    row = db.scalar(
        select(model_cls)
        .where(model_cls.id == entity_id)
        .with_for_update()
    )
    if row is None:
        raise EntityNotFoundError(f"Trashed {entity_type.replace('_', ' ')} not found.")
    if row.deleted_at is None:
        raise DomainConflictError(
            f'{entity_type.replace("_", " ").title()} is already active.',
            code="already_restored",
        )

    if entity_type == "attachment":
        check_attachment(row, version)
        if storage is not None:
            from app.domains.storage import Unavailable

            obj = db.get(FileObject, row.file_object_id) if row.file_object_id else None
            if obj is None or obj.upload_status != "ready":
                raise Unavailable("Stored binary object unavailable; cannot restore broken attachment.")
            with storage.verified(obj, factory=session_factory):
                pass
    else:
        check_version_precondition(current_version=row.version, if_match_version=version)
    adjusted: list[str] = []

    if entity_type == "resource":
        acquire_domain_lock(db, "resource:urls")
        dup = db.execute(
            select(Resource.id, Resource.title).where(
                Resource.normalized_url == row.normalized_url,
                Resource.deleted_at.is_(None),
                Resource.id != row.id,
            )
        ).first()
        if dup is not None:
            raise DomainConflictError(
                f'Cannot restore resource because active resource "{dup.title}" already owns this normalized URL.',
                code="restore_url_conflict",
            )
        if row.collection_id is not None:
            col_active = db.scalar(
                select(Collection.id).where(Collection.id == row.collection_id, Collection.deleted_at.is_(None))
            )
            if col_active is None:
                row.collection_id = None
                adjusted.append("collectionId")

    elif entity_type in {"attachment", "inbox"} and row.collection_id is not None:
        col_active = db.scalar(
            select(Collection.id).where(Collection.id == row.collection_id, Collection.deleted_at.is_(None))
        )
        if col_active is None:
            row.collection_id = None
            adjusted.append("collectionId")

    elif entity_type == "collection" and row.parent_id is not None:
        parent_active = db.scalar(
            select(Collection.id).where(Collection.id == row.parent_id, Collection.deleted_at.is_(None))
        )
        if parent_active is None:
            row.parent_id = None
            adjusted.append("parentId")

    elif entity_type == "note":
        if row.parent_id is not None:
            parent_active = db.scalar(select(Note.id).where(Note.id == row.parent_id, Note.deleted_at.is_(None)))
            if parent_active is None:
                row.parent_id = None
                adjusted.append("parentId")
        if row.collection_id is not None:
            col_active = db.scalar(
                select(Collection.id).where(Collection.id == row.collection_id, Collection.deleted_at.is_(None))
            )
            if col_active is None:
                row.collection_id = None
                adjusted.append("collectionId")

    elif entity_type == "goal" and row.parent_goal_id is not None:
        parent_active = db.scalar(
            select(Goal.id).where(Goal.id == row.parent_goal_id, Goal.deleted_at.is_(None))
        )
        if parent_active is None:
            row.parent_goal_id = None
            adjusted.append("parentGoalId")

    elif entity_type == "task":
        if row.project_id is not None:
            proj_active = db.scalar(
                select(Project.id).where(Project.id == row.project_id, Project.deleted_at.is_(None))
            )
            if proj_active is None:
                row.project_id = None
                adjusted.append("projectId")
        if row.goal_id is not None:
            goal_active = db.scalar(
                select(Goal.id).where(Goal.id == row.goal_id, Goal.deleted_at.is_(None))
            )
            if goal_active is None:
                row.goal_id = None
                adjusted.append("goalId")
        if row.learning_topic_id is not None:
            topic_active = db.scalar(
                select(LearningTopic.id)
                .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
                .where(LearningTopic.id == row.learning_topic_id, LearningTrack.deleted_at.is_(None))
            )
            if topic_active is None:
                row.learning_topic_id = None
                adjusted.append("learningTopicId")

    row.deleted_at = None
    title_val = str(getattr(row, title_attr, entity_type))
    record_activity(
        db,
        action=f"Restored {entity_type.replace('_', ' ')} from Trash",
        entity_type=entity_type,
        entity_id=entity_id,
        entity_title=title_val,
    )
    db.flush()
    return RestoreEntityResponse(entity_type=entity_type, id=entity_id, restored=True, adjusted_fields=adjusted)


def _purge_single_trashed_entity(db: Session, *, entity_type: str, entity_id: uuid.UUID) -> None:
    if entity_type == "learning_track":
        topic_ids = list(
            db.scalars(select(LearningTopic.id).where(LearningTopic.track_id == entity_id)).all()
        )
        for tid in topic_ids:
            purge_workspace_entity(db, entity_type="learning_topic", entity_id=tid)
        db.flush()
    purge_workspace_entity(db, entity_type=entity_type, entity_id=entity_id)


def permanently_delete_entity(
    db: Session,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    version: int | None = None,
    out_pending_deletions: list[uuid.UUID] | None = None,
) -> PermanentDeleteResponse:
    spec = SOFT_DELETABLE_MODELS.get(entity_type)
    if spec is None:
        raise DomainValidationError(f"Unsupported entityType {entity_type!r} for permanent deletion.")
    if entity_type == "attachment":
        from app.domains.storage import LOCK

        acquire_domain_lock(db, LOCK)

    model_cls, title_attr = spec
    row = db.scalar(select(model_cls).where(model_cls.id == entity_id).with_for_update())
    if row is None:
        raise EntityNotFoundError(f"{entity_type.replace('_', ' ').title()} record not found.")
    if row.deleted_at is None:
        raise DomainConflictError(
            "Only items currently in Trash can be permanently deleted.",
            code="not_in_trash",
        )

    obj: FileObject | None = None
    if entity_type == "attachment":
        obj = db.get(FileObject, row.file_object_id) if row.file_object_id else None
        if not obj or obj.storage_key != f"objects/{obj.content_hash[:2]}/{obj.content_hash[2:4]}/{obj.content_hash}":
            raise DomainConflictError("Unmanaged attachment.")
        check_attachment(row, version)
    else:
        check_version_precondition(current_version=row.version, if_match_version=version)
    title_val = str(getattr(row, title_attr, entity_type))
    _purge_single_trashed_entity(db, entity_type=entity_type, entity_id=entity_id)
    if entity_type == "attachment" and obj is not None:
        db.flush()
        if not db.scalar(select(Attachment.id).where(Attachment.file_object_id == obj.id).limit(1)):
            obj.upload_status = "pending_deletion"
            obj.orphaned_at = datetime.now(timezone.utc)
            if out_pending_deletions is not None:
                out_pending_deletions.append(obj.id)
    record_activity(
        db,
        action=f"Permanently deleted {entity_type.replace('_', ' ')}",
        entity_type=entity_type,
        entity_id=entity_id,
        entity_title=title_val,
    )
    db.flush()
    return PermanentDeleteResponse(entity_type=entity_type, id=entity_id, permanently_deleted=True)


def empty_trash(db: Session) -> EmptyTrashResponse:
    deleted_by_type: dict[str, int] = {}
    total_deleted = 0

    order = (
        "inbox",
        "calendar_event",
        "task",
        "note",
        "resource",
        "project",
        "goal",
        "learning_track",
        "database",
        "collection",
    )
    for et in order:
        model_cls, _ = SOFT_DELETABLE_MODELS[et]
        ids = list(
            db.scalars(
                select(model_cls.id).where(model_cls.deleted_at.is_not(None)).with_for_update()
            ).all()
        )
        if ids:
            deleted_by_type[et] = len(ids)
            total_deleted += len(ids)
            for eid in ids:
                _purge_single_trashed_entity(db, entity_type=et, entity_id=eid)

    skipped_attachments = db.scalar(
        select(func.count()).select_from(Attachment).where(Attachment.deleted_at.is_not(None))
    ) or 0

    if total_deleted > 0:
        record_activity(
            db,
            action="Emptied non-binary Trash",
            entity_type="collection",
            entity_id="trash",
            entity_title="Trash cleanup",
            details=f"Deleted {total_deleted} item(s); skipped {int(skipped_attachments)} attachment(s)",
        )
    db.flush()
    notice = (
        f"Skipped {int(skipped_attachments)} trashed attachment(s): purge each attachment separately with If-Match."
        if skipped_attachments
        else None
    )
    return EmptyTrashResponse(
        deleted_count=total_deleted,
        deleted_by_type=deleted_by_type,
        skipped_attachments_count=int(skipped_attachments),
        deferred_notice=notice,
    )


# ---------------------------------------------------------------------------
# Imports & Exports (No Fake Scraping; Strict Sanitization & CSV Injection Guard)
# ---------------------------------------------------------------------------
def _parse_csv_lines(raw_text: str) -> list[list[str]]:
    reader = csv.reader(io.StringIO(raw_text))
    return [list(r) for r in reader]


def _parse_resource_import_rows(
    db: Session, *, mode: str, raw_text: str
) -> list[ResourceImportRowRead]:
    existing_map = {
        norm: str(rid)
        for rid, norm in db.execute(
            select(Resource.id, Resource.normalized_url).where(Resource.deleted_at.is_(None))
        ).all()
    }
    seen_batch: set[str] = set()
    rows: list[ResourceImportRowRead] = []

    if mode == "urls":
        for line in raw_text.splitlines():
            trimmed = line.strip()
            if not trimmed or trimmed.startswith("#"):
                continue
            val = validate_safe_url(trimmed)
            if not val.valid or not val.url or not val.normalized_url:
                rows.append(
                    ResourceImportRowRead(
                        title=trimmed[:200],
                        url=trimmed,
                        normalized_url="",
                        platform="web",
                        content_type="website",
                        description="",
                        tags=[],
                        error=val.error or "Invalid URL",
                    )
                )
                continue
            det = detect_platform_and_type(val.url)
            dup = existing_map.get(val.normalized_url) or (
                "batch-duplicate" if val.normalized_url in seen_batch else None
            )
            seen_batch.add(val.normalized_url)
            rows.append(
                ResourceImportRowRead(
                    title=det.suggested_title,
                    url=val.url,
                    normalized_url=val.normalized_url,
                    platform=det.platform,
                    content_type=det.content_type,
                    description="",
                    tags=[],
                    duplicate_of_existing_id=dup,
                )
            )
        return rows

    lines = _parse_csv_lines(raw_text)
    if not lines:
        return []
    header = [c.strip().lower() for c in lines[0]]
    url_col = next((i for i, h in enumerate(header) if h in {"url", "link", "href"}), -1)
    if url_col < 0:
        url_col = 0
    title_col = next((i for i, h in enumerate(header) if h in {"title", "name"}), -1)
    desc_col = next((i for i, h in enumerate(header) if h in {"description", "notes"}), -1)
    tags_col = next((i for i, h in enumerate(header) if "tag" in h), -1)
    has_header = any(h in {"url", "link", "href", "title", "name"} for h in header)
    start_idx = 1 if has_header else 0

    for cells in lines[start_idx:]:
        if url_col >= len(cells):
            continue
        raw_url = cells[url_col].strip()
        if not raw_url:
            continue
        val = validate_safe_url(raw_url)
        if not val.valid or not val.url or not val.normalized_url:
            t_fallback = (cells[title_col].strip() if 0 <= title_col < len(cells) else "") or raw_url
            rows.append(
                ResourceImportRowRead(
                    title=t_fallback[:200],
                    url=raw_url,
                    normalized_url="",
                    platform="web",
                    content_type="website",
                    description="",
                    tags=[],
                    error=val.error or "Invalid URL",
                )
            )
            continue
        det = detect_platform_and_type(val.url)
        title = (cells[title_col].strip() if 0 <= title_col < len(cells) else "") or det.suggested_title
        desc = cells[desc_col].strip() if 0 <= desc_col < len(cells) else ""
        tags_raw = cells[tags_col] if 0 <= tags_col < len(cells) else ""
        tags = [t.strip() for t in tags_raw.replace(",", ";").split(";") if t.strip()]
        dup = existing_map.get(val.normalized_url) or (
            "batch-duplicate" if val.normalized_url in seen_batch else None
        )
        seen_batch.add(val.normalized_url)
        rows.append(
            ResourceImportRowRead(
                title=title[:400],
                url=val.url,
                normalized_url=val.normalized_url,
                platform=det.platform,
                content_type=det.content_type,
                description=desc[:20_000],
                tags=tags[:25],
                duplicate_of_existing_id=dup,
            )
        )
    return rows


def preview_resource_import(
    db: Session, payload: ResourceImportPreviewRequest
) -> ResourceImportPreviewResponse:
    rows = _parse_resource_import_rows(db, mode=payload.mode, raw_text=payload.raw_text)
    invalid_cnt = sum(1 for r in rows if r.error is not None)
    dup_cnt = sum(1 for r in rows if r.error is None and r.duplicate_of_existing_id is not None)
    valid_cnt = len(rows) - invalid_cnt - dup_cnt
    return ResourceImportPreviewResponse(
        mode=payload.mode,
        total_parsed=len(rows),
        valid_count=valid_cnt,
        duplicate_count=dup_cnt,
        invalid_count=invalid_cnt,
        rows=rows,
    )


def _ensure_tag_id(db: Session, name: str) -> uuid.UUID:
    tag_dto, _ = knowledge_service.create_or_get_tag(db, TagCreate(name=name))
    return tag_dto.id


def import_batch(db: Session, batch: ResourceBatch | NoteBatch, key: str | None, settings: AppSecuritySettings):
    if not key:
        raise DomainValidationError("Idempotency-Key required for batch import.")

    def work(tx: Session):
        created = []
        skipped = []
        if isinstance(batch, ResourceBatch):
            acquire_domain_lock(tx, "resource:urls")
            for index, resource in enumerate(batch.items):
                url = validate_safe_url(resource.url)
                if not url.valid or not url.normalized_url:
                    raise DomainValidationError(f"Invalid URL in row {index + 1}.")
                if tx.scalar(select(Resource.id).where(
                    Resource.normalized_url == url.normalized_url, Resource.deleted_at.is_(None)
                )) is not None:
                    skipped.append(index)
                    continue
                row, _, _ = knowledge_service.create_resource(tx, resource, settings=settings)
                created.append(row["id"])
        else:
            for note in batch.items:
                created.append(notes_service.create_note(tx, note).id)
        result = BatchResult(imported=len(created), skipped_duplicates=len(skipped),
                             skipped_indexes=skipped, created_ids=created)
        return result.model_dump(mode="json", by_alias=True), 201

    return run_idempotent(db, scope_key="POST:/api/v1/imports/batch", idempotency_key=key,
                          payload=batch.model_dump(mode="json"), settings=settings, work_fn=work)


def execute_resource_import(
    db: Session,
    payload: ResourceImportExecuteRequest,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        acquire_domain_lock(tx, "resource:urls")
        validate_collection_active(tx, payload.collection_id)
        rows = _parse_resource_import_rows(tx, mode=payload.mode, raw_text=payload.raw_text)

        created_ids: list[uuid.UUID] = []
        skipped_count = 0
        invalid_count = 0

        for r in rows:
            if r.error is not None:
                invalid_count += 1
                continue
            if r.duplicate_of_existing_id is not None:
                if payload.skip_duplicates:
                    skipped_count += 1
                    continue
                raise DomainConflictError(f'Duplicate resource URL detected: "{r.url}".')

            uid = register_workspace_entity(tx, entity_type="resource")
            res_obj = Resource(
                id=uid,
                entity_type="resource",
                title=r.title,
                url=r.url,
                normalized_url=r.normalized_url,
                content_type=r.content_type,
                source_platform=r.platform,
                description=r.description,
                reason_for_saving="Imported into Knowledge Vault",
                collection_id=payload.collection_id,
                priority="medium",
                status="unread",
            )
            tx.add(res_obj)
            tx.flush()
            if r.tags:
                tids = [_ensure_tag_id(tx, tname) for tname in r.tags if tname.strip()]
                sync_tag_links(
                    tx,
                    join_model=ResourceTag,
                    fk_column_name="resource_id",
                    entity_id=res_obj.id,
                    tag_ids=tids,
                )
            created_ids.append(res_obj.id)

        log_row = WorkspaceImportLog(
            source_format="csv" if payload.mode == "csv" else "url_list",
            source_name=payload.source_name,
            imported_count=len(created_ids),
            skipped_count=skipped_count + invalid_count,
            notes=f"Invalid rows: {invalid_count}",
        )
        tx.add(log_row)
        tx.flush()
        record_activity(
            tx,
            action=f"Imported {len(created_ids)} resource(s)",
            entity_type="resource",
            entity_id=created_ids[0] if created_ids else "import",
            entity_title=payload.source_name or f"{payload.mode.upper()} import",
            details=f"Skipped {skipped_count}, invalid {invalid_count}",
        )
        tx.flush()
        resp = ResourceImportExecuteResponse(
            import_log_id=log_row.id,
            imported_count=len(created_ids),
            skipped_count=skipped_count,
            invalid_count=invalid_count,
            created_resource_ids=created_ids,
        )
        return resp.model_dump(mode="json", by_alias=True), 201

    return run_idempotent(
        db,
        scope_key="POST:/api/v1/imports/resources",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )


def _markdown_to_safe_html(filename: str, markdown_text: str) -> tuple[str, str, str]:
    lines = markdown_text.splitlines()
    title = filename.rsplit(".", 1)[0].strip() or "Imported Note"
    body_lines: list[str] = []
    for idx, line in enumerate(lines):
        if idx == 0 and line.startswith("# "):
            title = line[2:].strip() or title
            continue
        body_lines.append(line)

    html_parts: list[str] = []
    for line in body_lines:
        if line.startswith("### "):
            html_parts.append(f"<h3>{html.escape(line[4:])}</h3>")
        elif line.startswith("## "):
            html_parts.append(f"<h2>{html.escape(line[3:])}</h2>")
        elif line.startswith("# "):
            html_parts.append(f"<h1>{html.escape(line[2:])}</h1>")
        elif line.startswith("> "):
            html_parts.append(f"<blockquote><p>{html.escape(line[2:])}</p></blockquote>")
        elif line.startswith("- ") or line.startswith("* "):
            html_parts.append(f"<ul><li><p>{html.escape(line[2:])}</p></li></ul>")
        elif line.strip():
            html_parts.append(f"<p>{html.escape(line)}</p>")

    safe_html = sanitize_rich_html("\n".join(html_parts) or "<p></p>")
    plain = strip_html_to_text(safe_html)
    return title[:400], safe_html, plain


def preview_markdown_import(payload: MarkdownImportRequest) -> list[MarkdownImportPreviewItem]:
    items: list[MarkdownImportPreviewItem] = []
    for f in payload.files:
        title, _, plain = _markdown_to_safe_html(f.filename, f.markdown_text)
        items.append(
            MarkdownImportPreviewItem(
                filename=f.filename,
                title=title,
                plain_text_preview=plain[:300],
            )
        )
    return items


def execute_markdown_import(
    db: Session,
    payload: MarkdownImportRequest,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        validate_collection_active(tx, payload.collection_id)
        acquire_domain_lock(tx, "hierarchy:notes")

        created_ids: list[uuid.UUID] = []
        for f in payload.files:
            title, safe_html, plain = _markdown_to_safe_html(f.filename, f.markdown_text)
            uid = register_workspace_entity(tx, entity_type="note")
            n = Note(
                id=uid,
                entity_type="note",
                title=title,
                content_html=safe_html,
                plain_text=plain,
                collection_id=payload.collection_id,
            )
            tx.add(n)
            tx.flush()
            created_ids.append(n.id)

        log_row = WorkspaceImportLog(
            source_format="markdown",
            source_name=payload.source_name,
            imported_count=len(created_ids),
            skipped_count=0,
        )
        tx.add(log_row)
        tx.flush()
        record_activity(
            tx,
            action=f"Imported {len(created_ids)} Markdown note(s)",
            entity_type="note",
            entity_id=created_ids[0] if created_ids else "import",
            entity_title=payload.source_name or "Markdown import",
        )
        tx.flush()
        resp = MarkdownImportExecuteResponse(
            import_log_id=log_row.id,
            imported_count=len(created_ids),
            created_note_ids=created_ids,
        )
        return resp.model_dump(mode="json", by_alias=True), 201

    return run_idempotent(
        db,
        scope_key="POST:/api/v1/imports/notes",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )


def _safe_csv_cell(val: str) -> str:
    if val and val[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{val}"
    return val


def export_resources_metadata(db: Session, *, fmt: str = "json") -> tuple[Any, str, str]:
    if fmt not in {"json", "csv"}:
        raise DomainValidationError("format must be 'json' or 'csv'.")
    items, _ = knowledge_service.list_resources(db, include_archived=True, limit=2000, offset=0)
    if fmt == "json":
        payload = {
            "exportScope": "metadata-only",
            "isFullBackup": False,
            "exportedAt": datetime.now(timezone.utc).isoformat(),
            "count": len(items),
            "resources": [it.model_dump(mode="json", by_alias=True) for it in items],
        }
        return payload, "application/json", "siriusos-resources-metadata.json"

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["title", "url", "platform", "contentType", "status", "priority", "description", "updatedAt"])
    for it in items:
        writer.writerow(
            [
                _safe_csv_cell(it.title),
                _safe_csv_cell(it.url),
                it.source_platform,
                it.content_type,
                it.status,
                it.priority,
                _safe_csv_cell(it.description),
                it.updated_at.isoformat(),
            ]
        )
    return buf.getvalue(), "text/csv; charset=utf-8", "siriusos-resources-metadata.csv"


def export_notes_metadata(db: Session, *, fmt: str = "json") -> tuple[Any, str, str]:
    if fmt not in {"json", "markdown"}:
        raise DomainValidationError("format must be 'json' or 'markdown'.")
    rows = list(
        db.scalars(
            select(Note).where(Note.deleted_at.is_(None)).order_by(Note.updated_at.desc()).limit(2000)
        ).all()
    )
    hydrated = notes_service._hydrate_notes(db, rows, include_revisions=False)
    if fmt == "json":
        payload = {
            "exportScope": "metadata-only",
            "isFullBackup": False,
            "exportedAt": datetime.now(timezone.utc).isoformat(),
            "count": len(hydrated),
            "notes": [it.model_dump(mode="json", by_alias=True) for it in hydrated],
        }
        return payload, "application/json", "siriusos-notes-metadata.json"

    sections = []
    for n in hydrated:
        sections.append(f"# {n.title}\n\n{n.plain_text}\n")
    return "\n---\n\n".join(sections), "text/markdown; charset=utf-8", "siriusos-notes-metadata.md"


# ---------------------------------------------------------------------------
# Workspace Meta & Bounded Snapshot
# ---------------------------------------------------------------------------
def get_workspace_meta(db: Session) -> WorkspaceMetaResponse:
    prefs = ensure_preferences_row(db, lock=False)
    owner_exists = (db.scalar(select(func.count()).select_from(Owner)) or 0) > 0
    counts = {
        "inbox": int(db.scalar(select(func.count()).select_from(InboxItem).where(InboxItem.deleted_at.is_(None))) or 0),
        "resources": int(db.scalar(select(func.count()).select_from(Resource).where(Resource.deleted_at.is_(None))) or 0),
        "collections": int(db.scalar(select(func.count()).select_from(Collection).where(Collection.deleted_at.is_(None))) or 0),
        "tags": int(db.scalar(select(func.count()).select_from(Tag)) or 0),
        "notes": int(db.scalar(select(func.count()).select_from(Note).where(Note.deleted_at.is_(None))) or 0),
        "attachments": int(db.scalar(select(func.count()).select_from(Attachment).where(Attachment.deleted_at.is_(None))) or 0),
        "tasks": int(db.scalar(select(func.count()).select_from(Task).where(Task.deleted_at.is_(None))) or 0),
        "projects": int(db.scalar(select(func.count()).select_from(Project).where(Project.deleted_at.is_(None))) or 0),
        "learningTracks": int(db.scalar(select(func.count()).select_from(LearningTrack).where(LearningTrack.deleted_at.is_(None))) or 0),
        "learningSessions": int(db.scalar(select(func.count()).select_from(LearningSession)) or 0),
        "goals": int(db.scalar(select(func.count()).select_from(Goal).where(Goal.deleted_at.is_(None))) or 0),
        "calendarEvents": int(db.scalar(select(func.count()).select_from(CalendarEvent).where(CalendarEvent.deleted_at.is_(None))) or 0),
        "focusSessions": int(db.scalar(select(func.count()).select_from(FocusSession)) or 0),
        "databases": int(db.scalar(select(func.count()).select_from(CustomDatabase).where(CustomDatabase.deleted_at.is_(None))) or 0),
        "activities": int(db.scalar(select(func.count()).select_from(ActivityRecord)) or 0),
        "savedViews": int(db.scalar(select(func.count()).select_from(SavedCustomView)) or 0),
    }
    return WorkspaceMetaResponse(
        api_version="0.4.0",
        schema_version=prefs.schema_version,
        timezone=prefs.timezone,
        owner_initialized=owner_exists,
        counts=counts,
        deferred_capabilities={
            "urlMetadataScraping": "deferred_phase_2_4_or_worker",
            "indexedDbMigration": "deferred_phase_2_5",
            "zipBackupAndRestore": "deferred_phase_2_7",
        },
    )


def get_bounded_snapshot(db: Session, *, overview: bool = False, learning_summary: bool = False, max_per_collection: int = 200) -> BoundedSnapshotResponse:
    prefs = ensure_preferences_row(db, lock=False)
    cap = max(1, min(max_per_collection, 200))
    truncated: list[str] = []

    def _dump(items: list[Any]) -> list[dict[str, Any]]:
        return [it.model_dump(mode="json", by_alias=True) for it in items]

    def _check_cap(name: str, items: list[Any], total: int) -> list[dict[str, Any]]:
        if total > len(items):
            truncated.append(name)
        return _dump(items)

    inbox_items, inbox_tot = knowledge_service.list_inbox_items(db, limit=cap, offset=0)
    collection_sizes = None
    if overview:
        live = Resource.deleted_at.is_(None)
        active_resources = (live, Resource.archived_at.is_(None))
        res_tot = db.scalar(select(func.count()).select_from(Resource).where(live))
        collection_sizes = {
            str(key) if key else "unassigned": count for key, count in db.execute(
                select(Resource.collection_id, func.count()).where(*active_resources).group_by(Resource.collection_id))
        }
        pinned = select(PinnedItem.entity_id).where(PinnedItem.entity_type == "resource")
        recent_resources = (select(Resource.id).where(*active_resources)
                            .order_by(Resource.updated_at.desc(), Resource.id).limit(12))
        reading = (select(Resource.id).where(*active_resources,
                   (Resource.status == "in_progress") | Resource.last_opened_at.is_not(None))
                   .order_by(func.coalesce(Resource.last_opened_at, Resource.updated_at).desc(), Resource.id).limit(6))
        resources = db.scalars(select(Resource).where(live, Resource.pinned | Resource.id.in_(pinned)
                               | Resource.id.in_(recent_resources) | Resource.id.in_(reading))
                               .order_by(Resource.updated_at.desc(), Resource.id)).all()
        res_items = knowledge_service._hydrate_resources(db, list(resources))
    else:
        res_items, res_tot = knowledge_service.list_resources(db, include_archived=True, limit=cap, offset=0)
    col_items, col_tot = knowledge_service.list_collections(db, include_archived=True, limit=cap, offset=0)
    tag_items = knowledge_service.list_tags(db)
    if len(tag_items) > cap:
        truncated.append("tags")
        tag_items = tag_items[:cap]

    note_tot = db.scalar(select(func.count()).select_from(Note).where(Note.deleted_at.is_(None))) or 0
    recent_topics = []
    due_count = None
    if overview:
        # Pinned navigation and six continue-reading slots need no editor data.
        recent = (select(Note.id).where(Note.deleted_at.is_(None), Note.archived_at.is_(None))
                  .order_by(func.coalesce(Note.last_opened_at, Note.updated_at).desc(), Note.id).limit(6))
        pins = select(PinnedItem.entity_id).where(PinnedItem.entity_type == "note")
        candidates = (select(Note.id).where(Note.deleted_at.is_(None), Note.archived_at.is_(None),
                                           ~Note.pinned, Note.id.not_in(pins))
                      .order_by(Note.updated_at.desc(), Note.id).limit(12))
        note_items = [dict(id=str(row.id), title=row.title, pinned=row.pinned, version=row.version,
                           updatedAt=row.updated_at.isoformat(),
                           archivedAt=row.archived_at.isoformat() if row.archived_at else None,
                           lastOpenedAt=row.last_opened_at.isoformat() if row.last_opened_at else None)
                      for row in db.execute(select(Note.id, Note.title, Note.pinned, Note.version, Note.updated_at,
                                                   Note.archived_at, Note.last_opened_at)
                                            .where(Note.deleted_at.is_(None), Note.pinned | Note.id.in_(recent) | Note.id.in_(pins) | Note.id.in_(candidates))
                                            .order_by(Note.updated_at.desc(), Note.id))]
        topic = LearningTopic
        track = LearningTrack
        active = (track.deleted_at.is_(None), track.archived_at.is_(None))
        due_count = db.scalar(select(func.count()).select_from(topic).join(track, track.id == topic.track_id)
                              .where(*active, topic.next_revision_date <= datetime.fromisoformat(
                                  get_today_date_key(prefs.timezone)).date()))
        latest = (select(topic.id, topic.title, topic.track_id, topic.competency_level,
                         func.coalesce(topic.last_revised_at, track.updated_at).label("stamp"))
                  .join(track, track.id == topic.track_id)
                  .where(*active, ~topic.completed | topic.last_revised_at.is_not(None))
                  .order_by(func.coalesce(topic.last_revised_at, track.updated_at).desc(), topic.id).limit(6))
        recent_topics = [dict(id=str(r.id), title=r.title, trackId=str(r.track_id),
                              competencyLevel=r.competency_level, stamp=r.stamp.isoformat()) for r in db.execute(latest)]
    else:
        note_rows = list(db.scalars(select(Note).where(Note.deleted_at.is_(None))
                                    .order_by(Note.updated_at.desc(), Note.id).limit(cap)))
        note_items = notes_service._hydrate_notes(db, note_rows, include_revisions=True)

    att_items, att_tot = library_service.list_attachments(db, include_archived=True, limit=cap, offset=0)
    task_items, task_tot = execution_service.list_tasks(db, include_archived=True, limit=cap, offset=0)
    proj_items, proj_tot = execution_service.list_projects(db, include_archived=True, limit=cap, offset=0)
    track_items, track_tot = learning_service.list_learning_tracks(db, summary=learning_summary, include_archived=True, limit=cap, offset=0)
    ls_items, ls_tot = learning_service.list_learning_sessions(db, limit=cap, offset=0)
    goal_items, goal_tot = planning_service.list_goals(db, include_archived=True, limit=cap, offset=0)
    cal_items, cal_tot = planning_service.list_calendar_events(db, limit=cap, offset=0)
    fs_items, fs_tot = planning_service.list_focus_sessions(db, limit=cap, offset=0)

    db_rows = [] if overview else list(
        db.scalars(
            select(CustomDatabase)
            .where(CustomDatabase.deleted_at.is_(None))
            .order_by(CustomDatabase.updated_at.desc())
            .limit(cap)
        ).all()
    )
    db_tot = db.scalar(select(func.count()).select_from(CustomDatabase).where(CustomDatabase.deleted_at.is_(None))) or 0
    db_items = [database_service._hydrate_database_detail(db, d) for d in db_rows]

    act_rows = list(
        db.scalars(
            select(ActivityRecord).order_by(ActivityRecord.occurred_at.desc(), ActivityRecord.id.desc()).limit(cap)
        ).all()
    )
    act_tot = db.scalar(select(func.count()).select_from(ActivityRecord)) or 0
    act_items = [_to_activity_read(a) for a in act_rows]

    sv_rows = list(
        db.scalars(select(SavedCustomView).order_by(SavedCustomView.name.asc()).limit(cap)).all()
    )
    sv_tot = db.scalar(select(func.count()).select_from(SavedCustomView)) or 0
    sv_items = [_to_saved_view_read(v) for v in sv_rows]

    return BoundedSnapshotResponse(
        schema_version=prefs.schema_version,
        bounded=True,
        max_per_collection=cap,
        truncated_collections=truncated,
        inbox=_check_cap("inbox", inbox_items, inbox_tot),
        overview_inbox_count=db.scalar(select(func.count()).select_from(InboxItem).where(
            InboxItem.deleted_at.is_(None), InboxItem.status == "unprocessed")) if overview else None,
        overview_trash_count=db.scalar(select(sum(
            select(func.count()).select_from(model).where(model.deleted_at.is_not(None)).scalar_subquery()
            for model, _ in SOFT_DELETABLE_MODELS.values()
        ))) if overview else None,
        overview_resource_count=res_tot if overview else None,
        collection_sizes=collection_sizes,
        resources=_dump(res_items) if overview else _check_cap("resources", res_items, res_tot),
        collections=_check_cap("collections", col_items, col_tot),
        tags=_dump(tag_items),
        overview_note_count=note_tot if overview else None,
        overview_due_count=due_count,
        recent_topics=recent_topics,
        notes=note_items if overview else _check_cap("notes", note_items, int(note_tot)),
        attachments=_check_cap("attachments", att_items, att_tot),
        tasks=_check_cap("tasks", task_items, task_tot),
        projects=_check_cap("projects", proj_items, proj_tot),
        learning_tracks=_check_cap("learningTracks", track_items, track_tot),
        learning_sessions=_check_cap("learningSessions", ls_items, ls_tot),
        goals=_check_cap("goals", goal_items, goal_tot),
        calendar_events=_check_cap("calendarEvents", cal_items, cal_tot),
        focus_sessions=_check_cap("focusSessions", fs_items, fs_tot),
        databases=[] if overview else _check_cap("databases", db_items, int(db_tot)),
        activities=_check_cap("activities", act_items, int(act_tot)),
        saved_views=_check_cap("savedViews", sv_items, int(sv_tot)),
    )
