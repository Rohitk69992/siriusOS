from __future__ import annotations

from datetime import date
from typing import Any
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import flag_modified

from app.core.config import AppSecuritySettings
from app.domains.execution_service import hydrate_tasks
from app.domains.relationships import fetch_relations_map, fetch_tag_ids_map, sync_entity_relations, sync_tag_links
from app.domains.shared import (
    acquire_domain_lock,
    add_days_to_date_key,
    add_months_to_date_key,
    get_today_date_key,
    parse_date_only,
    record_activity,
    register_workspace_entity,
    require_date_only,
    run_idempotent,
)
from app.models.execution import Task, TaskSubtask, TaskTag
from app.models.workspace import WorkspacePreferences
from app.schemas.execution import RecurrenceCheckRequest, RecurrenceCheckResponse

MAX_CATCHUP_ITERATIONS = 31


def _compute_next_occurrence_date(current_date: date, config: dict[str, Any]) -> str:
    freq = config.get("frequency", "daily")
    interval = max(1, int(config.get("interval", 1) or 1))
    curr_key = current_date.isoformat()

    if freq == "daily":
        return add_days_to_date_key(curr_key, interval)
    if freq == "monthly":
        return add_months_to_date_key(curr_key, interval)

    days_of_week = config.get("daysOfWeek") or []
    if isinstance(days_of_week, list) and len(days_of_week) > 0:
        clean_days = sorted({int(d) for d in days_of_week if 0 <= int(d) <= 6})
        if clean_days:
            # Convert Python weekday() (Mon=0..Sun=6) -> JS getUTCDay() (Sun=0..Sat=6)
            curr_dow = (current_date.weekday() + 1) % 7
            next_same_week = next((d for d in clean_days if d > curr_dow), None)
            if next_same_week is not None:
                return add_days_to_date_key(curr_key, next_same_week - curr_dow)
            days_until_next_sunday = 7 - curr_dow
            extra_weeks = (interval - 1) * 7
            return add_days_to_date_key(curr_key, days_until_next_sunday + extra_weeks + clean_days[0])

    return add_days_to_date_key(curr_key, interval * 7)


def run_recurrence_check(
    db: Session,
    payload: RecurrenceCheckRequest,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        acquire_domain_lock(tx, "recurrence:tasks")
        tz = tx.scalar(select(WorkspacePreferences.timezone).limit(1)) or "Asia/Kolkata"
        ref_str = (
            parse_date_only(payload.reference_date).isoformat()
            if payload.reference_date
            else get_today_date_key(tz)
        )

        active_tasks = list(
            tx.scalars(
                select(Task).where(Task.deleted_at.is_(None), Task.archived_at.is_(None)).with_for_update()
            ).all()
        )
        existing_pairs: set[tuple[str, str | None, str | None]] = {
            (
                t.title,
                t.due_date.isoformat() if t.due_date else None,
                t.scheduled_date.isoformat() if t.scheduled_date else None,
            )
            for t in active_tasks
        }

        template_tasks = [t for t in active_tasks if t.recurrence_config is not None]
        if not template_tasks:
            resp = RecurrenceCheckResponse(reference_date=ref_str, generated_tasks=[], generated_count=0)
            return resp.model_dump(mode="json", by_alias=True), 200

        tmpl_ids = [t.id for t in template_tasks]
        tag_map = fetch_tag_ids_map(tx, join_model=TaskTag, fk_column_name="task_id", entity_ids=tmpl_ids)
        rel_map = fetch_relations_map(
            tx, source_ids=tmpl_ids, source_type="task", relation_kinds=("uses", "references")
        )
        sub_map: dict[uuid.UUID, list[TaskSubtask]] = {tid: [] for tid in tmpl_ids}
        for sub in tx.scalars(
            select(TaskSubtask).where(TaskSubtask.task_id.in_(tmpl_ids)).order_by(TaskSubtask.sort_order.asc())
        ).all():
            sub_map[sub.task_id].append(sub)

        created_rows: list[Task] = []
        for task in template_tasks:
            rec = dict(task.recurrence_config or {})
            anchor_date = (
                parse_date_only(rec.get("lastGeneratedDate"))
                or task.due_date
                or task.scheduled_date
            )
            if anchor_date is None:
                continue

            end_str = rec.get("endDate")
            if end_str:
                parse_date_only(end_str)

            next_date_str = _compute_next_occurrence_date(anchor_date, rec)
            last_gen: str | None = rec.get("lastGeneratedDate")
            iterations = 0

            while next_date_str <= ref_str and iterations < MAX_CATCHUP_ITERATIONS:
                iterations += 1
                if end_str and next_date_str > end_str:
                    break

                already_exists = any(
                    ttl == task.title and (dd == next_date_str or sd == next_date_str)
                    for ttl, dd, sd in existing_pairs
                )
                if not already_exists and task.status == "done":
                    next_d = parse_date_only(next_date_str)
                    new_uid = register_workspace_entity(tx, entity_type="task")
                    new_task = Task(
                        id=new_uid,
                        entity_type="task",
                        title=task.title,
                        description=task.description,
                        status="todo",
                        priority=task.priority,
                        due_date=next_d,
                        scheduled_date=next_d,
                        completed_at=None,
                        estimated_minutes=task.estimated_minutes,
                        actual_minutes=None,
                        project_id=task.project_id,
                        goal_id=task.goal_id,
                        learning_topic_id=task.learning_topic_id,
                        recurrence_config=None,
                        pinned_today=False,
                        sort_order=task.sort_order,
                    )
                    tx.add(new_task)
                    tx.flush()

                    for idx, s in enumerate(sub_map.get(task.id, [])):
                        tx.add(
                            TaskSubtask(
                                id=uuid.uuid4(),
                                task_id=new_task.id,
                                title=s.title,
                                completed=False,
                                sort_order=idx,
                            )
                        )
                    t_tags = tag_map.get(task.id, [])
                    if t_tags:
                        sync_tag_links(
                            tx, join_model=TaskTag, fk_column_name="task_id", entity_id=new_task.id, tag_ids=t_tags
                        )
                    res_ids = rel_map.get((task.id, "uses"), [])
                    if res_ids:
                        sync_entity_relations(
                            tx, source_id=new_task.id, source_type="task", target_ids=res_ids, target_type="resource", relation_kind="uses"
                        )
                    note_ids = rel_map.get((task.id, "references"), [])
                    if note_ids:
                        sync_entity_relations(
                            tx, source_id=new_task.id, source_type="task", target_ids=note_ids, target_type="note", relation_kind="references"
                        )
                    record_activity(
                        tx,
                        action="Generated recurring task",
                        entity_type="task",
                        entity_id=new_task.id,
                        entity_title=new_task.title,
                        details=next_date_str,
                    )
                    created_rows.append(new_task)
                    existing_pairs.add((task.title, next_date_str, next_date_str))

                last_gen = next_date_str
                next_d_obj = require_date_only(next_date_str)
                next_date_str = _compute_next_occurrence_date(next_d_obj, rec)

            if last_gen and last_gen != rec.get("lastGeneratedDate"):
                rec["lastGeneratedDate"] = last_gen
                task.recurrence_config = rec
                flag_modified(task, "recurrence_config")

        tx.flush()
        for r in created_rows:
            tx.refresh(r)
        hydrated = hydrate_tasks(tx, created_rows)
        resp = RecurrenceCheckResponse(
            reference_date=ref_str,
            generated_tasks=hydrated,
            generated_count=len(hydrated),
        )
        return resp.model_dump(mode="json", by_alias=True), 200

    return run_idempotent(
        db,
        scope_key="POST:/api/v1/tasks/recurrence/check",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )
