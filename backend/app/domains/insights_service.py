from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.exceptions import DomainValidationError
from app.domains.execution_service import compute_project_progress_stats
from app.domains.html_sanitizer import strip_html_to_text
from app.domains.shared import (
    add_days_to_date_key,
    clamp_pct,
    get_today_date_key,
    parse_date_only,
    require_date_only,
)
from app.domains.workspace_service import _to_activity_read
from app.models.databases import CustomDatabase, CustomDatabaseRecordValue
from app.models.execution import Project, ProjectMilestone, Task
from app.models.knowledge import Collection, InboxItem, Resource, Tag
from app.models.learning import LearningSession, LearningTopic, LearningTrack
from app.models.library import Attachment
from app.models.notes import Note
from app.models.planning import CalendarEvent, FocusSession, Goal
from app.models.workspace import ActivityRecord, ReviewReflection, WorkspacePreferences
from app.schemas.workspace_lifecycle import (
    AnalyticsActivityBucket,
    AnalyticsNameCount,
    AnalyticsOverviewResponse,
    AnalyticsProjectSummary,
    AnalyticsTrackSummary,
    DashboardContinueEntry,
    DashboardCountsRead,
    DashboardSummaryResponse,
    FavoriteItemRead,
    GlobalSearchResponse,
    ReviewCompletedMilestoneRead,
    ReviewCompletedTaskRead,
    ReviewReflectionRead,
    ReviewResponse,
    ReviewUpsertRequest,
    SearchResultItemRead,
)


def _get_owner_tz_and_name(db: Session) -> tuple[str, str]:
    row = db.execute(
        select(WorkspacePreferences.timezone, WorkspacePreferences.owner_name).limit(1)
    ).first()
    if row is None:
        return "Asia/Kolkata", ""
    return (row.timezone or "Asia/Kolkata"), (row.owner_name or "")


def _greeting_for_tz(tz_name: str, owner_name: str) -> str:
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("Asia/Kolkata")
    hour = datetime.now(tz).hour
    if 5 <= hour < 12:
        salutation = "Good morning"
    elif 12 <= hour < 17:
        salutation = "Good afternoon"
    else:
        salutation = "Good evening"
    return f"{salutation}, {owner_name.strip()}" if owner_name.strip() else salutation


def _build_excerpt(text_val: str | None, query: str, max_len: int = 160) -> str:
    clean = " ".join((text_val or "").split())
    if not clean:
        return ""
    idx = clean.lower().find(query.lower())
    if idx < 0 or len(clean) <= max_len:
        return clean[:max_len] + ("..." if len(clean) > max_len else "")
    start = max(0, idx - 40)
    end = min(len(clean), start + max_len)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(clean) else ""
    return f"{prefix}{clean[start:end]}{suffix}"


# ---------------------------------------------------------------------------
# Dashboard Summary
# ---------------------------------------------------------------------------
def get_dashboard_summary(db: Session) -> DashboardSummaryResponse:
    tz_name, owner_name = _get_owner_tz_and_name(db)
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("Asia/Kolkata")
    today_key = get_today_date_key(tz_name)
    today_d = require_date_only(today_key)
    next_week_d = require_date_only(add_days_to_date_key(today_key, 7))

    inbox_unprocessed = db.scalar(
        select(func.count())
        .select_from(InboxItem)
        .where(InboxItem.deleted_at.is_(None), InboxItem.status == "unprocessed")
    ) or 0
    vault_count = db.scalar(
        select(func.count()).select_from(Resource).where(Resource.deleted_at.is_(None))
    ) or 0
    notes_count = db.scalar(
        select(func.count()).select_from(Note).where(Note.deleted_at.is_(None))
    ) or 0

    active = (Task.deleted_at.is_(None), Task.archived_at.is_(None))
    unfinished = Task.status != "done"
    overdue = Task.due_date < today_d
    open_count, completed_tasks_count, overdue_count = db.execute(
        select(func.count().filter(unfinished), func.count().filter(Task.status == "done"),
               func.count().filter(unfinished, overdue)).select_from(Task).where(*active)
    ).one()
    queue = select(Task).where(*active, unfinished).order_by(
        Task.due_date.asc().nulls_last(), Task.sort_order, Task.updated_at.desc(), Task.id)
    priorities = db.scalars(queue.where(Task.pinned_today.is_(True)).limit(4)).all()
    overdue_tasks = db.scalars(queue.where(overdue).limit(6)).all()
    today_tasks = db.scalars(queue.where(
        Task.pinned_today.is_(False), or_(Task.due_date == today_d, Task.scheduled_date == today_d)
    ).limit(6)).all()

    projects = select(Project).where(
        Project.deleted_at.is_(None), Project.archived_at.is_(None),
        Project.status.in_(("active", "planning")),
    )
    project_count = db.scalar(projects.with_only_columns(func.count(), maintain_column_froms=True))
    active_projs = db.scalars(projects.order_by(Project.updated_at.desc(), Project.id).limit(4)).all()
    proj_ids = [p.id for p in active_projs]
    ms_by_proj: dict[uuid.UUID, list[ProjectMilestone]] = {pid: [] for pid in proj_ids}
    if proj_ids:
        for ms in db.scalars(
            select(ProjectMilestone).where(ProjectMilestone.project_id.in_(proj_ids))
        ).all():
            ms_by_proj[ms.project_id].append(ms)
    prog_stats = compute_project_progress_stats(
        db,
        project_ids=proj_ids,
        milestones_by_proj=ms_by_proj,
        projects_by_id={p.id: p for p in active_projs},
    )

    active_tracks_count = db.scalar(
        select(func.count())
        .select_from(LearningTrack)
        .where(LearningTrack.deleted_at.is_(None), LearningTrack.archived_at.is_(None))
    ) or 0

    rev_rows = db.execute(
        select(LearningTopic, LearningTrack.name)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(
            LearningTrack.deleted_at.is_(None),
            LearningTrack.archived_at.is_(None),
            LearningTopic.next_revision_date.is_not(None),
            LearningTopic.next_revision_date <= next_week_d,
        )
        .order_by(LearningTopic.next_revision_date.asc(), LearningTopic.sort_order.asc(), LearningTopic.id).limit(6)
    ).all()
    due_rev_count = db.scalar(
        select(func.count())
        .select_from(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(
            LearningTrack.deleted_at.is_(None),
            LearningTrack.archived_at.is_(None),
            or_(
                LearningTopic.next_revision_date.is_(None),
                LearningTopic.next_revision_date <= today_d,
            ),
        )
    ) or 0

    recent_resources = list(
        db.scalars(
            select(Resource)
            .where(Resource.deleted_at.is_(None), Resource.archived_at.is_(None))
            .order_by(Resource.updated_at.desc())
            .limit(6)
        ).all()
    )
    recent_notes = list(
        db.scalars(
            select(Note)
            .where(Note.deleted_at.is_(None), Note.archived_at.is_(None))
            .order_by(Note.updated_at.desc())
            .limit(6)
        ).all()
    )
    recent_files = list(
        db.scalars(
            select(Attachment)
            .where(Attachment.deleted_at.is_(None), Attachment.archived_at.is_(None))
            .order_by(Attachment.updated_at.desc())
            .limit(6)
        ).all()
    )

    continue_candidates: list[DashboardContinueEntry] = []
    for r in recent_resources:
        if r.status in {"in_progress", "unread"}:
            continue_candidates.append(
                DashboardContinueEntry(
                    entity_type="resource",
                    entity_id=r.id,
                    title=r.title,
                    subtitle=f"{r.source_platform} · {r.status.replace('_', ' ')}",
                    updated_at=r.updated_at,
                )
            )
    for n in recent_notes:
        continue_candidates.append(
            DashboardContinueEntry(
                entity_type="note",
                entity_id=n.id,
                title=n.title,
                subtitle="Note",
                updated_at=n.updated_at,
            )
        )
    for a in recent_files:
        pct_str = f" · {int(round(float(a.reading_progress_pct)))}%" if a.reading_progress_pct is not None else ""
        continue_candidates.append(
            DashboardContinueEntry(
                entity_type="attachment",
                entity_id=a.id,
                title=a.name,
                subtitle=f"{a.file_kind.upper()}{pct_str}",
                updated_at=a.updated_at,
            )
        )
    continue_candidates.sort(key=lambda x: x.updated_at, reverse=True)

    focus_recent = list(
        db.scalars(
            select(FocusSession).where(
                FocusSession.ended_at >= datetime.now(timezone.utc) - timedelta(days=2)
            )
        ).all()
    )
    today_focus_secs = sum(
        s.elapsed_seconds
        for s in focus_recent
        if (s.ended_at or s.started_at).astimezone(tz).date().isoformat() == today_key
    )

    recent_acts = list(
        db.scalars(
            select(ActivityRecord).order_by(ActivityRecord.occurred_at.desc(), ActivityRecord.id.desc()).limit(10)
        ).all()
    )

    def _task_brief(t: Task) -> dict[str, Any]:
        return {
            "id": str(t.id),
            "title": t.title,
            "status": t.status,
            "priority": t.priority,
            "dueDate": t.due_date.isoformat() if t.due_date else None,
            "scheduledDate": t.scheduled_date.isoformat() if t.scheduled_date else None,
            "pinnedToday": t.pinned_today,
        }

    return DashboardSummaryResponse(
        today_key=today_key,
        timezone=tz_name,
        greeting=_greeting_for_tz(tz_name, owner_name),
        counts=DashboardCountsRead(
            inbox_unprocessed_count=int(inbox_unprocessed),
            vault_count=int(vault_count),
            notes_count=int(notes_count),
            open_tasks_count=open_count,
            completed_tasks_count=completed_tasks_count,
            overdue_tasks_count=overdue_count,
            active_projects_count=project_count,
            active_tracks_count=int(active_tracks_count),
            due_revision_count=int(due_rev_count),
            today_focus_minutes=int(round(today_focus_secs / 60)),
        ),
        priorities=[_task_brief(t) for t in priorities],
        overdue_tasks=[_task_brief(t) for t in overdue_tasks[:6]],
        today_tasks=[_task_brief(t) for t in today_tasks[:6]],
        continue_reading=continue_candidates[:6],
        recent_captures=[
            {
                "id": str(r.id),
                "title": r.title,
                "url": r.url,
                "sourcePlatform": r.source_platform,
                "contentType": r.content_type,
                "status": r.status,
                "priority": r.priority,
                "updatedAt": r.updated_at.isoformat(),
            }
            for r in recent_resources[:6]
        ],
        upcoming_revisions=[
            {
                "topicId": str(top.id),
                "trackId": str(top.track_id),
                "trackName": track_name,
                "title": top.title,
                "nextRevisionDate": top.next_revision_date.isoformat() if top.next_revision_date else None,
                "competencyLevel": int(top.competency_level),
            }
            for top, track_name in rev_rows[:6]
        ],
        active_projects=[
            {
                "id": str(p.id),
                "name": p.name,
                "status": p.status,
                "progressPct": prog_stats[p.id][0],
                "totalTasksCount": prog_stats[p.id][1],
                "completedTasksCount": prog_stats[p.id][2],
            }
            for p in active_projs[:4]
        ],
        recent_files=[
            {
                "id": str(a.id),
                "name": a.name,
                "fileKind": a.file_kind,
                "mimeType": a.mime_type,
                "sizeBytes": a.size_bytes,
                "readingProgressPct": float(a.reading_progress_pct)
                if a.reading_progress_pct is not None
                else None,
                "updatedAt": a.updated_at.isoformat(),
            }
            for a in recent_files[:6]
        ],
        recent_activities=[_to_activity_read(a) for a in recent_acts],
    )


# ---------------------------------------------------------------------------
# Favorites
# ---------------------------------------------------------------------------
def list_favorites(db: Session, *, entity_type: str | None = None) -> list[FavoriteItemRead]:
    items: list[FavoriteItemRead] = []
    allowed = {"collection", "resource", "note", "project", "attachment", "learning_track", "database"}
    if entity_type and entity_type not in allowed:
        raise DomainValidationError(f"Unsupported favorite entityType {entity_type!r}.")

    def _want(et: str) -> bool:
        return entity_type is None or entity_type == et

    if _want("collection"):
        for c in db.scalars(
            select(Collection).where(Collection.deleted_at.is_(None), Collection.archived_at.is_(None), Collection.favorite.is_(True))
        ).all():
            items.append(FavoriteItemRead(entity_type="collection", entity_id=c.id, title=c.name, subtitle="Collection", updated_at=c.updated_at))
    if _want("resource"):
        for r in db.scalars(
            select(Resource).where(Resource.deleted_at.is_(None), Resource.archived_at.is_(None), Resource.favorite.is_(True))
        ).all():
            items.append(FavoriteItemRead(entity_type="resource", entity_id=r.id, title=r.title, subtitle=r.source_platform, updated_at=r.updated_at))
    if _want("note"):
        for n in db.scalars(
            select(Note).where(Note.deleted_at.is_(None), Note.archived_at.is_(None), Note.favorite.is_(True))
        ).all():
            items.append(FavoriteItemRead(entity_type="note", entity_id=n.id, title=n.title, subtitle="Note", updated_at=n.updated_at))
    if _want("project"):
        for p in db.scalars(
            select(Project).where(Project.deleted_at.is_(None), Project.archived_at.is_(None), Project.favorite.is_(True))
        ).all():
            items.append(FavoriteItemRead(entity_type="project", entity_id=p.id, title=p.name, subtitle=f"Project · {p.status}", updated_at=p.updated_at))
    if _want("attachment"):
        for a in db.scalars(
            select(Attachment).where(Attachment.deleted_at.is_(None), Attachment.archived_at.is_(None), Attachment.favorite.is_(True))
        ).all():
            items.append(FavoriteItemRead(entity_type="attachment", entity_id=a.id, title=a.name, subtitle=a.file_kind.upper(), updated_at=a.updated_at))
    if _want("learning_track"):
        for t in db.scalars(
            select(LearningTrack).where(LearningTrack.deleted_at.is_(None), LearningTrack.archived_at.is_(None), LearningTrack.favorite.is_(True))
        ).all():
            items.append(FavoriteItemRead(entity_type="learning_track", entity_id=t.id, title=t.name, subtitle="Learning Track", updated_at=t.updated_at))
    if _want("database"):
        for d in db.scalars(
            select(CustomDatabase).where(CustomDatabase.deleted_at.is_(None), CustomDatabase.archived_at.is_(None), CustomDatabase.favorite.is_(True))
        ).all():
            items.append(FavoriteItemRead(entity_type="database", entity_id=d.id, title=d.name, subtitle="Custom Database", updated_at=d.updated_at))

    items.sort(key=lambda x: x.updated_at, reverse=True)
    return items


# ---------------------------------------------------------------------------
# Global Search (FTS + ILIKE, Soft-Delete Safe, Sanitized Snippets)
# ---------------------------------------------------------------------------
def global_search(
    db: Session,
    *,
    query: str,
    entity_types: list[str] | None = None,
    include_archived: bool = False,
    limit: int = 50,
) -> GlobalSearchResponse:
    q = (query or "").strip()
    if not q:
        return GlobalSearchResponse(query="", total=0, counts_by_type={}, items=[])

    type_filter = set(entity_types) if entity_types else None
    pat = f"%{q}%"
    q_lower = q.lower()
    results: list[SearchResultItemRead] = []

    def _want(et: str) -> bool:
        return type_filter is None or et in type_filter

    if _want("note"):
        tsq = func.plainto_tsquery("english", q)
        rank_expr = func.ts_rank(Note.search_vector, tsq)
        stmt = select(Note, rank_expr).where(
            Note.deleted_at.is_(None),
            or_(
                Note.search_vector.op("@@")(tsq),
                Note.title.ilike(pat),
                Note.plain_text.ilike(pat),
            ),
        )
        if not include_archived:
            stmt = stmt.where(Note.archived_at.is_(None))
        for n, fts_rank in db.execute(stmt.order_by(rank_expr.desc(), Note.updated_at.desc()).limit(25)).all():
            score = float(fts_rank or 0.0) + (2.0 if q_lower in n.title.lower() else 0.5)
            plain = strip_html_to_text(n.plain_text or n.content_html)
            results.append(
                SearchResultItemRead(
                    entity_type="note",
                    entity_id=n.id,
                    title=n.title,
                    snippet=_build_excerpt(plain or n.title, q),
                    subtitle="Note",
                    score_rank=round(score, 4),
                    updated_at=n.updated_at,
                )
            )

    if _want("resource"):
        stmt = select(Resource).where(
            Resource.deleted_at.is_(None),
            or_(
                Resource.title.ilike(pat),
                Resource.url.ilike(pat),
                Resource.description.ilike(pat),
                Resource.personal_notes.ilike(pat),
                Resource.key_takeaways.ilike(pat),
            ),
        )
        if not include_archived:
            stmt = stmt.where(Resource.archived_at.is_(None))
        for r in db.scalars(stmt.order_by(Resource.updated_at.desc()).limit(25)).all():
            score = 2.0 if q_lower in r.title.lower() else 1.0
            body = r.key_takeaways or r.personal_notes or r.description or r.url
            results.append(
                SearchResultItemRead(
                    entity_type="resource",
                    entity_id=r.id,
                    title=r.title,
                    snippet=_build_excerpt(body, q),
                    subtitle=f"{r.source_platform} · {r.content_type}",
                    score_rank=score,
                    updated_at=r.updated_at,
                )
            )

    if _want("task"):
        stmt = select(Task).where(
            Task.deleted_at.is_(None),
            or_(Task.title.ilike(pat), Task.description.ilike(pat)),
        )
        if not include_archived:
            stmt = stmt.where(Task.archived_at.is_(None))
        for t in db.scalars(stmt.order_by(Task.updated_at.desc()).limit(25)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="task",
                    entity_id=t.id,
                    title=t.title,
                    snippet=_build_excerpt(t.description or t.title, q),
                    subtitle=f"Task · {t.status.replace('_', ' ')}",
                    score_rank=2.0 if q_lower in t.title.lower() else 1.0,
                    updated_at=t.updated_at,
                )
            )

    if _want("project"):
        stmt = select(Project).where(
            Project.deleted_at.is_(None),
            or_(Project.name.ilike(pat), Project.description.ilike(pat), Project.objective.ilike(pat)),
        )
        if not include_archived:
            stmt = stmt.where(Project.archived_at.is_(None))
        for p in db.scalars(stmt.order_by(Project.updated_at.desc()).limit(20)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="project",
                    entity_id=p.id,
                    title=p.name,
                    snippet=_build_excerpt(p.objective or p.description or p.name, q),
                    subtitle=f"Project · {p.status}",
                    score_rank=2.0 if q_lower in p.name.lower() else 1.0,
                    updated_at=p.updated_at,
                )
            )

    if _want("collection"):
        stmt = select(Collection).where(
            Collection.deleted_at.is_(None),
            or_(Collection.name.ilike(pat), Collection.description.ilike(pat)),
        )
        if not include_archived:
            stmt = stmt.where(Collection.archived_at.is_(None))
        for c in db.scalars(stmt.order_by(Collection.updated_at.desc()).limit(15)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="collection",
                    entity_id=c.id,
                    title=c.name,
                    snippet=_build_excerpt(c.description or c.name, q),
                    subtitle="Collection",
                    score_rank=1.8 if q_lower in c.name.lower() else 0.9,
                    updated_at=c.updated_at,
                )
            )

    if _want("attachment"):
        stmt = select(Attachment).where(
            Attachment.deleted_at.is_(None),
            or_(
                Attachment.name.ilike(pat),
                Attachment.original_name.ilike(pat),
                Attachment.extracted_text_snippet.ilike(pat),
            ),
        )
        if not include_archived:
            stmt = stmt.where(Attachment.archived_at.is_(None))
        for a in db.scalars(stmt.order_by(Attachment.updated_at.desc()).limit(15)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="attachment",
                    entity_id=a.id,
                    title=a.name,
                    snippet=_build_excerpt(a.extracted_text_snippet or a.original_name, q),
                    subtitle=f"Library · {a.file_kind.upper()}",
                    score_rank=1.7 if q_lower in a.name.lower() else 0.9,
                    updated_at=a.updated_at,
                )
            )

    if _want("inbox"):
        for it in db.scalars(
            select(InboxItem)
            .where(
                InboxItem.deleted_at.is_(None),
                or_(InboxItem.title.ilike(pat), InboxItem.content.ilike(pat), InboxItem.url.ilike(pat)),
            )
            .order_by(InboxItem.updated_at.desc())
            .limit(15)
        ).all():
            results.append(
                SearchResultItemRead(
                    entity_type="inbox",
                    entity_id=it.id,
                    title=it.title,
                    snippet=_build_excerpt(it.content or it.url or it.title, q),
                    subtitle=f"Inbox · {it.status}",
                    score_rank=1.5 if q_lower in it.title.lower() else 0.8,
                    updated_at=it.updated_at,
                )
            )

    if _want("goal"):
        stmt = select(Goal).where(
            Goal.deleted_at.is_(None),
            or_(Goal.title.ilike(pat), Goal.description.ilike(pat)),
        )
        if not include_archived:
            stmt = stmt.where(Goal.archived_at.is_(None))
        for g in db.scalars(stmt.order_by(Goal.updated_at.desc()).limit(15)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="goal",
                    entity_id=g.id,
                    title=g.title,
                    snippet=_build_excerpt(g.description or g.title, q),
                    subtitle=f"Goal · {g.horizon}",
                    score_rank=1.6 if q_lower in g.title.lower() else 0.9,
                    updated_at=g.updated_at,
                )
            )

    if _want("calendar_event"):
        stmt = select(CalendarEvent).where(
            CalendarEvent.deleted_at.is_(None),
            or_(CalendarEvent.title.ilike(pat), CalendarEvent.description.ilike(pat)),
        )
        if not include_archived:
            stmt = stmt.where(CalendarEvent.archived_at.is_(None))
        for ev in db.scalars(stmt.order_by(CalendarEvent.event_date.desc()).limit(15)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="calendar_event",
                    entity_id=ev.id,
                    title=ev.title,
                    snippet=_build_excerpt(ev.description or ev.event_date.isoformat(), q),
                    subtitle=f"Event · {ev.event_date.isoformat()}",
                    score_rank=1.5 if q_lower in ev.title.lower() else 0.8,
                    updated_at=ev.updated_at,
                )
            )

    if _want("learning_track"):
        stmt = select(LearningTrack).where(
            LearningTrack.deleted_at.is_(None),
            or_(
                LearningTrack.name.ilike(pat),
                LearningTrack.description.ilike(pat),
                LearningTrack.objective.ilike(pat),
            ),
        )
        if not include_archived:
            stmt = stmt.where(LearningTrack.archived_at.is_(None))
        for tr in db.scalars(stmt.order_by(LearningTrack.updated_at.desc()).limit(15)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="learning_track",
                    entity_id=tr.id,
                    title=tr.name,
                    snippet=_build_excerpt(tr.objective or tr.description, q),
                    subtitle="Learning Track",
                    score_rank=1.8 if q_lower in tr.name.lower() else 1.0,
                    updated_at=tr.updated_at,
                )
            )

    if _want("learning_topic"):
        stmt = (
            select(LearningTopic, LearningTrack.name)
            .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
            .where(
                LearningTrack.deleted_at.is_(None),
                or_(LearningTopic.title.ilike(pat), LearningTopic.description.ilike(pat)),
            )
        )
        if not include_archived:
            stmt = stmt.where(LearningTrack.archived_at.is_(None))
        for tp, tr_name in db.execute(stmt.order_by(LearningTopic.updated_at.desc()).limit(15)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="learning_topic",
                    entity_id=tp.id,
                    title=tp.title,
                    snippet=_build_excerpt(tp.description or tp.title, q),
                    subtitle=f"Topic · {tr_name}",
                    score_rank=1.7 if q_lower in tp.title.lower() else 0.9,
                    updated_at=tp.updated_at,
                )
            )

    if _want("database"):
        cell_db_ids = select(CustomDatabaseRecordValue.database_id).where(
            CustomDatabaseRecordValue.value_text.ilike(pat)
        )
        stmt = select(CustomDatabase).where(
            CustomDatabase.deleted_at.is_(None),
            or_(
                CustomDatabase.name.ilike(pat),
                CustomDatabase.description.ilike(pat),
                CustomDatabase.id.in_(cell_db_ids),
            ),
        )
        if not include_archived:
            stmt = stmt.where(CustomDatabase.archived_at.is_(None))
        for d in db.scalars(stmt.order_by(CustomDatabase.updated_at.desc()).limit(15)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="database",
                    entity_id=d.id,
                    title=d.name,
                    snippet=_build_excerpt(d.description or d.name, q),
                    subtitle="Custom Database",
                    score_rank=1.7 if q_lower in d.name.lower() else 0.9,
                    updated_at=d.updated_at,
                )
            )

    if _want("tag"):
        for tg in db.scalars(select(Tag).where(Tag.name.ilike(pat)).order_by(Tag.name.asc()).limit(15)).all():
            results.append(
                SearchResultItemRead(
                    entity_type="tag",
                    entity_id=tg.id,
                    title=tg.name,
                    snippet=f"Tag: #{tg.name}",
                    subtitle="Tag",
                    score_rank=1.4,
                    updated_at=tg.updated_at,
                )
            )

    results.sort(key=lambda r: (r.score_rank, r.updated_at), reverse=True)
    sliced = results[:limit]
    counts_by_type: dict[str, int] = {}
    for item in results:
        counts_by_type[item.entity_type] = counts_by_type.get(item.entity_type, 0) + 1

    return GlobalSearchResponse(
        query=q,
        total=len(results),
        counts_by_type=counts_by_type,
        items=sliced,
    )


# ---------------------------------------------------------------------------
# Analytics Overview
# ---------------------------------------------------------------------------
def get_analytics_overview(db: Session, *, window: str = "weekly") -> AnalyticsOverviewResponse:
    if window not in {"daily", "weekly", "monthly"}:
        raise DomainValidationError("window must be 'daily', 'weekly', or 'monthly'.")
    tz_name, _ = _get_owner_tz_and_name(db)
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("Asia/Kolkata")
    today_key = get_today_date_key(tz_name)
    lookback_days = 1 if window == "daily" else (7 if window == "weekly" else 30)
    cutoff_key = add_days_to_date_key(today_key, -lookback_days)

    task_count, completed_tasks = db.execute(
        select(func.count(), func.count().filter(Task.status == "done"))
        .select_from(Task).where(Task.deleted_at.is_(None))
    ).one()
    pending_tasks = task_count - completed_tasks
    resource_count = consumed_resources = 0
    plat_counts: dict[str, int] = {}
    col_counts: dict[str, int] = {}
    distribution = (
        select(Resource.source_platform, Resource.collection_id, Collection.name, func.count(),
               func.count().filter(Resource.status == "completed"))
        .outerjoin(Collection, Collection.id == Resource.collection_id)
        .where(Resource.deleted_at.is_(None))
        .group_by(Resource.source_platform, Resource.collection_id, Collection.name)
    )
    for platform, collection, name, count, consumed in db.execute(distribution):
        resource_count += count
        consumed_resources += consumed
        plat_counts[platform] = plat_counts.get(platform, 0) + count
        label = ("Other" if name is None else name) if collection else "Unassigned"
        col_counts[label] = col_counts.get(label, 0) + count

    notes_cnt = db.scalar(select(func.count()).select_from(Note).where(Note.deleted_at.is_(None))) or 0
    cutoff = datetime.fromisoformat(cutoff_key).replace(tzinfo=tz)
    study_minutes = db.scalar(
        select(func.sum(LearningSession.duration_minutes))
        .join(LearningTrack, LearningTrack.id == LearningSession.track_id)
        .where(LearningTrack.deleted_at.is_(None), LearningSession.start_time >= cutoff)
    ) or 0
    focus_secs = db.scalar(select(func.sum(FocusSession.elapsed_seconds)).where(
        FocusSession.started_at >= cutoff)) or 0
    focus_minutes = int(round(focus_secs / 60))

    bucket_days = min(lookback_days, 10)
    buckets: dict[str, int] = {}
    for offset_idx in range(bucket_days - 1, -1, -1):
        dk = add_days_to_date_key(today_key, -offset_idx)
        buckets[dk] = 0
    recent_cutoff_dt = datetime.now(timezone.utc) - timedelta(days=bucket_days + 2)
    for act in db.scalars(
        select(ActivityRecord).where(ActivityRecord.occurred_at >= recent_cutoff_dt)
    ).all():
        dk = act.occurred_at.astimezone(tz).date().isoformat()
        if dk in buckets:
            buckets[dk] += 1

    projects = list(db.scalars(select(Project).where(Project.deleted_at.is_(None))).all())
    proj_ids = [p.id for p in projects]
    ms_by_proj: dict[uuid.UUID, list[ProjectMilestone]] = {pid: [] for pid in proj_ids}
    if proj_ids:
        for ms in db.scalars(select(ProjectMilestone).where(ProjectMilestone.project_id.in_(proj_ids))).all():
            ms_by_proj[ms.project_id].append(ms)
    prog_stats = compute_project_progress_stats(
        db, project_ids=proj_ids, milestones_by_proj=ms_by_proj, projects_by_id={p.id: p for p in projects}
    )

    tracks = list(db.scalars(select(LearningTrack).where(LearningTrack.deleted_at.is_(None))).all())
    topic_totals = {
        key: (total, completed, mastered, score)
        for key, total, completed, mastered, score in db.execute(
            select(LearningTopic.track_id, func.count(), func.count().filter(LearningTopic.completed),
                   func.count().filter(LearningTopic.competency_level >= 4),
                   func.sum(LearningTopic.competency_level)).group_by(LearningTopic.track_id)
        )
    }
    track_summaries: list[AnalyticsTrackSummary] = []
    for tr in tracks:
        tot_t, comp_t, mast_t, score = topic_totals.get(tr.id, (0, 0, 0, 0))
        avg_c = round(score / tot_t, 2) if tot_t else 0.0
        track_summaries.append(
            AnalyticsTrackSummary(
                id=tr.id,
                name=tr.name,
                completion_pct=clamp_pct((comp_t / tot_t) * 100) if tot_t > 0 else 0,
                completed_topics=comp_t,
                total_topics=tot_t,
                average_competency=avg_c,
                mastered_topics=mast_t,
            )
        )

    has_any = (task_count + resource_count + int(notes_cnt) + len(tracks)) > 0
    return AnalyticsOverviewResponse(
        window=window,  # type: ignore[arg-type]
        today_key=today_key,
        cutoff_key=cutoff_key,
        has_any_data=has_any,
        completed_tasks=completed_tasks,
        pending_tasks=pending_tasks,
        resources_total=resource_count,
        consumed_resources=consumed_resources,
        study_minutes=study_minutes,
        focus_minutes=focus_minutes,
        platform_data=[AnalyticsNameCount(name=k, count=v) for k, v in sorted(plat_counts.items())],
        collection_data=[AnalyticsNameCount(name=k, count=v) for k, v in sorted(col_counts.items())],
        activity_series=[
            AnalyticsActivityBucket(date=dk, label=dk[5:], events=cnt) for dk, cnt in buckets.items()
        ],
        active_projects=[
            AnalyticsProjectSummary(
                id=p.id,
                name=p.name,
                status=p.status,
                progress_pct=prog_stats[p.id][0],
                completed_tasks=prog_stats[p.id][2],
                total_tasks=prog_stats[p.id][1],
            )
            for p in projects
        ],
        learning_tracks=track_summaries,
    )


# ---------------------------------------------------------------------------
# Weekly / Monthly Reviews
# ---------------------------------------------------------------------------
def _compute_review_summary(
    db: Session, *, period_type: str, period_key: str
) -> ReviewResponse:
    if period_type not in {"weekly", "monthly"}:
        raise DomainValidationError("periodType must be 'weekly' or 'monthly'.")
    clean_key = period_key.strip()
    if not clean_key:
        raise DomainValidationError("periodKey cannot be empty.")

    tz_name, _ = _get_owner_tz_and_name(db)
    try:
        tz = ZoneInfo(tz_name)
    except ZoneInfoNotFoundError:
        tz = ZoneInfo("Asia/Kolkata")
    today_key = get_today_date_key(tz_name)
    today_d = parse_date_only(today_key)
    lookback_days = 7 if period_type == "weekly" else 30
    lookback_start = add_days_to_date_key(today_key, -lookback_days)

    active_tasks = list(db.scalars(select(Task).where(Task.deleted_at.is_(None))).all())
    completed_in_window = [
        ReviewCompletedTaskRead(id=t.id, title=t.title, completed_at=t.completed_at)
        for t in active_tasks
        if t.status == "done"
        and t.completed_at is not None
        and t.completed_at.astimezone(tz).date().isoformat() >= lookback_start
    ]
    outstanding_count = sum(1 for t in active_tasks if t.status != "done")

    ls_rows = list(
        db.scalars(
            select(LearningSession)
            .join(LearningTrack, LearningTrack.id == LearningSession.track_id)
            .where(LearningTrack.deleted_at.is_(None))
        ).all()
    )
    recent_ls = [s for s in ls_rows if s.start_time.astimezone(tz).date().isoformat() >= lookback_start]
    study_mins = sum(s.duration_minutes for s in recent_ls)

    fs_rows = list(db.scalars(select(FocusSession)).all())
    focus_secs = sum(
        s.elapsed_seconds for s in fs_rows if s.started_at.astimezone(tz).date().isoformat() >= lookback_start
    )

    due_revs = db.scalar(
        select(func.count())
        .select_from(LearningTopic)
        .join(LearningTrack, LearningTrack.id == LearningTopic.track_id)
        .where(
            LearningTrack.deleted_at.is_(None),
            LearningTrack.archived_at.is_(None),
            or_(LearningTopic.next_revision_date.is_(None), LearningTopic.next_revision_date <= today_d),
        )
    ) or 0

    completed_ms_rows = db.execute(
        select(Project.id, Project.name, ProjectMilestone.id, ProjectMilestone.title)
        .join(ProjectMilestone, ProjectMilestone.project_id == Project.id)
        .where(Project.deleted_at.is_(None), ProjectMilestone.completed.is_(True))
    ).all()

    refl = db.scalar(select(ReviewReflection).where(ReviewReflection.period_key == clean_key))
    refl_read = (
        ReviewReflectionRead(
            period_key=refl.period_key,
            period_type=refl.period_type,  # type: ignore[arg-type]
            observations=refl.observations,
            next_priorities=refl.next_priorities,
            updated_at=refl.updated_at,
        )
        if refl is not None
        else None
    )

    return ReviewResponse(
        period_type=period_type,  # type: ignore[arg-type]
        period_key=clean_key,
        lookback_start=lookback_start,
        today_key=today_key,
        completed_tasks=completed_in_window,
        outstanding_tasks_count=outstanding_count,
        learning_sessions_count=len(recent_ls),
        study_minutes=study_mins,
        focus_minutes=int(round(focus_secs / 60)),
        due_revision_count=int(due_revs),
        completed_milestones=[
            ReviewCompletedMilestoneRead(
                project_id=pid,
                project_name=pname,
                milestone_id=mid,
                milestone_title=mtitle,
            )
            for pid, pname, mid, mtitle in completed_ms_rows
        ],
        reflection=refl_read,
    )


def get_review(db: Session, *, period_type: str, period_key: str) -> ReviewResponse:
    return _compute_review_summary(db, period_type=period_type, period_key=period_key)


def upsert_review_reflection(
    db: Session,
    *,
    period_type: str,
    period_key: str,
    payload: ReviewUpsertRequest,
) -> ReviewResponse:
    if period_type not in {"weekly", "monthly"}:
        raise DomainValidationError("periodType must be 'weekly' or 'monthly'.")
    clean_key = period_key.strip()
    if not clean_key:
        raise DomainValidationError("periodKey cannot be empty.")

    now = datetime.now(timezone.utc)
    existing = db.scalar(
        select(ReviewReflection).where(ReviewReflection.period_key == clean_key).with_for_update()
    )
    if existing is None:
        db.add(
            ReviewReflection(
                period_key=clean_key,
                period_type=period_type,
                observations=payload.observations,
                next_priorities=payload.next_priorities,
                updated_at=now,
            )
        )
    else:
        if existing.period_type != period_type:
            raise DomainValidationError(
                f"Review periodKey '{clean_key}' already belongs to periodType '{existing.period_type}'."
            )
        existing.observations = payload.observations
        existing.next_priorities = payload.next_priorities
        existing.updated_at = now
    db.flush()
    return _compute_review_summary(db, period_type=period_type, period_key=clean_key)
