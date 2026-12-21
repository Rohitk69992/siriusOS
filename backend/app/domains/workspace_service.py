from __future__ import annotations

from datetime import datetime, timezone
import html
from typing import Any
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import AppSecuritySettings
from app.core.exceptions import DomainValidationError, EntityNotFoundError
from app.domains import knowledge_service, notes_service
from app.domains.relationships import ensure_target_exists_and_active, validate_collection_active
from app.domains.shared import (
    acquire_domain_lock,
    check_version_precondition,
    ensure_version_bumped,
    extract_urls_from_text,
    map_integrity_error,
    record_activity,
    run_idempotent,
    validate_safe_url,
    verify_registry_entity,
)
from app.models.databases import CustomDatabase
from app.models.execution import Project, Task
from app.models.knowledge import Collection, Resource
from app.models.learning import LearningTrack
from app.models.notes import Note
from app.models.planning import Goal
from app.models.workspace import (
    ActivityRecord,
    PinnedItem,
    ReviewReflection,
    SavedCustomView,
    VALID_ENTITY_TYPES,
    WorkspacePreferences,
)
from app.schemas.common import EntityRefDto
from app.schemas.knowledge import ResourceCreate
from app.schemas.notes_library import NoteCreate
from app.schemas.workspace_lifecycle import (
    ActivityEventCreate,
    ActivityRecordRead,
    PinnedItemCreate,
    PinnedItemRead,
    PinnedItemReorderRequest,
    ReviewReflectionRead,
    SavedCustomViewCreate,
    SavedCustomViewRead,
    SavedCustomViewUpdate,
    ScratchpadConvertRequest,
    ScratchpadRead,
    ScratchpadUpdate,
    WorkspacePreferencesRead,
    WorkspacePreferencesUpdate,
)

DEFAULT_DASHBOARD_WIDGETS = [
    {"id": "priorities", "title": "Today's Priorities", "visible": True, "order": 0},
    {"id": "continue_reading", "title": "Continue Where You Left Off", "visible": True, "order": 1},
    {"id": "recent_captures", "title": "Recently Captured Resources", "visible": True, "order": 2},
    {"id": "progress_summary", "title": "Progress & Activity", "visible": True, "order": 3},
]

DEFAULT_UTILITY_WIDGETS = [
    {"id": "compact_calendar", "title": "Calendar", "visible": True, "order": 0, "collapsed": False},
    {"id": "upcoming_schedule", "title": "Upcoming Schedule", "visible": True, "order": 1, "collapsed": False},
    {"id": "focus_session", "title": "Focus Session", "visible": True, "order": 2, "collapsed": False},
    {"id": "scratchpad", "title": "Scratchpad", "visible": True, "order": 3, "collapsed": False},
    {"id": "pinned_items", "title": "Pinned Items", "visible": True, "order": 4, "collapsed": False},
    {"id": "recent_files", "title": "Recent Files", "visible": False, "order": 5, "collapsed": False},
]

DEFAULT_SHORTCUTS = {
    "commandPalette": "ctrl+k",
    "quickCapture": "ctrl+shift+k",
    "toggleInspector": "ctrl+i",
    "toggleSidebar": "ctrl+b",
    "newNote": "alt+n",
    "newTask": "alt+t",
    "focusMode": "alt+f",
}

PINNABLE_MODELS: dict[str, tuple[type[Any], str]] = {
    "resource": (Resource, "title"),
    "note": (Note, "title"),
    "project": (Project, "name"),
    "task": (Task, "title"),
    "collection": (Collection, "name"),
    "goal": (Goal, "title"),
    "learning_track": (LearningTrack, "name"),
    "database": (CustomDatabase, "name"),
}


def ensure_preferences_row(db: Session, *, lock: bool = False) -> WorkspacePreferences:
    acquire_domain_lock(db, "prefs:singleton")
    stmt = select(WorkspacePreferences).where(WorkspacePreferences.singleton_key.is_(True))
    if lock:
        stmt = stmt.with_for_update()
    row = db.scalar(stmt)
    if row is not None:
        return row

    row = WorkspacePreferences(
        singleton_key=True,
        dashboard_widgets=list(DEFAULT_DASHBOARD_WIDGETS),
        utility_rail_widgets=list(DEFAULT_UTILITY_WIDGETS),
        shortcuts=dict(DEFAULT_SHORTCUTS),
        revision_intervals_days=[1, 3, 7, 14, 30],
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    return row


def _hydrate_preferences(db: Session, row: WorkspacePreferences) -> WorkspacePreferencesRead:
    pins = list(
        db.scalars(select(PinnedItem).order_by(PinnedItem.sort_order.asc(), PinnedItem.id.asc())).all()
    )
    reflections = list(db.scalars(select(ReviewReflection)).all())
    refl_map = {
        r.period_key: ReviewReflectionRead(
            period_key=r.period_key,
            period_type=r.period_type,  # type: ignore[arg-type]
            observations=r.observations,
            next_priorities=r.next_priorities,
            updated_at=r.updated_at,
        )
        for r in reflections
    }
    return WorkspacePreferencesRead(
        owner_name=row.owner_name,
        theme=row.theme,  # type: ignore[arg-type]
        density=row.density,  # type: ignore[arg-type]
        text_scale=row.text_scale,  # type: ignore[arg-type]
        reduced_motion=row.reduced_motion,
        motion_preference=row.motion_preference,  # type: ignore[arg-type]
        ambient_effects=row.ambient_effects,
        interactive_3d=row.interactive_3d,
        performance_mode=row.performance_mode,
        sidebar_collapsed=row.sidebar_collapsed,
        sidebar_compact=row.sidebar_compact,
        sidebar_width=row.sidebar_width,
        collapsed_sidebar_groups=row.collapsed_sidebar_groups or {},
        default_resource_view=row.default_resource_view,  # type: ignore[arg-type]
        default_collection_id=row.default_collection_id,
        timezone=row.timezone,
        date_format=row.date_format,  # type: ignore[arg-type]
        dashboard_widgets=row.dashboard_widgets or [],
        utility_rail_collapsed=row.utility_rail_collapsed,
        utility_rail_width=row.utility_rail_width,
        utility_rail_widgets=row.utility_rail_widgets or [],
        quick_scratchpad=row.quick_scratchpad,
        quick_scratchpad_updated_at=row.quick_scratchpad_updated_at,
        pinned_item_refs=[EntityRefDto(type=p.entity_type, id=p.entity_id) for p in pins],  # type: ignore[arg-type]
        shortcuts=row.shortcuts or {},
        revision_intervals_days=[int(x) for x in (row.revision_intervals_days or [1, 3, 7, 14, 30])],
        review_reflections=refl_map,
        schema_version=row.schema_version,
        version=row.version,
        updated_at=row.updated_at,
    )


def get_preferences(db: Session) -> WorkspacePreferencesRead:
    row = ensure_preferences_row(db, lock=False)
    return _hydrate_preferences(db, row)


def update_preferences(
    db: Session,
    payload: WorkspacePreferencesUpdate,
    *,
    if_match_version: int | None = None,
) -> WorkspacePreferencesRead:
    row = ensure_preferences_row(db, lock=True)
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version

    fields = payload.model_fields_set
    if "owner_name" in fields and payload.owner_name is not None:
        row.owner_name = payload.owner_name.strip()
    if "theme" in fields and payload.theme is not None:
        row.theme = payload.theme
    if "density" in fields and payload.density is not None:
        row.density = payload.density
    if "text_scale" in fields and payload.text_scale is not None:
        row.text_scale = payload.text_scale
    if "reduced_motion" in fields and payload.reduced_motion is not None:
        row.reduced_motion = payload.reduced_motion
    if "motion_preference" in fields and payload.motion_preference is not None:
        row.motion_preference = payload.motion_preference
    if "ambient_effects" in fields and payload.ambient_effects is not None:
        row.ambient_effects = payload.ambient_effects
    if "interactive_3d" in fields and payload.interactive_3d is not None:
        row.interactive_3d = payload.interactive_3d
    if "performance_mode" in fields and payload.performance_mode is not None:
        row.performance_mode = payload.performance_mode
    if "sidebar_collapsed" in fields and payload.sidebar_collapsed is not None:
        row.sidebar_collapsed = payload.sidebar_collapsed
    if "sidebar_compact" in fields and payload.sidebar_compact is not None:
        row.sidebar_compact = payload.sidebar_compact
    if "sidebar_width" in fields and payload.sidebar_width is not None:
        row.sidebar_width = payload.sidebar_width
    if "collapsed_sidebar_groups" in fields and payload.collapsed_sidebar_groups is not None:
        row.collapsed_sidebar_groups = dict(payload.collapsed_sidebar_groups)
    if "default_resource_view" in fields and payload.default_resource_view is not None:
        row.default_resource_view = payload.default_resource_view
    if "default_collection_id" in fields:
        validate_collection_active(db, payload.default_collection_id)
        row.default_collection_id = payload.default_collection_id
    if "timezone" in fields and payload.timezone is not None:
        tz = payload.timezone.strip()
        try:
            ZoneInfo(tz)
        except ZoneInfoNotFoundError as exc:
            raise DomainValidationError(f"Unknown IANA timezone {tz!r}.") from exc
        row.timezone = tz
    if "date_format" in fields and payload.date_format is not None:
        row.date_format = payload.date_format
    if "dashboard_widgets" in fields and payload.dashboard_widgets is not None:
        row.dashboard_widgets = [w.model_dump(mode="json", by_alias=True) for w in payload.dashboard_widgets]
    if "utility_rail_collapsed" in fields and payload.utility_rail_collapsed is not None:
        row.utility_rail_collapsed = payload.utility_rail_collapsed
    if "utility_rail_width" in fields and payload.utility_rail_width is not None:
        row.utility_rail_width = payload.utility_rail_width
    if "utility_rail_widgets" in fields and payload.utility_rail_widgets is not None:
        row.utility_rail_widgets = [w.model_dump(mode="json", by_alias=True) for w in payload.utility_rail_widgets]
    if "quick_scratchpad" in fields and payload.quick_scratchpad is not None:
        row.quick_scratchpad = payload.quick_scratchpad
        row.quick_scratchpad_updated_at = datetime.now(timezone.utc)
    if "shortcuts" in fields and payload.shortcuts is not None:
        row.shortcuts = {str(k)[:80]: str(v)[:80] for k, v in payload.shortcuts.items()}
    if "revision_intervals_days" in fields and payload.revision_intervals_days is not None:
        clean_ints = sorted({int(d) for d in payload.revision_intervals_days if 1 <= int(d) <= 3650})
        if not clean_ints:
            raise DomainValidationError("revisionIntervalsDays must include positive integer intervals.")
        row.revision_intervals_days = clean_ints

    if "pinned_item_refs" in fields and payload.pinned_item_refs is not None:
        _replace_pinned_items(db, payload.pinned_item_refs)

    if "review_reflections" in fields and payload.review_reflections is not None:
        now = datetime.now(timezone.utc)
        for pkey, entry in payload.review_reflections.items():
            existing_r = db.scalar(select(ReviewReflection).where(ReviewReflection.period_key == pkey))
            if existing_r is None:
                db.add(
                    ReviewReflection(
                        period_key=pkey,
                        period_type=entry.period_type,
                        observations=entry.observations,
                        next_priorities=entry.next_priorities,
                        updated_at=now,
                    )
                )
            else:
                existing_r.period_type = entry.period_type
                existing_r.observations = entry.observations
                existing_r.next_priorities = entry.next_priorities
                existing_r.updated_at = now

    try:
        ensure_version_bumped(db, row, baseline_version=baseline_version)
    except IntegrityError as exc:
        raise map_integrity_error(exc) from exc
    return _hydrate_preferences(db, row)


# ---------------------------------------------------------------------------
# Quick Scratchpad
# ---------------------------------------------------------------------------
def get_scratchpad(db: Session) -> ScratchpadRead:
    row = ensure_preferences_row(db, lock=False)
    return ScratchpadRead(
        content=row.quick_scratchpad,
        updated_at=row.quick_scratchpad_updated_at,
        version=row.version,
    )


def update_scratchpad(
    db: Session,
    payload: ScratchpadUpdate,
    *,
    if_match_version: int | None = None,
) -> ScratchpadRead:
    row = ensure_preferences_row(db, lock=True)
    check_version_precondition(
        current_version=row.version,
        expected_version=payload.expected_version,
        if_match_version=if_match_version,
    )
    baseline_version = row.version
    row.quick_scratchpad = payload.content
    row.quick_scratchpad_updated_at = datetime.now(timezone.utc)
    db.flush()
    db.refresh(row)
    return ScratchpadRead(
        content=row.quick_scratchpad,
        updated_at=row.quick_scratchpad_updated_at,
        version=row.version,
    )


def convert_scratchpad(
    db: Session,
    payload: ScratchpadConvertRequest,
    *,
    idempotency_key: str | None = None,
    settings: AppSecuritySettings,
) -> tuple[dict[str, Any], int, bool]:
    def _work(tx: Session) -> tuple[dict[str, Any], int]:
        prefs = ensure_preferences_row(tx, lock=True)
        raw_content = (
            payload.content_override if payload.content_override is not None else prefs.quick_scratchpad
        ) or ""
        if not raw_content.strip() and not (payload.url and payload.url.strip()):
            raise DomainValidationError("Scratchpad is empty; provide text or URL to convert.")

        validate_collection_active(tx, payload.collection_id)

        if payload.target_type == "note":
            paragraphs = [
                f"<p>{html.escape(line.strip())}</p>"
                for line in raw_content.splitlines()
                if line.strip()
            ]
            html_body = "\n".join(paragraphs) or "<p></p>"
            first_line = raw_content.strip().splitlines()[0][:80] if raw_content.strip() else "Scratchpad Note"
            title = (payload.title or "").strip() or first_line
            note_dto = notes_service.create_note(
                tx,
                NoteCreate(
                    title=title,
                    content_html=html_body,
                    collection_id=payload.collection_id,
                ),
            )
            created_id = note_dto.id
            entity_dict = note_dto.model_dump(mode="json", by_alias=True)
        else:
            candidate_url = (payload.url or "").strip()
            if not candidate_url:
                extracted = extract_urls_from_text(raw_content)
                if not extracted:
                    raise DomainValidationError(
                        "Scratchpad does not contain a valid HTTP(S) URL for resource conversion."
                    )
                candidate_url = extracted[0]
            url_check = validate_safe_url(candidate_url)
            if not url_check.valid or not url_check.url:
                raise DomainValidationError(url_check.error or "Invalid URL for resource conversion.")

            res_dict, _, _ = knowledge_service.create_resource(
                tx,
                ResourceCreate(
                    title=(payload.title or "").strip() or None,
                    url=url_check.url,
                    personal_notes=raw_content,
                    reason_for_saving="Converted from Quick Scratchpad",
                    collection_id=payload.collection_id,
                ),
                idempotency_key=None,
                settings=settings,
            )
            created_id = uuid.UUID(str(res_dict["id"]))
            entity_dict = res_dict

        cleared = False
        if payload.clear_scratchpad and payload.content_override is None:
            prefs.quick_scratchpad = ""
            prefs.quick_scratchpad_updated_at = datetime.now(timezone.utc)
            cleared = True

        tx.flush()
        body = {
            "targetType": payload.target_type,
            "createdId": str(created_id),
            "cleared": cleared,
            "entity": entity_dict,
        }
        return body, 201

    return run_idempotent(
        db,
        scope_key="POST:/api/v1/scratchpad/convert",
        idempotency_key=idempotency_key,
        payload=payload.model_dump(mode="json"),
        settings=settings,
        work_fn=_work,
    )


# ---------------------------------------------------------------------------
# Pinned Items
# ---------------------------------------------------------------------------
def _resolve_pinned_title(db: Session, entity_type: str, entity_id: uuid.UUID) -> str:
    spec = PINNABLE_MODELS.get(entity_type)
    if spec is None:
        return entity_type
    model_cls, title_attr = spec
    col = getattr(model_cls, title_attr)
    val = db.scalar(select(col).where(model_cls.id == entity_id))
    return str(val or entity_type)


def _set_underlying_pinned_flag(db: Session, entity_type: str, entity_id: uuid.UUID, pinned: bool) -> None:
    spec = PINNABLE_MODELS.get(entity_type)
    if spec is None:
        return
    model_cls, _ = spec
    if hasattr(model_cls, "pinned"):
        obj = db.scalar(select(model_cls).where(model_cls.id == entity_id))
        if obj is not None:
            obj.pinned = pinned


def _replace_pinned_items(db: Session, refs: list[EntityRefDto]) -> None:
    acquire_domain_lock(db, "pinned:items")
    old_pins = list(db.scalars(select(PinnedItem)).all())
    for old in old_pins:
        _set_underlying_pinned_flag(db, old.entity_type, old.entity_id, False)
    db.execute(delete(PinnedItem))
    db.flush()

    seen: set[tuple[str, uuid.UUID]] = set()
    now = datetime.now(timezone.utc)
    for idx, ref in enumerate(refs):
        key = (ref.type, ref.id)
        if key in seen:
            continue
        seen.add(key)
        ensure_target_exists_and_active(db, entity_id=ref.id, expected_type=ref.type)
        db.add(
            PinnedItem(
                entity_type=ref.type,
                entity_id=ref.id,
                sort_order=idx,
                created_at=now,
            )
        )
        _set_underlying_pinned_flag(db, ref.type, ref.id, True)
    db.flush()


def list_pinned_items(db: Session) -> list[PinnedItemRead]:
    rows = list(
        db.scalars(select(PinnedItem).order_by(PinnedItem.sort_order.asc(), PinnedItem.id.asc())).all()
    )
    return [
        PinnedItemRead(
            id=r.id,
            entity_type=r.entity_type,
            entity_id=r.entity_id,
            title=_resolve_pinned_title(db, r.entity_type, r.entity_id),
            sort_order=r.sort_order,
            created_at=r.created_at,
        )
        for r in rows
    ]


def add_pinned_item(db: Session, payload: PinnedItemCreate) -> PinnedItemRead:
    acquire_domain_lock(db, "pinned:items")
    if payload.entity_type not in VALID_ENTITY_TYPES:
        raise DomainValidationError(f"Unsupported entityType {payload.entity_type!r}.")
    ensure_target_exists_and_active(db, entity_id=payload.entity_id, expected_type=payload.entity_type)
    existing = db.scalar(
        select(PinnedItem).where(
            PinnedItem.entity_type == payload.entity_type,
            PinnedItem.entity_id == payload.entity_id,
        )
    )
    if existing is None:
        max_ord = db.scalar(select(func.coalesce(func.max(PinnedItem.sort_order), -1))) or -1
        existing = PinnedItem(
            entity_type=payload.entity_type,
            entity_id=payload.entity_id,
            sort_order=int(max_ord) + 1,
            created_at=datetime.now(timezone.utc),
        )
        db.add(existing)
        _set_underlying_pinned_flag(db, payload.entity_type, payload.entity_id, True)
        db.flush()
        db.refresh(existing)
    return PinnedItemRead(
        id=existing.id,
        entity_type=existing.entity_type,
        entity_id=existing.entity_id,
        title=_resolve_pinned_title(db, existing.entity_type, existing.entity_id),
        sort_order=existing.sort_order,
        created_at=existing.created_at,
    )


def reorder_pinned_items(db: Session, payload: PinnedItemReorderRequest) -> list[PinnedItemRead]:
    _replace_pinned_items(db, payload.items)
    return list_pinned_items(db)


def remove_pinned_item(db: Session, *, entity_type: str, entity_id: uuid.UUID) -> None:
    acquire_domain_lock(db, "pinned:items")
    row = db.scalar(
        select(PinnedItem).where(
            PinnedItem.entity_type == entity_type,
            PinnedItem.entity_id == entity_id,
        )
    )
    if row is None:
        raise EntityNotFoundError("Pinned item not found.")
    db.delete(row)
    _set_underlying_pinned_flag(db, entity_type, entity_id, False)
    db.flush()


# ---------------------------------------------------------------------------
# Saved Custom Views
# ---------------------------------------------------------------------------
def _to_saved_view_read(row: SavedCustomView) -> SavedCustomViewRead:
    return SavedCustomViewRead(
        id=row.id,
        module=row.module,  # type: ignore[arg-type]
        name=row.name,
        filters=row.filters or {},
        sort_by=row.sort_by,
        sort_dir=row.sort_dir,  # type: ignore[arg-type]
        view_mode=row.view_mode,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def list_saved_views(db: Session, *, module: str | None = None) -> list[SavedCustomViewRead]:
    stmt = select(SavedCustomView).order_by(SavedCustomView.name.asc(), SavedCustomView.id.asc())
    if module is not None:
        if module not in {"resources", "tasks"}:
            raise DomainValidationError("module must be 'resources' or 'tasks'.")
        stmt = stmt.where(SavedCustomView.module == module)
    return [_to_saved_view_read(r) for r in db.scalars(stmt).all()]


def create_saved_view(db: Session, payload: SavedCustomViewCreate) -> SavedCustomViewRead:
    clean_name = payload.name.strip()
    if not clean_name:
        raise DomainValidationError("Saved view name cannot be empty.")
    row = SavedCustomView(
        module=payload.module,
        name=clean_name,
        filters=dict(payload.filters),
        sort_by=payload.sort_by,
        sort_dir=payload.sort_dir,
        view_mode=payload.view_mode,
    )
    db.add(row)
    db.flush()
    db.refresh(row)
    return _to_saved_view_read(row)


def update_saved_view(
    db: Session, view_id: uuid.UUID, payload: SavedCustomViewUpdate
) -> SavedCustomViewRead:
    row = db.scalar(select(SavedCustomView).where(SavedCustomView.id == view_id).with_for_update())
    if row is None:
        raise EntityNotFoundError("Saved view not found.")
    fields = payload.model_fields_set
    if "name" in fields and payload.name is not None:
        clean_name = payload.name.strip()
        if not clean_name:
            raise DomainValidationError("Saved view name cannot be empty.")
        row.name = clean_name
    if "filters" in fields and payload.filters is not None:
        row.filters = dict(payload.filters)
    if "sort_by" in fields:
        row.sort_by = payload.sort_by
    if "sort_dir" in fields:
        row.sort_dir = payload.sort_dir
    if "view_mode" in fields:
        row.view_mode = payload.view_mode
    db.flush()
    db.refresh(row)
    return _to_saved_view_read(row)


def delete_saved_view(db: Session, view_id: uuid.UUID) -> uuid.UUID:
    row = db.scalar(select(SavedCustomView).where(SavedCustomView.id == view_id).with_for_update())
    if row is None:
        raise EntityNotFoundError("Saved view not found.")
    db.delete(row)
    db.flush()
    return view_id


# ---------------------------------------------------------------------------
# Activity Feed
# ---------------------------------------------------------------------------
def _to_activity_read(row: ActivityRecord) -> ActivityRecordRead:
    return ActivityRecordRead(
        id=row.id,
        action=row.action,
        entity_type=row.entity_type,
        entity_id=row.entity_id,
        entity_title=row.entity_title,
        timestamp=row.occurred_at,
        details=row.details,
    )


def list_activities(
    db: Session,
    *,
    entity_type: str | None = None,
    search: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ActivityRecordRead], int]:
    stmt = select(ActivityRecord)
    if entity_type and entity_type != "all":
        if entity_type not in VALID_ENTITY_TYPES:
            raise DomainValidationError(f"Unsupported entityType filter {entity_type!r}.")
        stmt = stmt.where(ActivityRecord.entity_type == entity_type)
    if search and search.strip():
        pat = f"%{search.strip()}%"
        stmt = stmt.where(or_(ActivityRecord.action.ilike(pat), ActivityRecord.entity_title.ilike(pat)))
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(ActivityRecord.occurred_at.desc(), ActivityRecord.id.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return [_to_activity_read(r) for r in rows], int(total)


def create_activity_event(db: Session, payload: ActivityEventCreate) -> ActivityRecordRead:
    if payload.entity_type not in VALID_ENTITY_TYPES:
        raise DomainValidationError(f"Unsupported entityType {payload.entity_type!r}.")
    verify_registry_entity(db, entity_id=payload.entity_id, expected_type=payload.entity_type)
    rec = record_activity(
        db,
        action=payload.action,
        entity_type=payload.entity_type,
        entity_id=payload.entity_id,
        entity_title=payload.entity_title,
        details=payload.details,
    )
    db.flush()
    db.refresh(rec)
    return _to_activity_read(rec)
