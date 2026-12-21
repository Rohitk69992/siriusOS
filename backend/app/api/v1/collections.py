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
from app.domains import knowledge_service
from app.schemas.common import PaginatedResponse
from app.schemas.knowledge import (
    CollectionCreate,
    CollectionRead,
    CollectionTreeNode,
    CollectionUpdate,
    ResourceRead,
)

router = APIRouter(prefix="/collections", tags=["collections"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=PaginatedResponse[CollectionRead], response_model_by_alias=True)
def list_collections_endpoint(
    parent_id: uuid.UUID | None = Query(default=None, alias="parentId"),
    top_level_only: bool = Query(default=False, alias="topLevelOnly"),
    favorite: bool | None = Query(default=None),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[CollectionRead]:
    with transaction_scope(session_factory) as db:
        items, total = knowledge_service.list_collections(
            db,
            parent_id=parent_id,
            top_level_only=top_level_only,
            favorite=favorite,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[CollectionRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.get("/tree", response_model=list[CollectionTreeNode], response_model_by_alias=True)
def get_collection_tree_endpoint(
    include_archived: bool = Query(default=False, alias="includeArchived"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> list[CollectionTreeNode]:
    with transaction_scope(session_factory) as db:
        return knowledge_service.get_collection_tree(db, include_archived=include_archived)


@router.post(
    "",
    response_model=CollectionRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_collection_endpoint(
    payload: CollectionCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CollectionRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.create_collection(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/{collection_id}", response_model=CollectionRead, response_model_by_alias=True)
def get_collection_endpoint(
    collection_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CollectionRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.get_collection(db, collection_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{collection_id}",
    response_model=CollectionRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_collection_endpoint(
    collection_id: uuid.UUID,
    payload: CollectionUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CollectionRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.update_collection(
            db,
            collection_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{collection_id}",
    response_model=CollectionRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_collection_endpoint(
    collection_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CollectionRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.soft_delete_collection(
            db,
            collection_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get(
    "/{collection_id}/resources",
    response_model=PaginatedResponse[ResourceRead],
    response_model_by_alias=True,
)
def list_collection_resources_endpoint(
    collection_id: uuid.UUID,
    include_descendants: bool = Query(default=False, alias="includeDescendants"),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    sort_by: str = Query(default="updatedAt", alias="sortBy"),
    sort_dir: str = Query(default="desc", alias="sortDir", pattern="^(asc|desc)$"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[ResourceRead]:
    with transaction_scope(session_factory) as db:
        items, total = knowledge_service.list_resources(
            db,
            collection_id=str(collection_id),
            include_descendants=include_descendants,
            include_archived=include_archived,
            sort_by=sort_by,
            sort_dir=sort_dir,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[ResourceRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )
