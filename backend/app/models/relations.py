from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, UUIDPrimaryKeyMixin

VALID_RELATION_KINDS: tuple[str, ...] = (
    "cites",
    "documents",
    "explains",
    "linked_note",
    "supports",
    "studies",
    "uses",
    "references",
    "documented_by",
    "learns_from",
    "noted_in",
    "attached_file",
)
RELATION_KIND_SQL_LIST = ", ".join(f"'{k}'" for k in VALID_RELATION_KINDS)


class EntityRelation(UUIDPrimaryKeyMixin, Base):
    """Heterogeneous cross-module relationship graph edge backed by composite registry FKs."""

    __tablename__ = "entity_relations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["source_id", "source_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_entity_relations_source",
        ),
        ForeignKeyConstraint(
            ["target_id", "target_type"],
            ["workspace_entities.id", "workspace_entities.entity_type"],
            ondelete="CASCADE",
            name="fk_entity_relations_target",
        ),
        UniqueConstraint(
            "source_id",
            "source_type",
            "target_id",
            "target_type",
            "relation_kind",
            name="uq_entity_relations_edge",
        ),
        CheckConstraint(
            "NOT (source_id = target_id AND source_type = target_type)",
            name="no_self_relation",
        ),
        CheckConstraint(
            f"relation_kind IN ({RELATION_KIND_SQL_LIST})",
            name="valid_relation_kind",
        ),
        Index("ix_entity_relations_target", "target_id", "target_type"),
    )

    source_type: Mapped[str] = mapped_column(Text, nullable=False)
    source_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    target_type: Mapped[str] = mapped_column(Text, nullable=False)
    target_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    relation_kind: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
