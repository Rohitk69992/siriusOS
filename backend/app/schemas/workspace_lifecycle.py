from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import Field

from app.schemas.knowledge import ResourceCreate
from app.schemas.notes_library import NoteCreate
from app.schemas.common import CamelModel, CamelResponseModel, EntityRefDto

ThemeLiteral = Literal["dark", "light", "system"]
DensityLiteral = Literal["compact", "default", "comfortable"]
TextScaleLiteral = Literal["sm", "md", "lg"]
MotionPreferenceLiteral = Literal["full", "reduced", "off"]
ResourceViewLiteral = Literal["list", "table", "gallery", "kanban"]
DateFormatLiteral = Literal["YYYY-MM-DD", "DD MMM YYYY", "MMM D, YYYY"]
ReviewPeriodTypeLiteral = Literal["weekly", "monthly"]
SavedViewModuleLiteral = Literal["resources", "tasks"]
AnalyticsWindowLiteral = Literal["daily", "weekly", "monthly"]


# ---------------------------------------------------------------------------
# Preferences, Scratchpad, Pins, Saved Views & Activity
# ---------------------------------------------------------------------------
class DashboardWidgetConfigSchema(CamelModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=120)
    visible: bool = True
    order: int = Field(default=0, ge=0, le=100)


class UtilityWidgetConfigSchema(CamelModel):
    id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=120)
    visible: bool = True
    order: int = Field(default=0, ge=0, le=100)
    collapsed: bool = False


class ReviewReflectionEntrySchema(CamelModel):
    period_key: str = Field(min_length=1, max_length=40)
    period_type: ReviewPeriodTypeLiteral
    observations: str = Field(default="", max_length=50_000)
    next_priorities: str = Field(default="", max_length=50_000)


class ReviewReflectionRead(CamelResponseModel):
    period_key: str
    period_type: ReviewPeriodTypeLiteral
    observations: str
    next_priorities: str
    updated_at: datetime


class WorkspacePreferencesUpdate(CamelModel):
    owner_name: str | None = Field(default=None, max_length=120)
    theme: ThemeLiteral | None = None
    density: DensityLiteral | None = None
    text_scale: TextScaleLiteral | None = None
    reduced_motion: bool | None = None
    motion_preference: MotionPreferenceLiteral | None = None
    ambient_effects: bool | None = None
    interactive_3d: bool | None = Field(default=None, alias="interactive3d")
    performance_mode: bool | None = None
    sidebar_collapsed: bool | None = None
    sidebar_compact: bool | None = None
    sidebar_width: int | None = Field(default=None, ge=180, le=480)
    collapsed_sidebar_groups: dict[str, bool] | None = None
    default_resource_view: ResourceViewLiteral | None = None
    default_collection_id: uuid.UUID | None = None
    timezone: str | None = Field(default=None, min_length=1, max_length=80)
    date_format: DateFormatLiteral | None = None
    dashboard_widgets: list[DashboardWidgetConfigSchema] | None = Field(default=None, max_length=50)
    utility_rail_collapsed: bool | None = None
    utility_rail_width: int | None = Field(default=None, ge=240, le=520)
    utility_rail_widgets: list[UtilityWidgetConfigSchema] | None = Field(default=None, max_length=50)
    quick_scratchpad: str | None = Field(default=None, max_length=200_000)
    pinned_item_refs: list[EntityRefDto] | None = Field(default=None, max_length=200)
    shortcuts: dict[str, str] | None = None
    revision_intervals_days: list[int] | None = Field(default=None, min_length=1, max_length=20)
    review_reflections: dict[str, ReviewReflectionEntrySchema] | None = None
    expected_version: int | None = Field(default=None, ge=1)


class WorkspacePreferencesRead(CamelResponseModel):
    owner_name: str
    theme: ThemeLiteral
    density: DensityLiteral
    text_scale: TextScaleLiteral
    reduced_motion: bool
    motion_preference: MotionPreferenceLiteral
    ambient_effects: bool
    interactive_3d: bool = Field(alias="interactive3d")
    performance_mode: bool
    sidebar_collapsed: bool
    sidebar_compact: bool
    sidebar_width: int
    collapsed_sidebar_groups: dict[str, Any]
    default_resource_view: ResourceViewLiteral
    default_collection_id: uuid.UUID | None = None
    timezone: str
    date_format: DateFormatLiteral
    dashboard_widgets: list[dict[str, Any]]
    utility_rail_collapsed: bool
    utility_rail_width: int
    utility_rail_widgets: list[dict[str, Any]]
    quick_scratchpad: str
    quick_scratchpad_updated_at: datetime | None = None
    pinned_item_refs: list[EntityRefDto]
    shortcuts: dict[str, str]
    revision_intervals_days: list[int]
    review_reflections: dict[str, ReviewReflectionRead]
    schema_version: int
    version: int
    updated_at: datetime


class ScratchpadUpdate(CamelModel):
    content: str = Field(max_length=200_000)
    expected_version: int | None = Field(default=None, ge=1)


class ScratchpadRead(CamelResponseModel):
    content: str
    updated_at: datetime | None = None
    version: int


class ScratchpadConvertRequest(CamelModel):
    target_type: Literal["note", "resource"]
    title: str | None = Field(default=None, max_length=400)
    url: str | None = Field(default=None, max_length=2048)
    content_override: str | None = Field(default=None, max_length=200_000)
    collection_id: uuid.UUID | None = None
    clear_scratchpad: bool = True


class ScratchpadConvertResponse(CamelResponseModel):
    target_type: Literal["note", "resource"]
    created_id: uuid.UUID
    cleared: bool
    entity: dict[str, Any]


class PinnedItemRead(CamelResponseModel):
    id: uuid.UUID
    entity_type: str
    entity_id: uuid.UUID
    title: str
    sort_order: int
    created_at: datetime


class PinnedItemCreate(CamelModel):
    entity_type: str = Field(min_length=1, max_length=40)
    entity_id: uuid.UUID


class PinnedItemReorderRequest(CamelModel):
    items: list[EntityRefDto] = Field(min_length=1, max_length=200)


class SavedCustomViewCreate(CamelModel):
    module: SavedViewModuleLiteral
    name: str = Field(min_length=1, max_length=120)
    filters: dict[str, Any] = Field(default_factory=dict)
    sort_by: str | None = Field(default=None, max_length=80)
    sort_dir: Literal["asc", "desc"] | None = None
    view_mode: str | None = Field(default=None, max_length=40)


class SavedCustomViewUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    filters: dict[str, Any] | None = None
    sort_by: str | None = Field(default=None, max_length=80)
    sort_dir: Literal["asc", "desc"] | None = None
    view_mode: str | None = Field(default=None, max_length=40)


class SavedCustomViewRead(CamelResponseModel):
    id: uuid.UUID
    module: SavedViewModuleLiteral
    name: str
    filters: dict[str, Any]
    sort_by: str | None = None
    sort_dir: Literal["asc", "desc"] | None = None
    view_mode: str | None = None
    created_at: datetime
    updated_at: datetime


class ActivityEventCreate(CamelModel):
    action: str = Field(min_length=1, max_length=160)
    entity_type: str = Field(min_length=1, max_length=40)
    entity_id: uuid.UUID
    entity_title: str = Field(min_length=1, max_length=300)
    details: str | None = Field(default=None, max_length=500)


class ActivityRecordRead(CamelResponseModel):
    id: uuid.UUID
    action: str
    entity_type: str
    entity_id: str
    entity_title: str
    timestamp: datetime
    details: str | None = None


# ---------------------------------------------------------------------------
# Insights: Dashboard, Favorites, Search, Analytics & Reviews
# ---------------------------------------------------------------------------
class DashboardCountsRead(CamelResponseModel):
    inbox_unprocessed_count: int
    vault_count: int
    notes_count: int
    open_tasks_count: int
    completed_tasks_count: int
    overdue_tasks_count: int
    active_projects_count: int
    active_tracks_count: int
    due_revision_count: int
    today_focus_minutes: int


class DashboardContinueEntry(CamelResponseModel):
    entity_type: str
    entity_id: uuid.UUID
    title: str
    subtitle: str
    updated_at: datetime


class DashboardSummaryResponse(CamelResponseModel):
    today_key: str
    timezone: str
    greeting: str
    counts: DashboardCountsRead
    priorities: list[dict[str, Any]]
    overdue_tasks: list[dict[str, Any]]
    today_tasks: list[dict[str, Any]]
    continue_reading: list[DashboardContinueEntry]
    recent_captures: list[dict[str, Any]]
    upcoming_revisions: list[dict[str, Any]]
    active_projects: list[dict[str, Any]]
    recent_files: list[dict[str, Any]]
    recent_activities: list[ActivityRecordRead]


class FavoriteItemRead(CamelResponseModel):
    entity_type: str
    entity_id: uuid.UUID
    title: str
    subtitle: str
    updated_at: datetime


class SearchResultItemRead(CamelResponseModel):
    entity_type: str
    entity_id: uuid.UUID
    title: str
    snippet: str
    subtitle: str
    score_rank: float
    updated_at: datetime


class GlobalSearchResponse(CamelResponseModel):
    query: str
    total: int
    counts_by_type: dict[str, int]
    items: list[SearchResultItemRead]


class AnalyticsNameCount(CamelResponseModel):
    name: str
    count: int


class AnalyticsActivityBucket(CamelResponseModel):
    date: str
    label: str
    events: int


class AnalyticsProjectSummary(CamelResponseModel):
    id: uuid.UUID
    name: str
    status: str
    progress_pct: int
    completed_tasks: int
    total_tasks: int


class AnalyticsTrackSummary(CamelResponseModel):
    id: uuid.UUID
    name: str
    completion_pct: int
    completed_topics: int
    total_topics: int
    average_competency: float
    mastered_topics: int


class AnalyticsOverviewResponse(CamelResponseModel):
    window: AnalyticsWindowLiteral
    today_key: str
    cutoff_key: str
    has_any_data: bool
    completed_tasks: int
    pending_tasks: int
    resources_total: int
    consumed_resources: int
    study_minutes: int
    focus_minutes: int
    platform_data: list[AnalyticsNameCount]
    collection_data: list[AnalyticsNameCount]
    activity_series: list[AnalyticsActivityBucket]
    active_projects: list[AnalyticsProjectSummary]
    learning_tracks: list[AnalyticsTrackSummary]


class ReviewCompletedTaskRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    completed_at: datetime | None = None


class ReviewCompletedMilestoneRead(CamelResponseModel):
    project_id: uuid.UUID
    project_name: str
    milestone_id: uuid.UUID
    milestone_title: str


class ReviewResponse(CamelResponseModel):
    period_type: ReviewPeriodTypeLiteral
    period_key: str
    lookback_start: str
    today_key: str
    completed_tasks: list[ReviewCompletedTaskRead]
    outstanding_tasks_count: int
    learning_sessions_count: int
    study_minutes: int
    focus_minutes: int
    due_revision_count: int
    completed_milestones: list[ReviewCompletedMilestoneRead]
    reflection: ReviewReflectionRead | None = None


class ReviewUpsertRequest(CamelModel):
    observations: str = Field(default="", max_length=50_000)
    next_priorities: str = Field(default="", max_length=50_000)


# ---------------------------------------------------------------------------
# Lifecycle: Trash, Imports, Exports & Bounded Snapshot
# ---------------------------------------------------------------------------
class TrashEntryRead(CamelResponseModel):
    entity_type: str
    id: uuid.UUID
    title: str
    deleted_at: datetime
    purge_supported: bool = True
    version: int | None = None


class RestoreEntityResponse(CamelResponseModel):
    entity_type: str
    id: uuid.UUID
    restored: bool = True
    adjusted_fields: list[str] = Field(default_factory=list)


class PermanentDeleteResponse(CamelResponseModel):
    entity_type: str
    id: uuid.UUID
    permanently_deleted: bool = True


class EmptyTrashResponse(CamelResponseModel):
    deleted_count: int
    deleted_by_type: dict[str, int]
    skipped_attachments_count: int
    deferred_notice: str | None = None


class ResourceImportPreviewRequest(CamelModel):
    mode: Literal["urls", "csv"] = "urls"
    raw_text: str = Field(min_length=1, max_length=5_000_000)


class ResourceImportRowRead(CamelResponseModel):
    title: str
    url: str
    normalized_url: str
    platform: str
    content_type: str
    description: str
    tags: list[str]
    duplicate_of_existing_id: str | None = None
    error: str | None = None


class ResourceImportPreviewResponse(CamelResponseModel):
    mode: Literal["urls", "csv"]
    total_parsed: int
    valid_count: int
    duplicate_count: int
    invalid_count: int
    rows: list[ResourceImportRowRead]


class ResourceBatch(CamelModel):
    kind: Literal["resources"]
    items: list[ResourceCreate] = Field(min_length=1, max_length=100)


class NoteBatch(CamelModel):
    kind: Literal["notes"]
    items: list[NoteCreate] = Field(min_length=1, max_length=100)


class BatchResult(CamelResponseModel):
    imported: int
    skipped_duplicates: int
    skipped_indexes: list[int]
    created_ids: list[uuid.UUID]


class ResourceImportExecuteRequest(CamelModel):
    mode: Literal["urls", "csv"] = "urls"
    raw_text: str = Field(min_length=1, max_length=5_000_000)
    collection_id: uuid.UUID | None = None
    skip_duplicates: bool = True
    source_name: str | None = Field(default=None, max_length=200)


class ResourceImportExecuteResponse(CamelResponseModel):
    import_log_id: uuid.UUID
    imported_count: int
    skipped_count: int
    invalid_count: int
    created_resource_ids: list[uuid.UUID]


class MarkdownImportFileItem(CamelModel):
    filename: str = Field(min_length=1, max_length=255)
    markdown_text: str = Field(max_length=500_000)


class MarkdownImportRequest(CamelModel):
    files: list[MarkdownImportFileItem] = Field(min_length=1, max_length=100)
    collection_id: uuid.UUID | None = None
    source_name: str | None = Field(default=None, max_length=200)


class MarkdownImportPreviewItem(CamelResponseModel):
    filename: str
    title: str
    plain_text_preview: str


class MarkdownImportExecuteResponse(CamelResponseModel):
    import_log_id: uuid.UUID
    imported_count: int
    created_note_ids: list[uuid.UUID]


class WorkspaceMetaResponse(CamelResponseModel):
    api_version: str
    schema_version: int
    timezone: str
    owner_initialized: bool
    counts: dict[str, int]
    deferred_capabilities: dict[str, str]


class BoundedSnapshotResponse(CamelResponseModel):
    overview_note_count: int | None = None
    overview_inbox_count: int | None = None
    overview_trash_count: int | None = None
    overview_resource_count: int | None = None
    collection_sizes: dict[str, int] | None = None
    overview_due_count: int | None = None
    recent_topics: list[dict[str, Any]] = Field(default_factory=list)
    schema_version: int
    bounded: bool = True
    max_per_collection: int
    truncated_collections: list[str]
    inbox: list[dict[str, Any]]
    resources: list[dict[str, Any]]
    collections: list[dict[str, Any]]
    tags: list[dict[str, Any]]
    notes: list[dict[str, Any]]
    attachments: list[dict[str, Any]]
    tasks: list[dict[str, Any]]
    projects: list[dict[str, Any]]
    learning_tracks: list[dict[str, Any]]
    learning_sessions: list[dict[str, Any]]
    goals: list[dict[str, Any]]
    calendar_events: list[dict[str, Any]]
    focus_sessions: list[dict[str, Any]]
    databases: list[dict[str, Any]]
    activities: list[dict[str, Any]]
    saved_views: list[dict[str, Any]]
