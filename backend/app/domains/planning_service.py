from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import AppSecuritySettings
from app.core.exceptions import DomainValidationError, EntityNotFoundError
from app.domains.execution_service import compute_project_progress_stats
from app.domains.relationships import ensure_target_exists_and_active
from app.domains.shared import (
    acquire_domain_lock,
    add_days_to_date_key,
    check_version_precondition,
    clamp_pct,
    dedupe_uuids,
    ensure_version_bumped,
    format_hhmm_time,
    get_today_date_key,
    map_integrity_error,
    parse_date_only,
    parse_hhmm_time,
    record_activity,
    register_workspace_entity,
    require_date_only,
    run_idempotent,
)
from app.models.execution import Project, ProjectMilestone, Task
from app.models.learning import LearningTopic, LearningTrack
from app.models.planning import (
    CalendarEvent,
    FocusSession,
    Goal,
    GoalLearningTrack,
    GoalMilestone,
    GoalProject,
)
from app.models.workspace import WorkspacePreferences
from app.schemas.common import EntityRefDto
from app.schemas.execution import MilestoneRead
from app.schemas.planning import (
    AgendaItemRead,
    CalendarEventCreate,
    CalendarEventRead,
    CalendarEventUpdate,
    FocusSessionCreate,
    FocusSessionRead,
    FocusSummaryResponse,
    GoalCreate,
    GoalRead,
    GoalUpdate,
    UnifiedAgendaResponse,
)

MAX_AGENDA_DAYS = 93


def _get_timezone(db: Session) -> str:
    return db.scalar(select(WorkspacePreferences.timezone).limit(1)) or "Asia/Kolkata"


# ---------------------------------------------------------------------------
# Goals
# ---------------------------------------------------------------------------
def _check_goal_cycle(db: Session, *, goal_id: uuid.UUID, parent_goal_id: uuid.UUID | None) -> None:
    if parent_goal_id is None:
        return
    if parent_goal_id == goal_id:
        raise DomainValidationError("A goal cannot be its own parent goal.")
    visited: set[uuid.UUID] = {goal_id}
    curr: uuid.UUID | None = parent_goal_id
    depth = 0
    while curr is not None:
        if curr in visited:
            raise DomainValidationError("Cannot create a circular goal hierarchy.")
        visited.add(curr)
        row = db.execute(select(Goal.parent_goal_id, Goal.deleted_at).where(Goal.id == curr)).first()
        if row is None:
            raise DomainValidationError(f"Parent goal {curr} does not exist.")
        if row.deleted_at is not None:
            raise DomainValidationError(f"Parent goal {curr} is in Trash.")
        curr = row.parent_goal_id
        depth += 1
        if depth > 128:
            raise DomainValidationError("Goal hierarchy depth exceeds maximum allowed depth (128).")


def _hydrate_goals(db: Session, rows: list[Goal]) -> list[GoalRead]:
    if not rows:
        return []
    ids = [g.id for g in rows]

    ms_map: dict[uuid.UUID, list[GoalMilestone]] = {gid: [] for gid in ids}
    for m in db.scalars(
        select(GoalMilestone)
        .where(GoalMilestone.goal_id.in_(ids))
        .order_by(GoalMilestone.goal_id, GoalMilestone.sort_order.asc(), GoalMilestone.id.asc())
    ).all():
        ms_map[m.goal_id].append(m)

    proj_map: dict[uuid.UUID, list[uuid.UUID]] = {gid: [] for gid in ids}
    all_proj_ids: set[uuid.UUID] = set()
    for gid, pid in db.execute(select(GoalProject.goal_id, GoalProject.project_id).where(GoalProject.goal_id.in_(ids))).all():
        proj_map[gid].append(pid)
        all_proj_ids.add(pid)

    track_map: dict[uuid.UUID, list[uuid.UUID]] = {gid: [] for gid in ids}
    for gid, tid in db.execute(
        select(GoalLearningTrack.goal_id, GoalLearningTrack.track_id).where(GoalLearningTrack.goal_id.in_(ids))
    ).all():
        track_map[gid].append(tid)

    active_projects = {
        p.id: p
        for p in (
            db.scalars(select(Project).where(Project.id.in_(list(all_proj_ids)), Project.deleted_at.is_(None))).all()
            if all_proj_ids
            else []
        )
    }
    proj_ms_map: dict[uuid.UUID, list[ProjectMilestone]] = {pid: [] for pid in active_projects}
    if active_projects:
        for pm in db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id.in_(list(active_projects.keys())))).all():
            proj_ms_map[pm.project_id].append(pm)
    proj_stats = compute_project_progress_stats(
        db,
        project_ids=list(active_projects.keys()),
        milestones_by_proj=proj_ms_map,
        projects_by_id=active_projects,
    )

    active_tasks = list(
        db.scalars(
            select(Task).where(
                Task.deleted_at.is_(None),
                Task.archived_at.is_(None),
                or_(Task.goal_id.in_(ids), Task.project_id.in_(list(active_projects.keys()) or [uuid.UUID(int=0)])),
            )
        ).all()
    )

    out: list[GoalRead] = []
    for g in rows:
        ms = ms_map.get(g.id, [])
        pids = proj_map.get(g.id, [])
        if g.progress_mode == "manual":
            pct = clamp_pct(float(g.manual_progress_pct or 0))
        elif g.progress_mode == "milestones":
            pct = 0 if not ms else clamp_pct(round((sum(1 for m in ms if m.completed) / len(ms)) * 100))
        else:
            pid_set = set(pids)
            goal_tasks = [t for t in active_tasks if t.goal_id == g.id or (t.project_id in pid_set)]
            if goal_tasks:
                pct = clamp_pct(round((sum(1 for t in goal_tasks if t.status == "done") / len(goal_tasks)) * 100))
            else:
                linked_active = [pid for pid in pids if pid in proj_stats]
                if linked_active:
                    pct = clamp_pct(round(sum(proj_stats[pid][0] for pid in linked_active) / len(linked_active)))
                else:
                    pct = 0

        out.append(
            GoalRead(
                id=g.id,
                title=g.title,
                description=g.description,
                horizon=g.horizon,  # type: ignore[arg-type]
                status=g.status,  # type: ignore[arg-type]
                parent_goal_id=g.parent_goal_id,
                target_date=g.target_date.isoformat() if g.target_date else None,
                progress_mode=g.progress_mode,  # type: ignore[arg-type]
                manual_progress_pct=float(g.manual_progress_pct) if g.manual_progress_pct is not None else None,
                progress_pct=pct,
                milestones=[
                    MilestoneRead(
                        id=m.id,
                        title=m.title,
                        description=m.description,
                        target_date=m.target_date.isoformat() if m.target_date else None,
                        completed=m.completed,
                        completed_at=m.completed_at,
                        sort_order=m.sort_order,
                    )
                    for m in ms
                ],
                project_ids=pids,
                track_ids=track_map.get(g.id, []),
                version=g.version,
                archived_at=g.archived_at,
                deleted_at=g.deleted_at,
                created_at=g.created_at,
                updated_at=g.updated_at,
            )
        )
    return out


def list_goals(
    db: Session,
    *,
    horizon: str | None = None,
    status_filter: str | None = None,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[GoalRead], int]:
    stmt = select(Goal).where(Goal.deleted_at.is_(None))
    if not include_archived and status_filter != "archived":
        stmt = stmt.where(Goal.archived_at.is_(None), Goal.status != "archived")
    if horizon and horizon != "all":
        stmt = stmt.where(Goal.horizon == horizon)
    if status_filter and status_filter != "all":
        stmt = stmt.where(Goal.status == status_filter)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(Goal.updated_at.desc(), Goal.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return _hydrate_goals(db, rows), int(total)


def create_goal(db: Session, payload: GoalCreate) -> GoalRead:
    clean_title = payload.title.strip()
    if not clean_title:
        raise DomainValidationError("Goal title cannot be empty.")
    acquire_domain_lock(db, "hierarchy:goals")

    clean_projs = dedupe_uuids(payload.project_ids)
    clean_tracks = dedupe_uuids(payload.track_ids)
    for pid in clean_projs:
        ensure_target_exists_and_active(db, entity_id=pid, expected_type="project")
    for tid in clean_tracks:
        ensure_target_exists_and_active(db, entity_id=tid, expected_type="learning_track")

    uid = register_workspace_entity(db, entity_type="goal")
    _check_goal_cycle(db, goal_id=uid, parent_goal_id=payload.parent_goal_id)

    now = datetime.now(timezone.utc)
    row = Goal(
        id=uid,
        entity_type="goal",
        title=clean_title,
        description=payload.description,
        horizon=payload.horizon,
        status=payload.status,
        parent_goal_id=payload.parent_goal_id,
        target_date=parse_date_only(payload.target_date),
        progress_mode=payload.progress_mode,
        manual_progress_pct=(
            Decimal(str(round(payload.manual_progress_pct, 2)))
            if payload.manual_progress_pct is not None
            else None
        ),
    )
    try:
        db.add(row)
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    for idx, m in enumerate(payload.milestones):
        db.add(
            GoalMilestone(
                id=m.id or uuid.uuid4(),
                goal_id=row.id,
                title=m.title.strip(),
                description=m.description,
                target_date=parse_date_only(m.target_date),
                completed=m.completed,
                completed_at=(m.completed_at or now) if m.completed else None,
                sort_order=idx,
            )
        )
    for pid in clean_projs:
        db.add(GoalProject(goal_id=row.id, project_id=pid))
    for tid in clean_tracks:
        db.add(GoalLearningTrack(goal_id=row.id, track_id=tid))

    record_activity(db, action="Created goal", entity_type="goal", entity_id=row.id, entity_title=row.title)
    db.flush()
    db.refresh(row)
    return _hydrate_goals(db, [row])[0]


def get_goal(db: Session, goal_id: uuid.UUID) -> GoalRead:
    row = db.scalar(select(Goal).where(Goal.id == goal_id, Goal.deleted_at.is_(None)))
    if row is None:
        raise EntityNotFoundError("Goal not found.")
    return _hydrate_goals(db, [row])[0]


def update_goal(
    db: Session,
    goal_id: uuid.UUID,
    payload: GoalUpdate,
    *,
    if_match_version: int | None = None,
) -> GoalRead:
    acquire_domain_lock(db, "hierarchy:goals")
    row = db.scalar(select(Goal).where(Goal.id == goal_id, Goal.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Goal not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    fields = payload.model_fields_set
    now = datetime.now(timezone.utc)
    if "title" in fields and payload.title is not None:
        clean_t = payload.title.strip()
        if not clean_t:
            raise DomainValidationError("Goal title cannot be empty.")
        row.title = clean_t
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    if "horizon" in fields and payload.horizon is not None:
        row.horizon = payload.horizon
    if "status" in fields and payload.status is not None:
        row.status = payload.status
        if payload.status == "archived" and row.archived_at is None:
            row.archived_at = now
        elif payload.status != "archived" and "archived_at" not in fields:
            row.archived_at = None
    if "parent_goal_id" in fields:
        _check_goal_cycle(db, goal_id=row.id, parent_goal_id=payload.parent_goal_id)
        row.parent_goal_id = payload.parent_goal_id
    if "target_date" in fields:
        row.target_date = parse_date_only(payload.target_date)
    if "progress_mode" in fields and payload.progress_mode is not None:
        row.progress_mode = payload.progress_mode
    if "manual_progress_pct" in fields:
        row.manual_progress_pct = (
            Decimal(str(round(payload.manual_progress_pct, 2)))
            if payload.manual_progress_pct is not None
            else None
        )
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    if "milestones" in fields and payload.milestones is not None:
        db.execute(delete(GoalMilestone).where(GoalMilestone.goal_id == row.id))
        for idx, m in enumerate(payload.milestones):
            db.add(
                GoalMilestone(
                    id=m.id or uuid.uuid4(),
                    goal_id=row.id,
                    title=m.title.strip(),
                    description=m.description,
                    target_date=parse_date_only(m.target_date),
                    completed=m.completed,
                    completed_at=(m.completed_at or now) if m.completed else None,
                    sort_order=idx,
                )
            )
    if "project_ids" in fields and payload.project_ids is not None:
        clean_projs = dedupe_uuids(payload.project_ids)
        for pid in clean_projs:
            ensure_target_exists_and_active(db, entity_id=pid, expected_type="project")
        db.execute(delete(GoalProject).where(GoalProject.goal_id == row.id))
        for pid in clean_projs:
            db.add(GoalProject(goal_id=row.id, project_id=pid))
    if "track_ids" in fields and payload.track_ids is not None:
        clean_tracks = dedupe_uuids(payload.track_ids)
        for tid in clean_tracks:
            ensure_target_exists_and_active(db, entity_id=tid, expected_type="learning_track")
        db.execute(delete(GoalLearningTrack).where(GoalLearningTrack.goal_id == row.id))
        for tid in clean_tracks:
            db.add(GoalLearningTrack(goal_id=row.id, track_id=tid))

    try:
        ensure_version_bumped(db, row, baseline_version=baseline_version)
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    return _hydrate_goals(db, [row])[0]


def soft_delete_goal(
    db: Session,
    goal_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> GoalRead:
    acquire_domain_lock(db, "hierarchy:goals")
    row = db.scalar(select(Goal).where(Goal.id == goal_id, Goal.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Goal not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    row.deleted_at = datetime.now(timezone.utc)
    for child in db.scalars(select(Goal).where(Goal.parent_goal_id == row.id).with_for_update()).all():
        child.parent_goal_id = None
    record_activity(db, action="Moved goal to Trash", entity_type="goal", entity_id=row.id, entity_title=row.title)
    db.flush()
    db.refresh(row)
    return _hydrate_goals(db, [row])[0]


# ---------------------------------------------------------------------------
# Calendar Events & Unified Agenda
# ---------------------------------------------------------------------------
def _to_calendar_read(row: CalendarEvent) -> CalendarEventRead:
    linked = (
        EntityRefDto(type=row.linked_entity_type, id=row.linked_entity_id)  # type: ignore[arg-type]
        if row.linked_entity_id and row.linked_entity_type
        else None
    )
    return CalendarEventRead(
        id=row.id,
        title=row.title,
        description=row.description,
        date=row.event_date.isoformat(),
        start_time=format_hhmm_time(row.start_time),
        end_time=format_hhmm_time(row.end_time),
        all_day=row.all_day,
        category=row.category,  # type: ignore[arg-type]
        linked_entity=linked,
        version=row.version,
        archived_at=row.archived_at,
        deleted_at=row.deleted_at,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_calendar_events(
    db: Session,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    category: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[CalendarEventRead], int]:
    stmt = select(CalendarEvent).where(CalendarEvent.deleted_at.is_(None), CalendarEvent.archived_at.is_(None))
    sd = parse_date_only(start_date)
    ed = parse_date_only(end_date)
    if sd and ed and ed < sd:
        raise DomainValidationError("endDate must not be earlier than startDate.")
    if sd and ed and (ed - sd).days > MAX_AGENDA_DAYS:
        raise DomainValidationError(f"Calendar query range must not exceed {MAX_AGENDA_DAYS} days.")
    if sd:
        stmt = stmt.where(CalendarEvent.event_date >= sd)
    if ed:
        stmt = stmt.where(CalendarEvent.event_date <= ed)
    if category and category != "all":
        stmt = stmt.where(CalendarEvent.category == category)

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(CalendarEvent.event_date.asc(), CalendarEvent.start_time.asc(), CalendarEvent.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [_to_calendar_read(r) for r in rows], int(total)


def create_calendar_event(db: Session, payload: CalendarEventCreate) -> CalendarEventRead:
    clean_title = payload.title.strip()
    if not clean_title:
        raise DomainValidationError("Calendar event title cannot be empty.")
    ev_date = require_date_only(payload.date, "date")
    st = None if payload.all_day else parse_hhmm_time(payload.start_time)
    et = None if payload.all_day else parse_hhmm_time(payload.end_time)
    if not payload.all_day and st is not None and et is not None and et < st:
        raise DomainValidationError("endTime must be >= startTime on the same day (cross-midnight events are not supported).")

    linked_type = payload.linked_entity.type if payload.linked_entity else None
    linked_id = payload.linked_entity.id if payload.linked_entity else None
    if linked_id is not None and linked_type is not None:
        ensure_target_exists_and_active(db, entity_id=linked_id, expected_type=linked_type)

    uid = register_workspace_entity(db, entity_type="calendar_event")
    row = CalendarEvent(
        id=uid,
        entity_type="calendar_event",
        title=clean_title,
        description=payload.description,
        event_date=ev_date,
        start_time=st,
        end_time=et,
        all_day=payload.all_day,
        category=payload.category,
        linked_entity_type=linked_type,
        linked_entity_id=linked_id,
    )
    try:
        db.add(row)
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    record_activity(
        db,
        action="Scheduled calendar event",
        entity_type="calendar_event",
        entity_id=row.id,
        entity_title=row.title,
    )
    db.flush()
    db.refresh(row)
    return _to_calendar_read(row)


def get_calendar_event(db: Session, event_id: uuid.UUID) -> CalendarEventRead:
    row = db.scalar(
        select(CalendarEvent).where(CalendarEvent.id == event_id, CalendarEvent.deleted_at.is_(None))
    )
    if row is None:
        raise EntityNotFoundError("Calendar event not found.")
    return _to_calendar_read(row)


def update_calendar_event(
    db: Session,
    event_id: uuid.UUID,
    payload: CalendarEventUpdate,
    *,
    if_match_version: int | None = None,
) -> CalendarEventRead:
    row = db.scalar(
        select(CalendarEvent).where(CalendarEvent.id == event_id, CalendarEvent.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Calendar event not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version
    fields = payload.model_fields_set
    if "title" in fields and payload.title is not None:
        clean_title = payload.title.strip()
        if not clean_title:
            raise DomainValidationError("Calendar event title cannot be empty.")
        row.title = clean_title
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    if "date" in fields and payload.date is not None:
        row.event_date = require_date_only(payload.date, "date")
    if "all_day" in fields and payload.all_day is not None:
        row.all_day = payload.all_day
        if payload.all_day:
            row.start_time = None
            row.end_time = None
    if not row.all_day:
        if "start_time" in fields:
            row.start_time = parse_hhmm_time(payload.start_time)
        if "end_time" in fields:
            row.end_time = parse_hhmm_time(payload.end_time)
        if row.start_time is not None and row.end_time is not None and row.end_time < row.start_time:
            raise DomainValidationError("endTime must be >= startTime on the same day.")
    if "category" in fields and payload.category is not None:
        row.category = payload.category
    if "linked_entity" in fields:
        if payload.linked_entity is None:
            row.linked_entity_type = None
            row.linked_entity_id = None
        else:
            ensure_target_exists_and_active(
                db, entity_id=payload.linked_entity.id, expected_type=payload.linked_entity.type
            )
            row.linked_entity_type = payload.linked_entity.type
            row.linked_entity_id = payload.linked_entity.id
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    try:
        ensure_version_bumped(db, row, baseline_version=baseline_version)
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    return _to_calendar_read(row)


def soft_delete_calendar_event(
    db: Session,
    event_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> CalendarEventRead:
    row = db.scalar(
        select(CalendarEvent).where(CalendarEvent.id == event_id, CalendarEvent.deleted_at.is_(None)).with_for_update()
    )
    if row is None:
        raise EntityNotFoundError("Calendar event not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    row.deleted_at = datetime.now(timezone.utc)
    db.flush()
    db.refresh(row)
    return _to_calendar_read(row)


def get_unified_agenda(
    db: Session,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
) -> UnifiedAgendaResponse:
    tz = _get_timezone(db)
    default_start = get_today_date_key(tz)
    sd = require_date_only(start_date or default_start, "startDate")
    ed = require_date_only(end_date or add_days_to_date_key(sd, 30), "endDate")
    if ed < sd:
        raise DomainValidationError("endDate must not be earlier than startDate.")
    if (ed - sd).days > MAX_AGENDA_DAYS:
        raise DomainValidationError(f"Agenda query window cannot exceed {MAX_AGENDA_DAYS} days.")

    items: list[AgendaItemRead] = []

    for ev in db.scalars(
        select(CalendarEvent).where(
            CalendarEvent.deleted_at.is_(None),
            CalendarEvent.archived_at.is_(None),
            CalendarEvent.event_date >= sd,
            CalendarEvent.event_date <= ed,
        )
    ).all():
        items.append(
            AgendaItemRead(
                id=f"ev:{ev.id}",
                source_type="calendar_event",
                entity_id=ev.id,
                entity_type="calendar_event",
                title=ev.title,
                date=ev.event_date.isoformat(),
                time_label=None if ev.all_day else format_hhmm_time(ev.start_time),
                all_day=ev.all_day,
                category=ev.category,
                status=None,
                completed=False,
            )
        )

    eff_task_date = func.coalesce(Task.scheduled_date, Task.due_date)
    for t in db.scalars(
        select(Task).where(
            Task.deleted_at.is_(None),
            Task.archived_at.is_(None),
            eff_task_date.is_not(None),
            eff_task_date >= sd,
            eff_task_date <= ed,
        )
    ).all():
        d_val = t.scheduled_date or t.due_date
        if d_val is None:
            continue
        items.append(
            AgendaItemRead(
                id=f"task:{t.id}",
                source_type="task",
                entity_id=t.id,
                entity_type="task",
                title=t.title,
                date=d_val.isoformat(),
                time_label=None,
                all_day=True,
                category="task",
                status=t.status,
                completed=(t.status == "done"),
            )
        )

    for ms, proj_name in db.execute(
        select(ProjectMilestone, Project.name)
        .join(Project, Project.id == ProjectMilestone.project_id)
        .where(
            Project.deleted_at.is_(None),
            Project.archived_at.is_(None),
            ProjectMilestone.completed.is_(False),
            ProjectMilestone.target_date.is_not(None),
            ProjectMilestone.target_date >= sd,
            ProjectMilestone.target_date <= ed,
        )
    ).all():
        if ms.target_date is None:
            continue
        items.append(
            AgendaItemRead(
                id=f"pms:{ms.id}",
                source_type="project_milestone",
                entity_id=ms.project_id,
                entity_type="project",
                title=f"{proj_name}: {ms.title}",
                date=ms.target_date.isoformat(),
                all_day=True,
                category="project",
                completed=ms.completed,
            )
        )

    for p in db.scalars(
        select(Project).where(
            Project.deleted_at.is_(None),
            Project.archived_at.is_(None),
            Project.status.notin_(("completed", "archived")),
            Project.target_date.is_not(None),
            Project.target_date >= sd,
            Project.target_date <= ed,
        )
    ).all():
        if p.target_date is None:
            continue
        items.append(
            AgendaItemRead(
                id=f"proj:{p.id}",
                source_type="project_deadline",
                entity_id=p.id,
                entity_type="project",
                title=f"{p.name} (Target)",
                date=p.target_date.isoformat(),
                all_day=True,
                category="project",
                status=p.status,
            )
        )

    for g in db.scalars(
        select(Goal).where(
            Goal.deleted_at.is_(None),
            Goal.archived_at.is_(None),
            Goal.status.notin_(("completed", "archived")),
            Goal.target_date.is_not(None),
            Goal.target_date >= sd,
            Goal.target_date <= ed,
        )
    ).all():
        if g.target_date is None:
            continue
        items.append(
            AgendaItemRead(
                id=f"goal:{g.id}",
                source_type="goal_deadline",
                entity_id=g.id,
                entity_type="goal",
                title=g.title,
                date=g.target_date.isoformat(),
                all_day=True,
                category="deadline",
                status=g.status,
            )
        )

    for top, track_id in db.execute(
        select(LearningTopic, LearningTrack.id)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(
            LearningTrack.deleted_at.is_(None),
            LearningTrack.archived_at.is_(None),
            LearningTopic.next_revision_date.is_not(None),
            LearningTopic.next_revision_date >= sd,
            LearningTopic.next_revision_date <= ed,
        )
    ).all():
        if top.next_revision_date is None:
            continue
        items.append(
            AgendaItemRead(
                id=f"rev:{top.id}",
                source_type="revision",
                entity_id=top.id,
                entity_type="learning_topic",
                title=f"Revise: {top.title}",
                date=top.next_revision_date.isoformat(),
                all_day=True,
                category="revision",
            )
        )

    items.sort(key=lambda x: (x.date, x.time_label or "99:99", x.source_type, x.title.lower()))
    return UnifiedAgendaResponse(
        start_date=sd.isoformat(),
        end_date=ed.isoformat(),
        items=items,
        total=len(items),
    )


# ---------------------------------------------------------------------------
# Focus Sessions
# ---------------------------------------------------------------------------
def _to_focus_read(row: FocusSession) -> FocusSessionRead:
    return FocusSessionRead(
        id=row.id,
        title=row.title,
        focus_duration_minutes=row.focus_duration_minutes,
        break_duration_minutes=row.break_duration_minutes,
        started_at=row.started_at,
        ended_at=row.ended_at,
        elapsed_seconds=row.elapsed_seconds,
        status=row.status,  # type: ignore[arg-type]
        task_id=row.task_id,
        topic_id=row.topic_id,
        notes=row.notes,
        created_at=row.created_at,
    )


def list_focus_sessions(
    db: Session,
    *,
    task_id: uuid.UUID | None = None,
    topic_id: uuid.UUID | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[FocusSessionRead], int]:
    stmt = select(FocusSession)
    if task_id is not None:
        stmt = stmt.where(FocusSession.task_id == task_id)
    if topic_id is not None:
        stmt = stmt.where(FocusSession.topic_id == topic_id)
    sd = parse_date_only(start_date)
    ed = parse_date_only(end_date)
    if sd:
        stmt = stmt.where(FocusSession.started_at >= datetime(sd.year, sd.month, sd.day, tzinfo=timezone.utc))
    if ed:
        stmt = stmt.where(
            FocusSession.started_at < datetime(ed.year, ed.month, ed.day, tzinfo=timezone.utc) + timedelta(days=1)
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(FocusSession.ended_at.desc(), FocusSession.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return [_to_focus_read(r) for r in rows], int(total)


def record_focus_session(
    db: Session,
    payload: FocusSessionCreate,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        clean_title = payload.title.strip()
        if not clean_title:
            raise DomainValidationError("Focus session title cannot be empty.")
        if payload.ended_at < payload.started_at:
            raise DomainValidationError("endedAt must be greater than or equal to startedAt.")
        if payload.task_id is not None:
            ensure_target_exists_and_active(tx, entity_id=payload.task_id, expected_type="task")
        if payload.topic_id is not None:
            ensure_target_exists_and_active(tx, entity_id=payload.topic_id, expected_type="learning_topic")

        row = FocusSession(
            title=clean_title,
            focus_duration_minutes=payload.focus_duration_minutes,
            break_duration_minutes=payload.break_duration_minutes,
            started_at=payload.started_at,
            ended_at=payload.ended_at,
            elapsed_seconds=payload.elapsed_seconds,
            status=payload.status,
            task_id=payload.task_id,
            topic_id=payload.topic_id,
            notes=payload.notes,
        )
        tx.add(row)
        tx.flush()
        mins = max(0, int(round(row.elapsed_seconds / 60)))
        record_activity(
            tx,
            action="Completed focus session",
            entity_type="task",
            entity_id=row.task_id or row.id,
            entity_title=row.title,
            details=f"{mins} min",
        )
        tx.flush()
        tx.refresh(row)
        return _to_focus_read(row).model_dump(mode="json", by_alias=True), 201

    return run_idempotent(
        db,
        scope_key="POST:/api/v1/focus/sessions",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )


def get_focus_summary(db: Session) -> FocusSummaryResponse:
    tz_name = _get_timezone(db)
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("Asia/Kolkata")
    today_key = get_today_date_key(tz_name)
    week_cutoff = add_days_to_date_key(today_key, -6)
    month_cutoff = add_days_to_date_key(today_key, -29)

    recent_cutoff = datetime.now(timezone.utc) - timedelta(days=35)
    rows = list(
        db.scalars(select(FocusSession).where(FocusSession.ended_at >= recent_cutoff)).all()
    )
    all_completed = db.scalar(
        select(func.count()).select_from(FocusSession).where(FocusSession.status == "completed")
    ) or 0

    today_secs = 0
    today_cnt = 0
    week_secs = 0
    week_cnt = 0
    month_secs = 0
    month_cnt = 0
    for s in rows:
        d_key = (s.ended_at or s.started_at).astimezone(tz).date().isoformat()
        if d_key == today_key:
            today_secs += s.elapsed_seconds
            today_cnt += 1
        if d_key >= week_cutoff:
            week_secs += s.elapsed_seconds
            week_cnt += 1
        if d_key >= month_cutoff:
            month_secs += s.elapsed_seconds
            month_cnt += 1

    return FocusSummaryResponse(
        today_minutes=int(round(today_secs / 60)),
        today_sessions=today_cnt,
        week_minutes=int(round(week_secs / 60)),
        week_sessions=week_cnt,
        month_minutes=int(round(month_secs / 60)),
        month_sessions=month_cnt,
        completed_sessions=int(all_completed),
    )
