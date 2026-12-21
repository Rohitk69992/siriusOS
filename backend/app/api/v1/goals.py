from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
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
from app.database.session import transaction_scope
from app.domains import planning_service
from app.schemas.common import PaginatedResponse
from app.schemas.planning import GoalCreate, GoalRead, GoalUpdate

router = APIRouter(prefix="/goals", tags=["goals"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=PaginatedResponse[GoalRead], response_model_by_alias=True)
def list_goals_endpoint(
    horizon: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[GoalRead]:
    with transaction_scope(session_factory) as db:
        items, total = planning_service.list_goals(
            db,
            horizon=horizon,
            status_filter=status_filter,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[GoalRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "",
    response_model=GoalRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_goal_endpoint(
    payload: GoalCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> GoalRead:
    with transaction_scope(session_factory) as db:
        item = planning_service.create_goal(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/{goal_id}", response_model=GoalRead, response_model_by_alias=True)
def get_goal_endpoint(
    goal_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> GoalRead:
    with transaction_scope(session_factory) as db:
        item = planning_service.get_goal(db, goal_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/{goal_id}",
    response_model=GoalRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_goal_endpoint(
    goal_id: uuid.UUID,
    payload: GoalUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> GoalRead:
    with transaction_scope(session_factory) as db:
        item = planning_service.update_goal(
            db,
            goal_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/{goal_id}",
    response_model=GoalRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_goal_endpoint(
    goal_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> GoalRead:
    with transaction_scope(session_factory) as db:
        item = planning_service.soft_delete_goal(
            db,
            goal_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
