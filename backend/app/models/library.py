from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, SoftLifecycleMixin, UUIDPrimaryKeyMixin


class FileObject(UUIDPrimaryKeyMixin, Base):
    """Physical binary storage object metadata separated from logical Attachments for deduplication."""

    __tablename__ = "file_objects"
    __table_args__ = (
        UniqueConstraint("content_hash", "byte_size", name="uq_file_objects_hash_size"),
        CheckConstraint("char_length(content_hash) >= 16", name="valid_sha256_hash"),
        CheckConstraint("byte_size >= 0", name="nonnegative_byte_size"),
        CheckConstraint("char_length(trim(storage_key)) > 0", name="nonempty_storage_key"),
        CheckConstraint(
            "upload_status IN ('pending', 'ready', 'orphaned')",
            name="valid_upload_status",
        ),
    )

    storage_key: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    byte_size: Mapped[int] = mapped_column(BigInteger, nullable=False)
    mime_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="application/octet-stream", server_default=text("'application/octet-stream'")
    )
    upload_status: Mapped[str] = mapped_column(
        Text, nullable=False, default="ready", server_default=text("'ready'")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class Attachment(UUIDPrimaryKeyMixin, SoftLifecycleMixin, Base):
    """Logical Digital Library file entry preserving reading state and optional FileObject binding."""

    __tablename__ = "attachments"
    __table_args__ = (
        ForeignKeyConstraint(
            ["id", "entity_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_attachments_entity_registry",
        ),
        CheckConstraint("entity_type = 'attachment'", name="fixed_entity_type"),
        CheckConstraint("size_bytes >= 0", name="nonnegative_size_bytes"),
        CheckConstraint(
            "file_kind IN ('pdf','image','markdown','text','doc','presentation','spreadsheet','other')",
            name="valid_file_kind",
        ),
        CheckConstraint("last_read_page IS NULL OR last_read_page >= 1", name="positive_last_read_page"),
        CheckConstraint("total_pages IS NULL OR total_pages >= 1", name="positive_total_pages"),
        CheckConstraint(
            "last_read_page IS NULL OR total_pages IS NULL OR last_read_page <= total_pages",
            name="last_page_within_total",
        ),
        CheckConstraint(
            "reading_progress_pct IS NULL OR (reading_progress_pct >= 0 AND reading_progress_pct <= 100)",
            name="valid_reading_pct",
        ),
        Index("ix_attachments_content_hash", "content_hash"),
        Index(
            "ix_attachments_active_updated",
            text("updated_at DESC"),
            postgresql_where=text("deleted_at IS NULL"),
        ),
    )

    entity_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="attachment", server_default=text("'attachment'")
    )
    file_object_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("file_objects.id", ondelete="RESTRICT"),
        nullable=True,
    )
    name: Mapped[str] = mapped_column(Text, nullable=False)
    original_name: Mapped[str] = mapped_column(Text, nullable=False)
    mime_type: Mapped[str] = mapped_column(
        Text, nullable=False, default="application/octet-stream", server_default=text("'application/octet-stream'")
    )
    size_bytes: Mapped[int] = mapped_column(BigInteger, nullable=False)
    file_kind: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(Text, nullable=False)
    collection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("collections.id", ondelete="SET NULL"),
        nullable=True,
    )
    last_read_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    total_pages: Mapped[int | None] = mapped_column(Integer, nullable=True)
    reading_progress_pct: Mapped[Decimal | None] = mapped_column(Numeric(5, 2), nullable=True)
    extracted_text_snippet: Mapped[str | None] = mapped_column(Text, nullable=True)
    favorite: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default=text("false"))
    last_opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class AttachmentTag(Base):
    """Junction between Digital Library Attachments and Tags."""

    __tablename__ = "attachment_tags"

    attachment_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("attachments.id", ondelete="CASCADE"), primary_key=True
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True
    )
