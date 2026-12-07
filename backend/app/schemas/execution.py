from __future__ import annotations

from datetime import datetime
from typing import Literal
import uuid

from pydantic import Field

from app.schemas.common import CamelModel, CamelResponseModel
from app.schemas.knowledge import PriorityLiteral

TaskStatusLiteral = Literal["backlog", "todo", "in_progress", "in_review", "done"]
ProjectCategoryLiteral = Literal["software", "research", "academic", "personal"]
ProjectStatusLiteral = Literal["planning", "active", "on_hold", "completed", "archived"]
ProgressModeLiteral = Literal["tasks", "milestones", "manual"]
ExperimentStatusLiteral = Literal["planned", "running", "validated", "rejected"]


# --- Subtasks & Recurrence ---
class SubtaskInput(CamelModel):
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    completed: bool = False


class SubtaskRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    completed: bool
    sort_order: int = 0


class RecurrenceConfigSchema(CamelModel):
    frequency: Literal["daily", "weekly", "monthly"]
    interval: int = Field(default=1, ge=1, le=365)
    days_of_week: list[int] | None = Field(default=None, max_length=7)
    last_generated_date: str | None = None
    end_date: str | None = None


class RecurrenceConfigRead(CamelResponseModel):
    frequency: Literal["daily", "weekly", "monthly"]
    interval: int
    days_of_week: list[int] | None = None
    last_generated_date: str | None = None
    end_date: str | None = None


# --- Tasks ---
class TaskCreate(CamelModel):
    title: str = Field(min_length=1, max_length=400)
    description: str = Field(default="", max_length=50_000)
    status: TaskStatusLiteral = "todo"
    priority: PriorityLiteral = "medium"
    due_date: str | None = None
    scheduled_date: str | None = None
    estimated_minutes: int | None = Field(default=None, ge=0, le=100_000)
    actual_minutes: int | None = Field(default=None, ge=0, le=100_000)
    subtasks: list[SubtaskInput] = Field(default_factory=list, max_length=200)
    dependency_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    project_id: uuid.UUID | None = None
    goal_id: uuid.UUID | None = None
    learning_topic_id: uuid.UUID | None = None
    resource_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    note_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    recurrence: RecurrenceConfigSchema | None = None
    pinned_today: bool = False
    sort_order: int = Field(default=0, ge=0, le=1_000_000)


class TaskUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=400)
    description: str | None = Field(default=None, max_length=50_000)
    status: TaskStatusLiteral | None = None
    priority: PriorityLiteral | None = None
    due_date: str | None = None
    scheduled_date: str | None = None
    completed_at: datetime | None = None
    estimated_minutes: int | None = Field(default=None, ge=0, le=100_000)
    actual_minutes: int | None = Field(default=None, ge=0, le=100_000)
    subtasks: list[SubtaskInput] | None = Field(default=None, max_length=200)
    dependency_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    project_id: uuid.UUID | None = None
    goal_id: uuid.UUID | None = None
    learning_topic_id: uuid.UUID | None = None
    resource_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    note_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    recurrence: RecurrenceConfigSchema | None = None
    pinned_today: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class TaskRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    description: str
    status: TaskStatusLiteral
    priority: PriorityLiteral
    due_date: str | None = None
    scheduled_date: str | None = None
    completed_at: datetime | None = None
    estimated_minutes: int | None = None
    actual_minutes: int | None = None
    subtasks: list[SubtaskRead]
    dependency_ids: list[uuid.UUID]
    project_id: uuid.UUID | None = None
    goal_id: uuid.UUID | None = None
    learning_topic_id: uuid.UUID | None = None
    resource_ids: list[uuid.UUID]
    note_ids: list[uuid.UUID]
    tag_ids: list[uuid.UUID]
    recurrence: RecurrenceConfigRead | None = None
    pinned_today: bool
    sort_order: int
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class TaskKanbanResponse(CamelResponseModel):
    backlog: list[TaskRead]
    todo: list[TaskRead]
    in_progress: list[TaskRead]
    in_review: list[TaskRead]
    done: list[TaskRead]


class RecurrenceCheckRequest(CamelModel):
    reference_date: str | None = None


class RecurrenceCheckResponse(CamelResponseModel):
    reference_date: str
    generated_tasks: list[TaskRead]
    generated_count: int


# --- Milestones, Logs & Experiments ---
class MilestoneInput(CamelModel):
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    target_date: str | None = None
    completed: bool = False
    completed_at: datetime | None = None


class MilestoneUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    target_date: str | None = None
    completed: bool | None = None


class MilestoneRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    description: str | None = None
    target_date: str | None = None
    completed: bool
    completed_at: datetime | None = None
    sort_order: int = 0


class ProjectLogCreate(CamelModel):
    id: uuid.UUID | None = None
    timestamp: datetime | None = None
    title: str = Field(min_length=1, max_length=300)
    content: str = Field(default="", max_length=50_000)


class ProjectLogRead(CamelResponseModel):
    id: uuid.UUID
    timestamp: datetime
    title: str
    content: str


class ProjectExperimentCreate(CamelModel):
    id: uuid.UUID | None = None
    title: str = Field(min_length=1, max_length=300)
    hypothesis: str = Field(default="", max_length=10_000)
    outcome: str = Field(default="", max_length=10_000)
    status: ExperimentStatusLiteral = "planned"


class ProjectExperimentUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    hypothesis: str | None = Field(default=None, max_length=10_000)
    outcome: str | None = Field(default=None, max_length=10_000)
    status: ExperimentStatusLiteral | None = None


class ProjectExperimentRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    hypothesis: str
    outcome: str
    status: ExperimentStatusLiteral
    created_at: datetime


# --- Projects ---
class ProjectCreate(CamelModel):
    name: str = Field(min_length=1, max_length=300)
    category: ProjectCategoryLiteral = "personal"
    description: str = Field(default="", max_length=50_000)
    objective: str = Field(default="", max_length=20_000)
    status: ProjectStatusLiteral = "planning"
    start_date: str | None = None
    target_date: str | None = None
    progress_mode: ProgressModeLiteral = "tasks"
    manual_progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    milestones: list[MilestoneInput] = Field(default_factory=list, max_length=200)
    resource_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    note_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    attachment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    logs: list[ProjectLogCreate] = Field(default_factory=list, max_length=200)
    experiments: list[ProjectExperimentCreate] = Field(default_factory=list, max_length=200)
    favorite: bool = False
    pinned: bool = False


class ProjectUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    category: ProjectCategoryLiteral | None = None
    description: str | None = Field(default=None, max_length=50_000)
    objective: str | None = Field(default=None, max_length=20_000)
    status: ProjectStatusLiteral | None = None
    start_date: str | None = None
    target_date: str | None = None
    progress_mode: ProgressModeLiteral | None = None
    manual_progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    milestones: list[MilestoneInput] | None = Field(default=None, max_length=200)
    resource_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    note_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    attachment_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    logs: list[ProjectLogCreate] | None = Field(default=None, max_length=200)
    experiments: list[ProjectExperimentCreate] | None = Field(default=None, max_length=200)
    favorite: bool | None = None
    pinned: bool | None = None
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class ProjectRead(CamelResponseModel):
    id: uuid.UUID
    name: str
    category: ProjectCategoryLiteral
    description: str
    objective: str
    status: ProjectStatusLiteral
    start_date: str | None = None
    target_date: str | None = None
    progress_mode: ProgressModeLiteral
    manual_progress_pct: float | None = None
    progress_pct: int = 0
    total_tasks_count: int = 0
    completed_tasks_count: int = 0
    milestones: list[MilestoneRead]
    resource_ids: list[uuid.UUID]
    note_ids: list[uuid.UUID]
    attachment_ids: list[uuid.UUID]
    logs: list[ProjectLogRead]
    experiments: list[ProjectExperimentRead]
    favorite: bool
    pinned: bool
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
