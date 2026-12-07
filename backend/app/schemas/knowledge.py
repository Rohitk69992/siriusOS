from __future__ import annotations

from datetime import datetime
from typing import Literal
import uuid

from pydantic import Field

from app.schemas.common import CamelModel, CamelResponseModel

PriorityLiteral = Literal["urgent", "high", "medium", "low", "none"]
ResourceContentTypeLiteral = Literal[
    "youtube",
    "linkedin",
    "github",
    "article",
    "blog",
    "paper",
    "course",
    "documentation",
    "website",
    "pdf",
    "image",
    "other",
]
SourcePlatformLiteral = Literal[
    "youtube",
    "linkedin",
    "github",
    "arxiv",
    "medium",
    "substack",
    "docs",
    "local",
    "web",
]
ResourceStatusLiteral = Literal["unread", "in_progress", "completed", "reference", "archived"]
InboxKindLiteral = Literal["url", "note", "task_idea", "file_ref", "text"]
InboxStatusLiteral = Literal["unprocessed", "processed"]


# --- Collections ---
class CollectionCreate(CamelModel):
    name: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)
    icon: str = Field(default="Folder", min_length=1, max_length=64)
    color: str | None = Field(default=None, max_length=64)
    parent_id: uuid.UUID | None = None
    favorite: bool = False
    sort_order: int = Field(default=0, ge=0, le=1_000_000)


class CollectionUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    icon: str | None = Field(default=None, min_length=1, max_length=64)
    color: str | None = Field(default=None, max_length=64)
    parent_id: uuid.UUID | None = None
    favorite: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class CollectionRead(CamelResponseModel):
    id: uuid.UUID
    name: str
    description: str
    icon: str
    color: str | None = None
    parent_id: uuid.UUID | None = None
    favorite: bool
    sort_order: int
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class CollectionTreeNode(CollectionRead):
    children: list[CollectionTreeNode] = []


# --- Tags ---
class TagCreate(CamelModel):
    name: str = Field(min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=64)


class TagUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    color: str | None = Field(default=None, max_length=64)


class TagRead(CamelResponseModel):
    id: uuid.UUID
    name: str
    color: str | None = None
    resource_count: int = 0
    note_count: int = 0
    task_count: int = 0
    attachment_count: int = 0
    created_at: datetime
    updated_at: datetime


# --- Resources ---
class ResourceCreate(CamelModel):
    title: str | None = Field(default=None, max_length=400)
    url: str = Field(min_length=1, max_length=2048)
    content_type: ResourceContentTypeLiteral | None = None
    source_platform: SourcePlatformLiteral | None = None
    description: str = Field(default="", max_length=20_000)
    personal_notes: str = Field(default="", max_length=100_000)
    key_takeaways: str = Field(default="", max_length=100_000)
    reason_for_saving: str = Field(default="", max_length=10_000)
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    priority: PriorityLiteral = "medium"
    status: ResourceStatusLiteral = "unread"
    estimated_minutes: int | None = Field(default=None, ge=0, le=100_000)
    favorite: bool = False
    pinned: bool = False
    related_note_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    related_task_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    related_project_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    related_topic_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    attachment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)


class ResourceUpdate(CamelModel):
    title: str | None = Field(default=None, min_length=1, max_length=400)
    url: str | None = Field(default=None, min_length=1, max_length=2048)
    content_type: ResourceContentTypeLiteral | None = None
    source_platform: SourcePlatformLiteral | None = None
    description: str | None = Field(default=None, max_length=20_000)
    personal_notes: str | None = Field(default=None, max_length=100_000)
    key_takeaways: str | None = Field(default=None, max_length=100_000)
    reason_for_saving: str | None = Field(default=None, max_length=10_000)
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    priority: PriorityLiteral | None = None
    status: ResourceStatusLiteral | None = None
    estimated_minutes: int | None = Field(default=None, ge=0, le=100_000)
    last_opened_at: datetime | None = None
    favorite: bool | None = None
    pinned: bool | None = None
    related_note_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    related_task_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    related_project_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    related_topic_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    attachment_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class ResourceRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    url: str
    normalized_url: str
    content_type: ResourceContentTypeLiteral
    source_platform: SourcePlatformLiteral
    description: str
    personal_notes: str
    key_takeaways: str
    reason_for_saving: str
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID]
    priority: PriorityLiteral
    status: ResourceStatusLiteral
    estimated_minutes: int | None = None
    last_opened_at: datetime | None = None
    favorite: bool
    pinned: bool
    related_note_ids: list[uuid.UUID]
    related_task_ids: list[uuid.UUID]
    related_project_ids: list[uuid.UUID]
    related_topic_ids: list[uuid.UUID]
    attachment_ids: list[uuid.UUID]
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class ResourceClassifyRequest(CamelModel):
    url: str = Field(min_length=1, max_length=2048)


class ResourceClassifyResponse(CamelResponseModel):
    valid: bool
    url: str | None = None
    normalized_url: str | None = None
    source_platform: SourcePlatformLiteral | None = None
    content_type: ResourceContentTypeLiteral | None = None
    suggested_title: str | None = None
    duplicate_existing_id: uuid.UUID | None = None
    duplicate_existing_title: str | None = None
    error: str | None = None


class ResourceBulkRequest(CamelModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    action: Literal[
        "archive",
        "unarchive",
        "soft_delete",
        "move_collection",
        "set_status",
        "add_tags",
        "remove_tags",
    ]
    collection_id: uuid.UUID | None = None
    status: ResourceStatusLiteral | None = None
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)


class ResourceBulkResponse(CamelResponseModel):
    action: str
    affected_count: int


# --- Inbox ---
class InboxConvertedRef(CamelResponseModel):
    type: Literal["resource", "note", "task"]
    id: uuid.UUID


class InboxCreate(CamelModel):
    kind: InboxKindLiteral = "text"
    title: str = Field(default="", max_length=400)
    content: str = Field(default="", max_length=100_000)
    url: str | None = Field(default=None, max_length=2048)
    source_platform: SourcePlatformLiteral | None = None
    attachment_id: uuid.UUID | None = None


class InboxUpdate(CamelModel):
    kind: InboxKindLiteral | None = None
    title: str | None = Field(default=None, max_length=400)
    content: str | None = Field(default=None, max_length=100_000)
    url: str | None = Field(default=None, max_length=2048)
    source_platform: SourcePlatformLiteral | None = None
    status: InboxStatusLiteral | None = None
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class InboxRead(CamelResponseModel):
    id: uuid.UUID
    kind: InboxKindLiteral
    title: str
    content: str
    url: str | None = None
    source_platform: SourcePlatformLiteral | None = None
    status: InboxStatusLiteral
    attachment_id: uuid.UUID | None = None
    converted_to: InboxConvertedRef | None = None
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class InboxConvertRequest(CamelModel):
    target_type: Literal["resource", "note", "task"]
    collection_id: uuid.UUID | None = None
    title: str | None = Field(default=None, max_length=400)
    url: str | None = Field(default=None, max_length=2048)
    priority: PriorityLiteral = "medium"
    due_date: str | None = None
    scheduled_date: str | None = None
    project_id: uuid.UUID | None = None


class InboxConvertResponse(CamelResponseModel):
    inbox_item: InboxRead
    converted_type: Literal["resource", "note", "task"]
    converted_id: uuid.UUID


class InboxBulkRequest(CamelModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=200)
    action: Literal["archive", "unarchive", "soft_delete", "mark_processed"]
