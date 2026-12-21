from __future__ import annotations

import uuid
from datetime import date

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
from app.domains import learning_service
from app.schemas.common import HardDeleteResponse, PaginatedResponse
from app.schemas.learning_databases import (
    RevisionCalendar,
    LearningActivityInput,
    LearningActivityRead,
    LearningActivityUpdate,
    LearningModuleInput,
    LearningModuleRead,
    LearningModuleUpdate,
    LearningSessionCreate,
    LearningSessionRead,
    LearningTopicInput,
    LearningTopicRead,
    LearningTopicUpdate,
    LearningTrackCreate,
    LearningTrackRead,
    LearningTrackUpdate,
    PracticeQuestionInput,
    PracticeQuestionRead,
    PracticeQuestionUpdate,
)

router = APIRouter(prefix="/learning", tags=["learning"], route_class=PreBodyGuardedRoute)


@router.get("/revision-calendar", response_model=RevisionCalendar)
def revision_calendar_endpoint(
    start: date, selected: date,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> RevisionCalendar:
    with transaction_scope(session_factory) as db:
        return learning_service.revision_calendar(db, start, selected)


@router.get("/tracks", response_model=PaginatedResponse[LearningTrackRead], response_model_by_alias=True)
def list_learning_tracks_endpoint(
    summary: bool = Query(False, description="Include module outlines and totals without topic details"),
    search: str | None = Query(default=None, max_length=200),
    favorite: bool | None = Query(default=None),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[LearningTrackRead]:
    with transaction_scope(session_factory) as db:
        items, total = learning_service.list_learning_tracks(
            db, summary=summary,
            search=search,
            favorite=favorite,
            include_archived=include_archived,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[LearningTrackRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.get("/tracks/{track_id}/topics", response_model=PaginatedResponse[LearningTopicRead])
def list_track_topics_endpoint(
    track_id: uuid.UUID,
    module_id: uuid.UUID | None = Query(None, alias="moduleId"),
    search: str | None = Query(None, max_length=200),
    version: int | None = Query(None, ge=1, alias="trackVersion"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[LearningTopicRead]:
    with transaction_scope(session_factory) as db:
        items, total = learning_service.list_track_topics(
            db, track_id, page.limit, page.offset, module_id=module_id, search=search, version=version)
    return PaginatedResponse[LearningTopicRead](
        items=items, total=total, limit=page.limit, offset=page.offset,
        has_more=page.offset + len(items) < total,
    )


@router.post(
    "/tracks",
    response_model=LearningTrackRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_learning_track_endpoint(
    payload: LearningTrackCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningTrackRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.create_learning_track(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/tracks/{track_id}", response_model=LearningTrackRead, response_model_by_alias=True)
def get_learning_track_endpoint(
    track_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningTrackRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.get_learning_track(db, track_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/tracks/{track_id}",
    response_model=LearningTrackRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_learning_track_endpoint(
    track_id: uuid.UUID,
    payload: LearningTrackUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningTrackRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.update_learning_track(
            db,
            track_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/tracks/{track_id}",
    response_model=LearningTrackRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_learning_track_endpoint(
    track_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningTrackRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.soft_delete_learning_track(
            db,
            track_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.post(
    "/tracks/{track_id}/modules",
    response_model=LearningModuleRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_learning_module_endpoint(
    track_id: uuid.UUID,
    payload: LearningModuleInput,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningModuleRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.add_learning_module(
            db,
            track_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/tracks/{track_id}/modules/{module_id}",
    response_model=LearningModuleRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_learning_module_endpoint(
    track_id: uuid.UUID,
    module_id: uuid.UUID,
    payload: LearningModuleUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningModuleRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.update_learning_module(
            db,
            track_id,
            module_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/tracks/{track_id}/modules/{module_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_learning_module_endpoint(
    track_id: uuid.UUID,
    module_id: uuid.UUID,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        deleted_id = learning_service.delete_learning_module(
            db,
            track_id,
            module_id,
            if_match_version=if_match_version,
        )
    return HardDeleteResponse(id=deleted_id, deleted=True)


@router.post(
    "/tracks/{track_id}/modules/{module_id}/topics",
    response_model=LearningTopicRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_learning_topic_endpoint(
    track_id: uuid.UUID,
    module_id: uuid.UUID,
    payload: LearningTopicInput,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningTopicRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.add_learning_topic(db, track_id, module_id, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/topics/{topic_id}", response_model=LearningTopicRead, response_model_by_alias=True)
def get_learning_topic_endpoint(
    topic_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningTopicRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.get_learning_topic(db, topic_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/topics/{topic_id}",
    response_model=LearningTopicRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_learning_topic_endpoint(
    topic_id: uuid.UUID,
    payload: LearningTopicUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningTopicRead:
    with transaction_scope(session_factory) as db:
        item = learning_service.update_learning_topic(
            db,
            topic_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/topics/{topic_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_learning_topic_endpoint(
    topic_id: uuid.UUID,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        deleted_id = learning_service.delete_learning_topic(
            db,
            topic_id,
            if_match_version=if_match_version,
        )
    return HardDeleteResponse(id=deleted_id, deleted=True)


@router.post(
    "/topics/{topic_id}/activities",
    response_model=LearningActivityRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_learning_activity_endpoint(
    topic_id: uuid.UUID,
    payload: LearningActivityInput,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningActivityRead:
    with transaction_scope(session_factory) as db:
        return learning_service.add_learning_activity(
            db,
            topic_id,
            payload,
            if_match_version=if_match_version,
        )


@router.patch(
    "/topics/{topic_id}/activities/{activity_id}",
    response_model=LearningActivityRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_learning_activity_endpoint(
    topic_id: uuid.UUID,
    activity_id: uuid.UUID,
    payload: LearningActivityUpdate,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> LearningActivityRead:
    with transaction_scope(session_factory) as db:
        return learning_service.update_learning_activity(
            db,
            topic_id,
            activity_id,
            payload,
            if_match_version=if_match_version,
        )


@router.delete(
    "/topics/{topic_id}/activities/{activity_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_learning_activity_endpoint(
    topic_id: uuid.UUID,
    activity_id: uuid.UUID,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        deleted_id = learning_service.delete_learning_activity(
            db,
            topic_id,
            activity_id,
            if_match_version=if_match_version,
        )
    return HardDeleteResponse(id=deleted_id, deleted=True)


@router.post(
    "/topics/{topic_id}/questions",
    response_model=PracticeQuestionRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def add_practice_question_endpoint(
    topic_id: uuid.UUID,
    payload: PracticeQuestionInput,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PracticeQuestionRead:
    with transaction_scope(session_factory) as db:
        return learning_service.add_practice_question(
            db,
            topic_id,
            payload,
            if_match_version=if_match_version,
        )


@router.patch(
    "/topics/{topic_id}/questions/{question_id}",
    response_model=PracticeQuestionRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_practice_question_endpoint(
    topic_id: uuid.UUID,
    question_id: uuid.UUID,
    payload: PracticeQuestionUpdate,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PracticeQuestionRead:
    with transaction_scope(session_factory) as db:
        return learning_service.update_practice_question(
            db,
            topic_id,
            question_id,
            payload,
            if_match_version=if_match_version,
        )


@router.delete(
    "/topics/{topic_id}/questions/{question_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_practice_question_endpoint(
    topic_id: uuid.UUID,
    question_id: uuid.UUID,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        deleted_id = learning_service.delete_practice_question(
            db,
            topic_id,
            question_id,
            if_match_version=if_match_version,
        )
    return HardDeleteResponse(id=deleted_id, deleted=True)


@router.get("/sessions", response_model=PaginatedResponse[LearningSessionRead], response_model_by_alias=True)
def list_learning_sessions_endpoint(
    track_id: uuid.UUID | None = Query(default=None, alias="trackId"),
    topic_id: uuid.UUID | None = Query(default=None, alias="topicId"),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[LearningSessionRead]:
    with transaction_scope(session_factory) as db:
        items, total = learning_service.list_learning_sessions(
            db,
            track_id=track_id,
            topic_id=topic_id,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[LearningSessionRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "/sessions",
    response_model=LearningSessionRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_learning_session_endpoint(
    payload: LearningSessionCreate,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = learning_service.create_learning_session(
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
