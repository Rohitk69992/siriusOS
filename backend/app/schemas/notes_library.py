from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
import uuid

from pydantic import Field

from app.schemas.common import CamelModel, CamelResponseModel

FileKindLiteral = Literal[
    "pdf",
    "image",
    "markdown",
    "text",
    "doc",
    "presentation",
    "spreadsheet",
    "other",
]
RelationKindLiteral = Literal[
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
]
GraphEntityTypeLiteral = Literal[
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


# --- Notes & Revisions ---
class NoteRevisionRead(CamelResponseModel):
    id: uuid.UUID
    note_id: uuid.UUID
    timestamp: datetime
    summary: str
    title: str
    content_html: str
    content_json: dict[str, Any] | list[Any] | None = None


class NoteCreate(CamelModel):
    title: str = Field(default="Untitled note", max_length=400)
    content_html: str = Field(default="<p></p>", max_length=500_000)
    content_json: dict[str, Any] | list[Any] | None = None
    parent_id: uuid.UUID | None = None
    sort_order: int = Field(default=0, ge=0, le=1_000_000)
    icon: str | None = Field(default=None, max_length=64)
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    linked_note_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    linked_resource_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    linked_project_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    linked_topic_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    attachment_ids: list[uuid.UUID] = Field(default_factory=list, max_length=200)
    favorite: bool = False
    pinned: bool = False


class NoteUpdate(CamelModel):
    title: str | None = Field(default=None, max_length=400)
    content_html: str | None = Field(default=None, max_length=500_000)
    content_json: dict[str, Any] | list[Any] | None = None
    parent_id: uuid.UUID | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1_000_000)
    icon: str | None = Field(default=None, max_length=64)
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    linked_note_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    linked_resource_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    linked_project_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    linked_topic_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    attachment_ids: list[uuid.UUID] | None = Field(default=None, max_length=200)
    favorite: bool | None = None
    pinned: bool | None = None
    last_opened_at: datetime | None = None
    archived_at: datetime | None = None
    record_revision: bool = False
    revision_summary: str | None = Field(default=None, max_length=200)
    expected_version: int | None = Field(default=None, ge=1)


class NoteRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    content_html: str
    content_json: dict[str, Any] | list[Any] | None = None
    plain_text: str
    parent_id: uuid.UUID | None = None
    sort_order: int
    icon: str | None = None
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID]
    linked_note_ids: list[uuid.UUID]
    linked_resource_ids: list[uuid.UUID]
    linked_project_ids: list[uuid.UUID]
    linked_topic_ids: list[uuid.UUID]
    attachment_ids: list[uuid.UUID]
    revisions: list[NoteRevisionRead]
    favorite: bool
    pinned: bool
    last_opened_at: datetime | None = None
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class NoteSummaryRead(CamelResponseModel):
    id: uuid.UUID
    title: str
    plain_text: str
    parent_id: uuid.UUID | None = None
    sort_order: int
    icon: str | None = None
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID]
    favorite: bool
    pinned: bool
    last_opened_at: datetime | None = None
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class NoteTreeNode(NoteSummaryRead):
    children: list[NoteTreeNode] = []


class NoteRevisionCreate(CamelModel):
    summary: str = Field(default="Manual snapshot", min_length=1, max_length=200)
    expected_version: int | None = Field(default=None, ge=1)


# --- Knowledge Graph & Backlinks ---
class GraphNodeRead(CamelResponseModel):
    key: str
    id: uuid.UUID
    entity_type: GraphEntityTypeLiteral
    title: str
    subtitle: str | None = None
    degree: int = 0


class GraphEdgeRead(CamelResponseModel):
    id: uuid.UUID | None = None
    source_key: str
    target_key: str
    source_id: uuid.UUID
    source_type: GraphEntityTypeLiteral
    target_id: uuid.UUID
    target_type: GraphEntityTypeLiteral
    relation_kind: str
    label: str
    deletable: bool = True


class KnowledgeGraphResponse(CamelResponseModel):
    nodes: list[GraphNodeRead]
    edges: list[GraphEdgeRead]
    total_nodes: int
    total_edges: int
    truncated: bool = False


class BacklinkItemRead(CamelResponseModel):
    relation_id: uuid.UUID | None = None
    source_id: uuid.UUID
    source_type: GraphEntityTypeLiteral
    source_title: str
    relation_label: str
    updated_at: datetime | None = None


class BacklinksResponse(CamelResponseModel):
    target_id: uuid.UUID
    target_type: GraphEntityTypeLiteral
    items: list[BacklinkItemRead]


class RelationCreateRequest(CamelModel):
    source_id: uuid.UUID
    source_type: GraphEntityTypeLiteral
    target_id: uuid.UUID
    target_type: GraphEntityTypeLiteral
    relation_kind: RelationKindLiteral


class RelationRead(CamelResponseModel):
    id: uuid.UUID | None = None
    source_id: uuid.UUID
    source_type: GraphEntityTypeLiteral
    target_id: uuid.UUID
    target_type: GraphEntityTypeLiteral
    relation_kind: str
    created_at: datetime


# --- Digital Library Metadata (No Unbacked Binaries) ---
class AttachmentMetadataUpdate(CamelModel):
    name: str | None = Field(default=None, min_length=1, max_length=300)
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID] | None = Field(default=None, max_length=100)
    last_read_page: int | None = Field(default=None, ge=1, le=50_000)
    total_pages: int | None = Field(default=None, ge=1, le=50_000)
    reading_progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    favorite: bool | None = None
    last_opened_at: datetime | None = None
    archived_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class AttachmentReadingProgressUpdate(CamelModel):
    last_read_page: int = Field(ge=1, le=50_000)
    total_pages: int | None = Field(default=None, ge=1, le=50_000)
    reading_progress_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    last_opened_at: datetime | None = None
    expected_version: int | None = Field(default=None, ge=1)


class AttachmentRead(CamelResponseModel):
    id: uuid.UUID
    file_object_id: uuid.UUID | None = None
    name: str
    original_name: str
    mime_type: str
    size_bytes: int
    file_kind: FileKindLiteral
    content_hash: str
    collection_id: uuid.UUID | None = None
    tag_ids: list[uuid.UUID]
    last_read_page: int | None = None
    total_pages: int | None = None
    reading_progress_pct: float | None = None
    extracted_text_snippet: str | None = None
    favorite: bool
    last_opened_at: datetime | None = None
    integrity_status: str | None = None
    verified_page_count: int | None = None
    version: int
    archived_at: datetime | None = None
    deleted_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class AttachmentStatsResponse(CamelResponseModel):
    total_active_files: int
    total_archived_files: int
    total_trashed_files: int
    total_size_bytes: int
    counts_by_kind: dict[str, int]
    binary_storage_status: str = "private_local"


class StorageUsageResponse(CamelResponseModel):
    active_attachments: int
    archived_attachments: int
    trashed_attachments: int
    physical_objects: int
    physical_bytes: int
    published_bytes: int
    logical_attachments: int
    logical_bytes: int
    orphaned_bytes: int
    reserved_bytes: int
    staging_bytes: int
    quarantine_bytes: int
    quarantined_objects: int
    missing_objects: int
    corrupted_objects: int
    pending_objects: int
    pending_deletion_objects: int
    deduplication_savings_bytes: int
    quota_bytes: int
    available_quota_bytes: int
    disk_total_bytes: int
    disk_free_bytes: int


class StorageVerifyRequest(CamelModel):
    attachment_id: uuid.UUID | None = None
    file_object_id: uuid.UUID | None = None
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class StorageVerifyDetail(CamelResponseModel):
    file_object_id: str
    storage_key: str
    status: str


class StorageVerifyResponse(CamelResponseModel):
    checked: int
    verified: int
    missing: int
    corrupted: int
    details: list[StorageVerifyDetail]
