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
from app.domains import workspace_service
from app.schemas.common import HardDeleteResponse, PaginatedResponse
from app.schemas.workspace_lifecycle import (
    ActivityEventCreate,
    ActivityRecordRead,
    PinnedItemCreate,
    PinnedItemRead,
    PinnedItemReorderRequest,
    SavedCustomViewCreate,
    SavedCustomViewRead,
    SavedCustomViewUpdate,
    ScratchpadConvertRequest,
    ScratchpadConvertResponse,
    ScratchpadRead,
    ScratchpadUpdate,
    WorkspacePreferencesRead,
    WorkspacePreferencesUpdate,
)

preferences_router = APIRouter(prefix="/preferences", tags=["preferences"], route_class=PreBodyGuardedRoute)
scratchpad_router = APIRouter(prefix="/scratchpad", tags=["scratchpad"], route_class=PreBodyGuardedRoute)
pinned_router = APIRouter(prefix="/pinned-items", tags=["pinned-items"], route_class=PreBodyGuardedRoute)
saved_views_router = APIRouter(prefix="/saved-views", tags=["saved-views"], route_class=PreBodyGuardedRoute)
activity_router = APIRouter(prefix="/activity", tags=["activity"], route_class=PreBodyGuardedRoute)


@preferences_router.get("", response_model=WorkspacePreferencesRead, response_model_by_alias=True)
def get_preferences_endpoint(
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> WorkspacePreferencesRead:
    with transaction_scope(session_factory) as db:
        item = workspace_service.get_preferences(db)
    response.headers["ETag"] = format_etag(item.version)
    return item


@preferences_router.patch(
    "",
    response_model=WorkspacePreferencesRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def patch_preferences_endpoint(
    payload: WorkspacePreferencesUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> WorkspacePreferencesRead:
    with transaction_scope(session_factory) as db:
        item = workspace_service.update_preferences(db, payload, if_match_version=if_match_version)
    response.headers["ETag"] = format_etag(item.version)
    return item


@preferences_router.put(
    "",
    response_model=WorkspacePreferencesRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def put_preferences_endpoint(
    payload: WorkspacePreferencesUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> WorkspacePreferencesRead:
    with transaction_scope(session_factory) as db:
        item = workspace_service.update_preferences(db, payload, if_match_version=if_match_version)
    response.headers["ETag"] = format_etag(item.version)
    return item


@scratchpad_router.get("", response_model=ScratchpadRead, response_model_by_alias=True)
def get_scratchpad_endpoint(
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ScratchpadRead:
    with transaction_scope(session_factory) as db:
        item = workspace_service.get_scratchpad(db)
    response.headers["ETag"] = format_etag(item.version)
    return item


@scratchpad_router.put(
    "",
    response_model=ScratchpadRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def put_scratchpad_endpoint(
    payload: ScratchpadUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ScratchpadRead:
    with transaction_scope(session_factory) as db:
        item = workspace_service.update_scratchpad(db, payload, if_match_version=if_match_version)
    response.headers["ETag"] = format_etag(item.version)
    return item


@scratchpad_router.post(
    "/convert",
    response_model=ScratchpadConvertResponse,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def convert_scratchpad_endpoint(
    payload: ScratchpadConvertRequest,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = workspace_service.convert_scratchpad(
            db,
            payload,
            idempotency_key=idempotency_key,
            settings=settings,
        )
    return JSONResponse(
        content=body,
        status_code=status_code,
        headers={"X-Idempotent-Replay": "true" if replayed else "false"},
    )


@pinned_router.get("", response_model=list[PinnedItemRead], response_model_by_alias=True)
def list_pinned_items_endpoint(
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> list[PinnedItemRead]:
    with transaction_scope(session_factory) as db:
        return workspace_service.list_pinned_items(db)


@pinned_router.post(
    "",
    response_model=PinnedItemRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_pinned_item_endpoint(
    payload: PinnedItemCreate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PinnedItemRead:
    with transaction_scope(session_factory) as db:
        return workspace_service.add_pinned_item(db, payload)


@pinned_router.put(
    "/reorder",
    response_model=list[PinnedItemRead],
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def reorder_pinned_items_endpoint(
    payload: PinnedItemReorderRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> list[PinnedItemRead]:
    with transaction_scope(session_factory) as db:
        return workspace_service.reorder_pinned_items(db, payload)


@pinned_router.delete(
    "/{entity_type}/{entity_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def remove_pinned_item_endpoint(
    entity_type: str,
    entity_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        workspace_service.remove_pinned_item(db, entity_type=entity_type, entity_id=entity_id)
    return HardDeleteResponse(id=entity_id, deleted=True)


@saved_views_router.get("", response_model=list[SavedCustomViewRead], response_model_by_alias=True)
def list_saved_views_endpoint(
    module: str | None = Query(default=None),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> list[SavedCustomViewRead]:
    with transaction_scope(session_factory) as db:
        return workspace_service.list_saved_views(db, module=module)


@saved_views_router.post(
    "",
    response_model=SavedCustomViewRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_saved_view_endpoint(
    payload: SavedCustomViewCreate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> SavedCustomViewRead:
    with transaction_scope(session_factory) as db:
        return workspace_service.create_saved_view(db, payload)


@saved_views_router.patch(
    "/{view_id}",
    response_model=SavedCustomViewRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_saved_view_endpoint(
    view_id: uuid.UUID,
    payload: SavedCustomViewUpdate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> SavedCustomViewRead:
    with transaction_scope(session_factory) as db:
        return workspace_service.update_saved_view(db, view_id, payload)


@saved_views_router.delete(
    "/{view_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_saved_view_endpoint(
    view_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        deleted_id = workspace_service.delete_saved_view(db, view_id)
    return HardDeleteResponse(id=deleted_id, deleted=True)


@activity_router.get("", response_model=PaginatedResponse[ActivityRecordRead], response_model_by_alias=True)
def list_activities_endpoint(
    entity_type: str | None = Query(default=None, alias="entityType"),
    search: str | None = Query(default=None, max_length=200),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[ActivityRecordRead]:
    with transaction_scope(session_factory) as db:
        items, total = workspace_service.list_activities(
            db,
            entity_type=entity_type,
            search=search,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[ActivityRecordRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@activity_router.post(
    "/events",
    response_model=ActivityRecordRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_activity_event_endpoint(
    payload: ActivityEventCreate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ActivityRecordRead:
    with transaction_scope(session_factory) as db:
        return workspace_service.create_activity_event(db, payload)
