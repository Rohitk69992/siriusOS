from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, SoftLifecycleMixin, UUIDPrimaryKeyMixin


class Project(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Structured workspace project linking tasks, milestones, logs, and experiments."""

    __tablename__ = "projects"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_projects_entity_registry",
        ),
        CheckConstraint("entity_type = 'project'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(name)) > 0", name="name_nonempty"),
        CheckConstraint(
            "category IN ('software', 'research', 'academic', 'personal')",
            name="valid_category",
        ),
        CheckConstraint(
            "status IN ('planning', 'active', 'on_hold', 'completed', 'archived')",
            name="valid_status",
        ),
        CheckConstraint(
            "progress_mode IN ('tasks', 'milestones', 'manual')",
            name="valid_progress_mode",
        ),
        CheckConstraint(
            "manual_progress_pct IS NULL OR (manual_progress_pct >= 0 AND manual_progress_pct <= 100)",
            name="valid_manual_pct",
        ),
        CheckConstraint(
            "start_date IS NULL OR target_date IS NULL OR target_date >= start_date",
            name="target_after_start",
        ),
        Index("ix_projects_status_active", "status", postgresql_where=text("deleted_at IS NULL")),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="project", server_default=text("'project'")
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[str] = mapped_column(
        Text, nullable=False, default="personal", server_default=text("'personal'")
    )
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    objective: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="planning", server_default=text("'planning'")
    )
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress_mode: Mapped[str] = mapped_column(
        Text, nullable=False, default="tasks", server_default=text("'tasks'")
    )
    manual_progress_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class ProjectMilestone(UUIDPrimaryKeyMixin, Base):
    """Project delivery milestone with optional date-only target."""

    __tablename__ = "project_milestones"
    __table_args__ = (
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        Index("ix_project_milestones_project", "project_id", "sort_order"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class ProjectLog(UUIDPrimaryKeyMixin, Base):
    """Chronological engineering or research log entries owned by a Project."""

    __tablename__ = "project_logs"
    __table_args__ = (
        Index("ix_project_logs_project_ts", "project_id", text("logged_at DESC")),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    logged_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))


class ProjectExperiment(UUIDPrimaryKeyMixin, Base):
    """Structured hypothesis/outcome experiment records inside a Project."""

    __tablename__ = "project_experiments"
    __table_args__ = (
        CheckConstraint(
            "status IN ('planned', 'running', 'validated', 'rejected')",
            name="valid_status",
        ),
        Index("ix_project_experiments_project", "project_id"),
    )

    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    hypothesis: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    outcome: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="planned", server_default=text("'planned'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class Task(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Actionable task with Kanban status, priority, date-only deadlines, recurrence, and associations."""

    __tablename__ = "tasks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_tasks_entity_registry",
        ),
        CheckConstraint("entity_type = 'task'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        CheckConstraint(
            "status IN ('backlog', 'todo', 'in_progress', 'in_review', 'done')",
            name="valid_status",
        ),
        CheckConstraint(
            "priority IN ('urgent', 'high', 'medium', 'low', 'none')",
            name="valid_priority",
        ),
        CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes >= 0",
            name="nonnegative_estimate",
        ),
        CheckConstraint(
            "actual_minutes IS NULL OR actual_minutes >= 0",
            name="nonnegative_actual",
        ),
        CheckConstraint(
            "recurrence_config IS NULL OR ("
            "jsonb_typeof(recurrence_config) = 'object' "
            "AND recurrence_config ? 'frequency' "
            "AND recurrence_config->>'frequency' IN ('daily','weekly','monthly')"
            ")",
            name="valid_recurrence_shape",
        ),
        Index(
            "ix_tasks_active_status_due",
            "status",
            "due_date",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_tasks_project_active",
            "project_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_tasks_scheduled_active",
            "scheduled_date",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="task", server_default=text("'task'")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="todo", server_default=text("'todo'")
    )
    priority: Mapped[str] = mapped_column(
        Text, nullable=False, default="medium", server_default=text("'medium'")
    )
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    actual_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="SET NULL"), nullable=True
    )
    goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goals.id", ondelete="SET NULL"), nullable=True
    )
    learning_topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_topics.id", ondelete="SET NULL"), nullable=True
    )
    recurrence_config: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    pinned_today: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class TaskSubtask(UUIDPrimaryKeyMixin, Base):
    """Ordered checklist item belonging to a Task."""

    __tablename__ = "task_subtasks"
    __table_args__ = (
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        Index("ix_task_subtasks_task_order", "task_id", "sort_order"),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class TaskDependency(Base):
    """Directed prerequisite edges between Tasks with self-loop check and recursive cycle trigger."""

    __tablename__ = "task_dependencies"
    __table_args__ = (
        CheckConstraint("task_id <> depends_on_task_id", name="no_self_dependency"),
        Index("ix_task_dependencies_depends_on", "depends_on_task_id"),
    )

    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    depends_on_task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )


class TaskTag(Base):
    """Junction between Tasks and Tags."""

    __tablename__ = "task_tags"

    task_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
