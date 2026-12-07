from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar
import uuid

from pydantic import BaseModel, ConfigDict, Field
from pydantic.alias_generators import to_camel

T = TypeVar("T")


class CamelModel(BaseModel):
    """Base schema exposing camelCase JSON aligned with TypeScript domain models."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )


class CamelResponseModel(BaseModel):
    """Response serializer allowing extra derived attributes to serialize cleanly in camelCase."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
    )


class PaginatedResponse(CamelResponseModel, Generic[T]):
    items: list[T]
    total: int
    limit: int
    offset: int
    has_more: bool


class SoftDeleteResponse(CamelResponseModel):
    id: uuid.UUID
    entity_type: str
    deleted: bool = True
    deleted_at: datetime


class HardDeleteResponse(CamelResponseModel):
    id: uuid.UUID
    deleted: bool = True


class EntityRefDto(CamelModel):
    type: Literal[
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
    ]
    id: uuid.UUID


class ErrorDetailSchema(CamelResponseModel):
    type: str
    title: str
    status: int
    detail: str
    code: str
    request_id: str | None = None
    errors: list[dict[str, Any]] | None = None
