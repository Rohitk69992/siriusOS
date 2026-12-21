from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

VALID_ENTITY_TYPES: tuple[str, ...] = (
    "resource",
    "note",
    "task",
    "project",
    "collection",
    "attachment",
    "learning_track",
    "learning_topic",
    "goal",
    "database",
    "calendar_event",
    "inbox",
)
ENTITY_TYPE_SQL_LIST = ", ".join(f"'{t}'" for t in VALID_ENTITY_TYPES)


class WorkspaceEntity(UUIDPrimaryKeyMixin, Base):
    """Canonical type-tagged UUID registry enabling FK enforcement for polymorphic links."""

    __tablename__ = "workspace_entities"
    __table_args__ = (
        UniqueConstraint("id", "entity_type", name="uq_workspace_entities_id_type"),
        CheckConstraint(f"entity_type IN ({ENTITY_TYPE_SQL_LIST})", name="valid_entity_type"),
    )

    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class WorkspacePreferences(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Singleton personal configuration row synchronized with frontend WorkspacePreferences."""

    __tablename__ = "workspace_preferences"
    __table_args__ = (
        CheckConstraint("singleton_key = true", name="single_preferences_only"),
        CheckConstraint("theme IN ('dark', 'light', 'system')", name="valid_theme"),
        CheckConstraint("density IN ('compact', 'default', 'comfortable')", name="valid_density"),
        CheckConstraint("text_scale IN ('sm', 'md', 'lg')", name="valid_text_scale"),
        CheckConstraint("motion_preference IN ('full', 'reduced', 'off')", name="valid_motion"),
        CheckConstraint("sidebar_width BETWEEN 180 AND 480", name="valid_sidebar_width"),
        CheckConstraint("utility_rail_width BETWEEN 240 AND 520", name="valid_utility_rail_width"),
        CheckConstraint(
            "default_resource_view IN ('list', 'table', 'gallery', 'kanban')",
            name="valid_resource_view",
        ),
        CheckConstraint(
            "date_format IN ('YYYY-MM-DD', 'DD MMM YYYY', 'MMM D, YYYY')",
            name="valid_date_format",
        ),
        CheckConstraint("schema_version >= 1", name="valid_schema_version"),
        CheckConstraint("version >= 1", name="valid_version"),
    )

    singleton_key: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        unique=True,
        default=True,
        server_default=text("true"),
    )
    owner_name: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    theme: Mapped[str] = mapped_column(Text, nullable=False, default="dark", server_default=text("'dark'"))
    density: Mapped[str] = mapped_column(Text, nullable=False, default="default", server_default=text("'default'"))
    text_scale: Mapped[str] = mapped_column(Text, nullable=False, default="md", server_default=text("'md'"))
    reduced_motion: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    motion_preference: Mapped[str] = mapped_column(
        Text, nullable=False, default="full", server_default=text("'full'")
    )
    ambient_effects: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    interactive_3d: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=text("true")
    )
    performance_mode: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    sidebar_collapsed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    sidebar_compact: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    sidebar_width: Mapped[int] = mapped_column(
        Integer, nullable=False, default=236, server_default=text("236")
    )
    utility_rail_collapsed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    utility_rail_width: Mapped[int] = mapped_column(
        Integer, nullable=False, default=312, server_default=text("312")
    )
    default_resource_view: Mapped[str] = mapped_column(
        Text, nullable=False, default="list", server_default=text("'list'")
    )
    default_collection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("collections.id", ondelete="SET NULL"),
        nullable=True,
    )
    timezone: Mapped[str] = mapped_column(
        Text, nullable=False, default="Asia/Kolkata", server_default=text("'Asia/Kolkata'")
    )
    date_format: Mapped[str] = mapped_column(
        Text, nullable=False, default="DD MMM YYYY", server_default=text("'DD MMM YYYY'")
    )
    quick_scratchpad: Mapped[str] = mapped_column(
        Text, nullable=False, default="", server_default=text("''")
    )
    quick_scratchpad_updated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    collapsed_sidebar_groups: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    dashboard_widgets: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    utility_rail_widgets: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, server_default=text("'[]'::jsonb")
    )
    shortcuts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    revision_intervals_days: Mapped[list[int]] = mapped_column(
        ARRAY(Integer),
        nullable=False,
        default=lambda: [1, 3, 7, 14, 30],
        server_default=text("ARRAY[1, 3, 7, 14, 30]::integer[]"),
    )
    schema_version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=2, server_default=text("2")
    )
    version: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default=text("1")
    )


class PinnedItem(UUIDPrimaryKeyMixin, Base):
    """Owner-curated pinned items shown in Sidebar and Utility Rail."""

    __tablename__ = "pinned_items"
    __table_args__ = (
        UniqueConstraint("entity_type", "entity_id", name="uq_pinned_items_entity"),
        ForeignKeyConstraint(
            ["entity_id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_pinned_items_entity_registry",
        ),
        Index("ix_pinned_items_sort_order", "sort_order"),
    )

    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ReviewReflection(UUIDPrimaryKeyMixin, Base):
    """Weekly/monthly written owner reflections keyed by period_key (e.g. '2026-12-W')."""

    __tablename__ = "review_reflections"
    __table_args__ = (
        CheckConstraint("char_length(trim(period_key)) > 0", name="period_key_nonempty"),
        CheckConstraint("period_type IN ('weekly', 'monthly')", name="valid_period_type"),
    )

    period_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    period_type: Mapped[str] = mapped_column(Text, nullable=False)
    observations: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    next_priorities: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class SavedCustomView(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Saved filtered/sorted views for Knowledge Vault and Tasks modules."""

    __tablename__ = "saved_custom_views"
    __table_args__ = (
        CheckConstraint("module IN ('resources', 'tasks')", name="valid_view_module"),
        CheckConstraint("char_length(trim(name)) > 0", name="view_name_nonempty"),
        CheckConstraint("sort_dir IS NULL OR sort_dir IN ('asc', 'desc')", name="valid_sort_dir"),
    )

    module: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    filters: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    sort_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_dir: Mapped[str | None] = mapped_column(Text, nullable=True)
    view_mode: Mapped[str | None] = mapped_column(Text, nullable=True)


class ActivityRecord(UUIDPrimaryKeyMixin, Base):
    """Chronological workspace activity log (entity_id is TEXT to allow bulk tokens like 'import')."""

    __tablename__ = "activity_records"
    __table_args__ = (
        CheckConstraint(f"entity_type IN ({ENTITY_TYPE_SQL_LIST})", name="valid_activity_entity_type"),
        Index("ix_activity_records_occurred_at_desc", text("occurred_at DESC")),
    )

    action: Mapped[str] = mapped_column(Text, nullable=False)
    entity_type: Mapped[str] = mapped_column(Text, nullable=False)
    entity_id: Mapped[str] = mapped_column(Text, nullable=False)
    entity_title: Mapped[str] = mapped_column(Text, nullable=False)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WorkspaceImportLog(UUIDPrimaryKeyMixin, Base):
    """Audit log foundation for future CSV, Markdown, JSON, and ZIP import operations."""

    __tablename__ = "workspace_import_logs"
    __table_args__ = (
        CheckConstraint(
            "source_format IN ('url_list', 'csv', 'bookmark_html', 'markdown', 'json', 'zip_backup')",
            name="valid_import_format",
        ),
        CheckConstraint("imported_count >= 0 AND skipped_count >= 0", name="nonnegative_counts"),
    )

    source_format: Mapped[str] = mapped_column(Text, nullable=False)
    source_name: Mapped[str | None] = mapped_column(Text, nullable=True)
    imported_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    skipped_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    imported_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class WorkspaceBackupMetadata(UUIDPrimaryKeyMixin, Base):
    """Audit metadata tracking future ZIP backup exports and restore operations."""

    __tablename__ = "workspace_backup_metadata"
    __table_args__ = (
        CheckConstraint("operation IN ('export', 'restore_replace', 'restore_merge')", name="valid_operation"),
        CheckConstraint("format_version >= 1 AND schema_version >= 1", name="positive_versions"),
        CheckConstraint("file_count >= 0", name="nonnegative_files"),
    )

    operation: Mapped[str] = mapped_column(Text, nullable=False)
    format_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))
    schema_version: Mapped[int] = mapped_column(Integer, nullable=False, default=2, server_default=text("2"))
    record_counts: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    file_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ApiIdempotencyKey(UUIDPrimaryKeyMixin, Base):
    """Persisted replay-safe API idempotency records scoped by operation and request digest."""

    __tablename__ = "api_idempotency_keys"
    __table_args__ = (
        UniqueConstraint("scope_key", "idempotency_key", name="uq_api_idempotency_scope_key"),
        CheckConstraint("char_length(trim(scope_key)) > 0", name="scope_key_nonempty"),
        CheckConstraint(
            "char_length(trim(idempotency_key)) BETWEEN 1 AND 255",
            name="idempotency_key_len",
        ),
        CheckConstraint("char_length(request_hash) = 64", name="valid_request_hash_len"),
        CheckConstraint("response_status BETWEEN 200 AND 299", name="valid_response_status"),
        CheckConstraint("expires_at > created_at", name="expires_after_created"),
        Index("ix_api_idempotency_keys_expires_at", "expires_at"),
    )

    scope_key: Mapped[str] = mapped_column(Text, nullable=False)
    idempotency_key: Mapped[str] = mapped_column(Text, nullable=False)
    request_hash: Mapped[str] = mapped_column(Text, nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_body: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
