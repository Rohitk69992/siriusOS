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
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, SoftLifecycleMixin, TimestampMixin, UUIDPrimaryKeyMixin

VALID_PROPERTY_TYPES = (
    "'text','long_text','number','date','checkbox','select','multi_select','url','status','relation','file'"
)


class CustomDatabase(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Owner-defined structured database container (metadata-driven, no dynamic DDL tables)."""

    __tablename__ = "custom_databases"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_custom_databases_entity_registry",
        ),
        CheckConstraint("entity_type = 'database'", name="fixed_entity_type"),
        CheckConstraint("char_length(trim(name)) > 0", name="name_nonempty"),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="database", server_default=text("'database'")
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False, default="", server_default=text("''"))
    icon: Mapped[str] = mapped_column(Text, nullable=False, default="Table2", server_default=text("'Table2'"))
    favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))


class CustomDatabaseProperty(UUIDPrimaryKeyMixin, Base):
    """Schema column definition preserving string template keys (`p-title`, `col-name`, or UUIDs)."""

    __tablename__ = "custom_database_properties"
    __table_args__ = (
        UniqueConstraint("database_id", "property_key", name="uq_db_prop_key"),
        UniqueConstraint("id", "database_id", name="uq_db_prop_id_db"),
        CheckConstraint("char_length(trim(property_key)) > 0", name="prop_key_nonempty"),
        CheckConstraint("char_length(trim(name)) > 0", name="name_nonempty"),
        CheckConstraint(f"property_type IN ({VALID_PROPERTY_TYPES})", name="valid_property_type"),
        CheckConstraint(
            "relation_target IS NULL OR relation_target IN ('resources', 'notes', 'tasks', 'projects')",
            name="valid_relation_target",
        ),
        CheckConstraint("width_px IS NULL OR width_px > 0", name="positive_width"),
        Index("ix_custom_database_properties_db_order", "database_id", "sort_order"),
    )

    database_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("custom_databases.id", ondelete="CASCADE"), nullable=False
    )
    property_key: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    property_type: Mapped[str] = mapped_column(Text, nullable=False)
    options_json: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    relation_target: Mapped[str | None] = mapped_column(Text, nullable=True)
    width_px: Mapped[int | None] = mapped_column(Integer, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class CustomDatabaseView(UUIDPrimaryKeyMixin, Base):
    """Saved Table/Gallery/Board view layout for a Custom Database."""

    __tablename__ = "custom_database_views"
    __table_args__ = (
        UniqueConstraint("database_id", "view_key", name="uq_db_view_key"),
        CheckConstraint("char_length(trim(view_key)) > 0", name="view_key_nonempty"),
        CheckConstraint("char_length(trim(name)) > 0", name="name_nonempty"),
        CheckConstraint("view_type IN ('table', 'gallery', 'board')", name="valid_view_type"),
        CheckConstraint("sort_dir IS NULL OR sort_dir IN ('asc', 'desc')", name="valid_sort_dir"),
        Index("ix_custom_database_views_db_order", "database_id", "sort_order"),
    )

    database_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("custom_databases.id", ondelete="CASCADE"), nullable=False
    )
    view_key: Mapped[str] = mapped_column(Text, nullable=False)
    name: Mapped[str] = mapped_column(Text, nullable=False)
    view_type: Mapped[str] = mapped_column(Text, nullable=False)
    group_by_property_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_by_property_key: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_dir: Mapped[str | None] = mapped_column(Text, nullable=True)
    filter_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))


class CustomDatabaseRecord(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single row belonging to a Custom Database."""

    __tablename__ = "custom_database_records"
    __table_args__ = (
        UniqueConstraint("id", "database_id", name="uq_db_record_id_db"),
        CheckConstraint("version >= 1", name="valid_version"),
        Index("ix_custom_database_records_db_order", "database_id", "sort_order"),
    )

    database_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("custom_databases.id", ondelete="CASCADE"), nullable=False
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default=text("0"))
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1, server_default=text("1"))


class CustomDatabaseRecordValue(UUIDPrimaryKeyMixin, Base):
    """
    Hybrid typed cell value scoped strictly to (record_id, database_id) and (property_id, database_id).
    A DB trigger further guarantees populated slot(s) match declared property_type.
    """

    __tablename__ = "custom_database_record_values"
    __table_args__ = (
        UniqueConstraint("record_id", "property_id", name="uq_db_cell_record_property"),
        ForeignKeyConstraint(
            ["record_id", "database_id"],
            ["custom_database_records.id", "custom_database_records.database_id"],
            ondelete="CASCADE",
            name="fk_cell_record_same_db",
        ),
        ForeignKeyConstraint(
            ["property_id", "database_id"],
            ["custom_database_properties.id", "custom_database_properties.database_id"],
            ondelete="CASCADE",
            name="fk_cell_property_same_db",
        ),
        ForeignKeyConstraint(
            ["value_relation_entity_id", "value_relation_entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="SET NULL",
            name="fk_cell_relation_entity",
        ),
        CheckConstraint(
            "(value_relation_entity_id IS NULL AND value_relation_entity_type IS NULL) OR "
            "(value_relation_entity_id IS NOT NULL AND value_relation_entity_type IN ('resource','note','task','project'))",
            name="valid_relation_pair",
        ),
        Index("ix_db_values_property", "property_id"),
    )

    database_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    property_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)

    value_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_number: Mapped[Decimal | None] = mapped_column(Numeric, nullable=True)
    value_boolean: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    value_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    value_json: Mapped[Any | None] = mapped_column(JSONB(none_as_null=True), nullable=True)
    value_relation_entity_type: Mapped[str | None] = mapped_column(Text, nullable=True)
    value_relation_entity_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    value_attachment_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("attachments.id", ondelete="SET NULL"), nullable=True
    )
