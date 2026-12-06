from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    DateTime,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, SoftLifecycleMixin, TimestampMixin, UUIDPrimaryKeyMixin


class Collection(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Hierarchical folder tree for Knowledge Vault, Notes, and Attachments."""

    __tablename__ = "collections"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_collections_entity_registry",
        ),
        CheckConstraint("entity_type = 'collection'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(name)) > 0", name="name_nonempty"),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="no_self_parent"),
        Index("ix_collections_parent_active", "parent_id", postgresql_where=text("deleted_at IS NULL")),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="collection", server_default=text("'collection'")
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    icon: Mapped[str] = mapped_column(Text, nullable=False, default="Folder", server_default=text("'Folder'"))
    color: Mapped[str | None] = mapped_column(Text, nullable=True)
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("collections.id", ondelete="SET NULL"),
        nullable=True,
    )
    favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class Tag(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Normalized lowercase workspace tag taxonomy."""

    __tablename__ = "tags"
    __table_args__ = (
        CheckConstraint("char_length(trim(name)) > 0", name="name_nonempty"),
        CheckConstraint("name = lower(trim(name))", name="canonical_lowercase_name"),
        Index("uq_tags_canonical_name", text("lower(btrim(name))"), unique=True),
    )

    name: Mapped[str] = mapped_column(Text, nullable=False)
    color: Mapped[str | None] = mapped_column(Text, nullable=True)


class Resource(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Saved Knowledge Vault resource with conservative URL deduplication."""

    __tablename__ = "resources"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_resources_entity_registry",
        ),
        CheckConstraint("entity_type = 'resource'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(title)) > 0", name="title_nonempty"),
        CheckConstraint("url ~* '^https?://'", name="safe_http_url"),
        CheckConstraint("char_length(trim(normalized_url)) > 0", name="normalized_url_nonempty"),
        CheckConstraint(
            "content_type IN ('youtube','linkedin','github','article','blog','paper','course','documentation','website','pdf','image','other')",
            name="valid_content_type",
        ),
        CheckConstraint(
            "source_platform IN ('youtube','linkedin','github','arxiv','medium','substack','docs','local','web')",
            name="valid_source_platform",
        ),
        CheckConstraint(
            "priority IN ('urgent','high','medium','low','none')",
            name="valid_priority",
        ),
        CheckConstraint(
            "status IN ('unread','in_progress','completed','reference','archived')",
            name="valid_status",
        ),
        CheckConstraint(
            "estimated_minutes IS NULL OR estimated_minutes >= 0",
            name="nonnegative_estimate",
        ),
        Index(
            "uq_resources_active_normalized_url",
            "normalized_url",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_resources_active_updated_at",
            text("updated_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
        Index(
            "ix_resources_collection_active",
            "collection_id",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="resource", server_default=text("'resource'")
    )
    title: Mapped[str] = mapped_column(Text, nullable=False)
    url: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_url: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_platform: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    personal_notes: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    key_takeaways: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    reason_for_saving: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    collection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("collections.id", ondelete="SET NULL"),
        nullable=True,
    )
    priority: Mapped[str] = mapped_column(
        Text, nullable=False, default="medium", server_default=text("'medium'")
    )
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="unread", server_default=text("'unread'")
    )
    estimated_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    pinned: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class ResourceTag(Base):
    """Junction between Knowledge Vault resources and tags."""

    __tablename__ = "resource_tags"

    resource_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("resources.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )


class InboxItem(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Transient capture inbox item before optional conversion into a typed entity."""

    __tablename__ = "inbox_items"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_inbox_items_entity_registry",
        ),
        ForeignKeyConstraint(
            ["converted_entity_id", "converted_entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="SET NULL",
            name="fk_inbox_items_converted_entity",
        ),
        CheckConstraint("entity_type = 'inbox'", name="fixed_entity_type"),
        CheckConstraint("kind IN ('url', 'note', 'task_idea', 'file_ref', 'text')", name="valid_kind"),
        CheckConstraint("status IN ('unprocessed', 'processed')", name="valid_status"),
        CheckConstraint(
            "source_platform IS NULL OR source_platform IN ('youtube','linkedin','github','arxiv','medium','substack','docs','local','web')",
            name="valid_platform",
        ),
        CheckConstraint(
            "(converted_entity_id IS NULL AND converted_entity_type IS NULL) OR "
            "(converted_entity_id IS NOT NULL AND converted_entity_type IN ('resource', 'note', 'task'))",
            name="valid_converted_pair",
        ),
        Index(
            "ix_inbox_items_active_status",
            "status",
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="inbox", server_default=text("'inbox'")
    )
    kind: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    url: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_platform: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(
        Text, nullable=False, default="unprocessed", server_default=text("'unprocessed'")
    )
    attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("attachments.id", ondelete="SET NULL"),
        nullable=True,
    )
    converted_entity_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    converted_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
