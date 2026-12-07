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
from app.schemas.planning import (
    CalendarEventCreate,
    CalendarEventRead,
    CalendarEventUpdate,
    UnifiedAgendaResponse,
)

router = APIRouter(prefix="/calendar", tags=["calendar"], route_class=PreBodyGuardedRoute)


@router.get("/agenda", response_model=UnifiedAgendaResponse, response_model_by_alias=True)
def get_unified_agenda_endpoint(
    start_date: str | None = Query(default=None, alias="startDate"),
    end_date: str | None = Query(default=None, alias="endDate"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> UnifiedAgendaResponse:
    with transaction_scope(session_factory) as db:
        return planning_service.get_unified_agenda(db, start_date=start_date, end_date=end_date)


@router.get("/events", response_model=PaginatedResponse[CalendarEventRead], response_model_by_alias=True)
def list_calendar_events_endpoint(
    start_date: str | None = Query(default=None, alias="startDate"),
    end_date: str | None = Query(default=None, alias="endDate"),
    category: str | None = Query(default=None),
    page: PaginationParams = Depends(get_pagination_params),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> PaginatedResponse[CalendarEventRead]:
    with transaction_scope(session_factory) as db:
        items, total = planning_service.list_calendar_events(
            db,
            start_date=start_date,
            end_date=end_date,
            category=category,
            limit=page.limit,
            offset=page.offset,
        )
    return PaginatedResponse[CalendarEventRead](
        items=items,
        total=total,
        limit=page.limit,
        offset=page.offset,
        has_more=(page.offset + len(items)) < total,
    )


@router.post(
    "/events",
    response_model=CalendarEventRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_calendar_event_endpoint(
    payload: CalendarEventCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CalendarEventRead:
    with transaction_scope(session_factory) as db:
        item = planning_service.create_calendar_event(db, payload)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.get("/events/{event_id}", response_model=CalendarEventRead, response_model_by_alias=True)
def get_calendar_event_endpoint(
    event_id: uuid.UUID,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CalendarEventRead:
    with transaction_scope(session_factory) as db:
        item = planning_service.get_calendar_event(db, event_id)
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.patch(
    "/events/{event_id}",
    response_model=CalendarEventRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_calendar_event_endpoint(
    event_id: uuid.UUID,
    payload: CalendarEventUpdate,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CalendarEventRead:
    with transaction_scope(session_factory) as db:
        item = planning_service.update_calendar_event(
            db,
            event_id,
            payload,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item


@router.delete(
    "/events/{event_id}",
    response_model=CalendarEventRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def soft_delete_calendar_event_endpoint(
    event_id: uuid.UUID,
    response: Response,
    if_match_version: int | None = Depends(get_if_match_version),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> CalendarEventRead:
    with transaction_scope(session_factory) as db:
        item = planning_service.soft_delete_calendar_event(
            db,
            event_id,
            if_match_version=if_match_version,
        )
    response.headers["ETag"] = format_etag(item.version)
    return item
