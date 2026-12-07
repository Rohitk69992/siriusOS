from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import (
    PreBodyGuardedRoute,
    PaginationParams,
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
    InboxBulkRequest,
    InboxConvertRequest,
    InboxConvertResponse,
    InboxCreate,
    InboxRead,
    InboxUpdate,
    ResourceBulkResponse,
)

router = APIRouter(prefix="/inbox", tags=["inbox"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=PaginatedResponse[InboxRead], response_model_by_alias=True)
def list_inbox_endpoint(
    status_filter: str | None = Query(default=None, alias="status"),
    kind: str | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[InboxRead]:
    with transaction_scope(session_factory) as db:
        items, total = knowledge_service.list_inbox_items(
            db,
            status=status_filter,
            kind=kind,
            search=search,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[InboxRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "",
    response_model=InboxRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_inbox_endpoint(
    payload: InboxCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> InboxRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.create_inbox_item(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.post(
    "/bulk",
    response_model=ResourceBulkResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def bulk_inbox_endpoint(
    payload: InboxBulkRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ResourceBulkResponse:
    with transaction_scope(session_factory) as db:
        affected = knowledge_service.bulk_mutate_inbox(db, payload)
    return ResourceBulkResponse(action=payload.action, affected_count=affected)


@router.get("/{inbox_id}", response_model=InboxRead, response_model_by_alias=True)
def get_inbox_endpoint(
    inbox_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> InboxRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.get_inbox_item(db, inbox_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{inbox_id}",
    response_model=InboxRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_inbox_endpoint(
    inbox_id: uuid.UUID,
    payload: InboxUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> InboxRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.update_inbox_item(
            db,
            inbox_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.post(
    "/{inbox_id}/convert",
    response_model=InboxConvertResponse,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def convert_inbox_endpoint(
    inbox_id: uuid.UUID,
    payload: InboxConvertRequest,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = knowledge_service.convert_inbox_item(
            db,
            inbox_id,
            payload,
            idempotency_key=idempotency_key,
            settings=settings,
        )
    return JSONResponse(
        content=body,
        status_code=status_code,
        headers={"X-Idempotent-Replay": "true" if replayed else "false"},
    )


@router.delete(
    "/{inbox_id}",
    response_model=InboxRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_inbox_endpoint(
    inbox_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> InboxRead:
    with transaction_scope(session_factory) as db:
        item = knowledge_service.soft_delete_inbox_item(
            db,
            inbox_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
