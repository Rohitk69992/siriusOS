from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Computed,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSVECTOR, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, SoftLifecycleMixin, UUIDPrimaryKeyMixin


class Note(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Hierarchical personal knowledge note storing sanitized HTML, optional JSONB, and search vector."""

    __tablename__ = "notes"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_notes_entity_registry",
        ),
        CheckConstraint("entity_type = 'note'", name="fixed_entity_type"),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="no_self_parent"),
        Index("ix_notes_search_vector_gin", "search_vector", postgresql_using="gin"),
        Index(
            "ix_notes_parent_sort",
            "parent_id",
            "sort_order",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="note", server_default=text("'note'")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    content_html: Mapped[str] = mapped_column(
        Text, nullable=False, default="<p></p>", server_default=text("'<p></p>'")
    )
    content_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    plain_text: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    search_vector: Mapped[Any] = mapped_column(
        TSVECTOR,
        Computed("to_tsvector('english', coalesce(title, '') || ' ' || coalesce(plain_text, ''))", persisted=True),
        nullable=False,
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("notes.id", ondelete="SET NULL"),
        nullable=True,
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    icon: Mapped[str | None] = mapped_column(Text, nullable=True)
    collection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("collections.id", ondelete="SET NULL"),
        nullable=True,
    )
    favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class NoteRevision(UUIDPrimaryKeyMixin, Base):
    """Non-destructive snapshot revisions of a Note's prior state."""

    __tablename__ = "note_revisions"
    __table_args__ = (
        Index("ix_note_revisions_note_ts_desc", "note_id", text("revision_timestamp DESC")),
    )

    note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notes.id", ondelete="CASCADE"), nullable=False
    )
    revision_timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    summary: Mapped[str] = mapped_column(
        Text, nullable=False, default="Manual snapshot", server_default=text("'Manual snapshot'")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content_html: Mapped[str] = mapped_column(Text, nullable=False)
    content_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class NoteLink(Base):
    """Directed internal wiki-link edges between Notes; backlinks query WHERE target_note_id = :id."""

    __tablename__ = "note_links"
    __table_args__ = (
        CheckConstraint("source_note_id <> target_note_id", name="no_self_note_link"),
        Index("ix_note_links_target_note_id", "target_note_id"),
    )

    source_note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True
    )
    target_note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True
    )


class NoteTag(Base):
    """Junction between Notes and Tags."""

    __tablename__ = "note_tags"

    note_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("notes.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
