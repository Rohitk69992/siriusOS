from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable, Sequence
import uuid

from sqlalchemy import any_, delete, func, select
from sqlalchemy.orm import Session

from app.core.exceptions import DomainValidationError
from app.domains.shared import dedupe_uuids, verify_registry_entity
from app.models.execution import Project, Task
from app.models.databases import CustomDatabase
from app.models.knowledge import Collection, InboxItem, Resource, Tag
from app.models.learning import LearningTopic, LearningTrack
from app.models.library import Attachment
from app.models.notes import Note, NoteLink
from app.models.planning import CalendarEvent, Goal
from app.models.relations import EntityRelation
from app.models.workspace import PinnedItem

_MODEL_BY_TYPE: dict[str, type[Any]] = {  # type: ignore[name-defined]
    "resource": Resource,
    "note": Note,
    "task": Task,
    "project": Project,
    "collection": Collection,
    "attachment": Attachment,
    "learning_track": LearningTrack,
    "learning_topic": LearningTopic,
    "goal": Goal,
    "calendar_event": CalendarEvent,
    "inbox": InboxItem,
    "database": CustomDatabase,
}


def ensure_target_exists_and_active(
    db: Session,
    *,
    entity_id: uuid.UUID,
    expected_type: str,
) -> None:
    verify_registry_entity(db, entity_id=entity_id, expected_type=expected_type)
    model_cls = _MODEL_BY_TYPE.get(expected_type)
    if model_cls is not None and hasattr(model_cls, "deleted_at"):
        deleted_at = db.scalar(select(model_cls.deleted_at).where(model_cls.id == entity_id))
        if deleted_at is not None:
            raise DomainValidationError(
                f"Referenced {expected_type.replace('_', ' ')} ({entity_id}) is currently in Trash."
            )


def validate_collection_active(db: Session, collection_id: uuid.UUID | None) -> None:
    if collection_id is None:
        return
    row = db.execute(
        select(Collection.id, Collection.deleted_at).where(Collection.id == collection_id)
    ).first()
    if row is None:
        raise DomainValidationError(f"Referenced collection {collection_id} does not exist.")
    if row.deleted_at is not None:
        raise DomainValidationError(f"Referenced collection {collection_id} is currently in Trash.")


def validate_tags_exist(db: Session, tag_ids: Iterable[uuid.UUID]) -> list[uuid.UUID]:
    clean_ids = dedupe_uuids(tag_ids)
    if not clean_ids:
        return []
    found = set(db.scalars(select(Tag.id).where(Tag.id.in_(clean_ids))).all())
    missing = [str(tid) for tid in clean_ids if tid not in found]
    if missing:
        raise DomainValidationError(f"Referenced tag IDs do not exist: {', '.join(missing)}.")
    return clean_ids


def sync_tag_links(
    db: Session,
    *,
    join_model: type[Any],  # type: ignore[name-defined]
    fk_column_name: str,
    entity_id: uuid.UUID,
    tag_ids: Iterable[uuid.UUID],
) -> list[uuid.UUID]:
    clean_ids = validate_tags_exist(db, tag_ids)
    fk_col = getattr(join_model, fk_column_name)
    db.execute(delete(join_model).where(fk_col == entity_id))
    for tid in clean_ids:
        db.add(join_model(**{fk_column_name: entity_id, "tag_id": tid}))
    return clean_ids


def fetch_tag_ids_map(
    db: Session,
    *,
    join_model: type[Any],  # type: ignore[name-defined]
    fk_column_name: str,
    entity_ids: Sequence[uuid.UUID],
) -> dict[uuid.UUID, list[uuid.UUID]]:
    result: dict[uuid.UUID, list[uuid.UUID]] = {eid: [] for eid in entity_ids}
    if not entity_ids:
        return result
    fk_col = getattr(join_model, fk_column_name)
    rows = db.execute(
        select(fk_col, join_model.tag_id).where(fk_col.in_(entity_ids))
    ).all()
    for eid, tid in rows:
        result[eid].append(tid)
    return result


def sync_entity_relations(
    db: Session,
    *,
    source_id: uuid.UUID,
    source_type: str,
    target_ids: Iterable[uuid.UUID],
    target_type: str,
    relation_kind: str,
) -> list[uuid.UUID]:
    clean_targets = [
        tid for tid in dedupe_uuids(target_ids)
        if not (tid == source_id and target_type == source_type)
    ]
    for tid in clean_targets:
        ensure_target_exists_and_active(db, entity_id=tid, expected_type=target_type)

    db.execute(
        delete(EntityRelation).where(
            EntityRelation.source_id == source_id,
            EntityRelation.source_type == source_type,
            EntityRelation.target_type == target_type,
            EntityRelation.relation_kind == relation_kind,
        )
    )
    for tid in clean_targets:
        db.add(
            EntityRelation(
                source_id=source_id,
                source_type=source_type,
                target_id=tid,
                target_type=target_type,
                relation_kind=relation_kind,
            )
        )
    return clean_targets


def fetch_relations_map(
    db: Session,
    *,
    source_ids: Sequence[uuid.UUID],
    source_type: str,
    relation_kinds: Sequence[str],
) -> dict[tuple[uuid.UUID, str], list[uuid.UUID]]:
    out: dict[tuple[uuid.UUID, str], list[uuid.UUID]] = {}
    if not source_ids or not relation_kinds:
        return out
    rows = db.execute(
        select(
            EntityRelation.source_id,
            EntityRelation.relation_kind,
            EntityRelation.target_id,
        ).where(
            EntityRelation.source_id == any_(list(source_ids)),
            EntityRelation.source_type == source_type,
            EntityRelation.relation_kind.in_(relation_kinds),
        )
    ).all()
    for src_id, kind, tgt_id in rows:
        out.setdefault((src_id, kind), []).append(tgt_id)
    return out


def sync_note_links(
    db: Session,
    *,
    source_note_id: uuid.UUID,
    target_note_ids: Iterable[uuid.UUID],
) -> list[uuid.UUID]:
    clean_targets = [nid for nid in dedupe_uuids(target_note_ids) if nid != source_note_id]
    for nid in clean_targets:
        ensure_target_exists_and_active(db, entity_id=nid, expected_type="note")
    db.execute(delete(NoteLink).where(NoteLink.source_note_id == source_note_id))
    for nid in clean_targets:
        db.add(NoteLink(source_note_id=source_note_id, target_note_id=nid))
    return clean_targets


def sync_pinned_flag(
    db: Session,
    *,
    entity_type: str,
    entity_id: uuid.UUID,
    pinned: bool,
) -> None:
    existing = db.scalar(
        select(PinnedItem).where(
            PinnedItem.entity_type == entity_type,
            PinnedItem.entity_id == entity_id,
        )
    )
    if pinned and existing is None:
        max_order = db.scalar(select(func.coalesce(func.max(PinnedItem.sort_order), -1))) or -1
        db.add(
            PinnedItem(
                entity_type=entity_type,
                entity_id=entity_id,
                sort_order=int(max_order) + 1,
                created_at=datetime.now(timezone.utc),
            )
        )
    elif not pinned and existing is not None:
        db.delete(existing)
