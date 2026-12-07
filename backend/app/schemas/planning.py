from __future__ import annotations

from datetime import datetime
from typing import Literal
import uuid

from pydantic import Field

from app.schemas.common import CamelModel, CamelResponseModel, EntityRefDto
from app.schemas.execution import MilestoneInput, MilestoneRead, ProgressModeLiteral

GoalHorizonLiteral = Literal["long_term", "yearly", "quarterly", "monthly", "weekly"]
GoalStatusLiteral = Literal["not_started", "in_progress", "at_risk", "completed", "archived"]
CalendarCategoryLiteral = Literal["personal", "academic", "project", "revision", "deadline"]
FocusStatusLiteral = Literal["completed", "ended_early"]


# --- Goals ---
class GoalCreate(CamelModel):
    title: str = Field(min_length=1, max_length=400)
    description: str = Field(default="", max_length=50_000)
    horizon: GoalHorizonLiteral = "quarterly"
    status: GoalStatusLiteral = "not_started"
    parent_goal_id: uuid.UUID | None = None
    target_date: str | None = None
    progress_mode: ProgressModeLiteral = "tasks"
    manual_progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    milestones: list[MilestoneInput] = Field(default_factory=list, max_length=200)
    project_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    track_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)


class GoalUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=400)
    description: str | None = Field(default=None, max_length=50_000)
    horizon: GoalHorizonLiteral | None = None
    status: GoalStatusLiteral | None = None
    parent_goal_id: uuid.UUID | None = None
    target_date: str | None = None
    progress_mode: ProgressModeLiteral | None = None
    manual_progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    milestones: list[MilestoneInput] | None = Field(default=None, max_length=200)
    project_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    track_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class GoalRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    description: str
    horizon: GoalHorizonLiteral
    status: GoalStatusLiteral
    parent_goal_id: uuid.UUID | None = None
    target_date: str | None = None
    progress_mode: ProgressModeLiteral
    manual_progress_pct: float | None = None
    progress_pct: int = 0
    milestones: list[MilestoneRead]
    project_ids: list[uuid.UUID]
    track_ids: list[uuid.UUID]
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


# --- Calendar ---
class CalendarEventCreate(CamelModel):
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=20_000)
    date: str
    start_time: str | None = None
    end_time: str | None = None
    all_day: bool = False
    category: CalendarCategoryLiteral = "personal"
    linked_entity: EntityRefDto | None = None


class CalendarEventUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=20_000)
    date: str | None = None
    start_time: str | None = None
    end_time: str | None = None
    all_day: bool | None = None
    category: CalendarCategoryLiteral | None = None
    linked_entity: EntityRefDto | None = None
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class CalendarEventRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    description: str
    date: str
    start_time: str | None = None
    end_time: str | None = None
    all_day: bool
    category: CalendarCategoryLiteral
    linked_entity: EntityRefDto | None = None
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AgendaItemRead(CamelResponseModel):
    id: str
    source_type: Literal[
        "calendar_event",
        "task",
        "project_milestone",
        "project_deadline",
        "goal_deadline",
        "revision",
    ]
    entity_id: uuid.UUID
    entity_type: str
    title: str
    date: str
    time_label: str | None = None
    all_day: bool = True
    category: str
    status: str | None = None
    completed: bool = False


class UnifiedAgendaResponse(CamelResponseModel):
    start_date: str
    end_date: str
    items: list[AgendaItemRead]
    total: int


# --- Focus Sessions ---
class FocusSessionCreate(CamelModel):
    title: str = Field(min_length=1, max_length=300)
    focus_duration_minutes: int = Field(ge=1, le=360)
    break_duration_minutes: int = Field(default=5, ge=0, le=120)
    started_at: datetime
    ended_at: datetime
    elapsed_seconds: int = Field(ge=0, le=43_200)
    status: FocusStatusLiteral = "completed"
    task_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    notes: str | None = Field(default=None, max_length=10_000)


class FocusSessionRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    focus_duration_minutes: int
    break_duration_minutes: int
    started_at: datetime
    ended_at: datetime
    elapsed_seconds: int
    status: FocusStatusLiteral
    task_id: uuid.UUID | None = None
    topic_id: uuid.UUID | None = None
    notes: str | None = None
    created_at: datetime


class FocusSummaryResponse(CamelResponseModel):
    today_minutes: int
    today_sessions: int
    week_minutes: int
    week_sessions: int
    month_minutes: int
    month_sessions: int
    completed_sessions: int
