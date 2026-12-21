from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
import uuid

from sqlalchemy import any_, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import AppSecuritySettings
from app.core.exceptions import DomainConflictError, DomainValidationError, EntityNotFoundError
from app.domains.relationships import (
    ensure_target_exists_and_active,
    fetch_relations_map,
    sync_entity_relations,
)
from app.domains.shared import (
    acquire_domain_lock,
    add_days_to_date_key,
    check_version_precondition,
    clamp_pct,
    dedupe_uuids,
    ensure_version_bumped,
    get_today_date_key,
    map_integrity_error,
    parse_date_only,
    purge_workspace_entity,
    record_activity,
    register_workspace_entity,
    require_date_only,
    run_idempotent,
)
from app.models.learning import (
    LearningActivity,
    LearningModule,
    LearningPracticeQuestion,
    LearningRevisionAttempt,
    LearningSession,
    LearningTopic,
    LearningTrack,
    LearningTrackPrerequisite,
)
from app.models.workspace import WorkspacePreferences
from app.schemas.learning_databases import (
    LearningActivityInput,
    LearningActivityRead,
    LearningActivityUpdate,
    LearningModuleInput,
    LearningModuleRead,
    LearningModuleUpdate,
    LearningSessionCreate,
    LearningSessionRead,
    LearningTopicInput,
    LearningTopicRead,
    LearningTopicUpdate,
    LearningTrackCreate,
    LearningTrackRead,
    LearningTrackUpdate,
    PracticeQuestionInput,
    PracticeQuestionRead,
    PracticeQuestionUpdate,
    RevisionAttemptCreate,
    RevisionAttemptRead,
    RevisionAttemptResponse,
    RevisionQueueItemRead,
    RevisionQueueResponse,
    RevisionScheduleUpdate,
    SkillTopicRead,
    SkillTrackSummaryRead,
    SkillsSummaryResponse,
)

DEFAULT_REVISION_INTERVALS = [1, 3, 7, 14, 30]

COMPETENCY_LABELS: dict[str, str] = {
    "0": "Level 0 — Not started",
    "1": "Level 1 — Introduced",
    "2": "Level 2 — Understands theory",
    "3": "Level 3 — Implements with assistance",
    "4": "Level 4 — Implements independently",
    "5": "Level 5 — Teaches & optimizes independently",
}


def _check_track_prereq_cycle(
    db: Session,
    *,
    track_id: uuid.UUID,
    prereq_ids: list[uuid.UUID],
) -> None:
    if not prereq_ids:
        return
    if track_id in prereq_ids:
        raise DomainValidationError("A learning track cannot be a prerequisite of itself.")

    rows = db.execute(
        select(LearningTrackPrerequisite.track_id, LearningTrackPrerequisite.prerequisite_track_id)
    ).all()
    adj: dict[uuid.UUID, set[uuid.UUID]] = {}
    for tid, pid in rows:
        if tid != track_id:
            adj.setdefault(tid, set()).add(pid)
    adj[track_id] = set(prereq_ids)

    visited: set[uuid.UUID] = set()
    stack = list(prereq_ids)
    while stack:
        cur = stack.pop()
        if cur == track_id:
            raise DomainValidationError("Circular learning track prerequisite dependency detected.")
        if cur in visited:
            continue
        visited.add(cur)
        stack.extend(adj.get(cur, ()))


def _hydrate_topics(db: Session, topic_rows: list[LearningTopic]) -> list[LearningTopicRead]:
    if not topic_rows:
        return []
    tids = [t.id for t in topic_rows]
    rel_map = fetch_relations_map(
        db,
        source_ids=tids,
        source_type="learning_topic",
        relation_kinds=("uses", "documented_by"),
    )

    acts_map: dict[uuid.UUID, list[LearningActivityRead]] = {tid: [] for tid in tids}
    for act in db.scalars(
        select(LearningActivity)
        .where(LearningActivity.topic_id == any_(tids))
        .order_by(LearningActivity.topic_id, LearningActivity.sort_order.asc(), LearningActivity.id.asc())
    ).all():
        acts_map[act.topic_id].append(
            LearningActivityRead(
                id=act.id,
                title=act.title,
                kind=act.kind,  # type: ignore[arg-type]
                completed=act.completed,
                resource_id=act.resource_id,
                note_id=act.note_id,
                estimated_minutes=act.estimated_minutes,
                sort_order=act.sort_order,
            )
        )

    q_map: dict[uuid.UUID, list[PracticeQuestionRead]] = {tid: [] for tid in tids}
    for q in db.scalars(
        select(LearningPracticeQuestion)
        .where(LearningPracticeQuestion.topic_id == any_(tids))
        .order_by(
            LearningPracticeQuestion.topic_id,
            LearningPracticeQuestion.sort_order.asc(),
            LearningPracticeQuestion.id.asc(),
        )
    ).all():
        q_map[q.topic_id].append(
            PracticeQuestionRead(
                id=q.id,
                prompt=q.prompt,
                answer=q.answer,
                difficulty=q.difficulty,  # type: ignore[arg-type]
                sort_order=q.sort_order,
            )
        )

    rev_map: dict[uuid.UUID, list[RevisionAttemptRead]] = {tid: [] for tid in tids}
    for att in db.scalars(
        select(LearningRevisionAttempt)
        .where(LearningRevisionAttempt.topic_id == any_(tids))
        .order_by(LearningRevisionAttempt.topic_id, LearningRevisionAttempt.attempted_at.desc(), LearningRevisionAttempt.id.desc())
    ).all():
        rev_map[att.topic_id].append(
            RevisionAttemptRead(
                id=att.id,
                timestamp=att.attempted_at,
                confidence=int(att.confidence),
                notes=att.notes,
                next_date=att.next_date.isoformat(),
            )
        )

    out: list[LearningTopicRead] = []
    for t in topic_rows:
        out.append(
            LearningTopicRead(
                id=t.id,
                track_id=t.track_id,
                module_id=t.module_id,
                title=t.title,
                description=t.description,
                completed=t.completed,
                competency_level=int(t.competency_level),
                resource_ids=rel_map.get((t.id, "uses"), []),
                note_ids=rel_map.get((t.id, "documented_by"), []),
                activities=acts_map.get(t.id, []),
                next_revision_date=t.next_revision_date.isoformat() if t.next_revision_date else None,
                revision_interval_days=t.revision_interval_days,
                last_revised_at=t.last_revised_at,
                recall_confidence=int(t.recall_confidence) if t.recall_confidence is not None else None,
                practice_questions=q_map.get(t.id, []),
                revision_history=rev_map.get(t.id, []),
                sort_order=t.sort_order,
                version=t.version,
            )
        )
    return out


def _hydrate_tracks(db: Session, tracks: list[LearningTrack], *, summary: bool = False) -> list[LearningTrackRead]:
    if not tracks:
        return []
    track_ids = [tr.id for tr in tracks]
    rel_map = fetch_relations_map(
        db,
        source_ids=track_ids,
        source_type="learning_track",
        relation_kinds=("uses", "documented_by"),
    )

    prereq_map: dict[uuid.UUID, list[uuid.UUID]] = {tid: [] for tid in track_ids}
    for pr in db.scalars(
        select(LearningTrackPrerequisite).where(LearningTrackPrerequisite.track_id.in_(track_ids))
    ).all():
        prereq_map[pr.track_id].append(pr.prerequisite_track_id)

    modules = list(
        db.scalars(
            select(LearningModule)
            .where(LearningModule.track_id.in_(track_ids))
            .order_by(LearningModule.track_id, LearningModule.sort_order.asc(), LearningModule.id.asc())
        ).all()
    )
    totals = {}
    if summary:
        t = LearningTopic
        stats = select(
            t.track_id, func.count(), func.count().filter(t.completed),
            func.count().filter(t.competency_level >= 4), func.sum(t.competency_level),
        ).where(t.track_id.in_(track_ids)).group_by(t.track_id)
        totals = {key: (total, done, mastered, points)
                  for key, total, done, mastered, points in db.execute(stats)}
    topics = [] if summary else list(
        db.scalars(
            select(LearningTopic)
            .where(LearningTopic.track_id.in_(track_ids))
            .order_by(LearningTopic.module_id, LearningTopic.sort_order.asc(), LearningTopic.id.asc())
        ).all()
    )
    hydrated_topics = _hydrate_topics(db, topics)
    topics_by_module: dict[uuid.UUID, list[LearningTopicRead]] = {m.id: [] for m in modules}
    topics_by_track: dict[uuid.UUID, list[LearningTopicRead]] = {tid: [] for tid in track_ids}
    for tp in hydrated_topics:
        topics_by_module.setdefault(tp.module_id, []).append(tp)
        topics_by_track.setdefault(tp.track_id, []).append(tp)

    mods_by_track: dict[uuid.UUID, list[LearningModuleRead]] = {tid: [] for tid in track_ids}
    for m in modules:
        mods_by_track[m.track_id].append(
            LearningModuleRead(
                id=m.id,
                title=m.title,
                description=m.description,
                sort_order=m.sort_order,
                version=m.version,
                topics=topics_by_module.get(m.id, []),
            )
        )

    out: list[LearningTrackRead] = []
    for tr in tracks:
        tr_topics = topics_by_track.get(tr.id, [])
        tot = len(tr_topics)
        comp = sum(1 for t in tr_topics if t.completed)
        mast = sum(1 for t in tr_topics if t.competency_level >= 4)
        avg_comp = round(sum(t.competency_level for t in tr_topics) / tot, 2) if tot > 0 else 0.0
        if summary:
            tot, comp, mast, points = totals.get(tr.id, (0, 0, 0, 0))
            avg_comp = round(points / tot, 2) if tot else 0.0
        pct = clamp_pct((comp / tot) * 100) if tot > 0 else 0
        out.append(
            LearningTrackRead(
                id=tr.id,
                name=tr.name,
                description=tr.description,
                objective=tr.objective,
                target_date=tr.target_date.isoformat() if tr.target_date else None,
                prerequisite_track_ids=prereq_map.get(tr.id, []),
                modules=mods_by_track.get(tr.id, []),
                resource_ids=rel_map.get((tr.id, "uses"), []),
                note_ids=rel_map.get((tr.id, "documented_by"), []),
                favorite=tr.favorite,
                completion_pct=pct,
                completed_topics=comp,
                total_topics=tot,
                average_competency=avg_comp,
                mastered_topics=mast,
                version=tr.version,
                archived_at=tr.archived_at,
                deleted_at=tr.deleted_at,
                created_at=tr.created_at,
                updated_at=tr.updated_at,
            )
        )
    return out


def _validate_activity_refs(db: Session, resource_id: uuid.UUID | None, note_id: uuid.UUID | None) -> None:
    if resource_id is not None:
        ensure_target_exists_and_active(db, entity_id=resource_id, expected_type="resource")
    if note_id is not None:
        ensure_target_exists_and_active(db, entity_id=note_id, expected_type="note")


def _insert_topic_children(
    db: Session,
    *,
    topic_id: uuid.UUID,
    inp: LearningTopicInput,
) -> None:
    for a_idx, act in enumerate(inp.activities):
        _validate_activity_refs(db, act.resource_id, act.note_id)
        db.add(
            LearningActivity(
                id=act.id or uuid.uuid4(),
                topic_id=topic_id,
                title=act.title.strip(),
                kind=act.kind,
                completed=act.completed,
                resource_id=act.resource_id,
                note_id=act.note_id,
                estimated_minutes=act.estimated_minutes,
                sort_order=a_idx,
            )
        )
    for q_idx, q in enumerate(inp.practice_questions):
        clean_prompt = q.prompt.strip()
        if not clean_prompt:
            raise DomainValidationError("Practice question prompt cannot be empty.")
        db.add(
            LearningPracticeQuestion(
                id=q.id or uuid.uuid4(),
                topic_id=topic_id,
                prompt=clean_prompt,
                answer=q.answer,
                difficulty=q.difficulty,
                sort_order=q_idx,
            )
        )
    sync_entity_relations(
        db,
        source_id=topic_id,
        source_type="learning_topic",
        target_ids=inp.resource_ids,
        target_type="resource",
        relation_kind="uses",
    )
    sync_entity_relations(
        db,
        source_id=topic_id,
        source_type="learning_topic",
        target_ids=inp.note_ids,
        target_type="note",
        relation_kind="documented_by",
    )


def list_learning_tracks(
    db: Session,
    *,
    summary: bool = False,
    search: str | None = None,
    favorite: bool | None = None,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[LearningTrackRead], int]:
    stmt = select(LearningTrack).where(LearningTrack.deleted_at.is_(None))
    if not include_archived:
        stmt = stmt.where(LearningTrack.archived_at.is_(None))
    if favorite is not None:
        stmt = stmt.where(LearningTrack.favorite.is_(favorite))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                LearningTrack.name.ilike(pat),
                LearningTrack.description.ilike(pat),
                LearningTrack.objective.ilike(pat),
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(LearningTrack.updated_at.desc(), LearningTrack.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return _hydrate_tracks(db, rows, summary=summary), int(total)


def revision_calendar(db: Session, start, selected):
    from datetime import timedelta, date
    from app.schemas.learning_databases import RevisionCalendar, RevisionPreview

    day = LearningTopic.next_revision_date
    active = (LearningTrack.archived_at.is_(None), LearningTrack.deleted_at.is_(None))
    if start > date.max - timedelta(days=42):
        raise DomainValidationError("Calendar range outside supported dates.")
    counts = (select(day, func.count()).select_from(LearningTopic)
              .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
              .where(*active, day.between(start, start + timedelta(days=41))).group_by(day))
    rows = (select(LearningTopic.id, LearningTopic.title, day)
            .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
            .where(*active, day.is_not(None)).order_by(day, LearningTopic.id))

    def preview(stmt):
        return [RevisionPreview(id=key, title=title, date=due.isoformat())
                for key, title, due in db.execute(stmt)]

    result = {key.isoformat(): count for key, count in db.execute(counts)}
    if selected.isoformat() not in result:
        result[selected.isoformat()] = db.scalar(select(func.count()).select_from(rows.where(day == selected).subquery()))
    return RevisionCalendar(counts=result, selected=preview(rows.where(day == selected).limit(4)),
                            upcoming=preview(rows.limit(5)))


def list_track_topics(db: Session, track_id: uuid.UUID, limit: int, offset: int, *,
                      module_id: uuid.UUID | None = None, search: str | None = None,
                      version: int | None = None):
    track = db.scalar(select(LearningTrack).where(
        LearningTrack.id == track_id, LearningTrack.deleted_at.is_(None)))
    if track is None:
        raise EntityNotFoundError("Learning track not found.")
    check_version_precondition(current_version=track.version, expected_version=version, required=False)
    query = select(LearningTopic).where(LearningTopic.track_id == track_id)
    if module_id is not None:
        query = query.where(LearningTopic.module_id == module_id)
    if search and search.strip():
        query = query.where(LearningTopic.title.icontains(search.strip(), autoescape=True))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.order_by(
        LearningTopic.module_id, LearningTopic.sort_order, LearningTopic.id
    ).offset(offset).limit(limit)).all()
    items = _hydrate_topics(db, list(rows))
    if version is not None:
        latest = db.scalar(select(LearningTrack.version).where(LearningTrack.id == track_id))
        if latest != version:
            raise DomainConflictError("Track changed during paging. Refresh the outline.")
    return items, int(total or 0)


def create_learning_track(db: Session, payload: LearningTrackCreate) -> LearningTrackRead:
    clean_name = payload.name.strip()
    if not clean_name:
        raise DomainValidationError("Learning track name cannot be empty.")

    acquire_domain_lock(db, "dag:learning_track_prereqs")
    clean_prereqs = dedupe_uuids(payload.prerequisite_track_ids)
    for pid in clean_prereqs:
        ensure_target_exists_and_active(db, entity_id=pid, expected_type="learning_track")

    track_id = register_workspace_entity(db, entity_type="learning_track")
    _check_track_prereq_cycle(db, track_id=track_id, prereq_ids=clean_prereqs)

    row = LearningTrack(
        id=track_id,
        entity_type="learning_track",
        name=clean_name,
        description=payload.description,
        objective=payload.objective,
        target_date=parse_date_only(payload.target_date),
        favorite=payload.favorite,
    )
    try:
        db.add(row)
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    for pid in clean_prereqs:
        db.add(LearningTrackPrerequisite(track_id=track_id, prerequisite_track_id=pid))

    for m_idx, mod_in in enumerate(payload.modules):
        clean_m_title = mod_in.title.strip()
        if not clean_m_title:
            raise DomainValidationError("Learning module title cannot be empty.")
        mod_id = mod_in.id or uuid.uuid4()
        db.add(
            LearningModule(
                id=mod_id,
                track_id=track_id,
                title=clean_m_title,
                description=mod_in.description,
                sort_order=mod_in.sort_order if mod_in.sort_order is not None else m_idx,
            )
        )
        db.flush()
        for t_idx, top_in in enumerate(mod_in.topics):
            clean_t_title = top_in.title.strip()
            if not clean_t_title:
                raise DomainValidationError("Learning topic title cannot be empty.")
            top_id = register_workspace_entity(db, entity_type="learning_topic", entity_id=top_in.id)
            db.add(
                LearningTopic(
                    id=top_id,
                    entity_type="learning_topic",
                    track_id=track_id,
                    module_id=mod_id,
                    title=clean_t_title,
                    description=top_in.description,
                    completed=top_in.completed,
                    competency_level=top_in.competency_level,
                    next_revision_date=parse_date_only(top_in.next_revision_date),
                    revision_interval_days=top_in.revision_interval_days,
                    recall_confidence=top_in.recall_confidence,
                    sort_order=top_in.sort_order if top_in.sort_order is not None else t_idx,
                )
            )
            db.flush()
            _insert_topic_children(db, topic_id=top_id, inp=top_in)

    sync_entity_relations(
        db,
        source_id=track_id,
        source_type="learning_track",
        target_ids=payload.resource_ids,
        target_type="resource",
        relation_kind="uses",
    )
    sync_entity_relations(
        db,
        source_id=track_id,
        source_type="learning_track",
        target_ids=payload.note_ids,
        target_type="note",
        relation_kind="documented_by",
    )
    record_activity(
        db,
        action="Created learning track",
        entity_type="learning_track",
        entity_id=track_id,
        entity_title=clean_name,
    )
    db.flush()
    db.refresh(row)
    return _hydrate_tracks(db, [row])[0]


def get_learning_track(db: Session, track_id: uuid.UUID) -> LearningTrackRead:
    row = db.scalar(
        select(LearningTrack).where(LearningTrack.id == track_id, LearningTrack.deleted_at.is_(None))
    )
    if row is None:
        raise EntityNotFoundError("Learning track not found.")
    return _hydrate_tracks(db, [row])[0]


def _sync_track_modules_preserving_topics(
    db: Session,
    *,
    track_id: uuid.UUID,
    modules_in: list[LearningModuleInput],
) -> None:
    existing_mods = {
        m.id: m
        for m in db.scalars(select(LearningModule).where(LearningModule.track_id == track_id)).all()
    }
    existing_topics = {
        t.id: t
        for t in db.scalars(select(LearningTopic).where(LearningTopic.track_id == track_id)).all()
    }

    kept_mod_ids: set[uuid.UUID] = set()
    kept_top_ids: set[uuid.UUID] = set()
    topic_specs: list[tuple[uuid.UUID, int, LearningTopicInput]] = []

    for m_idx, mod_in in enumerate(modules_in):
        clean_m_title = mod_in.title.strip()
        if not clean_m_title:
            raise DomainValidationError("Learning module title cannot be empty.")
        sort_ord = mod_in.sort_order if mod_in.sort_order is not None else m_idx
        if mod_in.id and mod_in.id in existing_mods:
            mod = existing_mods[mod_in.id]
            mod.title = clean_m_title
            mod.description = mod_in.description
            mod.sort_order = sort_ord
            mod_id = mod.id
        else:
            mod_id = mod_in.id or uuid.uuid4()
            db.add(
                LearningModule(
                    id=mod_id,
                    track_id=track_id,
                    title=clean_m_title,
                    description=mod_in.description,
                    sort_order=sort_ord,
                )
            )
        kept_mod_ids.add(mod_id)
        for t_idx, top_in in enumerate(mod_in.topics):
            topic_specs.append((mod_id, top_in.sort_order if top_in.sort_order is not None else t_idx, top_in))

    db.flush()

    for mod_id, t_ord, top_in in topic_specs:
        clean_t_title = top_in.title.strip()
        if not clean_t_title:
            raise DomainValidationError("Learning topic title cannot be empty.")
        if top_in.id and top_in.id in existing_topics:
            tp = existing_topics[top_in.id]
            tp.module_id = mod_id
            tp.title = clean_t_title
            tp.description = top_in.description
            tp.completed = top_in.completed
            tp.competency_level = top_in.competency_level
            tp.next_revision_date = parse_date_only(top_in.next_revision_date)
            tp.revision_interval_days = top_in.revision_interval_days
            tp.recall_confidence = top_in.recall_confidence
            tp.sort_order = t_ord
            db.execute(delete(LearningActivity).where(LearningActivity.topic_id == tp.id))
            db.execute(delete(LearningPracticeQuestion).where(LearningPracticeQuestion.topic_id == tp.id))
            db.flush()
            _insert_topic_children(db, topic_id=tp.id, inp=top_in)
            kept_top_ids.add(tp.id)
        else:
            top_id = register_workspace_entity(db, entity_type="learning_topic", entity_id=top_in.id)
            db.add(
                LearningTopic(
                    id=top_id,
                    entity_type="learning_topic",
                    track_id=track_id,
                    module_id=mod_id,
                    title=clean_t_title,
                    description=top_in.description,
                    completed=top_in.completed,
                    competency_level=top_in.competency_level,
                    next_revision_date=parse_date_only(top_in.next_revision_date),
                    revision_interval_days=top_in.revision_interval_days,
                    recall_confidence=top_in.recall_confidence,
                    sort_order=t_ord,
                )
            )
            db.flush()
            _insert_topic_children(db, topic_id=top_id, inp=top_in)
            kept_top_ids.add(top_id)

    db.flush()

    for removed_tid in existing_topics:
        if removed_tid not in kept_top_ids:
            purge_workspace_entity(db, entity_type="learning_topic", entity_id=removed_tid)
    db.flush()

    removed_mids = [mid for mid in existing_mods if mid not in kept_mod_ids]
    if removed_mids:
        db.execute(delete(LearningModule).where(LearningModule.id.in_(removed_mids)))
        db.flush()


def update_learning_track(
    db: Session,
    track_id: uuid.UUID,
    payload: LearningTrackUpdate,
    *,
    if_match_version: int | None = None,
) -> LearningTrackRead:
    acquire_domain_lock(db, "dag:learning_track_prereqs")
    row = db.scalar(
        select(LearningTrack).where(LearningTrack.id == track_id, LearningTrack.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Learning track not found.")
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
            raise DomainValidationError("Learning track name cannot be empty.")
        row.name = clean_name
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    if "objective" in fields and payload.objective is not None:
        row.objective = payload.objective
    if "target_date" in fields:
        row.target_date = parse_date_only(payload.target_date)
    if "favorite" in fields and payload.favorite is not None:
        row.favorite = payload.favorite
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    if "prerequisite_track_ids" in fields and payload.prerequisite_track_ids is not None:
        clean_prereqs = dedupe_uuids(payload.prerequisite_track_ids)
        for pid in clean_prereqs:
            ensure_target_exists_and_active(db, entity_id=pid, expected_type="learning_track")
        _check_track_prereq_cycle(db, track_id=row.id, prereq_ids=clean_prereqs)
        db.execute(delete(LearningTrackPrerequisite).where(LearningTrackPrerequisite.track_id == row.id))
        for pid in clean_prereqs:
            db.add(LearningTrackPrerequisite(track_id=row.id, prerequisite_track_id=pid))

    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    if "modules" in fields and payload.modules is not None:
        _sync_track_modules_preserving_topics(db, track_id=row.id, modules_in=payload.modules)

    if "resource_ids" in fields and payload.resource_ids is not None:
        sync_entity_relations(
            db,
            source_id=row.id,
            source_type="learning_track",
            target_ids=payload.resource_ids,
            target_type="resource",
            relation_kind="uses",
        )
    if "note_ids" in fields and payload.note_ids is not None:
        sync_entity_relations(
            db,
            source_id=row.id,
            source_type="learning_track",
            target_ids=payload.note_ids,
            target_type="note",
            relation_kind="documented_by",
        )

    ensure_version_bumped(db, row, baseline_version=baseline_version)
    return _hydrate_tracks(db, [row])[0]


def soft_delete_learning_track(
    db: Session,
    track_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> LearningTrackRead:
    acquire_domain_lock(db, "dag:learning_track_prereqs")
    row = db.scalar(
        select(LearningTrack).where(LearningTrack.id == track_id, LearningTrack.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Learning track not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
    )
    row.deleted_at = datetime.now(timezone.utc)
    record_activity(
        db,
        action="Moved learning track to Trash",
        entity_type="learning_track",
        entity_id=row.id,
        entity_title=row.name,
    )
    db.flush()
    db.refresh(row)
    return _hydrate_tracks(db, [row])[0]


# ---------------------------------------------------------------------------
# Granular Modules, Topics, Activities & Practice Questions
# ---------------------------------------------------------------------------
def add_learning_module(
    db: Session,
    track_id: uuid.UUID,
    payload: LearningModuleInput,
    *,
    if_match_version: int | None = None,
) -> LearningModuleRead:
    track = db.scalar(
        select(LearningTrack).where(LearningTrack.id == track_id, LearningTrack.deleted_at.is_(None)).with_for_update()
    )
    if track is None:
        raise EntityNotFoundError("Learning track not found.")
    check_version_precondition(
        current_version=track.version,
        if_match_version=if_match_version,
    )
    track_baseline = track.version
    clean_title = payload.title.strip()
    if not clean_title:
        raise DomainValidationError("Learning module title cannot be empty.")
    max_ord = db.scalar(
        select(func.coalesce(func.max(LearningModule.sort_order), -1)).where(LearningModule.track_id == track_id)
    )
    mod_id = payload.id or uuid.uuid4()
    mod = LearningModule(
        id=mod_id,
        track_id=track_id,
        title=clean_title,
        description=payload.description,
        sort_order=payload.sort_order if payload.sort_order is not None else int(max_ord or -1) + 1,
    )
    db.add(mod)
    db.flush()
    topics_created: list[LearningTopic] = []
    for t_idx, top_in in enumerate(payload.topics):
        clean_t_title = top_in.title.strip()
        if not clean_t_title:
            raise DomainValidationError("Learning topic title cannot be empty.")
        top_id = register_workspace_entity(db, entity_type="learning_topic", entity_id=top_in.id)
        tp = LearningTopic(
            id=top_id,
            entity_type="learning_topic",
            track_id=track_id,
            module_id=mod.id,
            title=clean_t_title,
            description=top_in.description,
            completed=top_in.completed,
            competency_level=top_in.competency_level,
            next_revision_date=parse_date_only(top_in.next_revision_date),
            revision_interval_days=top_in.revision_interval_days,
            recall_confidence=top_in.recall_confidence,
            sort_order=top_in.sort_order if top_in.sort_order is not None else t_idx,
        )
        db.add(tp)
        db.flush()
        _insert_topic_children(db, topic_id=top_id, inp=top_in)
        topics_created.append(tp)
    ensure_version_bumped(db, track, baseline_version=track_baseline)
    db.refresh(mod)
    return LearningModuleRead(
        id=mod.id,
        title=mod.title,
        description=mod.description,
        sort_order=mod.sort_order,
        version=mod.version,
        topics=_hydrate_topics(db, topics_created),
    )


def update_learning_module(
    db: Session,
    track_id: uuid.UUID,
    module_id: uuid.UUID,
    payload: LearningModuleUpdate,
    *,
    if_match_version: int | None = None,
) -> LearningModuleRead:
    track = db.scalar(
        select(LearningTrack).where(LearningTrack.id == track_id, LearningTrack.deleted_at.is_(None)).with_for_update()
    )
    if track is None:
        raise EntityNotFoundError("Learning track not found.")
    track_baseline = track.version
    mod = db.scalar(
        select(LearningModule).where(LearningModule.id == module_id, LearningModule.track_id == track_id).with_for_update()
    )
    if mod is None:
        raise EntityNotFoundError("Learning module not found.")
    check_version_precondition(
        current_version=mod.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    mod_baseline = mod.version
    fields = payload.model_fields_set
    if "title" in fields and payload.title is not None:
        clean_title = payload.title.strip()
        if not clean_title:
            raise DomainValidationError("Learning module title cannot be empty.")
        mod.title = clean_title
    if "description" in fields and payload.description is not None:
        mod.description = payload.description
    if "sort_order" in fields and payload.sort_order is not None:
        mod.sort_order = payload.sort_order
    ensure_version_bumped(db, mod, baseline_version=mod_baseline)
    ensure_version_bumped(db, track, baseline_version=track_baseline)
    topics = list(
        db.scalars(
            select(LearningTopic)
            .where(LearningTopic.module_id == mod.id, LearningTopic.track_id == track_id)
            .order_by(LearningTopic.sort_order.asc(), LearningTopic.id.asc())
        ).all()
    )
    return LearningModuleRead(
        id=mod.id,
        title=mod.title,
        description=mod.description,
        sort_order=mod.sort_order,
        version=mod.version,
        topics=_hydrate_topics(db, topics),
    )


def delete_learning_module(
    db: Session,
    track_id: uuid.UUID,
    module_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> uuid.UUID:
    track = db.scalar(
        select(LearningTrack).where(LearningTrack.id == track_id, LearningTrack.deleted_at.is_(None)).with_for_update()
    )
    if track is None:
        raise EntityNotFoundError("Learning track not found.")
    track_baseline = track.version
    mod = db.scalar(
        select(LearningModule).where(LearningModule.id == module_id, LearningModule.track_id == track_id).with_for_update()
    )
    if mod is None:
        raise EntityNotFoundError("Learning module not found.")
    check_version_precondition(
        current_version=mod.version,
        if_match_version=if_match_version,
    )
    topic_ids = list(
        db.scalars(
            select(LearningTopic.id).where(LearningTopic.module_id == module_id, LearningTopic.track_id == track_id)
        ).all()
    )
    for tid in topic_ids:
        purge_workspace_entity(db, entity_type="learning_topic", entity_id=tid)
    db.delete(mod)
    ensure_version_bumped(db, track, baseline_version=track_baseline)
    return module_id


def add_learning_topic(
    db: Session,
    track_id: uuid.UUID,
    module_id: uuid.UUID,
    payload: LearningTopicInput,
) -> LearningTopicRead:
    track = db.scalar(
        select(LearningTrack).where(LearningTrack.id == track_id, LearningTrack.deleted_at.is_(None)).with_for_update()
    )
    if track is None:
        raise EntityNotFoundError("Learning track not found.")
    track_baseline = track.version
    mod = db.scalar(
        select(LearningModule).where(LearningModule.id == module_id, LearningModule.track_id == track_id).with_for_update()
    )
    if mod is None:
        raise EntityNotFoundError("Learning module not found in specified track.")
    mod_baseline = mod.version
    clean_title = payload.title.strip()
    if not clean_title:
        raise DomainValidationError("Learning topic title cannot be empty.")
    max_ord = db.scalar(
        select(func.coalesce(func.max(LearningTopic.sort_order), -1)).where(LearningTopic.module_id == module_id)
    )
    top_id = register_workspace_entity(db, entity_type="learning_topic", entity_id=payload.id)
    row = LearningTopic(
        id=top_id,
        entity_type="learning_topic",
        track_id=track_id,
        module_id=module_id,
        title=clean_title,
        description=payload.description,
        completed=payload.completed,
        competency_level=payload.competency_level,
        next_revision_date=parse_date_only(payload.next_revision_date),
        revision_interval_days=payload.revision_interval_days,
        recall_confidence=payload.recall_confidence,
        sort_order=payload.sort_order if payload.sort_order is not None else int(max_ord or -1) + 1,
    )
    db.add(row)
    db.flush()
    _insert_topic_children(db, topic_id=row.id, inp=payload)
    ensure_version_bumped(db, mod, baseline_version=mod_baseline)
    ensure_version_bumped(db, track, baseline_version=track_baseline)
    db.refresh(row)
    return _hydrate_topics(db, [row])[0]


def get_learning_topic(db: Session, topic_id: uuid.UUID) -> LearningTopicRead:
    row = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
    )
    if row is None:
        raise EntityNotFoundError("Learning topic not found.")
    return _hydrate_topics(db, [row])[0]


def update_learning_topic(
    db: Session,
    topic_id: uuid.UUID,
    payload: LearningTopicUpdate,
    *,
    if_match_version: int | None = None,
) -> LearningTopicRead:
    row = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    fields = payload.model_fields_set
    if "module_id" in fields and payload.module_id is not None and payload.module_id != row.module_id:
        mod = db.scalar(
            select(LearningModule).where(
                LearningModule.id == payload.module_id,
                LearningModule.track_id == row.track_id,
            )
        )
        if mod is None:
            raise DomainValidationError("Target module must belong to the same learning track.")
        row.module_id = payload.module_id

    if "title" in fields and payload.title is not None:
        clean_title = payload.title.strip()
        if not clean_title:
            raise DomainValidationError("Learning topic title cannot be empty.")
        row.title = clean_title
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    was_completed = row.completed
    if "completed" in fields and payload.completed is not None:
        row.completed = payload.completed
    if "competency_level" in fields and payload.competency_level is not None:
        row.competency_level = payload.competency_level
    if "next_revision_date" in fields:
        row.next_revision_date = parse_date_only(payload.next_revision_date)
    if "revision_interval_days" in fields:
        row.revision_interval_days = payload.revision_interval_days
    if "recall_confidence" in fields:
        row.recall_confidence = payload.recall_confidence
    if "sort_order" in fields and payload.sort_order is not None:
        row.sort_order = payload.sort_order

    if "resource_ids" in fields and payload.resource_ids is not None:
        sync_entity_relations(
            db,
            source_id=row.id,
            source_type="learning_topic",
            target_ids=payload.resource_ids,
            target_type="resource",
            relation_kind="uses",
        )
    if "note_ids" in fields and payload.note_ids is not None:
        sync_entity_relations(
            db,
            source_id=row.id,
            source_type="learning_topic",
            target_ids=payload.note_ids,
            target_type="note",
            relation_kind="documented_by",
        )

    if row.completed and not was_completed:
        record_activity(
            db,
            action="Completed learning topic",
            entity_type="learning_topic",
            entity_id=row.id,
            entity_title=row.title,
        )

    ensure_version_bumped(db, row, baseline_version=baseline_version)
    # A title edit, move or reorder can change membership of a visible page.
    if fields.intersection({"title", "sort_order", "module_id"}):
        track = db.get(LearningTrack, row.track_id)
        ensure_version_bumped(db, track, baseline_version=track.version)
    return _hydrate_topics(db, [row])[0]


def delete_learning_topic(
    db: Session,
    topic_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> uuid.UUID:
    row = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
    )
    track = db.get(LearningTrack, row.track_id)
    before = track.version
    purge_workspace_entity(db, entity_type="learning_topic", entity_id=topic_id)
    ensure_version_bumped(db, track, baseline_version=before)
    return topic_id


def add_learning_activity(
    db: Session,
    topic_id: uuid.UUID,
    payload: LearningActivityInput,
    *,
    if_match_version: int | None = None,
) -> LearningActivityRead:
    topic = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if topic is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=topic.version,
        if_match_version=if_match_version,
    )
    topic_baseline = topic.version
    _validate_activity_refs(db, payload.resource_id, payload.note_id)
    max_ord = db.scalar(
        select(func.coalesce(func.max(LearningActivity.sort_order), -1)).where(LearningActivity.topic_id == topic_id)
    )
    act = LearningActivity(
        id=payload.id or uuid.uuid4(),
        topic_id=topic_id,
        title=payload.title.strip(),
        kind=payload.kind,
        completed=payload.completed,
        resource_id=payload.resource_id,
        note_id=payload.note_id,
        estimated_minutes=payload.estimated_minutes,
        sort_order=int(max_ord or -1) + 1,
    )
    db.add(act)
    ensure_version_bumped(db, topic, baseline_version=topic_baseline)
    return LearningActivityRead(
        id=act.id,
        title=act.title,
        kind=act.kind,  # type: ignore[arg-type]
        completed=act.completed,
        resource_id=act.resource_id,
        note_id=act.note_id,
        estimated_minutes=act.estimated_minutes,
        sort_order=act.sort_order,
    )


def update_learning_activity(
    db: Session,
    topic_id: uuid.UUID,
    activity_id: uuid.UUID,
    payload: LearningActivityUpdate,
    *,
    if_match_version: int | None = None,
) -> LearningActivityRead:
    topic = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if topic is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=topic.version,
        if_match_version=if_match_version,
    )
    topic_baseline = topic.version
    act = db.scalar(
        select(LearningActivity)
        .where(LearningActivity.id == activity_id, LearningActivity.topic_id == topic_id)
        .with_for_update()
    )
    if act is None:
        raise EntityNotFoundError("Learning activity not found.")
    fields = payload.model_fields_set
    if "title" in fields and payload.title is not None:
        clean_title = payload.title.strip()
        if not clean_title:
            raise DomainValidationError("Activity title cannot be empty.")
        act.title = clean_title
    if "kind" in fields and payload.kind is not None:
        act.kind = payload.kind
    if "completed" in fields and payload.completed is not None:
        act.completed = payload.completed
    if "resource_id" in fields:
        if payload.resource_id is not None:
            ensure_target_exists_and_active(db, entity_id=payload.resource_id, expected_type="resource")
        act.resource_id = payload.resource_id
    if "note_id" in fields:
        if payload.note_id is not None:
            ensure_target_exists_and_active(db, entity_id=payload.note_id, expected_type="note")
        act.note_id = payload.note_id
    if "estimated_minutes" in fields:
        act.estimated_minutes = payload.estimated_minutes
    if "sort_order" in fields and payload.sort_order is not None:
        act.sort_order = payload.sort_order
    ensure_version_bumped(db, topic, baseline_version=topic_baseline)
    return LearningActivityRead(
        id=act.id,
        title=act.title,
        kind=act.kind,  # type: ignore[arg-type]
        completed=act.completed,
        resource_id=act.resource_id,
        note_id=act.note_id,
        estimated_minutes=act.estimated_minutes,
        sort_order=act.sort_order,
    )


def delete_learning_activity(
    db: Session,
    topic_id: uuid.UUID,
    activity_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> uuid.UUID:
    topic = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if topic is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=topic.version,
        if_match_version=if_match_version,
    )
    topic_baseline = topic.version
    act = db.scalar(
        select(LearningActivity)
        .where(LearningActivity.id == activity_id, LearningActivity.topic_id == topic_id)
        .with_for_update()
    )
    if act is None:
        raise EntityNotFoundError("Learning activity not found.")
    db.delete(act)
    ensure_version_bumped(db, topic, baseline_version=topic_baseline)
    return activity_id


def add_practice_question(
    db: Session,
    topic_id: uuid.UUID,
    payload: PracticeQuestionInput,
    *,
    if_match_version: int | None = None,
) -> PracticeQuestionRead:
    topic = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if topic is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=topic.version,
        if_match_version=if_match_version,
    )
    topic_baseline = topic.version
    clean_prompt = payload.prompt.strip()
    if not clean_prompt:
        raise DomainValidationError("Practice question prompt cannot be empty.")
    max_ord = db.scalar(
        select(func.coalesce(func.max(LearningPracticeQuestion.sort_order), -1)).where(
            LearningPracticeQuestion.topic_id == topic_id
        )
    )
    q = LearningPracticeQuestion(
        id=payload.id or uuid.uuid4(),
        topic_id=topic_id,
        prompt=clean_prompt,
        answer=payload.answer,
        difficulty=payload.difficulty,
        sort_order=int(max_ord or -1) + 1,
    )
    db.add(q)
    ensure_version_bumped(db, topic, baseline_version=topic_baseline)
    return PracticeQuestionRead(
        id=q.id,
        prompt=q.prompt,
        answer=q.answer,
        difficulty=q.difficulty,  # type: ignore[arg-type]
        sort_order=q.sort_order,
    )


def update_practice_question(
    db: Session,
    topic_id: uuid.UUID,
    question_id: uuid.UUID,
    payload: PracticeQuestionUpdate,
    *,
    if_match_version: int | None = None,
) -> PracticeQuestionRead:
    topic = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if topic is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=topic.version,
        if_match_version=if_match_version,
    )
    topic_baseline = topic.version
    q = db.scalar(
        select(LearningPracticeQuestion)
        .where(LearningPracticeQuestion.id == question_id, LearningPracticeQuestion.topic_id == topic_id)
        .with_for_update()
    )
    if q is None:
        raise EntityNotFoundError("Practice question not found.")
    fields = payload.model_fields_set
    if "prompt" in fields and payload.prompt is not None:
        clean_prompt = payload.prompt.strip()
        if not clean_prompt:
            raise DomainValidationError("Practice question prompt cannot be empty.")
        q.prompt = clean_prompt
    if "answer" in fields and payload.answer is not None:
        q.answer = payload.answer
    if "difficulty" in fields and payload.difficulty is not None:
        q.difficulty = payload.difficulty
    if "sort_order" in fields and payload.sort_order is not None:
        q.sort_order = payload.sort_order
    ensure_version_bumped(db, topic, baseline_version=topic_baseline)
    return PracticeQuestionRead(
        id=q.id,
        prompt=q.prompt,
        answer=q.answer,
        difficulty=q.difficulty,  # type: ignore[arg-type]
        sort_order=q.sort_order,
    )


def delete_practice_question(
    db: Session,
    topic_id: uuid.UUID,
    question_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> uuid.UUID:
    topic = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if topic is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=topic.version,
        if_match_version=if_match_version,
    )
    topic_baseline = topic.version
    q = db.scalar(
        select(LearningPracticeQuestion)
        .where(LearningPracticeQuestion.id == question_id, LearningPracticeQuestion.topic_id == topic_id)
        .with_for_update()
    )
    if q is None:
        raise EntityNotFoundError("Practice question not found.")
    db.delete(q)
    ensure_version_bumped(db, topic, baseline_version=topic_baseline)
    return question_id


# ---------------------------------------------------------------------------
# Learning Sessions
# ---------------------------------------------------------------------------
def _to_session_read(row: LearningSession) -> LearningSessionRead:
    return LearningSessionRead(
        id=row.id,
        track_id=row.track_id,
        topic_id=row.topic_id,
        start_time=row.start_time,
        end_time=row.end_time,
        duration_minutes=row.duration_minutes,
        objective=row.objective,
        summary=row.summary,
        understood=row.understood,
        doubts=row.doubts,
        next_action=row.next_action,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_learning_sessions(
    db: Session,
    *,
    track_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[LearningSessionRead], int]:
    stmt = (
        select(LearningSession)
        .join(LearningTrack, LearningTrack.id == LearningSession.track_id)
        .where(LearningTrack.deleted_at.is_(None))
    )
    if track_id is not None:
        stmt = stmt.where(LearningSession.track_id == track_id)
    if topic_id is not None:
        stmt = stmt.where(LearningSession.topic_id == topic_id)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(LearningSession.start_time.desc(), LearningSession.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return [_to_session_read(r) for r in rows], int(total)


def create_learning_session(
    db: Session,
    payload: LearningSessionCreate,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        if payload.end_time < payload.start_time:
            raise DomainValidationError("endTime must be greater than or equal to startTime.")
        ensure_target_exists_and_active(tx, entity_id=payload.track_id, expected_type="learning_track")
        topic = tx.scalar(
            select(LearningTopic).where(
                LearningTopic.id == payload.topic_id,
                LearningTopic.track_id == payload.track_id,
            )
        )
        if topic is None:
            raise DomainValidationError("Learning topic does not exist in the specified track.")

        row = LearningSession(
            track_id=payload.track_id,
            topic_id=payload.topic_id,
            start_time=payload.start_time,
            end_time=payload.end_time,
            duration_minutes=payload.duration_minutes,
            objective=payload.objective,
            summary=payload.summary,
            understood=payload.understood,
            doubts=payload.doubts,
            next_action=payload.next_action,
        )
        tx.add(row)
        tx.flush()
        record_activity(
            tx,
            action="Logged learning session",
            entity_type="learning_topic",
            entity_id=topic.id,
            entity_title=topic.title,
            details=f"{payload.duration_minutes}m",
        )
        tx.flush()
        tx.refresh(row)
        return _to_session_read(row).model_dump(mode="json", by_alias=True), 201

    return run_idempotent(
        db,
        scope_key="POST:/api/v1/learning/sessions",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )


# ---------------------------------------------------------------------------
# Revision Centre & Skills Matrix
# ---------------------------------------------------------------------------
def _get_revision_prefs(db: Session) -> tuple[str, list[int]]:
    row = db.execute(
        select(WorkspacePreferences.timezone, WorkspacePreferences.revision_intervals_days).limit(1)
    ).first()
    if row is None:
        return "Asia/Kolkata", list(DEFAULT_REVISION_INTERVALS)
    tz = row.timezone or "Asia/Kolkata"
    raw_ints = row.revision_intervals_days or list(DEFAULT_REVISION_INTERVALS)
    clean_ints = sorted({int(x) for x in raw_ints if int(x) >= 1})
    return tz, (clean_ints or list(DEFAULT_REVISION_INTERVALS))


def get_revision_queue(
    db: Session,
    *,
    filter_mode: str = "due",
    track_id: uuid.UUID | None = None,
    limit: int = 50,
    offset: int = 0,
) -> RevisionQueueResponse:
    if filter_mode not in {"due", "upcoming", "difficult", "all"}:
        raise DomainValidationError("filter must be one of: due, upcoming, difficult, all.")
    tz, intervals = _get_revision_prefs(db)
    today_key = get_today_date_key(tz)

    stmt = (
        select(LearningTopic, LearningModule.title, LearningTrack.name)
        .join(LearningModule, LearningModule.id == LearningTopic.module_id)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTrack.deleted_at.is_(None), LearningTrack.archived_at.is_(None))
        .order_by(LearningTopic.next_revision_date.asc().nullsfirst(), LearningTopic.sort_order.asc())
    )
    if track_id is not None:
        stmt = stmt.where(LearningTopic.track_id == track_id)

    today = datetime.fromisoformat(today_key).date()
    due = or_(LearningTopic.next_revision_date.is_(None), LearningTopic.next_revision_date <= today)
    upcoming = LearningTopic.next_revision_date > today
    difficult = or_(LearningTopic.recall_confidence <= 2, LearningTopic.competency_level <= 2)
    counts = stmt.order_by(None).with_only_columns(
        func.count(), func.count().filter(due), func.count().filter(upcoming),
        func.count().filter(difficult), maintain_column_froms=True,
    )
    total, due_count, upcoming_count, difficult_count = db.execute(counts).one()
    filters = {"due": (due, due_count), "upcoming": (upcoming, upcoming_count),
               "difficult": (difficult, difficult_count)}
    matched = total
    if filter_mode in filters:
        condition, matched = filters[filter_mode]
        stmt = stmt.where(condition)
    page = db.execute(stmt.order_by(LearningTopic.id).offset(offset).limit(limit)).all()
    hydrated = {tp.id: tp for tp in _hydrate_topics(db, [row[0] for row in page])} if page else {}
    items = []
    for topic, mod_title, track_name in page:
        is_due = topic.next_revision_date is None or topic.next_revision_date <= today
        items.append(RevisionQueueItemRead(
            track_id=topic.track_id, track_name=track_name, module_id=topic.module_id,
            module_title=mod_title, topic=hydrated[topic.id], is_due=is_due, is_upcoming=not is_due,
            is_difficult=(topic.recall_confidence is not None and topic.recall_confidence <= 2)
                         or topic.competency_level <= 2,
        ))
    return RevisionQueueResponse(
        today_key=today_key, intervals_days=intervals, due_count=due_count, upcoming_count=upcoming_count,
        difficult_count=difficult_count, total_count=total, items=items, limit=limit, offset=offset,
        has_more=offset + len(items) < matched,
    )


def record_revision_attempt(
    db: Session,
    topic_id: uuid.UUID,
    payload: RevisionAttemptCreate,
    *,
    idempotency_key: str | None = None,
    if_match_version: int | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        topic = tx.scalar(
            select(LearningTopic)
            .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
            .where(
                LearningTopic.id == topic_id,
                LearningTrack.deleted_at.is_(None),
                LearningTrack.archived_at.is_(None),
            )
            .with_for_update()
        )
        if topic is None:
            raise EntityNotFoundError("Active learning topic not found.")
        check_version_precondition(
            current_version=topic.version,
            if_match_version=if_match_version,
        )

        tz, intervals = _get_revision_prefs(tx)
        today_key = get_today_date_key(tz)

        current_interval = topic.revision_interval_days or intervals[0]
        if payload.confidence >= 4:
            next_interval = next((d for d in intervals if d > current_interval), intervals[-1])
        elif payload.confidence == 3:
            next_interval = current_interval
        else:
            next_interval = intervals[0]

        next_date_str = add_days_to_date_key(today_key, next_interval)
        next_date_obj = require_date_only(next_date_str)
        now = datetime.now(timezone.utc)
        note_text = payload.notes.strip() or f"Rated recall {payload.confidence}/5"

        attempt = LearningRevisionAttempt(
            topic_id=topic.id,
            attempted_at=now,
            confidence=payload.confidence,
            notes=note_text,
            next_date=next_date_obj,
        )
        tx.add(attempt)

        topic.recall_confidence = payload.confidence
        topic.revision_interval_days = next_interval
        topic.next_revision_date = next_date_obj
        topic.last_revised_at = now
        tx.flush()

        record_activity(
            tx,
            action="Completed spaced repetition recall",
            entity_type="learning_topic",
            entity_id=topic.id,
            entity_title=topic.title,
            details=f"{payload.confidence}/5 (next {next_interval}d)",
        )
        tx.flush()
        tx.refresh(attempt)
        tx.refresh(topic)

        resp = RevisionAttemptResponse(
            attempt=RevisionAttemptRead(
                id=attempt.id,
                timestamp=attempt.attempted_at,
                confidence=int(attempt.confidence),
                notes=attempt.notes,
                next_date=attempt.next_date.isoformat(),
            ),
            topic=_hydrate_topics(tx, [topic])[0],
            next_interval_days=next_interval,
            next_revision_date=next_date_str,
        )
        return resp.model_dump(mode="json", by_alias=True), 201

    return run_idempotent(
        db,
        scope_key=f"POST:/api/v1/revisions/{topic_id}/attempts",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )


def update_revision_schedule(
    db: Session,
    topic_id: uuid.UUID,
    payload: RevisionScheduleUpdate,
    *,
    if_match_version: int | None = None,
) -> LearningTopicRead:
    topic = db.scalar(
        select(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(LearningTopic.id == topic_id, LearningTrack.deleted_at.is_(None))
        .with_for_update()
    )
    if topic is None:
        raise EntityNotFoundError("Learning topic not found.")
    check_version_precondition(
        current_version=topic.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = topic.version
    fields = payload.model_fields_set
    if "next_revision_date" in fields:
        topic.next_revision_date = parse_date_only(payload.next_revision_date)
    if "revision_interval_days" in fields:
        topic.revision_interval_days = payload.revision_interval_days
    ensure_version_bumped(db, topic, baseline_version=baseline_version)
    return _hydrate_topics(db, [topic])[0]


def get_skills_summary(db: Session) -> SkillsSummaryResponse:
    tracks = list(
        db.scalars(
            select(LearningTrack)
            .where(LearningTrack.deleted_at.is_(None), LearningTrack.archived_at.is_(None))
            .order_by(LearningTrack.name.asc(), LearningTrack.id.asc())
        ).all()
    )
    if not tracks:
        return SkillsSummaryResponse(
            total_tracks=0,
            total_topics=0,
            completed_topics=0,
            mastered_topics=0,
            overall_completion_pct=0,
            overall_average_competency=0.0,
            competency_labels=dict(COMPETENCY_LABELS),
            tracks=[],
        )

    tids = [t.id for t in tracks]
    topics = list(
        db.scalars(
            select(LearningTopic)
            .where(LearningTopic.track_id.in_(tids))
            .order_by(LearningTopic.track_id, LearningTopic.sort_order.asc(), LearningTopic.id.asc())
        ).all()
    )
    by_track: dict[uuid.UUID, list[LearningTopic]] = {tid: [] for tid in tids}
    for tp in topics:
        by_track[tp.track_id].append(tp)

    track_summaries: list[SkillTrackSummaryRead] = []
    tot_all = 0
    comp_all = 0
    mast_all = 0
    sum_comp_all = 0

    for tr in tracks:
        tps = by_track.get(tr.id, [])
        t_cnt = len(tps)
        c_cnt = sum(1 for tp in tps if tp.completed)
        m_cnt = sum(1 for tp in tps if tp.competency_level >= 4)
        s_comp = sum(int(tp.competency_level) for tp in tps)

        tot_all += t_cnt
        comp_all += c_cnt
        mast_all += m_cnt
        sum_comp_all += s_comp

        track_summaries.append(
            SkillTrackSummaryRead(
                track_id=tr.id,
                track_name=tr.name,
                objective=tr.objective,
                completion_pct=clamp_pct((c_cnt / t_cnt) * 100) if t_cnt > 0 else 0,
                completed_topics=c_cnt,
                total_topics=t_cnt,
                average_competency=round(s_comp / t_cnt, 2) if t_cnt > 0 else 0.0,
                mastered_topics=m_cnt,
                topics=[
                    SkillTopicRead(
                        id=tp.id,
                        module_id=tp.module_id,
                        title=tp.title,
                        completed=tp.completed,
                        competency_level=int(tp.competency_level),
                        competency_label=COMPETENCY_LABELS.get(str(int(tp.competency_level)), ""),
                    )
                    for tp in tps
                ],
            )
        )

    return SkillsSummaryResponse(
        total_tracks=len(tracks),
        total_topics=tot_all,
        completed_topics=comp_all,
        mastered_topics=mast_all,
        overall_completion_pct=clamp_pct((comp_all / tot_all) * 100) if tot_all > 0 else 0,
        overall_average_competency=round(sum_comp_all / tot_all, 2) if tot_all > 0 else 0.0,
        competency_labels=dict(COMPETENCY_LABELS),
        tracks=track_summaries,
    )
