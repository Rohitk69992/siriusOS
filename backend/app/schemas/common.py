from __future__ import annotations

from datetime import datetime
from typing import Any, Generic, Literal, TypeVar
import uuid

from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic.alias_generators import to_camel

from app.core.config import get_security_settings

T = TypeVar("T")


def _assert_max_json_depth(value: Any, *, max_depth: int, depth: int = 0) -> None:
    if depth > max_depth:
        raise ValueError(f"JSON payload nesting depth exceeds maximum allowed ({max_depth}).")
    if isinstance(value, dict):
        for item in value.values():
            _assert_max_json_depth(item, max_depth=max_depth, depth=depth + 1)
    elif isinstance(value, list):
        for item in value:
            _assert_max_json_depth(item, max_depth=max_depth, depth=depth + 1)


class CamelModel(BaseModel):
    """Base schema exposing camelCase JSON aligned with TypeScript domain models."""

    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        extra="forbid",
    )

    @model_validator(mode="before")
    @classmethod
    def _enforce_nesting_depth(cls, data: Any) -> Any:
        if isinstance(data, (dict, list)):
            max_depth = get_security_settings().max_json_nesting_depth
            _assert_max_json_depth(data, max_depth=max_depth)
        return data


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
