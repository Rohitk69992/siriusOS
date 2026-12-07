from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import (
    PreBodyGuardedRoute,
    PaginationParams,
    format_etag,
    get_if_match_version,
    get_pagination_params,
    get_session_factory_dep,
    require_api_mutation,
)
from app.core.exceptions import DeferredFeatureError
from app.database.session import transaction_scope
from app.domains import library_service
from app.schemas.common import PaginatedResponse
from app.schemas.notes_library import (
    AttachmentMetadataUpdate,
    AttachmentRead,
    AttachmentStatsResponse,
)

router = APIRouter(prefix="/attachments", tags=["attachments"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=PaginatedResponse[AttachmentRead], response_model_by_alias=True)
def list_attachments_endpoint(
    collection_id: uuid.UUID | None = Query(default=None, alias="collectionId"),
    tag_id: uuid.UUID | None = Query(default=None, alias="tagId"),
    file_kind: str | None = Query(default=None, alias="fileKind"),
    favorite: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[AttachmentRead]:
    with transaction_scope(session_factory) as db:
        items, total = library_service.list_attachments(
            db,
            collection_id=collection_id,
            tag_id=tag_id,
            file_kind=file_kind,
            favorite=favorite,
            search=search,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[AttachmentRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.get("/stats", response_model=AttachmentStatsResponse, response_model_by_alias=True)
def get_attachment_stats_endpoint(
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentStatsResponse:
    with transaction_scope(session_factory) as db:
        return library_service.get_attachment_stats(db)


@router.post(
    "/upload",
    dependencies=[Depends(require_api_mutation)],
)
def deferred_binary_upload_endpoint() -> None:
    """Deferred Phase 2.4 contract: multipart physical file upload requires persistent object storage."""
    raise DeferredFeatureError(
        "Binary file uploads require Phase 2.4 persistent file storage and are intentionally disabled."
    )


@router.get("/{attachment_id}/content")
def deferred_binary_content_endpoint(attachment_id: uuid.UUID) -> None:
    """Deferred Phase 2.4 contract: HTTP Range binary streaming requires persistent object storage."""
    raise DeferredFeatureError(
        "Binary file streaming and downloads require Phase 2.4 persistent file storage."
    )


@router.get("/{attachment_id}", response_model=AttachmentRead, response_model_by_alias=True)
def get_attachment_endpoint(
    attachment_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentRead:
    with transaction_scope(session_factory) as db:
        item = library_service.get_attachment(db, attachment_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{attachment_id}",
    response_model=AttachmentRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_attachment_metadata_endpoint(
    attachment_id: uuid.UUID,
    payload: AttachmentMetadataUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentRead:
    with transaction_scope(session_factory) as db:
        item = library_service.update_attachment_metadata(
            db,
            attachment_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{attachment_id}",
    response_model=AttachmentRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_attachment_endpoint(
    attachment_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AttachmentRead:
    with transaction_scope(session_factory) as db:
        item = library_service.soft_delete_attachment(
            db,
            attachment_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
