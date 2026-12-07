from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import (
    PaginationParams,
    format_etag,
    get_if_match_version,
    get_pagination_params,
    get_session_factory_dep,
    require_api_mutation,
)
from app.database.session import transaction_scope
from app.domains import database_service
from app.schemas.common import CamelResponseModel, HardDeleteResponse, PaginatedResponse
from app.schemas.learning_databases import (
    CustomDatabaseCreate,
    CustomDatabaseRead,
    CustomDatabaseSummaryRead,
    CustomDatabaseUpdate,
    DatabaseCellUpdate,
    DatabasePropertyInput,
    DatabasePropertyRead,
    DatabasePropertyReorderRequest,
    DatabasePropertyUpdate,
    DatabaseRecordCreate,
    DatabaseRecordRead,
    DatabaseRecordUpdate,
    DatabaseViewInput,
    DatabaseViewRead,
    DatabaseViewUpdate,
)

router = APIRouter(prefix="/databases", tags=["databases"])


class KeyDeleteResponse(CamelResponseModel):
    id: str
    deleted: bool = True


@router.get("", response_model=PaginatedResponse[CustomDatabaseSummaryRead], response_model_by_alias=True)
def list_databases_endpoint(
    search: str | None = Query(default=None, max_length=200),
    favorite: bool | None = Query(default=None),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[CustomDatabaseSummaryRead]:
    with transaction_scope(session_factory) as db:
        items, total = database_service.list_databases(
            db,
            search=search,
            favorite=favorite,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[CustomDatabaseSummaryRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "",
    response_model=CustomDatabaseRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_database_endpoint(
    payload: CustomDatabaseCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CustomDatabaseRead:
    with transaction_scope(session_factory) as db:
        item = database_service.create_database(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/{database_id}", response_model=CustomDatabaseRead, response_model_by_alias=True)
def get_database_endpoint(
    database_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CustomDatabaseRead:
    with transaction_scope(session_factory) as db:
        item = database_service.get_database(db, database_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{database_id}",
    response_model=CustomDatabaseRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_database_endpoint(
    database_id: uuid.UUID,
    payload: CustomDatabaseUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CustomDatabaseRead:
    with transaction_scope(session_factory) as db:
        item = database_service.update_database(
            db,
            database_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{database_id}",
    response_model=CustomDatabaseRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_database_endpoint(
    database_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CustomDatabaseRead:
    with transaction_scope(session_factory) as db:
        return database_service.soft_delete_database(db, database_id)


@router.post(
    "/{database_id}/properties",
    response_model=DatabasePropertyRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_database_property_endpoint(
    database_id: uuid.UUID,
    payload: DatabasePropertyInput,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DatabasePropertyRead:
    with transaction_scope(session_factory) as db:
        return database_service.add_database_property(db, database_id, payload)


@router.post(
    "/{database_id}/properties/reorder",
    response_model=list[DatabasePropertyRead],
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def reorder_database_properties_endpoint(
    database_id: uuid.UUID,
    payload: DatabasePropertyReorderRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> list[DatabasePropertyRead]:
    with transaction_scope(session_factory) as db:
        return database_service.reorder_database_properties(db, database_id, payload)


@router.patch(
    "/{database_id}/properties/{property_key}",
    response_model=DatabasePropertyRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_database_property_endpoint(
    database_id: uuid.UUID,
    property_key: str,
    payload: DatabasePropertyUpdate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DatabasePropertyRead:
    with transaction_scope(session_factory) as db:
        return database_service.update_database_property(db, database_id, property_key, payload)


@router.delete(
    "/{database_id}/properties/{property_key}",
    response_model=KeyDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_database_property_endpoint(
    database_id: uuid.UUID,
    property_key: str,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> KeyDeleteResponse:
    with transaction_scope(session_factory) as db:
        key = database_service.delete_database_property(db, database_id, property_key)
    return KeyDeleteResponse(id=key, deleted=True)


@router.get("/{database_id}/records", response_model=PaginatedResponse[DatabaseRecordRead], response_model_by_alias=True)
def list_database_records_endpoint(
    database_id: uuid.UUID,
    search: str | None = Query(default=None, max_length=200),
    sort_by: str | None = Query(default=None, alias="sortBy"),
    sort_dir: str = Query(default="asc", alias="sortDir", pattern="^(asc|desc)$"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[DatabaseRecordRead]:
    with transaction_scope(session_factory) as db:
        items, total = database_service.list_database_records(
            db,
            database_id=database_id,
            search=search,
            sort_by=sort_by,
            sort_dir=sort_dir,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[DatabaseRecordRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "/{database_id}/records",
    response_model=DatabaseRecordRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_database_record_endpoint(
    database_id: uuid.UUID,
    payload: DatabaseRecordCreate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DatabaseRecordRead:
    with transaction_scope(session_factory) as db:
        return database_service.create_database_record(db, database_id, payload)


@router.patch(
    "/{database_id}/records/{record_id}",
    response_model=DatabaseRecordRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_database_record_endpoint(
    database_id: uuid.UUID,
    record_id: uuid.UUID,
    payload: DatabaseRecordUpdate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DatabaseRecordRead:
    with transaction_scope(session_factory) as db:
        return database_service.update_database_record(db, database_id, record_id, payload)


@router.put(
    "/{database_id}/records/{record_id}/cells/{property_key}",
    response_model=DatabaseRecordRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_database_cell_endpoint(
    database_id: uuid.UUID,
    record_id: uuid.UUID,
    property_key: str,
    payload: DatabaseCellUpdate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DatabaseRecordRead:
    with transaction_scope(session_factory) as db:
        return database_service.update_database_cell(
            db, database_id, record_id, property_key, payload.value
        )


@router.post(
    "/{database_id}/records/{record_id}/duplicate",
    response_model=DatabaseRecordRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def duplicate_database_record_endpoint(
    database_id: uuid.UUID,
    record_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DatabaseRecordRead:
    with transaction_scope(session_factory) as db:
        return database_service.duplicate_database_record(db, database_id, record_id)


@router.delete(
    "/{database_id}/records/{record_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_database_record_endpoint(
    database_id: uuid.UUID,
    record_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        deleted_id = database_service.delete_database_record(db, database_id, record_id)
    return HardDeleteResponse(id=deleted_id, deleted=True)


@router.post(
    "/{database_id}/views",
    response_model=DatabaseViewRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_database_view_endpoint(
    database_id: uuid.UUID,
    payload: DatabaseViewInput,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DatabaseViewRead:
    with transaction_scope(session_factory) as db:
        return database_service.add_database_view(db, database_id, payload)


@router.patch(
    "/{database_id}/views/{view_key}",
    response_model=DatabaseViewRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_database_view_endpoint(
    database_id: uuid.UUID,
    view_key: str,
    payload: DatabaseViewUpdate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DatabaseViewRead:
    with transaction_scope(session_factory) as db:
        return database_service.update_database_view(db, database_id, view_key, payload)


@router.delete(
    "/{database_id}/views/{view_key}",
    response_model=KeyDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_database_view_endpoint(
    database_id: uuid.UUID,
    view_key: str,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> KeyDeleteResponse:
    with transaction_scope(session_factory) as db:
        key = database_service.delete_database_view(db, database_id, view_key)
    return KeyDeleteResponse(id=key, deleted=True)
