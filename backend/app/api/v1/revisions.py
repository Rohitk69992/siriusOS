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
from app.domains import learning_service
from app.schemas.learning_databases import (
    LearningTopicRead,
    RevisionAttemptCreate,
    RevisionAttemptResponse,
    RevisionQueueResponse,
    RevisionScheduleUpdate,
    SkillsSummaryResponse,
)

router = APIRouter(prefix="/revisions", tags=["revisions"], route_class=PreBodyGuardedRoute)
skills_router = APIRouter(prefix="/skills", tags=["skills"], route_class=PreBodyGuardedRoute)


@router.get("/queue", response_model=RevisionQueueResponse, response_model_by_alias=True)
def get_revision_queue_endpoint(
    filter_mode: str = Query(default="due", alias="filter"),
    track_id: uuid.UUID | None = Query(default=None, alias="trackId"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> RevisionQueueResponse:
    with transaction_scope(session_factory) as db:
        return learning_service.get_revision_queue(
            db,
            filter_mode=filter_mode,
            track_id=track_id,
            limit=page.limit,
            offset=page.offset,
        )


@router.post(
    "/{topic_id}/attempts",
    response_model=RevisionAttemptResponse,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def record_revision_attempt_endpoint(
    topic_id: uuid.UUID,
    payload: RevisionAttemptCreate,
    idempotency_key: str | None = Depends(get_idempotency_key),
    if_match_version: int | None = Depends(get_if_match_version),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = learning_service.record_revision_attempt(
            db,
            topic_id,
            payload,
            idempotency_key=idempotency_key,
            if_match_version=if_match_version,
            settings=settings,
        )
    resp_headers = {"X-Idempotent-Replay": "true" if replayed else "false"}
    topic_ver = (body.get("topic") or {}).get("version")
    if isinstance(topic_ver, int):
        resp_headers["ETag"] = format_etag(topic_ver)
    return JSONResponse(
        content=body,
        status_code=status_code,
        headers=resp_headers,
    )


@router.patch(
    "/{topic_id}/schedule",
    response_model=LearningTopicRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_revision_schedule_endpoint(
    topic_id: uuid.UUID,
    payload: RevisionScheduleUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningTopicRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.update_revision_schedule(
            db,
            topic_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@skills_router.get("/summary", response_model=SkillsSummaryResponse, response_model_by_alias=True)
def get_skills_summary_endpoint(
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> SkillsSummaryResponse:
    with transaction_scope(session_factory) as db:
        return learning_service.get_skills_summary(db)
