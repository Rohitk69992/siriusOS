from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import (
    PaginationParams,
    PreBodyGuardedRoute,
    format_etag,
    get_if_match_version,
    get_pagination_params,
    get_session_factory_dep,
    require_api_mutation,
)
from app.database.session import transaction_scope
from app.domains import notes_service
from app.schemas.common import CamelModel, PaginatedResponse
from app.schemas.notes_library import (
    NoteCreate,
    NoteRead,
    NoteRevisionCreate,
    NoteRevisionRead,
    NoteSummaryRead,
    NoteTreeNode,
    NoteUpdate,
)

router = APIRouter(prefix="/notes", tags=["notes"], route_class=PreBodyGuardedRoute)


class NoteRestoreBody(CamelModel):
    expected_version: int | None = None


@router.get("", response_model=PaginatedResponse[NoteSummaryRead], response_model_by_alias=True)
def list_notes_endpoint(
    search: str | None = Query(default=None, max_length=200),
    collection_id: uuid.UUID | None = Query(default=None, alias="collectionId"),
    parent_id: uuid.UUID | None = Query(default=None, alias="parentId"),
    top_level_only: bool = Query(default=False, alias="topLevelOnly"),
    tag_id: uuid.UUID | None = Query(default=None, alias="tagId"),
    favorite: bool | None = Query(default=None),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[NoteSummaryRead]:
    with transaction_scope(session_factory) as db:
        items, total = notes_service.list_notes(
            db,
            search=search,
            collection_id=collection_id,
            parent_id=parent_id,
            top_level_only=top_level_only,
            tag_id=tag_id,
            favorite=favorite,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[NoteSummaryRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.get("/tree", response_model=list[NoteTreeNode], response_model_by_alias=True)
def get_note_tree_endpoint(
    include_archived: bool = Query(default=False, alias="includeArchived"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> list[NoteTreeNode]:
    with transaction_scope(session_factory) as db:
        return notes_service.get_note_tree(db, include_archived=include_archived)


@router.post(
    "",
    response_model=NoteRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_note_endpoint(
    payload: NoteCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> NoteRead:
    with transaction_scope(session_factory) as db:
        item = notes_service.create_note(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/{note_id}", response_model=NoteRead, response_model_by_alias=True)
def get_note_endpoint(
    note_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> NoteRead:
    with transaction_scope(session_factory) as db:
        item = notes_service.get_note(db, note_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{note_id}",
    response_model=NoteRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_note_endpoint(
    note_id: uuid.UUID,
    payload: NoteUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> NoteRead:
    with transaction_scope(session_factory) as db:
        item = notes_service.update_note(
            db,
            note_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.post(
    "/{note_id}/duplicate",
    response_model=NoteRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def duplicate_note_endpoint(
    note_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> NoteRead:
    with transaction_scope(session_factory) as db:
        item = notes_service.duplicate_note(db, note_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{note_id}",
    response_model=NoteRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_note_endpoint(
    note_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> NoteRead:
    with transaction_scope(session_factory) as db:
        item = notes_service.soft_delete_note(
            db,
            note_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get(
    "/{note_id}/revisions",
    response_model=PaginatedResponse[NoteRevisionRead],
    response_model_by_alias=True,
)
def list_note_revisions_endpoint(
    note_id: uuid.UUID,
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[NoteRevisionRead]:
    with transaction_scope(session_factory) as db:
        items, total = notes_service.list_note_revisions(
            db,
            note_id,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[NoteRevisionRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "/{note_id}/revisions",
    response_model=NoteRevisionRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_note_revision_endpoint(
    note_id: uuid.UUID,
    payload: NoteRevisionCreate,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> NoteRevisionRead:
    with transaction_scope(session_factory) as db:
        return notes_service.create_note_revision(
            db,
            note_id,
            payload,
            if_match_version=if_match_version,
        )


@router.post(
    "/{note_id}/revisions/{revision_id}/restore",
    response_model=NoteRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def restore_note_revision_endpoint(
    note_id: uuid.UUID,
    revision_id: uuid.UUID,
    response: Response,
    payload: NoteRestoreBody | None = None,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> NoteRead:
    with transaction_scope(session_factory) as db:
        item = notes_service.restore_note_revision(
            db,
            note_id,
            revision_id,
            expected_version=payload.expected_version if payload else None,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
