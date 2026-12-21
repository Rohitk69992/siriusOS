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
from app.domains import execution_service
from app.schemas.common import PaginatedResponse
from app.schemas.execution import (
    MilestoneInput,
    MilestoneUpdate,
    ProjectCreate,
    ProjectExperimentCreate,
    ProjectExperimentUpdate,
    ProjectLogCreate,
    ProjectRead,
    ProjectUpdate,
)

router = APIRouter(prefix="/projects", tags=["projects"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=PaginatedResponse[ProjectRead], response_model_by_alias=True)
def list_projects_endpoint(
    status_filter: str | None = Query(default=None, alias="status"),
    category: str | None = Query(default=None),
    favorite: bool | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[ProjectRead]:
    with transaction_scope(session_factory) as db:
        items, total = execution_service.list_projects(
            db,
            status_filter=status_filter,
            category=category,
            favorite=favorite,
            search=search,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[ProjectRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "",
    response_model=ProjectRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_project_endpoint(
    payload: ProjectCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.create_project(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/{project_id}", response_model=ProjectRead, response_model_by_alias=True)
def get_project_endpoint(
    project_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.get_project(db, project_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{project_id}",
    response_model=ProjectRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_project_endpoint(
    project_id: uuid.UUID,
    payload: ProjectUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.update_project(
            db,
            project_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{project_id}",
    response_model=ProjectRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_project_endpoint(
    project_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.soft_delete_project(
            db,
            project_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.post(
    "/{project_id}/milestones",
    response_model=ProjectRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_project_milestone_endpoint(
    project_id: uuid.UUID,
    payload: MilestoneInput,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.add_project_milestone(
            db,
            project_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{project_id}/milestones/{milestone_id}",
    response_model=ProjectRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_project_milestone_endpoint(
    project_id: uuid.UUID,
    milestone_id: uuid.UUID,
    payload: MilestoneUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.update_project_milestone(
            db,
            project_id,
            milestone_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{project_id}/milestones/{milestone_id}",
    response_model=ProjectRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_project_milestone_endpoint(
    project_id: uuid.UUID,
    milestone_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.delete_project_milestone(
            db,
            project_id,
            milestone_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.post(
    "/{project_id}/logs",
    response_model=ProjectRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_project_log_endpoint(
    project_id: uuid.UUID,
    payload: ProjectLogCreate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.add_project_log(
            db,
            project_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{project_id}/logs/{log_id}",
    response_model=ProjectRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_project_log_endpoint(
    project_id: uuid.UUID,
    log_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.delete_project_log(
            db,
            project_id,
            log_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.post(
    "/{project_id}/experiments",
    response_model=ProjectRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_project_experiment_endpoint(
    project_id: uuid.UUID,
    payload: ProjectExperimentCreate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.add_project_experiment(
            db,
            project_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{project_id}/experiments/{experiment_id}",
    response_model=ProjectRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_project_experiment_endpoint(
    project_id: uuid.UUID,
    experiment_id: uuid.UUID,
    payload: ProjectExperimentUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.update_project_experiment(
            db,
            project_id,
            experiment_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{project_id}/experiments/{experiment_id}",
    response_model=ProjectRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_project_experiment_endpoint(
    project_id: uuid.UUID,
    experiment_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ProjectRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.delete_project_experiment(
            db,
            project_id,
            experiment_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
