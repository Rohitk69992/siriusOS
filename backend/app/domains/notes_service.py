from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import DomainValidationError, EntityNotFoundError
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
    ensure_version_bumped,
    map_integrity_error,
    record_activity,
    register_workspace_entity,
)
from app.models.notes import Note, NoteLink, NoteRevision, NoteTag
from app.schemas.notes_library import (
    NoteCreate,
    NoteRead,
    NoteRevisionCreate,
    NoteRevisionRead,
    NoteSummaryRead,
    NoteTreeNode,
    NoteUpdate,
)


def _to_revision_read(rev: NoteRevision) -> NoteRevisionRead:
    return NoteRevisionRead(
        id=rev.id,
        note_id=rev.note_id,
        timestamp=rev.revision_timestamp,
        summary=rev.summary,
        title=rev.title,
        content_html=rev.content_html,
        content_json=rev.content_json,
    )


def _hydrate_notes(db: Session, rows: list[Note], *, include_revisions: bool = True) -> list[NoteRead]:
    if not rows:
        return []
    ids = [n.id for n in rows]
    tag_map = fetch_tag_ids_map(db, join_model=NoteTag, fk_column_name="note_id", entity_ids=ids)
    rel_map = fetch_relations_map(
        db,
        source_ids=ids,
        source_type="note",
        relation_kinds=("cites", "documents", "explains", "attached_file"),
    )

    wiki_map: dict[uuid.UUID, list[uuid.UUID]] = {nid: [] for nid in ids}
    link_rows = db.execute(
        select(NoteLink.source_note_id, NoteLink.target_note_id).where(NoteLink.source_note_id.in_(ids))
    ).all()
    for src, tgt in link_rows:
        wiki_map[src].append(tgt)

    rev_map: dict[uuid.UUID, list[NoteRevisionRead]] = {nid: [] for nid in ids}
    if include_revisions:
        revs = list(
            db.scalars(
                select(NoteRevision)
                .where(NoteRevision.note_id.in_(ids))
                .order_by(NoteRevision.revision_timestamp.desc(), NoteRevision.id.desc())
            ).all()
        )
        for rv in revs:
            if len(rev_map[rv.note_id]) < 50:
                rev_map[rv.note_id].append(_to_revision_read(rv))

    return [
        NoteRead(
            id=n.id,
            title=n.title,
            content_html=n.content_html,
            content_json=n.content_json,
            plain_text=n.plain_text,
            parent_id=n.parent_id,
            sort_order=n.sort_order,
            icon=n.icon,
            collection_id=n.collection_id,
            tag_ids=tag_map.get(n.id, []),
            linked_note_ids=wiki_map.get(n.id, []),
            linked_resource_ids=rel_map.get((n.id, "cites"), []),
            linked_project_ids=rel_map.get((n.id, "documents"), []),
            linked_topic_ids=rel_map.get((n.id, "explains"), []),
            attachment_ids=rel_map.get((n.id, "attached_file"), []),
            revisions=rev_map.get(n.id, []),
            favorite=n.favorite,
            pinned=n.pinned,
            last_opened_at=n.last_opened_at,
            version=n.version,
            archived_at=n.archived_at,
            deleted_at=n.deleted_at,
            created_at=n.created_at,
            updated_at=n.updated_at,
        )
        for n in rows
    ]


def _check_note_cycle(db: Session, *, note_id: uuid.UUID, parent_id: uuid.UUID | None) -> None:
    if parent_id is None:
        return
    if parent_id == note_id:
        raise DomainValidationError("Cannot nest a note inside itself or one of its child pages.")
    visited: set[uuid.UUID] = {note_id}
    curr: uuid.UUID | None = parent_id
    depth = 0
    while curr is not None:
        if curr in visited:
            raise DomainValidationError("Cannot nest a note inside itself or one of its child pages.")
        visited.add(curr)
        row = db.execute(select(Note.parent_id, Note.deleted_at).where(Note.id == curr)).first()
        if row is None:
            raise DomainValidationError(f"Parent note {curr} does not exist.")
        if row.deleted_at is not None:
            raise DomainValidationError(f"Parent note {curr} is in Trash.")
        curr = row.parent_id
        depth += 1
        if depth > 128:
            raise DomainValidationError("Note hierarchy depth exceeds maximum allowed depth (128).")


def list_notes(
    db: Session,
    *,
    search: str | None = None,
    collection_id: uuid.UUID | None = None,
    parent_id: uuid.UUID | None = None,
    top_level_only: bool = False,
    tag_id: uuid.UUID | None = None,
    favorite: bool | None = None,
    include_archived: bool = False,
    include_deleted: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NoteSummaryRead], int]:
    stmt = select(Note)
    if not include_deleted:
        stmt = stmt.where(Note.deleted_at.is_(None))
    if not include_archived:
        stmt = stmt.where(Note.archived_at.is_(None))
    if collection_id is not None:
        stmt = stmt.where(Note.collection_id == collection_id)
    if top_level_only:
        stmt = stmt.where(Note.parent_id.is_(None))
    elif parent_id is not None:
        stmt = stmt.where(Note.parent_id == parent_id)
    if tag_id is not None:
        stmt = stmt.where(Note.id.in_(select(NoteTag.note_id).where(NoteTag.tag_id == tag_id)))
    if favorite is not None:
        stmt = stmt.where(Note.favorite.is_(favorite))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(or_(Note.title.ilike(pat), Note.plain_text.ilike(pat)))

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(Note.sort_order.asc(), Note.updated_at.desc(), Note.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    tag_map = fetch_tag_ids_map(db, join_model=NoteTag, fk_column_name="note_id", entity_ids=[r.id for r in rows])
    items = [
        NoteSummaryRead(
            id=n.id,
            title=n.title,
            plain_text=n.plain_text,
            parent_id=n.parent_id,
            sort_order=n.sort_order,
            icon=n.icon,
            collection_id=n.collection_id,
            tag_ids=tag_map.get(n.id, []),
            favorite=n.favorite,
            pinned=n.pinned,
            last_opened_at=n.last_opened_at,
            version=n.version,
            archived_at=n.archived_at,
            deleted_at=n.deleted_at,
            created_at=n.created_at,
            updated_at=n.updated_at,
        )
        for n in rows
    ]
    return items, int(total)


def get_note_tree(db: Session, *, include_archived: bool = False) -> list[NoteTreeNode]:
    items, _total = list_notes(
        db,
        include_archived=include_archived,
        include_deleted=False,
        limit=500,
        offset=0,
    )
    by_id: dict[uuid.UUID, NoteTreeNode] = {
        it.id: NoteTreeNode(**it.model_dump(), children=[]) for it in items
    }
    roots: list[NoteTreeNode] = []
    for it in items:
        node = by_id[it.id]
        if it.parent_id and it.parent_id in by_id:
            by_id[it.parent_id].children.append(node)
        else:
            roots.append(node)
    return roots


def create_note(db: Session, payload: NoteCreate) -> NoteRead:
    acquire_domain_lock(db, "hierarchy:notes")
    validate_collection_active(db, payload.collection_id)
    safe_html = sanitize_rich_html(payload.content_html)
    plain = strip_html_to_text(safe_html)
    clean_title = payload.title.strip() or "Untitled note"

    uid = register_workspace_entity(db, entity_type="note")
    _check_note_cycle(db, note_id=uid, parent_id=payload.parent_id)

    row = Note(
        id=uid,
        entity_type="note",
        title=clean_title,
        content_html=safe_html,
        content_json=payload.content_json,
        plain_text=plain,
        parent_id=payload.parent_id,
        sort_order=payload.sort_order,
        icon=payload.icon.strip() if payload.icon else None,
        collection_id=payload.collection_id,
        favorite=payload.favorite,
        pinned=payload.pinned,
    )
    try:
        db.add(row)
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    merged_wiki_links = dedupe_uuids([*payload.linked_note_ids, *extract_linked_note_ids_from_html(safe_html)])
    sync_tag_links(db, join_model=NoteTag, fk_column_name="note_id", entity_id=row.id, tag_ids=payload.tag_ids)
    sync_note_links(db, source_note_id=row.id, target_note_ids=merged_wiki_links)
    sync_entity_relations(db, source_id=row.id, source_type="note", target_ids=payload.linked_resource_ids, target_type="resource", relation_kind="cites")
    sync_entity_relations(db, source_id=row.id, source_type="note", target_ids=payload.linked_project_ids, target_type="project", relation_kind="documents")
    sync_entity_relations(db, source_id=row.id, source_type="note", target_ids=payload.linked_topic_ids, target_type="learning_topic", relation_kind="explains")
    sync_entity_relations(db, source_id=row.id, source_type="note", target_ids=payload.attachment_ids, target_type="attachment", relation_kind="attached_file")
    if payload.pinned:
        sync_pinned_flag(db, entity_type="note", entity_id=row.id, pinned=True)

    record_activity(db, action="Created note", entity_type="note", entity_id=row.id, entity_title=row.title)
    db.flush()
    db.refresh(row)
    return _hydrate_notes(db, [row])[0]


def get_note(db: Session, note_id: uuid.UUID, *, include_deleted: bool = False) -> NoteRead:
    stmt = select(Note).where(Note.id == note_id)
    if not include_deleted:
        stmt = stmt.where(Note.deleted_at.is_(None))
    row = db.scalar(stmt)
    if row is None:
        raise EntityNotFoundError("Note not found.")
    return _hydrate_notes(db, [row])[0]


def update_note(
    db: Session,
    note_id: uuid.UUID,
    payload: NoteUpdate,
    *,
    if_match_version: int | None = None,
) -> NoteRead:
    acquire_domain_lock(db, "hierarchy:notes")
    row = db.scalar(
        select(Note).where(Note.id == note_id, Note.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Note not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    if payload.record_revision:
        db.add(
            NoteRevision(
                note_id=row.id,
                revision_timestamp=datetime.now(timezone.utc),
                summary=(payload.revision_summary or "Manual snapshot").strip() or "Manual snapshot",
                title=row.title,
                content_html=row.content_html,
                content_json=row.content_json,
            )
        )

    fields = payload.model_fields_set
    if "title" in fields and payload.title is not None:
        row.title = payload.title.strip() or "Untitled note"
    if "content_html" in fields and payload.content_html is not None:
        row.content_html = sanitize_rich_html(payload.content_html)
        row.plain_text = strip_html_to_text(row.content_html)
    if "content_json" in fields:
        row.content_json = payload.content_json
    if "parent_id" in fields:
        _check_note_cycle(db, note_id=row.id, parent_id=payload.parent_id)
        row.parent_id = payload.parent_id
    if "sort_order" in fields and payload.sort_order is not None:
        row.sort_order = payload.sort_order
    if "icon" in fields:
        row.icon = payload.icon.strip() if payload.icon else None
    if "collection_id" in fields:
        validate_collection_active(db, payload.collection_id)
        row.collection_id = payload.collection_id
    if "favorite" in fields and payload.favorite is not None:
        row.favorite = payload.favorite
    if "pinned" in fields and payload.pinned is not None:
        row.pinned = payload.pinned
        sync_pinned_flag(db, entity_type="note", entity_id=row.id, pinned=payload.pinned)
    if "last_opened_at" in fields:
        row.last_opened_at = payload.last_opened_at
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    if "tag_ids" in fields and payload.tag_ids is not None:
        sync_tag_links(db, join_model=NoteTag, fk_column_name="note_id", entity_id=row.id, tag_ids=payload.tag_ids)

    if "linked_note_ids" in fields or "content_html" in fields:
        base_links = (
            payload.linked_note_ids
            if ("linked_note_ids" in fields and payload.linked_note_ids is not None)
            else list(db.scalars(select(NoteLink.target_note_id).where(NoteLink.source_note_id == row.id)).all())
        )
        html_links = extract_linked_note_ids_from_html(row.content_html)
        sync_note_links(db, source_note_id=row.id, target_note_ids=[*base_links, *html_links])

    if "linked_resource_ids" in fields and payload.linked_resource_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="note", target_ids=payload.linked_resource_ids, target_type="resource", relation_kind="cites")
    if "linked_project_ids" in fields and payload.linked_project_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="note", target_ids=payload.linked_project_ids, target_type="project", relation_kind="documents")
    if "linked_topic_ids" in fields and payload.linked_topic_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="note", target_ids=payload.linked_topic_ids, target_type="learning_topic", relation_kind="explains")
    if "attachment_ids" in fields and payload.attachment_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="note", target_ids=payload.attachment_ids, target_type="attachment", relation_kind="attached_file")

    if payload.record_revision:
        record_activity(db, action="Updated note", entity_type="note", entity_id=row.id, entity_title=row.title)

    ensure_version_bumped(db, row, baseline_version=baseline_version)
    return _hydrate_notes(db, [row])[0]


def soft_delete_note(
    db: Session,
    note_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> NoteRead:
    acquire_domain_lock(db, "hierarchy:notes")
    row = db.scalar(select(Note).where(Note.id == note_id, Note.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Note not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    row.deleted_at = datetime.now(timezone.utc)
    for child in db.scalars(select(Note).where(Note.parent_id == row.id).with_for_update()).all():
        child.parent_id = None
    record_activity(db, action="Moved note to Trash", entity_type="note", entity_id=row.id, entity_title=row.title)
    db.flush()
    db.refresh(row)
    return _hydrate_notes(db, [row])[0]


def duplicate_note(db: Session, note_id: uuid.UUID) -> NoteRead:
    src = get_note(db, note_id)
    create_payload = NoteCreate(
        title=f"{src.title} (Copy)"[:400],
        content_html=src.content_html,
        content_json=src.content_json,
        parent_id=src.parent_id,
        sort_order=src.sort_order + 1,
        icon=src.icon,
        collection_id=src.collection_id,
        tag_ids=src.tag_ids,
        linked_note_ids=src.linked_note_ids,
        linked_resource_ids=src.linked_resource_ids,
        linked_project_ids=src.linked_project_ids,
        linked_topic_ids=src.linked_topic_ids,
        attachment_ids=src.attachment_ids,
        favorite=False,
        pinned=False,
    )
    return create_note(db, create_payload)


def list_note_revisions(
    db: Session,
    note_id: uuid.UUID,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[NoteRevisionRead], int]:
    exists = db.scalar(select(Note.id).where(Note.id == note_id, Note.deleted_at.is_(None)))
    if exists is None:
        raise EntityNotFoundError("Note not found.")
    stmt = select(NoteRevision).where(NoteRevision.note_id == note_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(NoteRevision.revision_timestamp.desc(), NoteRevision.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [_to_revision_read(r) for r in rows], int(total)


def create_note_revision(
    db: Session,
    note_id: uuid.UUID,
    payload: NoteRevisionCreate,
    *,
    if_match_version: int | None = None,
) -> NoteRevisionRead:
    row = db.scalar(select(Note).where(Note.id == note_id, Note.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Note not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
        required=False,
    )
    rev = NoteRevision(
        note_id=row.id,
        revision_timestamp=datetime.now(timezone.utc),
        summary=payload.summary.strip() or "Manual snapshot",
        title=row.title,
        content_html=row.content_html,
        content_json=row.content_json,
    )
    db.add(rev)
    db.flush()
    db.refresh(rev)
    return _to_revision_read(rev)


def restore_note_revision(
    db: Session,
    note_id: uuid.UUID,
    revision_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
    expected_version: int | None = None,
) -> NoteRead:
    row = db.scalar(select(Note).where(Note.id == note_id, Note.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Note not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version
    rev = db.scalar(
        select(NoteRevision).where(NoteRevision.id == revision_id, NoteRevision.note_id == note_id)
    )
    if rev is None:
        raise EntityNotFoundError("Note revision not found.")

    # Non-destructively archive current content before restoring revision
    db.add(
        NoteRevision(
            note_id=row.id,
            revision_timestamp=datetime.now(timezone.utc),
            summary=f"Pre-restore backup (before restoring '{rev.summary[:80]}')",
            title=row.title,
            content_html=row.content_html,
            content_json=row.content_json,
        )
    )

    row.title = rev.title
    row.content_html = sanitize_rich_html(rev.content_html)
    row.content_json = rev.content_json
    row.plain_text = strip_html_to_text(row.content_html)
    html_links = extract_linked_note_ids_from_html(row.content_html)
    existing_links = list(db.scalars(select(NoteLink.target_note_id).where(NoteLink.source_note_id == row.id)).all())
    sync_note_links(db, source_note_id=row.id, target_note_ids=[*existing_links, *html_links])

    record_activity(db, action="Restored note revision", entity_type="note", entity_id=row.id, entity_title=row.title)
    ensure_version_bumped(db, row, baseline_version=baseline_version)
    return _hydrate_notes(db, [row])[0]
