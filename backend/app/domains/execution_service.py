from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal
import uuid

from sqlalchemy import case, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import DomainValidationError, EntityNotFoundError
from app.domains.relationships import (
    ensure_target_exists_and_active,
    fetch_relations_map,
    fetch_tag_ids_map,
    sync_entity_relations,
    sync_pinned_flag,
    sync_tag_links,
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
    record_activity,
    register_workspace_entity,
    require_date_only,
)
from app.models.execution import (
    Project,
    ProjectExperiment,
    ProjectLog,
    ProjectMilestone,
    Task,
    TaskDependency,
    TaskSubtask,
    TaskTag,
)
from app.models.workspace import WorkspacePreferences
from app.schemas.execution import (
    MilestoneInput,
    MilestoneRead,
    MilestoneUpdate,
    ProjectCreate,
    ProjectExperimentCreate,
    ProjectExperimentRead,
    ProjectExperimentUpdate,
    ProjectLogCreate,
    ProjectLogRead,
    ProjectRead,
    ProjectUpdate,
    RecurrenceConfigRead,
    SubtaskRead,
    TaskCreate,
    TaskKanbanResponse,
    TaskRead,
    TaskUpdate,
)

TASK_PRIORITY_RANK_SQL = case(
    (Task.priority == "urgent", 4),
    (Task.priority == "high", 3),
    (Task.priority == "medium", 2),
    (Task.priority == "low", 1),
    else_=0,
)


def _get_timezone(db: Session) -> str:
    tz = db.scalar(select(WorkspacePreferences.timezone).limit(1))
    return tz or "Asia/Kolkata"


# ---------------------------------------------------------------------------
# Tasks
# ---------------------------------------------------------------------------
def _validate_recurrence(rec_dict: dict | None) -> dict | None:
    if rec_dict is None:
        return None
    if rec_dict.get("lastGeneratedDate"):
        parse_date_only(rec_dict["lastGeneratedDate"])
    if rec_dict.get("endDate"):
        parse_date_only(rec_dict["endDate"])
    days = rec_dict.get("daysOfWeek")
    if days is not None:
        clean_days = sorted({int(d) for d in days})
        if any(d < 0 or d > 6 for d in clean_days):
            raise DomainValidationError("recurrence.daysOfWeek values must be integers between 0 and 6.")
        rec_dict["daysOfWeek"] = clean_days
    return rec_dict


def _check_task_dependency_cycle(
    db: Session,
    *,
    task_id: uuid.UUID,
    dep_ids: list[uuid.UUID],
) -> None:
    for dep_id in dep_ids:
        if dep_id == task_id:
            raise DomainValidationError("Cannot add a circular task dependency.")
        ensure_target_exists_and_active(db, entity_id=dep_id, expected_type="task")

    adj_rows = db.execute(select(TaskDependency.task_id, TaskDependency.depends_on_task_id)).all()
    adj: dict[uuid.UUID, list[uuid.UUID]] = {}
    for src, dst in adj_rows:
        adj.setdefault(src, []).append(dst)

    for dep_id in dep_ids:
        visited: set[uuid.UUID] = set()
        stack = [dep_id]
        while stack:
            curr = stack.pop()
            if curr == task_id:
                raise DomainValidationError("Circular task dependency detected.")
            if curr in visited:
                continue
            visited.add(curr)
            stack.extend(adj.get(curr, []))


def hydrate_tasks(db: Session, rows: list[Task]) -> list[TaskRead]:
    if not rows:
        return []
    ids = [t.id for t in rows]
    tag_map = fetch_tag_ids_map(db, join_model=TaskTag, fk_column_name="task_id", entity_ids=ids)
    rel_map = fetch_relations_map(
        db,
        source_ids=ids,
        source_type="task",
        relation_kinds=("uses", "references"),
    )

    sub_map: dict[uuid.UUID, list[SubtaskRead]] = {tid: [] for tid in ids}
    for s in db.scalars(
        select(TaskSubtask)
        .where(TaskSubtask.task_id.in_(ids))
        .order_by(TaskSubtask.task_id, TaskSubtask.sort_order.asc(), TaskSubtask.id.asc())
    ).all():
        sub_map[s.task_id].append(
            SubtaskRead(id=s.id, title=s.title, completed=s.completed, sort_order=s.sort_order)
        )

    dep_map: dict[uuid.UUID, list[uuid.UUID]] = {tid: [] for tid in ids}
    for t_id, d_id in db.execute(
        select(TaskDependency.task_id, TaskDependency.depends_on_task_id).where(TaskDependency.task_id.in_(ids))
    ).all():
        dep_map[t_id].append(d_id)

    out: list[TaskRead] = []
    for t in rows:
        rec_obj = None
        if t.recurrence_config:
            rec_obj = RecurrenceConfigRead(
                frequency=t.recurrence_config["frequency"],
                interval=int(t.recurrence_config.get("interval", 1)),
                days_of_week=t.recurrence_config.get("daysOfWeek"),
                last_generated_date=t.recurrence_config.get("lastGeneratedDate"),
                end_date=t.recurrence_config.get("endDate"),
            )
        out.append(
            TaskRead(
                id=t.id,
                title=t.title,
                description=t.description,
                status=t.status,  # type: ignore[arg-type]
                priority=t.priority,  # type: ignore[arg-type]
                due_date=t.due_date.isoformat() if t.due_date else None,
                scheduled_date=t.scheduled_date.isoformat() if t.scheduled_date else None,
                completed_at=t.completed_at,
                estimated_minutes=t.estimated_minutes,
                actual_minutes=t.actual_minutes,
                subtasks=sub_map.get(t.id, []),
                dependency_ids=dep_map.get(t.id, []),
                project_id=t.project_id,
                goal_id=t.goal_id,
                learning_topic_id=t.learning_topic_id,
                resource_ids=rel_map.get((t.id, "uses"), []),
                note_ids=rel_map.get((t.id, "references"), []),
                tag_ids=tag_map.get(t.id, []),
                recurrence=rec_obj,
                pinned_today=t.pinned_today,
                sort_order=t.sort_order,
                version=t.version,
                archived_at=t.archived_at,
                deleted_at=t.deleted_at,
                created_at=t.created_at,
                updated_at=t.updated_at,
            )
        )
    return out


def list_tasks(
    db: Session,
    *,
    view: str | None = None,
    status_filter: str | None = None,
    priority: str | None = None,
    project_id: uuid.UUID | None = None,
    goal_id: uuid.UUID | None = None,
    learning_topic_id: uuid.UUID | None = None,
    search: str | None = None,
    include_archived: bool = False,
    sort_by: str = "dueDate",
    sort_dir: str = "asc",
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[TaskRead], int]:
    stmt = select(Task).where(Task.deleted_at.is_(None))
    if not include_archived:
        stmt = stmt.where(Task.archived_at.is_(None))

    if view and view != "all" and view != "kanban":
        tz = _get_timezone(db)
        today_str = get_today_date_key(tz)
        today_d = require_date_only(today_str)
        if view == "today":
            stmt = stmt.where(
                Task.status != "done",
                or_(Task.due_date == today_d, Task.scheduled_date == today_d, Task.pinned_today.is_(True)),
            )
        elif view == "upcoming":
            end_d = parse_date_only(add_days_to_date_key(today_str, 7))
            stmt = stmt.where(
                Task.status != "done",
                Task.due_date.is_not(None),
                Task.due_date >= today_d,
                Task.due_date <= end_d,
            )
        elif view == "overdue":
            stmt = stmt.where(Task.status != "done", Task.due_date.is_not(None), Task.due_date < today_d)
        elif view == "backlog":
            stmt = stmt.where(Task.status == "backlog")
        elif view == "completed":
            stmt = stmt.where(Task.status == "done")
        elif view == "recurring":
            stmt = stmt.where(Task.recurrence_config.is_not(None))
        else:
            raise DomainValidationError(f"Unsupported task view filter {view!r}.")

    if status_filter and status_filter != "all":
        stmt = stmt.where(Task.status == status_filter)
    if priority and priority != "all":
        stmt = stmt.where(Task.priority == priority)
    if project_id is not None:
        stmt = stmt.where(Task.project_id == project_id)
    if goal_id is not None:
        stmt = stmt.where(Task.goal_id == goal_id)
    if learning_topic_id is not None:
        stmt = stmt.where(Task.learning_topic_id == learning_topic_id)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(or_(Task.title.ilike(pat), Task.description.ilike(pat)))

    sort_map = {
        "dueDate": func.coalesce(Task.due_date, parse_date_only("9999-12-31")),
        "priority": TASK_PRIORITY_RANK_SQL,
        "updatedAt": Task.updated_at,
        "title": Task.title,
        "sortOrder": Task.sort_order,
    }
    if sort_by not in sort_map:
        raise DomainValidationError(f"Unsupported task sortBy parameter {sort_by!r}.")
    expr = sort_map[sort_by]
    order_clauses = [expr.asc(), Task.id.asc()] if sort_dir == "asc" else [expr.desc(), Task.id.desc()]

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(db.scalars(stmt.order_by(*order_clauses).limit(limit).offset(offset)).all())
    return hydrate_tasks(db, rows), int(total)


def get_task_kanban(db: Session, *, project_id: uuid.UUID | None = None, limit_per_column: int = 100) -> TaskKanbanResponse:
    cols: dict[str, list[TaskRead]] = {
        "backlog": [],
        "todo": [],
        "in_progress": [],
        "in_review": [],
        "done": [],
    }
    for st_key in cols:
        items, _ = list_tasks(
            db,
            status_filter=st_key,
            project_id=project_id,
            sort_by="sortOrder",
            sort_dir="asc",
            limit=limit_per_column,
            offset=0,
        )
        cols[st_key] = items
    return TaskKanbanResponse(**cols)


def create_task(db: Session, payload: TaskCreate) -> TaskRead:
    clean_title = payload.title.strip()
    if not clean_title:
        raise DomainValidationError("Task title cannot be empty.")

    acquire_domain_lock(db, "dag:tasks")
    due_d = parse_date_only(payload.due_date)
    sched_d = parse_date_only(payload.scheduled_date)
    if payload.project_id is not None:
        ensure_target_exists_and_active(db, entity_id=payload.project_id, expected_type="project")
    if payload.goal_id is not None:
        ensure_target_exists_and_active(db, entity_id=payload.goal_id, expected_type="goal")
    if payload.learning_topic_id is not None:
        ensure_target_exists_and_active(db, entity_id=payload.learning_topic_id, expected_type="learning_topic")

    rec_json = _validate_recurrence(payload.recurrence.model_dump(by_alias=True)) if payload.recurrence else None

    uid = register_workspace_entity(db, entity_type="task")
    clean_deps = dedupe_uuids(payload.dependency_ids)
    _check_task_dependency_cycle(db, task_id=uid, dep_ids=clean_deps)

    now = datetime.now(timezone.utc)
    row = Task(
        id=uid,
        entity_type="task",
        title=clean_title,
        description=payload.description,
        status=payload.status,
        priority=payload.priority,
        due_date=due_d,
        scheduled_date=sched_d,
        completed_at=now if payload.status == "done" else None,
        estimated_minutes=payload.estimated_minutes,
        actual_minutes=payload.actual_minutes,
        project_id=payload.project_id,
        goal_id=payload.goal_id,
        learning_topic_id=payload.learning_topic_id,
        recurrence_config=rec_json,
        pinned_today=payload.pinned_today,
        sort_order=payload.sort_order,
    )
    try:
        db.add(row)
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    for idx, sub in enumerate(payload.subtasks):
        st_title = sub.title.strip()
        if not st_title:
            raise DomainValidationError("Subtask title cannot be empty.")
        db.add(
            TaskSubtask(
                id=sub.id or uuid.uuid4(),
                task_id=row.id,
                title=st_title,
                completed=sub.completed,
                sort_order=idx,
            )
        )
    for dep_id in clean_deps:
        db.add(TaskDependency(task_id=row.id, depends_on_task_id=dep_id))

    sync_tag_links(db, join_model=TaskTag, fk_column_name="task_id", entity_id=row.id, tag_ids=payload.tag_ids)
    sync_entity_relations(db, source_id=row.id, source_type="task", target_ids=payload.resource_ids, target_type="resource", relation_kind="uses")
    sync_entity_relations(db, source_id=row.id, source_type="task", target_ids=payload.note_ids, target_type="note", relation_kind="references")
    record_activity(db, action="Created task", entity_type="task", entity_id=row.id, entity_title=row.title)
    db.flush()
    db.refresh(row)
    return hydrate_tasks(db, [row])[0]


def get_task(db: Session, task_id: uuid.UUID) -> TaskRead:
    row = db.scalar(select(Task).where(Task.id == task_id, Task.deleted_at.is_(None)))
    if row is None:
        raise EntityNotFoundError("Task not found.")
    return hydrate_tasks(db, [row])[0]


def update_task(
    db: Session,
    task_id: uuid.UUID,
    payload: TaskUpdate,
    *,
    if_match_version: int | None = None,
) -> TaskRead:
    acquire_domain_lock(db, "dag:tasks")
    row = db.scalar(select(Task).where(Task.id == task_id, Task.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Task not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    fields = payload.model_fields_set
    prev_status = row.status
    now = datetime.now(timezone.utc)

    if "title" in fields and payload.title is not None:
        clean_title = payload.title.strip()
        if not clean_title:
            raise DomainValidationError("Task title cannot be empty.")
        row.title = clean_title
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    if "status" in fields and payload.status is not None:
        row.status = payload.status
        if payload.status == "done" and prev_status != "done":
            row.completed_at = now
        elif payload.status != "done":
            row.completed_at = None
    if "completed_at" in fields:
        row.completed_at = payload.completed_at
    if "priority" in fields and payload.priority is not None:
        row.priority = payload.priority
    if "due_date" in fields:
        row.due_date = parse_date_only(payload.due_date)
    if "scheduled_date" in fields:
        row.scheduled_date = parse_date_only(payload.scheduled_date)
    if "estimated_minutes" in fields:
        row.estimated_minutes = payload.estimated_minutes
    if "actual_minutes" in fields:
        row.actual_minutes = payload.actual_minutes
    if "project_id" in fields:
        if payload.project_id is not None:
            ensure_target_exists_and_active(db, entity_id=payload.project_id, expected_type="project")
        row.project_id = payload.project_id
    if "goal_id" in fields:
        if payload.goal_id is not None:
            ensure_target_exists_and_active(db, entity_id=payload.goal_id, expected_type="goal")
        row.goal_id = payload.goal_id
    if "learning_topic_id" in fields:
        if payload.learning_topic_id is not None:
            ensure_target_exists_and_active(db, entity_id=payload.learning_topic_id, expected_type="learning_topic")
        row.learning_topic_id = payload.learning_topic_id
    if "recurrence" in fields:
        row.recurrence_config = (
            _validate_recurrence(payload.recurrence.model_dump(by_alias=True))
            if payload.recurrence
            else None
        )
    if "pinned_today" in fields and payload.pinned_today is not None:
        row.pinned_today = payload.pinned_today
    if "sort_order" in fields and payload.sort_order is not None:
        row.sort_order = payload.sort_order
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    if "subtasks" in fields and payload.subtasks is not None:
        db.execute(delete(TaskSubtask).where(TaskSubtask.task_id == row.id))
        for idx, sub in enumerate(payload.subtasks):
            st_title = sub.title.strip()
            if not st_title:
                raise DomainValidationError("Subtask title cannot be empty.")
            db.add(
                TaskSubtask(
                    id=sub.id or uuid.uuid4(),
                    task_id=row.id,
                    title=st_title,
                    completed=sub.completed,
                    sort_order=idx,
                )
            )

    if "dependency_ids" in fields and payload.dependency_ids is not None:
        clean_deps = dedupe_uuids(payload.dependency_ids)
        _check_task_dependency_cycle(db, task_id=row.id, dep_ids=clean_deps)
        db.execute(delete(TaskDependency).where(TaskDependency.task_id == row.id))
        for dep_id in clean_deps:
            db.add(TaskDependency(task_id=row.id, depends_on_task_id=dep_id))

    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    if "tag_ids" in fields and payload.tag_ids is not None:
        sync_tag_links(db, join_model=TaskTag, fk_column_name="task_id", entity_id=row.id, tag_ids=payload.tag_ids)
    if "resource_ids" in fields and payload.resource_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="task", target_ids=payload.resource_ids, target_type="resource", relation_kind="uses")
    if "note_ids" in fields and payload.note_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="task", target_ids=payload.note_ids, target_type="note", relation_kind="references")

    if row.status == "done" and prev_status != "done":
        record_activity(db, action="Completed task", entity_type="task", entity_id=row.id, entity_title=row.title)

    ensure_version_bumped(db, row, baseline_version=baseline_version)
    return hydrate_tasks(db, [row])[0]


def soft_delete_task(
    db: Session,
    task_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> TaskRead:
    row = db.scalar(select(Task).where(Task.id == task_id, Task.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Task not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    row.deleted_at = datetime.now(timezone.utc)
    record_activity(db, action="Moved task to Trash", entity_type="task", entity_id=row.id, entity_title=row.title)
    db.flush()
    db.refresh(row)
    return hydrate_tasks(db, [row])[0]


# ---------------------------------------------------------------------------
# Projects & Progress
# ---------------------------------------------------------------------------
def compute_project_progress_stats(
    db: Session,
    *,
    project_ids: list[uuid.UUID],
    milestones_by_proj: dict[uuid.UUID, list[ProjectMilestone]],
    projects_by_id: dict[uuid.UUID, Project],
) -> dict[uuid.UUID, tuple[int, int, int]]:
    if not project_ids:
        return {}
    task_counts: dict[uuid.UUID, tuple[int, int]] = {pid: (0, 0) for pid in project_ids}
    rows = db.execute(
        select(
            Task.project_id,
            func.count(),
            func.coalesce(func.sum(case((Task.status == "done", 1), else_=0)), 0),
        )
        .where(
            Task.project_id.in_(project_ids),
            Task.deleted_at.is_(None),
            Task.archived_at.is_(None),
        )
        .group_by(Task.project_id)
    ).all()
    for pid, tot, done_c in rows:
        if pid is not None:
            task_counts[pid] = (int(tot), int(done_c))

    out: dict[uuid.UUID, tuple[int, int, int]] = {}
    for pid in project_ids:
        proj = projects_by_id[pid]
        tot_t, done_t = task_counts[pid]
        if proj.progress_mode == "manual":
            pct = clamp_pct(float(proj.manual_progress_pct or 0))
        elif proj.progress_mode == "milestones":
            ms = milestones_by_proj.get(pid, [])
            pct = 0 if not ms else clamp_pct(round((sum(1 for m in ms if m.completed) / len(ms)) * 100))
        else:
            pct = 0 if tot_t == 0 else clamp_pct(round((done_t / tot_t) * 100))
        out[pid] = (pct, tot_t, done_t)
    return out


def _hydrate_projects(db: Session, rows: list[Project]) -> list[ProjectRead]:
    if not rows:
        return []
    ids = [p.id for p in rows]
    by_id = {p.id: p for p in rows}
    rel_map = fetch_relations_map(
        db,
        source_ids=ids,
        source_type="project",
        relation_kinds=("uses", "documented_by", "attached_file"),
    )

    ms_map: dict[uuid.UUID, list[ProjectMilestone]] = {pid: [] for pid in ids}
    for m in db.scalars(
        select(ProjectMilestone)
        .where(ProjectMilestone.project_id.in_(ids))
        .order_by(ProjectMilestone.project_id, ProjectMilestone.sort_order.asc(), ProjectMilestone.id.asc())
    ).all():
        ms_map[m.project_id].append(m)

    logs_map: dict[uuid.UUID, list[ProjectLogRead]] = {pid: [] for pid in ids}
    for lg in db.scalars(
        select(ProjectLog)
        .where(ProjectLog.project_id.in_(ids))
        .order_by(ProjectLog.logged_at.desc(), ProjectLog.id.desc())
    ).all():
        logs_map[lg.project_id].append(
            ProjectLogRead(id=lg.id, timestamp=lg.logged_at, title=lg.title, content=lg.content)
        )

    exp_map: dict[uuid.UUID, list[ProjectExperimentRead]] = {pid: [] for pid in ids}
    for ex in db.scalars(
        select(ProjectExperiment)
        .where(ProjectExperiment.project_id.in_(ids))
        .order_by(ProjectExperiment.created_at.desc(), ProjectExperiment.id.desc())
    ).all():
        exp_map[ex.project_id].append(
            ProjectExperimentRead(
                id=ex.id,
                title=ex.title,
                hypothesis=ex.hypothesis,
                outcome=ex.outcome,
                status=ex.status,  # type: ignore[arg-type]
                created_at=ex.created_at,
            )
        )

    prog_stats = compute_project_progress_stats(
        db, project_ids=ids, milestones_by_proj=ms_map, projects_by_id=by_id
    )

    out: list[ProjectRead] = []
    for p in rows:
        pct, tot_t, done_t = prog_stats[p.id]
        out.append(
            ProjectRead(
                id=p.id,
                name=p.name,
                category=p.category,  # type: ignore[arg-type]
                description=p.description,
                objective=p.objective,
                status=p.status,  # type: ignore[arg-type]
                start_date=p.start_date.isoformat() if p.start_date else None,
                target_date=p.target_date.isoformat() if p.target_date else None,
                progress_mode=p.progress_mode,  # type: ignore[arg-type]
                manual_progress_pct=float(p.manual_progress_pct) if p.manual_progress_pct is not None else None,
                progress_pct=pct,
                total_tasks_count=tot_t,
                completed_tasks_count=done_t,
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
                    for m in ms_map.get(p.id, [])
                ],
                resource_ids=rel_map.get((p.id, "uses"), []),
                note_ids=rel_map.get((p.id, "documented_by"), []),
                attachment_ids=rel_map.get((p.id, "attached_file"), []),
                logs=logs_map.get(p.id, []),
                experiments=exp_map.get(p.id, []),
                favorite=p.favorite,
                pinned=p.pinned,
                version=p.version,
                archived_at=p.archived_at,
                deleted_at=p.deleted_at,
                created_at=p.created_at,
                updated_at=p.updated_at,
            )
        )
    return out


def list_projects(
    db: Session,
    *,
    status_filter: str | None = None,
    category: str | None = None,
    favorite: bool | None = None,
    search: str | None = None,
    include_archived: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ProjectRead], int]:
    stmt = select(Project).where(Project.deleted_at.is_(None))
    if not include_archived and status_filter != "archived":
        stmt = stmt.where(Project.archived_at.is_(None))
    if status_filter and status_filter != "all":
        stmt = stmt.where(Project.status == status_filter)
    if category and category != "all":
        stmt = stmt.where(Project.category == category)
    if favorite is not None:
        stmt = stmt.where(Project.favorite.is_(favorite))
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(or_(Project.name.ilike(pat), Project.description.ilike(pat), Project.objective.ilike(pat)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(Project.updated_at.desc(), Project.id.desc()).limit(limit).offset(offset)
        ).all()
    )
    return _hydrate_projects(db, rows), int(total)


def create_project(db: Session, payload: ProjectCreate) -> ProjectRead:
    clean_name = payload.name.strip()
    if not clean_name:
        raise DomainValidationError("Project name cannot be empty.")
    sd = parse_date_only(payload.start_date)
    td = parse_date_only(payload.target_date)
    if sd and td and td < sd:
        raise DomainValidationError("Project targetDate cannot be earlier than startDate.")

    uid = register_workspace_entity(db, entity_type="project")
    now = datetime.now(timezone.utc)
    row = Project(
        id=uid,
        entity_type="project",
        name=clean_name,
        category=payload.category,
        description=payload.description,
        objective=payload.objective,
        status=payload.status,
        start_date=sd,
        target_date=td,
        progress_mode=payload.progress_mode,
        manual_progress_pct=(
            Decimal(str(round(payload.manual_progress_pct, 2)))
            if payload.manual_progress_pct is not None
            else None
        ),
        favorite=payload.favorite,
        pinned=payload.pinned,
    )
    try:
        db.add(row)
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    for idx, m in enumerate(payload.milestones):
        db.add(
            ProjectMilestone(
                id=m.id or uuid.uuid4(),
                project_id=row.id,
                title=m.title.strip(),
                description=m.description,
                target_date=parse_date_only(m.target_date),
                completed=m.completed,
                completed_at=(m.completed_at or now) if m.completed else None,
                sort_order=idx,
            )
        )
    for lg in payload.logs:
        db.add(
            ProjectLog(
                id=lg.id or uuid.uuid4(),
                project_id=row.id,
                logged_at=lg.timestamp or now,
                title=lg.title.strip(),
                content=lg.content,
            )
        )
    for ex in payload.experiments:
        db.add(
            ProjectExperiment(
                id=ex.id or uuid.uuid4(),
                project_id=row.id,
                title=ex.title.strip(),
                hypothesis=ex.hypothesis,
                outcome=ex.outcome,
                status=ex.status,
            )
        )

    sync_entity_relations(db, source_id=row.id, source_type="project", target_ids=payload.resource_ids, target_type="resource", relation_kind="uses")
    sync_entity_relations(db, source_id=row.id, source_type="project", target_ids=payload.note_ids, target_type="note", relation_kind="documented_by")
    sync_entity_relations(db, source_id=row.id, source_type="project", target_ids=payload.attachment_ids, target_type="attachment", relation_kind="attached_file")
    if payload.pinned:
        sync_pinned_flag(db, entity_type="project", entity_id=row.id, pinned=True)

    record_activity(db, action="Created project", entity_type="project", entity_id=row.id, entity_title=row.name)
    db.flush()
    db.refresh(row)
    return _hydrate_projects(db, [row])[0]


def get_project(db: Session, project_id: uuid.UUID) -> ProjectRead:
    row = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)))
    if row is None:
        raise EntityNotFoundError("Project not found.")
    return _hydrate_projects(db, [row])[0]


def update_project(
    db: Session,
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    row = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    fields = payload.model_fields_set
    now = datetime.now(timezone.utc)
    if "name" in fields and payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise DomainValidationError("Project name cannot be empty.")
        row.name = clean_name
    if "category" in fields and payload.category is not None:
        row.category = payload.category
    if "description" in fields and payload.description is not None:
        row.description = payload.description
    if "objective" in fields and payload.objective is not None:
        row.objective = payload.objective
    if "status" in fields and payload.status is not None:
        row.status = payload.status
        if payload.status == "archived" and row.archived_at is None:
            row.archived_at = now
        elif payload.status != "archived" and "archived_at" not in fields:
            row.archived_at = None
    if "start_date" in fields:
        row.start_date = parse_date_only(payload.start_date)
    if "target_date" in fields:
        row.target_date = parse_date_only(payload.target_date)
    if row.start_date and row.target_date and row.target_date < row.start_date:
        raise DomainValidationError("Project targetDate cannot be earlier than startDate.")
    if "progress_mode" in fields and payload.progress_mode is not None:
        row.progress_mode = payload.progress_mode
    if "manual_progress_pct" in fields:
        row.manual_progress_pct = (
            Decimal(str(round(payload.manual_progress_pct, 2)))
            if payload.manual_progress_pct is not None
            else None
        )
    if "favorite" in fields and payload.favorite is not None:
        row.favorite = payload.favorite
    if "pinned" in fields and payload.pinned is not None:
        row.pinned = payload.pinned
        sync_pinned_flag(db, entity_type="project", entity_id=row.id, pinned=payload.pinned)
    if "archived_at" in fields:
        row.archived_at = payload.archived_at

    if "milestones" in fields and payload.milestones is not None:
        db.execute(delete(ProjectMilestone).where(ProjectMilestone.project_id == row.id))
        for idx, m in enumerate(payload.milestones):
            db.add(
                ProjectMilestone(
                    id=m.id or uuid.uuid4(),
                    project_id=row.id,
                    title=m.title.strip(),
                    description=m.description,
                    target_date=parse_date_only(m.target_date),
                    completed=m.completed,
                    completed_at=(m.completed_at or now) if m.completed else None,
                    sort_order=idx,
                )
            )
    if "logs" in fields and payload.logs is not None:
        db.execute(delete(ProjectLog).where(ProjectLog.project_id == row.id))
        for lg in payload.logs:
            db.add(
                ProjectLog(
                    id=lg.id or uuid.uuid4(),
                    project_id=row.id,
                    logged_at=lg.timestamp or now,
                    title=lg.title.strip(),
                    content=lg.content,
                )
            )
    if "experiments" in fields and payload.experiments is not None:
        db.execute(delete(ProjectExperiment).where(ProjectExperiment.project_id == row.id))
        for ex in payload.experiments:
            db.add(
                ProjectExperiment(
                    id=ex.id or uuid.uuid4(),
                    project_id=row.id,
                    title=ex.title.strip(),
                    hypothesis=ex.hypothesis,
                    outcome=ex.outcome,
                    status=ex.status,
                )
            )

    try:
        db.flush()
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc

    if "resource_ids" in fields and payload.resource_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="project", target_ids=payload.resource_ids, target_type="resource", relation_kind="uses")
    if "note_ids" in fields and payload.note_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="project", target_ids=payload.note_ids, target_type="note", relation_kind="documented_by")
    if "attachment_ids" in fields and payload.attachment_ids is not None:
        sync_entity_relations(db, source_id=row.id, source_type="project", target_ids=payload.attachment_ids, target_type="attachment", relation_kind="attached_file")

    ensure_version_bumped(db, row, baseline_version=baseline_version)
    return _hydrate_projects(db, [row])[0]


def soft_delete_project(
    db: Session,
    project_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    row = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if row is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=row.version,
        if_match_version=if_match_version,
        required=False,
    )
    row.deleted_at = datetime.now(timezone.utc)
    record_activity(db, action="Moved project to Trash", entity_type="project", entity_id=row.id, entity_title=row.name)
    db.flush()
    db.refresh(row)
    return _hydrate_projects(db, [row])[0]


def add_project_milestone(
    db: Session,
    project_id: uuid.UUID,
    payload: MilestoneInput,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if proj is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=proj.version,
        if_match_version=if_match_version,
        required=False,
    )
    proj_baseline = proj.version
    max_ord = db.scalar(
        select(func.coalesce(func.max(ProjectMilestone.sort_order), -1)).where(ProjectMilestone.project_id == project_id)
    )
    now = datetime.now(timezone.utc)
    db.add(
        ProjectMilestone(
            id=payload.id or uuid.uuid4(),
            project_id=project_id,
            title=payload.title.strip(),
            description=payload.description,
            target_date=parse_date_only(payload.target_date),
            completed=payload.completed,
            completed_at=(payload.completed_at or now) if payload.completed else None,
            sort_order=int(max_ord if max_ord is not None else -1) + 1,
        )
    )
    if payload.completed:
        record_activity(
            db,
            action="Completed project milestone",
            entity_type="project",
            entity_id=proj.id,
            entity_title=payload.title.strip(),
        )
    ensure_version_bumped(db, proj, baseline_version=proj_baseline)
    return _hydrate_projects(db, [proj])[0]


def update_project_milestone(
    db: Session,
    project_id: uuid.UUID,
    milestone_id: uuid.UUID,
    payload: MilestoneUpdate,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if proj is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=proj.version,
        if_match_version=if_match_version,
        required=False,
    )
    proj_baseline = proj.version
    ms = db.scalar(
        select(ProjectMilestone)
        .where(ProjectMilestone.id == milestone_id, ProjectMilestone.project_id == project_id)
        .with_for_update()
    )
    if ms is None:
        raise EntityNotFoundError("Project milestone not found.")
    fields = payload.model_fields_set
    was_completed = ms.completed
    if "title" in fields and payload.title is not None:
        ms.title = payload.title.strip()
    if "description" in fields:
        ms.description = payload.description
    if "target_date" in fields:
        ms.target_date = parse_date_only(payload.target_date)
    if "completed" in fields and payload.completed is not None:
        ms.completed = payload.completed
        ms.completed_at = datetime.now(timezone.utc) if payload.completed else None
        if payload.completed and not was_completed:
            record_activity(
                db,
                action="Completed project milestone",
                entity_type="project",
                entity_id=proj.id,
                entity_title=ms.title,
            )
    ensure_version_bumped(db, proj, baseline_version=proj_baseline)
    return _hydrate_projects(db, [proj])[0]


def add_project_log(
    db: Session,
    project_id: uuid.UUID,
    payload: ProjectLogCreate,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if proj is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=proj.version,
        if_match_version=if_match_version,
        required=False,
    )
    proj_baseline = proj.version
    db.add(
        ProjectLog(
            id=payload.id or uuid.uuid4(),
            project_id=project_id,
            logged_at=payload.timestamp or datetime.now(timezone.utc),
            title=payload.title.strip(),
            content=payload.content,
        )
    )
    ensure_version_bumped(db, proj, baseline_version=proj_baseline)
    return _hydrate_projects(db, [proj])[0]


def add_project_experiment(
    db: Session,
    project_id: uuid.UUID,
    payload: ProjectExperimentCreate,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if proj is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=proj.version,
        if_match_version=if_match_version,
        required=False,
    )
    proj_baseline = proj.version
    db.add(
        ProjectExperiment(
            id=payload.id or uuid.uuid4(),
            project_id=project_id,
            title=payload.title.strip(),
            hypothesis=payload.hypothesis,
            outcome=payload.outcome,
            status=payload.status,
        )
    )
    ensure_version_bumped(db, proj, baseline_version=proj_baseline)
    return _hydrate_projects(db, [proj])[0]


def update_project_experiment(
    db: Session,
    project_id: uuid.UUID,
    exp_id: uuid.UUID,
    payload: ProjectExperimentUpdate,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if proj is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=proj.version,
        if_match_version=if_match_version,
        required=False,
    )
    proj_baseline = proj.version
    ex = db.scalar(
        select(ProjectExperiment)
        .where(ProjectExperiment.id == exp_id, ProjectExperiment.project_id == project_id)
        .with_for_update()
    )
    if ex is None:
        raise EntityNotFoundError("Project experiment not found.")
    fields = payload.model_fields_set
    if "title" in fields and payload.title is not None:
        ex.title = payload.title.strip()
    if "hypothesis" in fields and payload.hypothesis is not None:
        ex.hypothesis = payload.hypothesis
    if "outcome" in fields and payload.outcome is not None:
        ex.outcome = payload.outcome
    if "status" in fields and payload.status is not None:
        ex.status = payload.status
    ensure_version_bumped(db, proj, baseline_version=proj_baseline)
    return _hydrate_projects(db, [proj])[0]


def delete_project_milestone(
    db: Session,
    project_id: uuid.UUID,
    milestone_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if proj is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=proj.version,
        if_match_version=if_match_version,
        required=False,
    )
    proj_baseline = proj.version
    ms = db.scalar(
        select(ProjectMilestone)
        .where(ProjectMilestone.id == milestone_id, ProjectMilestone.project_id == project_id)
        .with_for_update()
    )
    if ms is None:
        raise EntityNotFoundError("Project milestone not found.")
    db.delete(ms)
    ensure_version_bumped(db, proj, baseline_version=proj_baseline)
    return _hydrate_projects(db, [proj])[0]


def delete_project_log(
    db: Session,
    project_id: uuid.UUID,
    log_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if proj is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=proj.version,
        if_match_version=if_match_version,
        required=False,
    )
    proj_baseline = proj.version
    lg = db.scalar(
        select(ProjectLog)
        .where(ProjectLog.id == log_id, ProjectLog.project_id == project_id)
        .with_for_update()
    )
    if lg is None:
        raise EntityNotFoundError("Project log entry not found.")
    db.delete(lg)
    ensure_version_bumped(db, proj, baseline_version=proj_baseline)
    return _hydrate_projects(db, [proj])[0]


def delete_project_experiment(
    db: Session,
    project_id: uuid.UUID,
    exp_id: uuid.UUID,
    *,
    if_match_version: int | None = None,
) -> ProjectRead:
    proj = db.scalar(select(Project).where(Project.id == project_id, Project.deleted_at.is_(None)).with_for_update())
    if proj is None:
        raise EntityNotFoundError("Project not found.")
    check_version_precondition(
        current_version=proj.version,
        if_match_version=if_match_version,
        required=False,
    )
    proj_baseline = proj.version
    ex = db.scalar(
        select(ProjectExperiment)
        .where(ProjectExperiment.id == exp_id, ProjectExperiment.project_id == project_id)
        .with_for_update()
    )
    if ex is None:
        raise EntityNotFoundError("Project experiment not found.")
    db.delete(ex)
    ensure_version_bumped(db, proj, baseline_version=proj_baseline)
    return _hydrate_projects(db, [proj])[0]

