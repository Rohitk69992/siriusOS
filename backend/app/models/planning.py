from __future__ import annotations

import uuid
from datetime import date, datetime, time
from decimal import Decimal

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
    Time,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, SoftLifecycleMixin, UUIDPrimaryKeyMixin
from app.models.workspace import ENTITY_TYPE_SQL_LIST


class Goal(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Hierarchical personal goal spanning long-term through weekly horizons."""

    __tablename__ = "goals"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_goals_entity_registry",
        ),
        CheckConstraint("entity_type = 'goal'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        CheckConstraint(
            "horizon IN ('long_term', 'yearly', 'quarterly', 'monthly', 'weekly')",
            name="valid_horizon",
        ),
        CheckConstraint(
            "status IN ('not_started', 'in_progress', 'at_risk', 'completed', 'archived')",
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
        CheckConstraint("parent_goal_id IS NULL OR parent_goal_id <> id", name="no_self_parent"),
        Index("ix_goals_parent_active", "parent_goal_id", postgresql_where=text("deleted_at IS NULL")),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="goal", server_default=text("'goal'")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    horizon: Mapped[str] = mapped_column(
        Text, nullable=False, default="quarterly", server_default=text("'quarterly'")
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="not_started", server_default=text("'not_started'")
    )
    parent_goal_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goals.id", ondelete="SET NULL"), nullable=True
    )
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    progress_mode: Mapped[str] = mapped_column(
        Text, nullable=False, default="tasks", server_default=text("'tasks'")
    )
    manual_progress_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)


class GoalMilestone(UUIDPrimaryKeyMixin, Base):
    """Milestone checkpoint nested under a Goal."""

    __tablename__ = "goal_milestones"
    __table_args__ = (
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        Index("ix_goal_milestones_goal", "goal_id", "sort_order"),
    )

    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goals.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class GoalProject(Base):
    """M:N junction linking Goals to Projects."""

    __tablename__ = "goal_projects"

    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goals.id", ondelete="CASCADE"), primary_key=True
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True
    )


class GoalLearningTrack(Base):
    """M:N junction linking Goals to Learning Tracks."""

    __tablename__ = "goal_learning_tracks"

    goal_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("goals.id", ondelete="CASCADE"), primary_key=True
    )
    track_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_tracks.id", ondelete="CASCADE"), primary_key=True
    )


class CalendarEvent(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Explicit standalone calendar event (distinct from derived task/milestone/revision dates)."""

    __tablename__ = "calendar_events"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_calendar_events_entity_registry",
        ),
        ForeignKeyConstraint(
            ["linked_entity_id", "linked_entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="SET NULL",
            name="fk_calendar_events_linked_entity",
        ),
        CheckConstraint("entity_type = 'calendar_event'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        CheckConstraint(
            "category IN ('personal', 'academic', 'project', 'revision', 'deadline')",
            name="valid_category",
        ),
        CheckConstraint(
            "all_day = true OR start_time IS NULL OR end_time IS NULL OR end_time >= start_time",
            name="end_after_start_time",
        ),
        CheckConstraint(
            "(linked_entity_id IS NULL AND linked_entity_type IS NULL) OR "
            f"(linked_entity_id IS NOT NULL AND linked_entity_type IN ({ENTITY_TYPE_SQL_LIST}))",
            name="valid_linked_entity_pair",
        ),
        Index(
            "ix_calendar_events_active_date",
            "event_date",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="calendar_event", server_default=text("'calendar_event'")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    event_date: Mapped[date] = mapped_column(Date, nullable=False)
    start_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    end_time: Mapped[time | None] = mapped_column(Time, nullable=True)
    all_day: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    category: Mapped[str] = mapped_column(
        Text, nullable=False, default="personal", server_default=text("'personal'")
    )
    linked_entity_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    linked_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)


class FocusSession(UUIDPrimaryKeyMixin, Base):
    """Completed or ended-early deep focus session recorded from timer state."""

    __tablename__ = "focus_sessions"
    __table_args__ = (
        CheckConstraint("focus_duration_minutes > 0", name="positive_focus_minutes"),
        CheckConstraint("break_duration_minutes >= 0", name="nonnegative_break_minutes"),
        CheckConstraint("ended_at >= started_at", name="ended_after_started"),
        CheckConstraint("elapsed_seconds >= 0", name="nonnegative_elapsed"),
        CheckConstraint("status IN ('completed', 'ended_early')", name="valid_status"),
        Index("ix_focus_sessions_ended_at_desc", text("ended_at DESC")),
    )

    title: Mapped[str] = mapped_column(Text, nullable=False)
    focus_duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    break_duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    elapsed_seconds: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(Text, nullable=False)
    task_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tasks.id", ondelete="SET NULL"), nullable=True
    )
    topic_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_topics.id", ondelete="SET NULL"), nullable=True
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
