from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import (
    PaginationParams,
    PreBodyGuardedRoute,
    get_idempotency_key,
    get_pagination_params,
    get_session_factory_dep,
    get_settings_dep,
    require_api_mutation,
)
from app.core.config import AppSecuritySettings
from app.database.session import transaction_scope
from app.domains import planning_service
from app.schemas.common import PaginatedResponse
from app.schemas.planning import FocusSessionCreate, FocusSessionRead, FocusSummaryResponse

router = APIRouter(prefix="/focus", tags=["focus"], route_class=PreBodyGuardedRoute)


@router.get("/summary", response_model=FocusSummaryResponse, response_model_by_alias=True)
def get_focus_summary_endpoint(
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> FocusSummaryResponse:
    with transaction_scope(session_factory) as db:
        return planning_service.get_focus_summary(db)


@router.get("/sessions", response_model=PaginatedResponse[FocusSessionRead], response_model_by_alias=True)
def list_focus_sessions_endpoint(
    task_id: uuid.UUID | None = Query(default=None, alias="taskId"),
    topic_id: uuid.UUID | None = Query(default=None, alias="topicId"),
    start_date: str | None = Query(default=None, alias="startDate"),
    end_date: str | None = Query(default=None, alias="endDate"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[FocusSessionRead]:
    with transaction_scope(session_factory) as db:
        items, total = planning_service.list_focus_sessions(
            db,
            task_id=task_id,
            topic_id=topic_id,
            start_date=start_date,
            end_date=end_date,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[FocusSessionRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "/sessions",
    response_model=FocusSessionRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def record_focus_session_endpoint(
    payload: FocusSessionCreate,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = planning_service.record_focus_session(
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
