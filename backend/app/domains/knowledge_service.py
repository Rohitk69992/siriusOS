from __future__ import annotations

from datetime import datetime, timedelta, timezone
import html
from typing import Any
import uuid

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import AppSecuritySettings
from app.core.exceptions import DomainConflictError, DomainValidationError, EntityNotFoundError
from app.domains.html_sanitizer import (
    extract_linked_note_ids_from_html,
    sanitize_rich_html,
    strip_html_to_text,
)
from app.domains.relationships import (
    fetch_relations_map,
    fetch_tag_ids_map,
    sync_entity_relations,
    sync_note_links,
    sync_pinned_flag,
    sync_tag_links,
    validate_collection_active,
)
from app.domains.shared import (
    acquire_domain_lock,
    check_version_precondition,
    dedupe_uuids,
    detect_platform_and_type,
    ensure_version_bumped,
    extract_urls_from_text,
    map_integrity_error,
    parse_date_only,
    record_activity,
    register_workspace_entity,
    run_idempotent,
    validate_safe_url,
)
from app.models.execution import Task, TaskTag
from app.models.knowledge import Collection, InboxItem, Resource, ResourceTag, Tag
from app.models.library import Attachment, AttachmentTag
from app.models.notes import Note, NoteTag
from app.models.relations import EntityRelation
from app.schemas.knowledge import (
    CollectionCreate,
    CollectionRead,
    CollectionTreeNode,
    CollectionUpdate,
    InboxBulkRequest,
    InboxConvertedRef,
    InboxConvertRequest,
    InboxConvertResponse,
    InboxCreate,
    InboxRead,
    InboxUpdate,
    ResourceBulkRequest,
    ResourceClassifyResponse,
    ResourceCreate,
    ResourceRead,
    ResourceUpdate,
    TagCreate,
    TagRead,
    TagUpdate,
)

PRIORITY_RANK_SQL = case(
    (Resource.priority == "urgent", 4),
    (Resource.priority == "high", 3),
    (Resource.priority == "medium", 2),
    (Resource.priority == "low", 1),
    else_=0,
)


# ---------------------------------------------------------------------------
# Collections
# ---------------------------------------------------------------------------
def _to_collection_read(row: Collection) -> CollectionRead:
    return CollectionRead(
        id=row.id,
        name=row.name,
        description=row.description,
        icon=row.icon,
        color=row.color,
        parent_id=row.parent_id,
        favorite=row.favorite,
        sort_order=row.sort_order,
        version=row.version,
        archived_at=row.archived_at,
        deleted_at=row.deleted_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _check_collection_cycle(db: Session, *, collection_id: uuid.UUID, parent_id: uuid.UUID | None) -> None:
    if parent_id is None:
        return
    if parent_id == collection_id:
        raise DomainValidationError("Cannot move a collection inside itself or one of its descendants.")
    visited: set[uuid.UUID] = {collection_id}
    curr: uuid.UUID | None = parent_id
    depth = 0
    while curr is not None:
        if curr in visited:
            raise DomainValidationError("Cannot move a collection inside itself or one of its descendants.")
        visited.add(curr)
        row = db.execute(
            select(Collection.parent_id, Collection.deleted_at).where(Collection.id == curr)
        ).first()
        if row is None:
            raise DomainValidationError(f"Parent collection {curr} does not exist.")
        if row.deleted_at is not None:
            raise DomainValidationError(f"Parent collection {curr} is in Trash.")
        curr = row.parent_id
        depth += 1
        if depth > 128:
            raise DomainValidationError("Collection hierarchy depth exceeds maximum allowed depth (128).")


def list_collections(
    db: Session,
    *,
    parent_id: uuid.UUID | None = None,
    top_level_only: bool = False,
    favorite: bool | None = None,
    include_archived: bool = False,
    include_deleted: bool = False,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[CollectionRead], int]:
    stmt = select(Collection)
    if not include_deleted:
        stmt = stmt.where(Collection.deleted_at.is_(None))
    if not include_archived:
        stmt = stmt.where(Collection.archived_at.is_(None))
    if top_level_only:
        stmt = stmt.where(Collection.parent_id.is_(None))
    elif parent_id is not None:
        stmt = stmt.where(Collection.parent_id == parent_id)
    if favorite is not None:
        stmt = stmt.where(Collection.favorite.is_(favorite))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(Collection.sort_order.asc(), Collection.name.asc(), Collection.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [_to_collection_read(r) for r in rows], int(total)


def get_collection_tree(db: Session, *, include_archived: bool = False) -> list[CollectionTreeNode]:
    stmt = select(Collection).where(Collection.deleted_at.is_(None))
    if not include_archived:
        stmt = stmt.where(Collection.archived_at.is_(None))
    rows = list(
        db.scalars(
            stmt.order_by(Collection.sort_order.asc(), Collection.name.asc(), Collection.id.asc())
        ).all()
    )
    nodes_by_id: dict[uuid.UUID, CollectionTreeNode] = {
        r.id: CollectionTreeNode(**_to_collection_read(r).model_dump(), children=[])
        for r in rows
    }
    roots: list[CollectionTreeNode] = []
    for r in rows:
        node = nodes_by_id[r.id]
        if r.parent_id and r.parent_id in nodes_by_id:
            nodes_by_id[r.parent_id].children.append(node)
        else:
            roots.append(node)
    return roots


def create_collection(db: Session, payload: CollectionCreate) -> CollectionRead:
    clean_name = payload.name.strip()
    if not clean_name:
        raise DomainValidationError("Collection name cannot be empty.")

    acquire_domain_lock(db, "hierarchy:collections")
    validate_collection_active(db, payload.parent_id)
    uid = register_workspace_entity(db, entity_type="collection")
    row = Collection(
        id=uid,
        entity_type="collection",
        name=clean_name,
        description=payload.description,
        icon=payload.icon.strip() or "Folder",
        color=payload.color.strip() if payload.color else None,
        parent_id=payload.parent_id,
        favorite=payload.favorite,
        sort_order=payload.sort_order,
    )
    try:
        db.add(row)
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    record_activity(db, action="Created collection", entity_type="collection", entity_id=row.id, entity_title=row.name)
    db.refresh(row)
    return _to_collection_read(row)


def get_collection(db: Session, collection_id: uuid.UUID, *, include_deleted: bool = False) -> CollectionRead:
    stmt = select(Collection).where(Collection.id == collection_id)
    if not include_deleted:
        stmt = stmt.where(Collection.deleted_at.is_(None))
    row = db.scalar(stmt)
    if row is None:
        raise EntityNotFoundError("Collection not found.")
    return _to_collection_read(row)


def update_collection(
    db: Session,
    collection_id: uuid.UUID,
    payload: CollectionUpdate,
    *,
    if_match_version: int | None = None,
) -> CollectionRead:
    acquire_domain_lock(db, "hierarchy:collections")
    row = db.scalar(
        select(Collection).where(Collection.id == collection_id, Collection.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Collection not found.")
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
            raise DomainValidationError("Collection name cannot be empty.")
        row.name = clean_name
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    if "icon" in fields and payload.icon is not None:
        row.icon = payload.icon.strip() or "Folder"
    if "color" in fields:
        row.color = payload.color.strip() if payload.color else None
    if "parent_id" in fields:
        _check_collection_cycle(db, collection_id=row.id, parent_id=payload.parent_id)
        row.parent_id = payload.parent_id
    if "favorite" in fields and payload.favorite is not None:
        row.favorite = payload.favorite
    if "sort_order" in fields and payload.sort_order is not None:
        row.sort_order = payload.sort_order
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    try:
        ensure_version_bumped(db, row, baseline_version=baseline_version)
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    return _to_collection_read(row)


def soft_delete_collection(
    db: Session,
    collection_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> CollectionRead:
    acquire_domain_lock(db, "hierarchy:collections")
    row = db.scalar(
        select(Collection).where(Collection.id == collection_id, Collection.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Collection not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    now = datetime.now(timezone.utc)
    row.deleted_at = now
    children = list(
        db.scalars(select(Collection).where(Collection.parent_id == row.id).with_for_update()).all()
    )
    for child in children:
        child.parent_id = None
    record_activity(
        db,
        action="Moved collection to Trash",
        entity_type="collection",
        entity_id=row.id,
        entity_title=row.name,
    )
    db.flush()
    db.refresh(row)
    return _to_collection_read(row)


def _expand_collection_descendants(db: Session, root_id: uuid.UUID) -> list[uuid.UUID]:
    all_rows = db.execute(
        select(Collection.id, Collection.parent_id).where(Collection.deleted_at.is_(None))
    ).all()
    children_map: dict[uuid.UUID | None, list[uuid.UUID]] = {}
    exists = False
    for cid, pid in all_rows:
        if cid == root_id:
            exists = True
        children_map.setdefault(pid, []).append(cid)
    if not exists:
        raise EntityNotFoundError("Collection not found.")
    seen: list[uuid.UUID] = []
    queue: list[uuid.UUID] = [root_id]
    visited: set[uuid.UUID] = {root_id}
    while queue:
        curr = queue.pop(0)
        seen.append(curr)
        for nxt in children_map.get(curr, []):
            if nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return seen


# ---------------------------------------------------------------------------
# Tags
# ---------------------------------------------------------------------------
def _to_tag_read(
    row: Tag,
    *,
    resource_count: int = 0,
    note_count: int = 0,
    task_count: int = 0,
    attachment_count: int = 0,
) -> TagRead:
    return TagRead(
        id=row.id,
        name=row.name,
        color=row.color,
        resource_count=resource_count,
        note_count=note_count,
        task_count=task_count,
        attachment_count=attachment_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_tags(db: Session, *, search: str | None = None) -> list[TagRead]:
    stmt = select(Tag)
    if search and search.strip():
        stmt = stmt.where(Tag.name.ilike(f"%{search.strip()}%"))
    tags = list(db.scalars(stmt.order_by(Tag.name.asc())).all())
    if not tags:
        return []
    tag_ids = [t.id for t in tags]

    res_counts = dict(
        db.execute(
            select(ResourceTag.tag_id, func.count())
            .join(Resource, Resource.id == ResourceTag.resource_id)
            .where(ResourceTag.tag_id.in_(tag_ids), Resource.deleted_at.is_(None))
            .group_by(ResourceTag.tag_id)
        ).all()
    )
    note_counts = dict(
        db.execute(
            select(NoteTag.tag_id, func.count())
            .join(Note, Note.id == NoteTag.note_id)
            .where(NoteTag.tag_id.in_(tag_ids), Note.deleted_at.is_(None))
            .group_by(NoteTag.tag_id)
        ).all()
    )
    task_counts = dict(
        db.execute(
            select(TaskTag.tag_id, func.count())
            .join(Task, Task.id == TaskTag.task_id)
            .where(TaskTag.tag_id.in_(tag_ids), Task.deleted_at.is_(None))
            .group_by(TaskTag.tag_id)
        ).all()
    )
    att_counts = dict(
        db.execute(
            select(AttachmentTag.tag_id, func.count())
            .join(Attachment, Attachment.id == AttachmentTag.attachment_id)
            .where(AttachmentTag.tag_id.in_(tag_ids), Attachment.deleted_at.is_(None))
            .group_by(AttachmentTag.tag_id)
        ).all()
    )
    return [
        _to_tag_read(
            t,
            resource_count=int(res_counts.get(t.id, 0)),
            note_count=int(note_counts.get(t.id, 0)),
            task_count=int(task_counts.get(t.id, 0)),
            attachment_count=int(att_counts.get(t.id, 0)),
        )
        for t in tags
    ]


def create_or_get_tag(db: Session, payload: TagCreate) -> tuple[TagRead, bool]:
    canonical = payload.name.strip().lower()
    if not canonical:
        raise DomainValidationError("Tag name cannot be empty.")
    existing = db.scalar(select(Tag).where(func.lower(func.btrim(Tag.name)) == canonical))
    if existing is not None:
        return _to_tag_read(existing), False
    tag = Tag(name=canonical, color=payload.color.strip() if payload.color else None)
    try:
        db.add(tag)
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    db.refresh(tag)
    return _to_tag_read(tag), True


def update_tag(db: Session, tag_id: uuid.UUID, payload: TagUpdate) -> TagRead:
    tag = db.scalar(select(Tag).where(Tag.id == tag_id).with_for_update())
    if tag is None:
        raise EntityNotFoundError("Tag not found.")
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        canonical = payload.name.strip().lower()
        if not canonical:
            raise DomainValidationError("Tag name cannot be empty.")
        conflict = db.scalar(
            select(Tag.id).where(func.lower(func.btrim(Tag.name)) == canonical, Tag.id != tag_id)
        )
        if conflict is not None:
            raise DomainConflictError("Another tag with this canonical name already exists.")
        tag.name = canonical
    if "color" in fields:
        tag.color = payload.color.strip() if payload.color else None
    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    db.refresh(tag)
    return _to_tag_read(tag)


def delete_tag(db: Session, tag_id: uuid.UUID) -> None:
    res = db.execute(delete(Tag).where(Tag.id == tag_id))
    if (res.rowcount or 0) == 0:
        raise EntityNotFoundError("Tag not found.")


# ---------------------------------------------------------------------------
# Resources
# ---------------------------------------------------------------------------
def _hydrate_resources(db: Session, rows: list[Resource]) -> list[ResourceRead]:
    if not rows:
        return []
    ids = [r.id for r in rows]
    tag_map = fetch_tag_ids_map(db, join_model=ResourceTag, fk_column_name="resource_id", entity_ids=ids)
    rel_map = fetch_relations_map(
        db,
        source_ids=ids,
        source_type="resource",
        relation_kinds=("linked_note", "references", "supports", "studies", "attached_file"),
    )
    out: list[ResourceRead] = []
    for r in rows:
        out.append(
            ResourceRead(
                id=r.id,
                title=r.title,
                url=r.url,
                normalized_url=r.normalized_url,
                content_type=r.content_type,  # type: ignore[arg-type]
                source_platform=r.source_platform,  # type: ignore[arg-type]
                description=r.description,
                personal_notes=r.personal_notes,
                key_takeaways=r.key_takeaways,
                reason_for_saving=r.reason_for_saving,
                collection_id=r.collection_id,
                tag_ids=tag_map.get(r.id, []),
                priority=r.priority,  # type: ignore[arg-type]
                status=r.status,  # type: ignore[arg-type]
                estimated_minutes=r.estimated_minutes,
                last_opened_at=r.last_opened_at,
                favorite=r.favorite,
                pinned=r.pinned,
                related_note_ids=rel_map.get((r.id, "linked_note"), []),
                related_task_ids=rel_map.get((r.id, "references"), []),
                related_project_ids=rel_map.get((r.id, "supports"), []),
                related_topic_ids=rel_map.get((r.id, "studies"), []),
                attachment_ids=rel_map.get((r.id, "attached_file"), []),
                version=r.version,
                archived_at=r.archived_at,
                deleted_at=r.deleted_at,
                created_at=r.created_at,
                updated_at=r.updated_at,
            )
        )
    return out


def classify_resource_url(db: Session, raw_url: str) -> ResourceClassifyResponse:
    res = validate_safe_url(raw_url)
    if not res.valid or not res.url or not res.normalized_url:
        return ResourceClassifyResponse(valid=False, error=res.error or "Invalid URL.")
    det = detect_platform_and_type(res.url)
    dup = db.execute(
        select(Resource.id, Resource.title).where(
            Resource.normalized_url == res.normalized_url,
            Resource.deleted_at.is_(None),
        )
    ).first()
    return ResourceClassifyResponse(
        valid=True,
        url=res.url,
        normalized_url=res.normalized_url,
        source_platform=det.platform,  # type: ignore[arg-type]
        content_type=det.content_type,  # type: ignore[arg-type]
        suggested_title=det.suggested_title,
        duplicate_existing_id=dup.id if dup else None,
        duplicate_existing_title=dup.title if dup else None,
    )


def list_resources(
    db: Session,
    *,
    search: str | None = None,
    collection_id: str | None = None,
    include_descendants: bool = False,
    tag_id: uuid.UUID | None = None,
    platform: str | None = None,
    content_type: str | None = None,
    priority: str | None = None,
    status: str | None = None,
    project_id: uuid.UUID | None = None,
    favorite: bool | None = None,
    date_range: str | None = None,
    include_archived: bool = False,
    include_deleted: bool = False,
    sort_by: str = "updatedAt",
    sort_dir: str = "desc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ResourceRead], int]:
    stmt = select(Resource)
    if not include_deleted:
        stmt = stmt.where(Resource.deleted_at.is_(None))
    if not include_archived and status != "archived":
        stmt = stmt.where(Resource.archived_at.is_(None))

    if collection_id:
        if collection_id == "unassigned":
            stmt = stmt.where(Resource.collection_id.is_(None))
        elif collection_id != "all":
            try:
                cid = uuid.UUID(collection_id)
            except ValueError as exc:
                raise DomainValidationError("Invalid collectionId filter.") from exc
            if include_descendants:
                cids = _expand_collection_descendants(db, cid)
                stmt = stmt.where(Resource.collection_id.in_(cids))
            else:
                stmt = stmt.where(Resource.collection_id == cid)

    if tag_id is not None:
        stmt = stmt.where(
            Resource.id.in_(select(ResourceTag.resource_id).where(ResourceTag.tag_id == tag_id))
        )
    if platform and platform != "all":
        stmt = stmt.where(Resource.source_platform == platform)
    if content_type and content_type != "all":
        stmt = stmt.where(Resource.content_type == content_type)
    if priority and priority != "all":
        stmt = stmt.where(Resource.priority == priority)
    if status and status != "all":
        stmt = stmt.where(Resource.status == status)
    if project_id is not None:
        stmt = stmt.where(
            Resource.id.in_(
                select(EntityRelation.source_id).where(
                    EntityRelation.source_type == "resource",
                    EntityRelation.target_id == project_id,
                    EntityRelation.target_type == "project",
                    EntityRelation.relation_kind == "supports",
                )
            )
        )
    if favorite is not None:
        stmt = stmt.where(Resource.favorite.is_(favorite))

    if date_range in {"7d", "30d", "90d"}:
        days = int(date_range[:-1])
        cutoff = datetime.now(timezone.utc) - timedelta(days=days)
        stmt = stmt.where(Resource.created_at >= cutoff)

    if search and search.strip():
        tokens = [t for t in search.strip().split()[:8] if t]
        for tok in tokens:
            pat = f"%{tok}%"
            stmt = stmt.where(
                or_(
                    Resource.title.ilike(pat),
                    Resource.url.ilike(pat),
                    Resource.description.ilike(pat),
                    Resource.personal_notes.ilike(pat),
                    Resource.key_takeaways.ilike(pat),
                    Resource.reason_for_saving.ilike(pat),
                )
            )

    sort_col_map = {
        "updatedAt": Resource.updated_at,
        "updated_at": Resource.updated_at,
        "createdAt": Resource.created_at,
        "created_at": Resource.created_at,
        "title": Resource.title,
        "priority": PRIORITY_RANK_SQL,
        "lastOpenedAt": func.coalesce(Resource.last_opened_at, Resource.updated_at),
    }
    if sort_by not in sort_col_map:
        raise DomainValidationError(f"Unsupported resource sortBy parameter {sort_by!r}.")
    sort_expr = sort_col_map[sort_by]
    order_clauses = (
        [sort_expr.asc(), Resource.id.asc()] if sort_dir == "asc" else [sort_expr.desc(), Resource.id.desc()]
    )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(db.scalars(stmt.order_by(*order_clauses).limit(limit).offset(offset)).all())
    return _hydrate_resources(db, rows), int(total)


def create_resource(
    db: Session,
    payload: ResourceCreate,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        url_check = validate_safe_url(payload.url)
        if not url_check.valid or not url_check.url or not url_check.normalized_url:
            raise DomainValidationError(url_check.error or "Invalid resource URL.")

        dup = tx.execute(
            select(Resource.id, Resource.title).where(
                Resource.normalized_url == url_check.normalized_url,
                Resource.deleted_at.is_(None),
            )
        ).first()
        if dup is not None:
            raise DomainConflictError(
                f'Duplicate URL detected: already saved as "{dup.title}".'
            )

        det = detect_platform_and_type(url_check.url)
        clean_title = (payload.title or "").strip() or det.suggested_title
        validate_collection_active(tx, payload.collection_id)

        uid = register_workspace_entity(tx, entity_type="resource")
        row = Resource(
            id=uid,
            entity_type="resource",
            title=clean_title,
            url=url_check.url,
            normalized_url=url_check.normalized_url,
            content_type=payload.content_type or det.content_type,
            source_platform=payload.source_platform or det.platform,
            description=payload.description,
            personal_notes=payload.personal_notes,
            key_takeaways=payload.key_takeaways,
            reason_for_saving=payload.reason_for_saving,
            collection_id=payload.collection_id,
            priority=payload.priority,
            status=payload.status,
            estimated_minutes=payload.estimated_minutes,
            favorite=payload.favorite,
            pinned=payload.pinned,
        )
        try:
            tx.add(row)
            tx.flush()
        except IntegrityError as exc:
            raise map_integrity_error(exc) from exc

        sync_tag_links(tx, join_model=ResourceTag, fk_column_name="resource_id", entity_id=row.id, tag_ids=payload.tag_ids)
        sync_entity_relations(tx, source_id=row.id, source_type="resource", target_ids=payload.related_note_ids, target_type="note", relation_kind="linked_note")
        sync_entity_relations(tx, source_id=row.id, source_type="resource", target_ids=payload.related_task_ids, target_type="task", relation_kind="references")
        sync_entity_relations(tx, source_id=row.id, source_type="resource", target_ids=payload.related_project_ids, target_type="project", relation_kind="supports")
        sync_entity_relations(tx, source_id=row.id, source_type="resource", target_ids=payload.related_topic_ids, target_type="learning_topic", relation_kind="studies")
        sync_entity_relations(tx, source_id=row.id, source_type="resource", target_ids=payload.attachment_ids, target_type="attachment", relation_kind="attached_file")
        if payload.pinned:
            sync_pinned_flag(tx, entity_type="resource", entity_id=row.id, pinned=True)

        record_activity(tx, action="Saved resource", entity_type="resource", entity_id=row.id, entity_title=row.title)
        tx.flush()
        tx.refresh(row)
        read_obj = _hydrate_resources(tx, [row])[0]
        return read_obj.model_dump(mode="json", by_alias=True), 201

    return run_idempotent(
        db,
        scope_key="POST:/api/v1/resources",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )


def get_resource(db: Session, resource_id: uuid.UUID, *, include_deleted: bool = False) -> ResourceRead:
    stmt = select(Resource).where(Resource.id == resource_id)
    if not include_deleted:
        stmt = stmt.where(Resource.deleted_at.is_(None))
    row = db.scalar(stmt)
    if row is None:
        raise EntityNotFoundError("Resource not found.")
    return _hydrate_resources(db, [row])[0]


def update_resource(
    db: Session,
    resource_id: uuid.UUID,
    payload: ResourceUpdate,
    *,
    if_match_version: int | None = None,
) -> ResourceRead:
    row = db.scalar(
        select(Resource).where(Resource.id == resource_id, Resource.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Resource not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    fields = payload.model_fields_set
    if "url" in fields and payload.url is not None and payload.url.strip() != row.url:
        url_check = validate_safe_url(payload.url)
        if not url_check.valid or not url_check.url or not url_check.normalized_url:
            raise DomainValidationError(url_check.error or "Invalid resource URL.")
        dup = db.execute(
            select(Resource.id, Resource.title).where(
                Resource.normalized_url == url_check.normalized_url,
                Resource.deleted_at.is_(None),
                Resource.id != row.id,
            )
        ).first()
        if dup is not None:
            raise DomainConflictError(
                f'Duplicate URL detected: another active resource "{dup.title}" already uses this normalized URL.'
            )
        row.url = url_check.url
        row.normalized_url = url_check.normalized_url

    if "title" in fields and payload.title is not None:
        clean_t = payload.title.strip()
        if not clean_t:
            raise DomainValidationError("Resource title cannot be empty.")
        row.title = clean_t
    if "content_type" in fields and payload.content_type is not None:
        row.content_type = payload.content_type
    if "source_platform" in fields and payload.source_platform is not None:
        row.source_platform = payload.source_platform
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    if "personal_notes" in fields and payload.personal_notes is not None:
        row.personal_notes = payload.personal_notes
    if "key_takeaways" in fields and payload.key_takeaways is not None:
        row.key_takeaways = payload.key_takeaways
    if "reason_for_saving" in fields and payload.reason_for_saving is not None:
        row.reason_for_saving = payload.reason_for_saving
    if "collection_id" in fields:
        validate_collection_active(db, payload.collection_id)
        row.collection_id = payload.collection_id
    if "priority" in fields and payload.priority is not None:
        row.priority = payload.priority
    if "status" in fields and payload.status is not None:
        row.status = payload.status
        if payload.status == "archived" and row.archived_at is None:
            row.archived_at = datetime.now(timezone.utc)
        elif payload.status != "archived" and "archived_at" not in fields:
            row.archived_at = None
    if "estimated_minutes" in fields:
        row.estimated_minutes = payload.estimated_minutes
    if "last_opened_at" in fields:
        row.last_opened_at = payload.last_opened_at
    if "favorite" in fields and payload.favorite is not None:
        row.favorite = payload.favorite
    if "pinned" in fields and payload.pinned is not None:
        row.pinned = payload.pinned
        sync_pinned_flag(db, entity_type="resource", entity_id=row.id, pinned=payload.pinned)
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    if "tag_ids" in fields and payload.tag_ids is not None:
        sync_tag_links(db, join_model=ResourceTag, fk_column_name="resource_id", entity_id=row.id, tag_ids=payload.tag_ids)
    if "related_note_ids" in fields and payload.related_note_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="resource", target_ids=payload.related_note_ids, target_type="note", relation_kind="linked_note")
    if "related_task_ids" in fields and payload.related_task_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="resource", target_ids=payload.related_task_ids, target_type="task", relation_kind="references")
    if "related_project_ids" in fields and payload.related_project_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="resource", target_ids=payload.related_project_ids, target_type="project", relation_kind="supports")
    if "related_topic_ids" in fields and payload.related_topic_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="resource", target_ids=payload.related_topic_ids, target_type="learning_topic", relation_kind="studies")
    if "attachment_ids" in fields and payload.attachment_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="resource", target_ids=payload.attachment_ids, target_type="attachment", relation_kind="attached_file")

    record_activity(db, action="Updated resource", entity_type="resource", entity_id=row.id, entity_title=row.title)
    ensure_version_bumped(db, row, baseline_version=baseline_version)
    return _hydrate_resources(db, [row])[0]


def soft_delete_resource(
    db: Session,
    resource_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> ResourceRead:
    row = db.scalar(
        select(Resource).where(Resource.id == resource_id, Resource.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Resource not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    row.deleted_at = datetime.now(timezone.utc)
    record_activity(db, action="Moved resource to Trash", entity_type="resource", entity_id=row.id, entity_title=row.title)
    db.flush()
    db.refresh(row)
    return _hydrate_resources(db, [row])[0]


def bulk_mutate_resources(db: Session, payload: ResourceBulkRequest) -> int:
    clean_ids = dedupe_uuids(payload.ids)
    rows = list(
        db.scalars(
            select(Resource).where(Resource.id.in_(clean_ids), Resource.deleted_at.is_(None)).with_for_update()
        ).all()
    )
    if not rows:
        return 0
    now = datetime.now(timezone.utc)

    if payload.action == "move_collection":
        validate_collection_active(db, payload.collection_id)
    if payload.action in {"add_tags", "remove_tags"}:
        from app.domains.relationships import validate_tags_exist

        clean_tags = validate_tags_exist(db, payload.tag_ids)
    else:
        clean_tags = []

    for r in rows:
        if payload.action == "archive":
            r.archived_at = now
            r.status = "archived"
        elif payload.action == "unarchive":
            r.archived_at = None
            if r.status == "archived":
                r.status = "unread"
        elif payload.action == "soft_delete":
            r.deleted_at = now
        elif payload.action == "move_collection":
            r.collection_id = payload.collection_id
        elif payload.action == "set_status":
            if payload.status is None:
                raise DomainValidationError("status is required for set_status bulk action.")
            r.status = payload.status
            r.archived_at = now if payload.status == "archived" else None
        elif payload.action == "add_tags":
            existing_tags = set(
                db.scalars(select(ResourceTag.tag_id).where(ResourceTag.resource_id == r.id)).all()
            )
            for tid in clean_tags:
                if tid not in existing_tags:
                    db.add(ResourceTag(resource_id=r.id, tag_id=tid))
        elif payload.action == "remove_tags":
            if clean_tags:
                db.execute(
                    delete(ResourceTag).where(
                        ResourceTag.resource_id == r.id,
                        ResourceTag.tag_id.in_(clean_tags),
                    )
                )
    db.flush()
    return len(rows)


# ---------------------------------------------------------------------------
# Inbox
# ---------------------------------------------------------------------------
def _to_inbox_read(row: InboxItem) -> InboxRead:
    conv = None
    if row.converted_entity_id and row.converted_entity_type:
        conv = InboxConvertedRef(type=row.converted_entity_type, id=row.converted_entity_id)  # type: ignore[arg-type]
    return InboxRead(
        id=row.id,
        kind=row.kind,  # type: ignore[arg-type]
        title=row.title,
        content=row.content,
        url=row.url,
        source_platform=row.source_platform,  # type: ignore[arg-type]
        status=row.status,  # type: ignore[arg-type]
        attachment_id=row.attachment_id,
        converted_to=conv,
        version=row.version,
        archived_at=row.archived_at,
        deleted_at=row.deleted_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_inbox_items(
    db: Session,
    *,
    status: str | None = None,
    kind: str | None = None,
    search: str | None = None,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[InboxRead], int]:
    stmt = select(InboxItem).where(InboxItem.deleted_at.is_(None))
    if not include_archived:
        stmt = stmt.where(InboxItem.archived_at.is_(None))
    if status and status != "all":
        stmt = stmt.where(InboxItem.status == status)
    if kind and kind != "all":
        stmt = stmt.where(InboxItem.kind == kind)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(or_(InboxItem.title.ilike(pat), InboxItem.content.ilike(pat), InboxItem.url.ilike(pat)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(InboxItem.created_at.desc(), InboxItem.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return [_to_inbox_read(r) for r in rows], int(total)


def create_inbox_item(db: Session, payload: InboxCreate) -> InboxRead:
    clean_url: str | None = None
    detected_platform = payload.source_platform
    if payload.url:
        u = validate_safe_url(payload.url)
        if not u.valid or not u.url:
            raise DomainValidationError(u.error or "Invalid URL.")
        clean_url = u.url
        if detected_platform is None:
            detected_platform = detect_platform_and_type(u.url).platform  # type: ignore[assignment]

    if payload.attachment_id is not None:
        from app.domains.relationships import ensure_target_exists_and_active

        ensure_target_exists_and_active(db, entity_id=payload.attachment_id, expected_type="attachment")

    clean_title = payload.title.strip() or (
        detect_platform_and_type(clean_url).suggested_title if clean_url else (payload.content.strip().splitlines()[0][:80] if payload.content.strip() else "Quick Capture")
    )
    uid = register_workspace_entity(db, entity_type="inbox")
    row = InboxItem(
        id=uid,
        entity_type="inbox",
        kind=payload.kind,
        title=clean_title,
        content=payload.content,
        url=clean_url,
        source_platform=detected_platform,
        status="unprocessed",
        attachment_id=payload.attachment_id,
    )
    db.add(row)
    db.flush()
    record_activity(db, action="Captured to Inbox", entity_type="inbox", entity_id=row.id, entity_title=row.title)
    db.flush()
    db.refresh(row)
    return _to_inbox_read(row)


def get_inbox_item(db: Session, inbox_id: uuid.UUID) -> InboxRead:
    row = db.scalar(select(InboxItem).where(InboxItem.id == inbox_id, InboxItem.deleted_at.is_(None)))
    if row is None:
        raise EntityNotFoundError("Inbox item not found.")
    return _to_inbox_read(row)


def update_inbox_item(
    db: Session,
    inbox_id: uuid.UUID,
    payload: InboxUpdate,
    *,
    if_match_version: int | None = None,
) -> InboxRead:
    row = db.scalar(
        select(InboxItem).where(InboxItem.id == inbox_id, InboxItem.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Inbox item not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version
    fields = payload.model_fields_set
    if "kind" in fields and payload.kind is not None:
        row.kind = payload.kind
    if "title" in fields and payload.title is not None:
        row.title = payload.title.strip() or row.title
    if "content" in fields and payload.content is not None:
        row.content = payload.content
    if "url" in fields:
        if payload.url is None or not payload.url.strip():
            row.url = None
        else:
            u = validate_safe_url(payload.url)
            if not u.valid or not u.url:
                raise DomainValidationError(u.error or "Invalid URL.")
            row.url = u.url
    if "source_platform" in fields:
        row.source_platform = payload.source_platform
    if "status" in fields and payload.status is not None:
        row.status = payload.status
    if "archived_at" in fields:
        row.archived_at = payload.archived_at
    ensure_version_bumped(db, row, baseline_version=baseline_version)
    return _to_inbox_read(row)


def soft_delete_inbox_item(
    db: Session,
    inbox_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> InboxRead:
    row = db.scalar(
        select(InboxItem).where(InboxItem.id == inbox_id, InboxItem.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Inbox item not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    row.deleted_at = datetime.now(timezone.utc)
    db.flush()
    db.refresh(row)
    return _to_inbox_read(row)


def bulk_mutate_inbox(db: Session, payload: InboxBulkRequest) -> int:
    clean_ids = dedupe_uuids(payload.ids)
    rows = list(
        db.scalars(
            select(InboxItem).where(InboxItem.id.in_(clean_ids), InboxItem.deleted_at.is_(None)).with_for_update()
        ).all()
    )
    now = datetime.now(timezone.utc)
    for r in rows:
        if payload.action == "archive":
            r.archived_at = now
        elif payload.action == "unarchive":
            r.archived_at = None
        elif payload.action == "soft_delete":
            r.deleted_at = now
        elif payload.action == "mark_processed":
            r.status = "processed"
    db.flush()
    return len(rows)


def convert_inbox_item(
    db: Session,
    inbox_id: uuid.UUID,
    payload: InboxConvertRequest,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        from app.models.execution import Task

        item = tx.scalar(
            select(InboxItem).where(InboxItem.id == inbox_id, InboxItem.deleted_at.is_(None)).with_for_update()
        )
        if item is None:
            raise EntityNotFoundError("Inbox item not found.")
        if item.converted_entity_id is not None or item.status == "processed":
            raise DomainConflictError("Inbox item has already been converted or processed.")

        target_id: uuid.UUID
        if payload.target_type == "resource":
            extracted_urls = extract_urls_from_text(item.content)
            candidate_url = payload.url or item.url or (extracted_urls[0] if extracted_urls else None)
            if not candidate_url:
                raise DomainValidationError("Inbox item does not contain a valid HTTP/HTTPS URL to convert into a Resource.")
            url_check = validate_safe_url(candidate_url)
            if not url_check.valid or not url_check.url or not url_check.normalized_url:
                raise DomainValidationError(url_check.error or "Invalid URL.")
            dup = tx.execute(
                select(Resource.id, Resource.title).where(
                    Resource.normalized_url == url_check.normalized_url,
                    Resource.deleted_at.is_(None),
                )
            ).first()
            if dup is not None:
                raise DomainConflictError(f'Duplicate URL detected: already saved as "{dup.title}".')
            validate_collection_active(tx, payload.collection_id)
            det = detect_platform_and_type(url_check.url)
            target_id = register_workspace_entity(tx, entity_type="resource")
            res = Resource(
                id=target_id,
                entity_type="resource",
                title=(payload.title or item.title or det.suggested_title).strip(),
                url=url_check.url,
                normalized_url=url_check.normalized_url,
                content_type=det.content_type,
                source_platform=det.platform,
                personal_notes=item.content if item.content != url_check.url else "",
                reason_for_saving="Triaged from Inbox",
                collection_id=payload.collection_id,
                priority=payload.priority,
                status="unread",
            )
            tx.add(res)
            tx.flush()
            if item.attachment_id:
                sync_entity_relations(
                    tx,
                    source_id=target_id,
                    source_type="resource",
                    target_ids=[item.attachment_id],
                    target_type="attachment",
                    relation_kind="attached_file",
                )
            record_activity(tx, action="Saved resource", entity_type="resource", entity_id=target_id, entity_title=res.title)

        elif payload.target_type == "note":
            validate_collection_active(tx, payload.collection_id)
            paragraphs = [f"<p>{html.escape(line)}</p>" for line in (item.content.splitlines() or [""])]
            raw_html = "".join(paragraphs)
            safe_html = sanitize_rich_html(raw_html)
            plain = strip_html_to_text(safe_html)
            target_id = register_workspace_entity(tx, entity_type="note")
            note = Note(
                id=target_id,
                entity_type="note",
                title=(payload.title or item.title or "Inbox Note").strip() or "Inbox Note",
                content_html=safe_html,
                plain_text=plain,
                collection_id=payload.collection_id,
            )
            tx.add(note)
            tx.flush()
            wiki_links = extract_linked_note_ids_from_html(safe_html)
            if wiki_links:
                sync_note_links(tx, source_note_id=target_id, target_note_ids=wiki_links)
            if item.attachment_id:
                sync_entity_relations(
                    tx,
                    source_id=target_id,
                    source_type="note",
                    target_ids=[item.attachment_id],
                    target_type="attachment",
                    relation_kind="attached_file",
                )
            record_activity(tx, action="Created note", entity_type="note", entity_id=target_id, entity_title=note.title)

        else:  # task
            due_d = parse_date_only(payload.due_date)
            sched_d = parse_date_only(payload.scheduled_date)
            if payload.project_id is not None:
                from app.domains.relationships import ensure_target_exists_and_active

                ensure_target_exists_and_active(tx, entity_id=payload.project_id, expected_type="project")
            target_id = register_workspace_entity(tx, entity_type="task")
            task = Task(
                id=target_id,
                entity_type="task",
                title=(payload.title or item.title or item.content[:70] or "Inbox Task").strip(),
                description=item.content,
                status="todo",
                priority=payload.priority,
                due_date=due_d,
                scheduled_date=sched_d,
                project_id=payload.project_id,
            )
            tx.add(task)
            tx.flush()
            record_activity(tx, action="Created task", entity_type="task", entity_id=target_id, entity_title=task.title)

        item.status = "processed"
        item.converted_entity_type = payload.target_type
        item.converted_entity_id = target_id
        record_activity(
            tx,
            action=f"Converted inbox item to {payload.target_type}",
            entity_type="inbox",
            entity_id=item.id,
            entity_title=item.title,
        )
        tx.flush()
        tx.refresh(item)
        resp = InboxConvertResponse(
            inbox_item=_to_inbox_read(item),
            converted_type=payload.target_type,
            converted_id=target_id,
        )
        return resp.model_dump(mode="json", by_alias=True), 201

    return run_idempotent(
        db,
        scope_key=f"POST:/api/v1/inbox/{inbox_id}/convert",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )
