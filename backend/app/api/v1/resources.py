from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import (
    PaginationParams,
    PreBodyGuardedRoute,
    format_etag,
    get_idempotency_key,
    get_if_match_version,
    get_pagination_params,
    get_session_factory_dep,
    get_settings_dep,
    require_api_mutation,
)
from app.core.config import AppSecuritySettings
from app.database.session import transaction_scope
from app.domains import knowledge_service
from app.schemas.common import PaginatedResponse
from app.schemas.knowledge import (
    ResourceBulkRequest,
    ResourceBulkResponse,
    ResourceClassifyRequest,
    ResourceClassifyResponse,
    ResourceCreate,
    ResourceRead,
    ResourceUpdate,
)

router = APIRouter(prefix="/resources", tags=["resources"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=PaginatedResponse[ResourceRead], response_model_by_alias=True)
def list_resources_endpoint(
    search: str | None = Query(default=None, max_length=200),
    collection_id: str | None = Query(default=None, alias="collectionId"),
    include_descendants: bool = Query(default=False, alias="includeDescendants"),
    tag_id: uuid.UUID | None = Query(default=None, alias="tagId"),
    platform: str | None = Query(default=None),
    content_type: str | None = Query(default=None, alias="contentType"),
    priority: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    project_id: uuid.UUID | None = Query(default=None, alias="projectId"),
    favorite: bool | None = Query(default=None),
    date_range: str | None = Query(default=None, alias="dateRange"),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    sort_by: str = Query(default="updatedAt", alias="sortBy"),
    sort_dir: str = Query(default="desc", alias="sortDir", pattern="^(asc|desc)$"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[ResourceRead]:
    with transaction_scope(session_factory) as db:
        items, total = knowledge_service.list_resources(
            db,
            search=search,
            collection_id=collection_id,
            include_descendants=include_descendants,
            tag_id=tag_id,
            platform=platform,
            content_type=content_type,
            priority=priority,
            status=status_filter,
            project_id=project_id,
            favorite=favorite,
            date_range=date_range,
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


@router.post(
    "",
    response_model=ResourceRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_resource_endpoint(
    payload: ResourceCreate,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = knowledge_service.create_resource(
            db,
            payload,
            idempotency_key=idempotency_key,
            settings=settings,
        )
    headers = {"X-Idempotent-Replay": "true" if replayed else "false"}
    if isinstance(body.get("version"), int):
        headers["ETag"] = format_etag(body["version"])
    return JSONResponse(content=body, status_code=status_code, headers=headers)


@router.post(
    "/classify-url",
    response_model=ResourceClassifyResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def classify_url_endpoint(
    payload: ResourceClassifyRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ResourceClassifyResponse:
    with transaction_scope(session_factory) as db:
        return knowledge_service.classify_resource_url(db, payload.url)


@router.post(
    "/bulk",
    response_model=ResourceBulkResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def bulk_resources_endpoint(
    payload: ResourceBulkRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ResourceBulkResponse:
    with transaction_scope(session_factory) as db:
        affected = knowledge_service.bulk_mutate_resources(db, payload)
    return ResourceBulkResponse(action=payload.action, affected_count=affected)


@router.get("/{resource_id}", response_model=ResourceRead, response_model_by_alias=True)
def get_resource_endpoint(
    resource_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ResourceRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.get_resource(db, resource_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{resource_id}",
    response_model=ResourceRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_resource_endpoint(
    resource_id: uuid.UUID,
    payload: ResourceUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ResourceRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.update_resource(
            db,
            resource_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{resource_id}",
    response_model=ResourceRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_resource_endpoint(
    resource_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ResourceRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.soft_delete_resource(
            db,
            resource_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
