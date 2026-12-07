from __future__ import annotations

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    SmallInteger,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, SoftLifecycleMixin, TimestampMixin, UUIDPrimaryKeyMixin


class LearningTrack(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Structured learning track containing ordered modules and topics."""

    __tablename__ = "learning_tracks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_learning_tracks_entity_registry",
        ),
        CheckConstraint("entity_type = 'learning_track'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(name)) > 0", name="name_nonempty"),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="learning_track", server_default=text("'learning_track'")
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    objective: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    target_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class LearningTrackPrerequisite(Base):
    """Directed prerequisite relation between Learning Tracks."""

    __tablename__ = "learning_track_prerequisites"
    __table_args__ = (
        CheckConstraint("track_id <> prerequisite_track_id", name="no_self_prerequisite"),
    )

    track_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_tracks.id", ondelete="CASCADE"), primary_key=True
    )
    prerequisite_track_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_tracks.id", ondelete="CASCADE"), primary_key=True
    )


class LearningModule(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Module grouping topics inside a Learning Track."""

    __tablename__ = "learning_modules"
    __table_args__ = (
        UniqueConstraint("id", "track_id", name="uq_learning_modules_id_track"),
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        CheckConstraint("version >= 1", name="valid_version"),
        Index("ix_learning_modules_track_order", "track_id", "sort_order"),
    )

    track_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_tracks.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))


class LearningTopic(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Granular concept/topic tracking completion separately from competency (0-5) and revisions."""

    __tablename__ = "learning_topics"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_learning_topics_entity_registry",
        ),
        ForeignKeyConstraint(
            ["module_id", "track_id"],
            ["learning_modules.id", "learning_modules.track_id"],
            ondelete="CASCADE",
            name="fk_learning_topics_module_track",
        ),
        CheckConstraint("entity_type = 'learning_topic'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        CheckConstraint("competency_level BETWEEN 0 AND 5", name="valid_competency_level"),
        CheckConstraint(
            "revision_interval_days IS NULL OR revision_interval_days >= 1",
            name="positive_revision_interval",
        ),
        CheckConstraint(
            "recall_confidence IS NULL OR recall_confidence BETWEEN 1 AND 5",
            name="valid_recall_confidence",
        ),
        CheckConstraint("version >= 1", name="valid_version"),
        Index("ix_learning_topics_next_revision", "next_revision_date"),
        Index("ix_learning_topics_module_order", "module_id", "sort_order"),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="learning_topic", server_default=text("'learning_topic'")
    )
    track_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    module_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    competency_level: Mapped[int] = mapped_column(
        SmallInteger, nullable=False, default=0, server_default=text("0")
    )
    next_revision_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    revision_interval_days: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_revised_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recall_confidence: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))


class LearningActivity(UUIDPrimaryKeyMixin, Base):
    """Concrete study step or material linked inside a Learning Topic."""

    __tablename__ = "learning_activities"
    __table_args__ = (
        CheckConstraint(
            "kind IN ('video', 'reading', 'exercise', 'project', 'notes')",
            name="valid_kind",
        ),
        CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes >= 0",
            name="nonnegative_estimate",
        ),
        Index("ix_learning_activities_topic", "topic_id", "sort_order"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_topics.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    resource_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="SET NULL"), nullable=True
    )
    note_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notes.id", ondelete="SET NULL"), nullable=True
    )
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class LearningPracticeQuestion(UUIDPrimaryKeyMixin, Base):
    """Owner-authored self-testing prompt and answer attached to a Learning Topic."""

    __tablename__ = "learning_practice_questions"
    __table_args__ = (
        CheckConstraint("char_length(trim(prompt)) > 0", name="prompt_nonempty"),
        CheckConstraint("difficulty IN ('easy', 'medium', 'hard')", name="valid_difficulty"),
        Index("ix_learning_practice_questions_topic", "topic_id", "sort_order"),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_topics.id", ondelete="CASCADE"), nullable=False
    )
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    answer: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    difficulty: Mapped[str] = mapped_column(
        Text, nullable=False, default="medium", server_default=text("'medium'")
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class LearningRevisionAttempt(UUIDPrimaryKeyMixin, Base):
    """Historical spaced-repetition recall ratings for a Learning Topic."""

    __tablename__ = "learning_revision_attempts"
    __table_args__ = (
        CheckConstraint("confidence BETWEEN 1 AND 5", name="valid_confidence"),
        Index("ix_learning_revision_attempts_topic_ts", "topic_id", text("attempted_at DESC")),
    )

    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_topics.id", ondelete="CASCADE"), nullable=False
    )
    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    confidence: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    next_date: Mapped[date] = mapped_column(Date, nullable=False)


class LearningSession(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Structured study session log with reflections and understanding notes."""

    __tablename__ = "learning_sessions"
    __table_args__ = (
        CheckConstraint("end_time >= start_time", name="end_after_start"),
        CheckConstraint("duration_minutes >= 0", name="nonnegative_duration"),
        Index("ix_learning_sessions_start_desc", text("start_time DESC")),
    )

    track_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_tracks.id", ondelete="CASCADE"), nullable=False
    )
    topic_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("learning_topics.id", ondelete="CASCADE"), nullable=False
    )
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False)
    objective: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    understood: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    doubts: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    next_action: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
