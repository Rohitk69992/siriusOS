from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import Field

from app.schemas.common import CamelModel, CamelResponseModel

ActivityKindLiteral = Literal["video", "reading", "exercise", "project", "notes"]
DifficultyLiteral = Literal["easy", "medium", "hard"]
DatabasePropertyTypeLiteral = Literal[
    "text",
    "long_text",
    "number",
    "date",
    "checkbox",
    "select",
    "multi_select",
    "url",
    "status",
    "relation",
    "file",
]
RelationTargetLiteral = Literal["resources", "notes", "tasks", "projects"]
DatabaseViewTypeLiteral = Literal["table", "gallery", "board"]
ConversionPolicyLiteral = Literal["strict", "clear_incompatible"]


# ---------------------------------------------------------------------------
# Learning OS & Revision Schemas
# ---------------------------------------------------------------------------
class LearningActivityInput(CamelModel):
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    kind: ActivityKindLiteral = "reading"
    completed: bool = False
    resource_id: uuid.UUID | None = None
    note_id: uuid.UUID | None = None
    estimated_minutes: int | None = Field(default=None, ge=0, le=100_000)


class LearningActivityUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    kind: ActivityKindLiteral | None = None
    completed: bool | None = None
    resource_id: uuid.UUID | None = None
    note_id: uuid.UUID | None = None
    estimated_minutes: int | None = Field(default=None, ge=0, le=100_000)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)


class LearningActivityRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    kind: ActivityKindLiteral
    completed: bool
    resource_id: uuid.UUID | None = None
    note_id: uuid.UUID | None = None
    estimated_minutes: int | None = None
    sort_order: int = 0


class PracticeQuestionInput(CamelModel):
    id: uuid.UUID | None = None
    prompt: str = Field(min_length=1, max_length=5000)
    answer: str = Field(default="", max_length=10_000)
    difficulty: DifficultyLiteral = "medium"


class PracticeQuestionUpdate(CamelModel):
    prompt: str | None = Field(default=None, min_length=1, max_length=5000)
    answer: str | None = Field(default=None, max_length=10_000)
    difficulty: DifficultyLiteral | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)


class PracticeQuestionRead(CamelResponseModel):
    id: uuid.UUID
    prompt: str
    answer: str
    difficulty: DifficultyLiteral
    sort_order: int = 0


class RevisionAttemptRead(CamelResponseModel):
    id: uuid.UUID
    timestamp: datetime
    confidence: int
    notes: str
    next_date: str


class LearningTopicInput(CamelModel):
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=400)
    description: str = Field(default="", max_length=50_000)
    completed: bool = False
    competency_level: int = Field(default=0, ge=0, le=5)
    resource_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    note_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    activities: list[LearningActivityInput] = Field(default_factory=list, max_length=200)
    next_revision_date: str | None = None
    revision_interval_days: int | None = Field(default=None, ge=1, le=3650)
    recall_confidence: int | None = Field(default=None, ge=1, le=5)
    practice_questions: list[PracticeQuestionInput] = Field(default_factory=list, max_length=200)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)


class LearningTopicUpdate(CamelModel):
    module_id: uuid.UUID | None = None
    title: str | None = Field(default=None, min_length=1, max_length=400)
    description: str | None = Field(default=None, max_length=50_000)
    completed: bool | None = None
    competency_level: int | None = Field(default=None, ge=0, le=5)
    resource_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    note_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    next_revision_date: str | None = None
    revision_interval_days: int | None = Field(default=None, ge=1, le=3650)
    recall_confidence: int | None = Field(default=None, ge=1, le=5)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)
    expected_version: int | None = Field(default=None, ge=1)


class RevisionPreview(CamelResponseModel):
    id: uuid.UUID
    title: str
    date: str


class RevisionCalendar(CamelResponseModel):
    counts: dict[str, int]
    selected: list[RevisionPreview]
    upcoming: list[RevisionPreview]


class LearningTopicRead(CamelResponseModel):
    id: uuid.UUID
    track_id: uuid.UUID
    module_id: uuid.UUID
    title: str
    description: str
    completed: bool
    competency_level: int
    resource_ids: list[uuid.UUID]
    note_ids: list[uuid.UUID]
    activities: list[LearningActivityRead]
    next_revision_date: str | None = None
    revision_interval_days: int | None = None
    last_revised_at: datetime | None = None
    recall_confidence: int | None = None
    practice_questions: list[PracticeQuestionRead]
    revision_history: list[RevisionAttemptRead]
    sort_order: int = 0
    version: int = 1


class LearningModuleInput(CamelModel):
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=20_000)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)
    topics: list[LearningTopicInput] = Field(default_factory=list, max_length=200)


class LearningModuleUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=20_000)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)
    expected_version: int | None = Field(default=None, ge=1)


class LearningModuleRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    description: str
    sort_order: int
    version: int = 1
    topics: list[LearningTopicRead]


class LearningTrackCreate(CamelModel):
    name: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=50_000)
    objective: str = Field(default="", max_length=20_000)
    target_date: str | None = None
    prerequisite_track_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    modules: list[LearningModuleInput] = Field(default_factory=list, max_length=100)
    resource_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    note_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    favorite: bool = False


class LearningTrackUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=50_000)
    objective: str | None = Field(default=None, max_length=20_000)
    target_date: str | None = None
    prerequisite_track_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    modules: list[LearningModuleInput] | None = Field(default=None, max_length=100)
    resource_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    note_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    favorite: bool | None = None
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class LearningTrackRead(CamelResponseModel):
    id: uuid.UUID
    name: str
    description: str
    objective: str
    target_date: str | None = None
    prerequisite_track_ids: list[uuid.UUID]
    modules: list[LearningModuleRead]
    resource_ids: list[uuid.UUID]
    note_ids: list[uuid.UUID]
    favorite: bool
    completion_pct: int = 0
    completed_topics: int = 0
    total_topics: int = 0
    average_competency: float = 0.0
    mastered_topics: int = 0
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class LearningSessionCreate(CamelModel):
    track_id: uuid.UUID
    topic_id: uuid.UUID
    start_time: datetime
    end_time: datetime
    duration_minutes: int = Field(ge=0, le=1440)
    objective: str = Field(default="", max_length=10_000)
    summary: str = Field(default="", max_length=20_000)
    understood: str = Field(default="", max_length=20_000)
    doubts: str = Field(default="", max_length=20_000)
    next_action: str = Field(default="", max_length=10_000)


class LearningSessionRead(CamelResponseModel):
    id: uuid.UUID
    track_id: uuid.UUID
    topic_id: uuid.UUID
    start_time: datetime
    end_time: datetime
    duration_minutes: int
    objective: str
    summary: str
    understood: str
    doubts: str
    next_action: str
    created_at: datetime
    updated_at: datetime


class RevisionAttemptCreate(CamelModel):
    confidence: int = Field(ge=1, le=5)
    notes: str = Field(default="", max_length=5000)


class RevisionScheduleUpdate(CamelModel):
    next_revision_date: str | None = None
    revision_interval_days: int | None = Field(default=None, ge=1, le=3650)
    expected_version: int | None = Field(default=None, ge=1)


class RevisionQueueItemRead(CamelResponseModel):
    track_id: uuid.UUID
    track_name: str
    module_id: uuid.UUID
    module_title: str
    topic: LearningTopicRead
    is_due: bool
    is_upcoming: bool
    is_difficult: bool


class RevisionQueueResponse(CamelResponseModel):
    today_key: str
    intervals_days: list[int]
    due_count: int
    upcoming_count: int
    difficult_count: int
    total_count: int
    items: list[RevisionQueueItemRead]
    limit: int
    offset: int
    has_more: bool


class RevisionAttemptResponse(CamelResponseModel):
    attempt: RevisionAttemptRead
    topic: LearningTopicRead
    next_interval_days: int
    next_revision_date: str


class SkillTopicRead(CamelResponseModel):
    id: uuid.UUID
    module_id: uuid.UUID
    title: str
    completed: bool
    competency_level: int
    competency_label: str


class SkillTrackSummaryRead(CamelResponseModel):
    track_id: uuid.UUID
    track_name: str
    objective: str
    completion_pct: int
    completed_topics: int
    total_topics: int
    average_competency: float
    mastered_topics: int
    topics: list[SkillTopicRead]


class SkillsSummaryResponse(CamelResponseModel):
    total_tracks: int
    total_topics: int
    completed_topics: int
    mastered_topics: int
    overall_completion_pct: int
    overall_average_competency: float
    competency_labels: dict[str, str]
    tracks: list[SkillTrackSummaryRead]


# ---------------------------------------------------------------------------
# Custom Database Schemas
# ---------------------------------------------------------------------------
class DatabasePropertyInput(CamelModel):
    id: str | None = Field(default=None, min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    type: DatabasePropertyTypeLiteral
    options: list[str] | None = Field(default=None, max_length=200)
    relation_target: RelationTargetLiteral | None = None
    width: int | None = Field(default=None, ge=40, le=2000)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)


class DatabasePropertyUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: DatabasePropertyTypeLiteral | None = None
    options: list[str] | None = Field(default=None, max_length=200)
    relation_target: RelationTargetLiteral | None = None
    width: int | None = Field(default=None, ge=40, le=2000)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)
    conversion_policy: ConversionPolicyLiteral = "strict"


class DatabasePropertyReorderRequest(CamelModel):
    property_ids: list[str] = Field(min_length=1, max_length=200)


class DatabasePropertyRead(CamelResponseModel):
    id: str
    name: str
    type: DatabasePropertyTypeLiteral
    options: list[str] | None = None
    relation_target: RelationTargetLiteral | None = None
    width: int | None = None
    sort_order: int = 0


class DatabaseViewInput(CamelModel):
    id: str | None = Field(default=None, min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    type: DatabaseViewTypeLiteral = "table"
    group_by_property_id: str | None = Field(default=None, max_length=100)
    sort_by_property_id: str | None = Field(default=None, max_length=100)
    sort_dir: Literal["asc", "desc"] | None = None
    filter_text: str | None = Field(default=None, max_length=500)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)


class DatabaseViewUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    type: DatabaseViewTypeLiteral | None = None
    group_by_property_id: str | None = Field(default=None, max_length=100)
    sort_by_property_id: str | None = Field(default=None, max_length=100)
    sort_dir: Literal["asc", "desc"] | None = None
    filter_text: str | None = Field(default=None, max_length=500)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)


class DatabaseViewRead(CamelResponseModel):
    id: str
    name: str
    type: DatabaseViewTypeLiteral
    group_by_property_id: str | None = None
    sort_by_property_id: str | None = None
    sort_dir: Literal["asc", "desc"] | None = None
    filter_text: str | None = None
    sort_order: int = 0


class DatabaseRecordCreate(CamelModel):
    id: uuid.UUID | None = None
    values: dict[str, Any] = Field(default_factory=dict)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)


class DatabaseRecordUpdate(CamelModel):
    values: dict[str, Any] = Field(default_factory=dict)
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)
    expected_version: int | None = Field(default=None, ge=1)


class DatabaseCellUpdate(CamelModel):
    value: Any = None
    expected_version: int | None = Field(default=None, ge=1)


class DatabaseRecordRead(CamelResponseModel):
    missing_keys: list[str] = Field(default_factory=list)
    empty_text_keys: list[str] = Field(default_factory=list)
    id: uuid.UUID
    values: dict[str, Any]
    sort_order: int = 0
    version: int = 1
    created_at: datetime
    updated_at: datetime


class CustomDatabaseCreate(CamelModel):
    name: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=20_000)
    icon: str = Field(default="Table2", min_length=1, max_length=80)
    favorite: bool = False
    properties: list[DatabasePropertyInput] = Field(default_factory=list, max_length=100)
    records: list[DatabaseRecordCreate] = Field(default_factory=list, max_length=500)
    views: list[DatabaseViewInput] = Field(default_factory=list, max_length=50)


class CustomDatabaseUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=20_000)
    icon: str | None = Field(default=None, min_length=1, max_length=80)
    favorite: bool | None = None
    properties: list[DatabasePropertyInput] | None = Field(default=None, max_length=100)
    views: list[DatabaseViewInput] | None = Field(default=None, max_length=50)
    conversion_policy: ConversionPolicyLiteral = "strict"
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class CustomDatabaseRead(CamelResponseModel):
    id: uuid.UUID
    name: str
    description: str
    icon: str
    favorite: bool
    properties: list[DatabasePropertyRead]
    records: list[DatabaseRecordRead]
    views: list[DatabaseViewRead]
    record_count: int = 0
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CustomDatabaseSummaryRead(CamelResponseModel):
    id: uuid.UUID
    name: str
    description: str
    icon: str
    favorite: bool
    properties: list[DatabasePropertyRead]
    views: list[DatabaseViewRead]
    record_count: int = 0
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
