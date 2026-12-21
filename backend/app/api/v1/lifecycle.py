from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import (
    PaginationParams,
    PreBodyGuardedRoute,
    get_idempotency_key,
    get_if_match_version,
    get_pagination_params,
    get_session_factory_dep,
    get_settings_dep,
    require_api_mutation,
)
from app.core.config import AppSecuritySettings
from app.core.exceptions import DeferredFeatureError
from app.database.session import transaction_scope
from app.domains import lifecycle_service
from app.schemas.common import PaginatedResponse
from app.schemas.workspace_lifecycle import (
    BatchResult, NoteBatch, ResourceBatch,
    BoundedSnapshotResponse,
    EmptyTrashResponse,
    MarkdownImportExecuteResponse,
    MarkdownImportPreviewItem,
    MarkdownImportRequest,
    PermanentDeleteResponse,
    ResourceImportExecuteRequest,
    ResourceImportExecuteResponse,
    ResourceImportPreviewRequest,
    ResourceImportPreviewResponse,
    RestoreEntityResponse,
    TrashEntryRead,
    WorkspaceMetaResponse,
)

trash_router = APIRouter(prefix="/trash", tags=["trash"], route_class=PreBodyGuardedRoute)
imports_router = APIRouter(prefix="/imports", tags=["imports"], route_class=PreBodyGuardedRoute)
exports_router = APIRouter(prefix="/exports", tags=["exports"], route_class=PreBodyGuardedRoute)
workspace_router = APIRouter(prefix="/workspace", tags=["workspace"], route_class=PreBodyGuardedRoute)
deferred_router = APIRouter(tags=["deferred"], route_class=PreBodyGuardedRoute)


@trash_router.get("", response_model=PaginatedResponse[TrashEntryRead], response_model_by_alias=True)
def list_trash_endpoint(
    entity_type: str | None = Query(default=None, alias="entityType"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[TrashEntryRead]:
    with transaction_scope(session_factory) as db:
        items, total = lifecycle_service.list_trash(
            db,
            entity_type=entity_type,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[TrashEntryRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@trash_router.post(
    "/empty",
    response_model=EmptyTrashResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def empty_trash_endpoint(
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> EmptyTrashResponse:
    with transaction_scope(session_factory) as db:
        return lifecycle_service.empty_trash(db)


@trash_router.post(
    "/{entity_type}/{entity_id}/restore",
    response_model=RestoreEntityResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def restore_entity_endpoint(
    entity_type: str,
    entity_id: uuid.UUID,
    request: Request,
    version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> RestoreEntityResponse:
    store = getattr(request.app.state, "storage", None)
    with transaction_scope(session_factory) as db:
        return lifecycle_service.restore_entity(
            db,
            entity_type=entity_type,
            entity_id=entity_id,
            version=version,
            storage=store,
            session_factory=session_factory,
        )


@trash_router.delete(
    "/{entity_type}/{entity_id}",
    response_model=PermanentDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def permanently_delete_entity_endpoint(
    entity_type: str,
    entity_id: uuid.UUID,
    request: Request,
    version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PermanentDeleteResponse:
    pending_targets: list[uuid.UUID] = []
    with transaction_scope(session_factory) as db:
        result = lifecycle_service.permanently_delete_entity(
            db,
            entity_type=entity_type,
            entity_id=entity_id,
            version=version,
            out_pending_deletions=pending_targets,
        )
    store = getattr(request.app.state, "storage", None)
    if store is not None and pending_targets:
        for obj_id in pending_targets:
            store.finalize_pending_deletion(session_factory, obj_id)
    return result


@imports_router.post(
    "/resources/preview",
    response_model=ResourceImportPreviewResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def preview_resource_import_endpoint(
    payload: ResourceImportPreviewRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ResourceImportPreviewResponse:
    with transaction_scope(session_factory) as db:
        return lifecycle_service.preview_resource_import(db, payload)


@imports_router.post("/batch", response_model=BatchResult, status_code=201,
                     dependencies=[Depends(require_api_mutation)])
def import_batch_endpoint(
    payload: ResourceBatch | NoteBatch,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, code, replayed = lifecycle_service.import_batch(db, payload, idempotency_key, settings)
    return JSONResponse(content=body, status_code=code,
                        headers={"X-Idempotent-Replay": str(replayed).lower()})


@imports_router.post(
    "/resources",
    response_model=ResourceImportExecuteResponse,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def execute_resource_import_endpoint(
    payload: ResourceImportExecuteRequest,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = lifecycle_service.execute_resource_import(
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


@imports_router.post(
    "/notes/preview",
    response_model=list[MarkdownImportPreviewItem],
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def preview_markdown_import_endpoint(
    payload: MarkdownImportRequest,
) -> list[MarkdownImportPreviewItem]:
    return lifecycle_service.preview_markdown_import(payload)


@imports_router.post(
    "/notes",
    response_model=MarkdownImportExecuteResponse,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def execute_markdown_import_endpoint(
    payload: MarkdownImportRequest,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = lifecycle_service.execute_markdown_import(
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


@exports_router.get("/resources")
def export_resources_endpoint(
    fmt: str = Query(default="json", alias="format"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> Response:
    with transaction_scope(session_factory) as db:
        data, media_type, filename = lifecycle_service.export_resources_metadata(db, fmt=fmt)
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Export-Scope": "metadata-only",
    }
    if fmt == "json":
        return JSONResponse(content=data, headers=headers)
    return Response(content=data, media_type=media_type, headers=headers)


@exports_router.get("/notes")
def export_notes_endpoint(
    fmt: str = Query(default="json", alias="format"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> Response:
    with transaction_scope(session_factory) as db:
        data, media_type, filename = lifecycle_service.export_notes_metadata(db, fmt=fmt)
    headers = {
        "Content-Disposition": f'attachment; filename="{filename}"',
        "X-Export-Scope": "metadata-only",
    }
    if fmt == "json":
        return JSONResponse(content=data, headers=headers)
    return Response(content=data, media_type=media_type, headers=headers)


@workspace_router.get("/meta", response_model=WorkspaceMetaResponse, response_model_by_alias=True)
def get_workspace_meta_endpoint(
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> WorkspaceMetaResponse:
    with transaction_scope(session_factory) as db:
        return lifecycle_service.get_workspace_meta(db)


@workspace_router.get("/snapshot", response_model=BoundedSnapshotResponse, response_model_by_alias=True)
def get_workspace_snapshot_endpoint(
    overview: bool = Query(False),
    learning_summary: bool = Query(False, alias="learningSummary"),
    max_per_collection: int = Query(default=200, ge=1, le=200, alias="maxPerCollection"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> BoundedSnapshotResponse:
    with transaction_scope(session_factory) as db:
        return lifecycle_service.get_bounded_snapshot(db, max_per_collection=max_per_collection, learning_summary=learning_summary or overview, overview=overview)


@deferred_router.post("/backup/export", dependencies=[Depends(require_api_mutation)])
def deferred_backup_export_endpoint() -> None:
    raise DeferredFeatureError(
        "Encrypted ZIP backup export is deferred to Phase 2.7.",
        code="backup_export_deferred",
    )


@deferred_router.post("/backup/restore", dependencies=[Depends(require_api_mutation)])
def deferred_backup_restore_endpoint() -> None:
    raise DeferredFeatureError(
        "Encrypted ZIP backup restore is deferred to Phase 2.7.",
        code="backup_restore_deferred",
    )


@deferred_router.post("/migration/indexeddb", dependencies=[Depends(require_api_mutation)])
def deferred_indexeddb_migration_endpoint() -> None:
    raise DeferredFeatureError(
        "IndexedDB workspace migration endpoint is deferred to Phase 2.5.",
        code="indexeddb_migration_deferred",
    )
