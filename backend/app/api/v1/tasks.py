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
from app.domains import execution_service, recurrence_service
from app.schemas.common import PaginatedResponse
from app.schemas.execution import (
    RecurrenceCheckRequest,
    RecurrenceCheckResponse,
    TaskCreate,
    TaskKanbanResponse,
    TaskRead,
    TaskUpdate,
)

router = APIRouter(prefix="/tasks", tags=["tasks"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=PaginatedResponse[TaskRead], response_model_by_alias=True)
def list_tasks_endpoint(
    view: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    priority: str | None = Query(default=None),
    project_id: uuid.UUID | None = Query(default=None, alias="projectId"),
    goal_id: uuid.UUID | None = Query(default=None, alias="goalId"),
    learning_topic_id: uuid.UUID | None = Query(default=None, alias="learningTopicId"),
    search: str | None = Query(default=None, max_length=200),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    sort_by: str = Query(default="dueDate", alias="sortBy"),
    sort_dir: str = Query(default="asc", alias="sortDir", pattern="^(asc|desc)$"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[TaskRead]:
    with transaction_scope(session_factory) as db:
        items, total = execution_service.list_tasks(
            db,
            view=view,
            status_filter=status_filter,
            priority=priority,
            project_id=project_id,
            goal_id=goal_id,
            learning_topic_id=learning_topic_id,
            search=search,
            include_archived=include_archived,
            sort_by=sort_by,
            sort_dir=sort_dir,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[TaskRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.get("/kanban", response_model=TaskKanbanResponse, response_model_by_alias=True)
def get_task_kanban_endpoint(
    project_id: uuid.UUID | None = Query(default=None, alias="projectId"),
    limit_per_column: int = Query(default=100, ge=1, le=200, alias="limitPerColumn"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> TaskKanbanResponse:
    with transaction_scope(session_factory) as db:
        return execution_service.get_task_kanban(
            db,
            project_id=project_id,
            limit_per_column=limit_per_column,
        )


@router.post(
    "/recurrence-check",
    response_model=RecurrenceCheckResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def run_recurrence_check_endpoint(
    payload: RecurrenceCheckRequest | None = None,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    req = payload or RecurrenceCheckRequest()
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = recurrence_service.run_recurrence_check(
            db,
            req,
            idempotency_key=idempotency_key,
            settings=settings,
        )
    return JSONResponse(
        content=body,
        status_code=status_code,
        headers={"X-Idempotent-Replay": "true" if replayed else "false"},
    )


@router.post(
    "",
    response_model=TaskRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_task_endpoint(
    payload: TaskCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> TaskRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.create_task(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/{task_id}", response_model=TaskRead, response_model_by_alias=True)
def get_task_endpoint(
    task_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> TaskRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.get_task(db, task_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{task_id}",
    response_model=TaskRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_task_endpoint(
    task_id: uuid.UUID,
    payload: TaskUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> TaskRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.update_task(
            db,
            task_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{task_id}",
    response_model=TaskRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_task_endpoint(
    task_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> TaskRead:
    with transaction_scope(session_factory) as db:
        item = execution_service.soft_delete_task(
            db,
            task_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
