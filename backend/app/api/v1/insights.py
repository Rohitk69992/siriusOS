from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import PreBodyGuardedRoute, get_session_factory_dep, require_api_mutation
from app.database.session import transaction_scope
from app.domains import insights_service
from app.schemas.workspace_lifecycle import (
    AnalyticsOverviewResponse,
    DashboardSummaryResponse,
    FavoriteItemRead,
    GlobalSearchResponse,
    ReviewResponse,
    ReviewUpsertRequest,
)

dashboard_router = APIRouter(prefix="/dashboard", tags=["dashboard"], route_class=PreBodyGuardedRoute)
favorites_router = APIRouter(prefix="/favorites", tags=["favorites"], route_class=PreBodyGuardedRoute)
search_router = APIRouter(prefix="/search", tags=["search"], route_class=PreBodyGuardedRoute)
analytics_router = APIRouter(prefix="/analytics", tags=["analytics"], route_class=PreBodyGuardedRoute)
reviews_router = APIRouter(prefix="/reviews", tags=["reviews"], route_class=PreBodyGuardedRoute)


@dashboard_router.get("/summary", response_model=DashboardSummaryResponse, response_model_by_alias=True)
def get_dashboard_summary_endpoint(
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> DashboardSummaryResponse:
    with transaction_scope(session_factory) as db:
        return insights_service.get_dashboard_summary(db)


@favorites_router.get("", response_model=list[FavoriteItemRead], response_model_by_alias=True)
def list_favorites_endpoint(
    entity_type: str | None = Query(default=None, alias="entityType"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> list[FavoriteItemRead]:
    with transaction_scope(session_factory) as db:
        return insights_service.list_favorites(db, entity_type=entity_type)


@search_router.get("", response_model=GlobalSearchResponse, response_model_by_alias=True)
def global_search_endpoint(
    q: str = Query(min_length=1, max_length=200),
    entity_types: list[str] | None = Query(default=None, alias="entityType"),
    include_archived: bool = Query(default=False, alias="includeArchived"),
    limit: int = Query(default=50, ge=1, le=200),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> GlobalSearchResponse:
    with transaction_scope(session_factory) as db:
        return insights_service.global_search(
            db,
            query=q,
            entity_types=entity_types,
            include_archived=include_archived,
            limit=limit,
        )


@analytics_router.get("/overview", response_model=AnalyticsOverviewResponse, response_model_by_alias=True)
def get_analytics_overview_endpoint(
    window: str = Query(default="weekly"),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> AnalyticsOverviewResponse:
    with transaction_scope(session_factory) as db:
        return insights_service.get_analytics_overview(db, window=window)


@reviews_router.get(
    "/{period_type}/{period_key}",
    response_model=ReviewResponse,
    response_model_by_alias=True,
)
def get_review_endpoint(
    period_type: str,
    period_key: str,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ReviewResponse:
    with transaction_scope(session_factory) as db:
        return insights_service.get_review(db, period_type=period_type, period_key=period_key)


@reviews_router.put(
    "/{period_type}/{period_key}",
    response_model=ReviewResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def upsert_review_endpoint(
    period_type: str,
    period_key: str,
    payload: ReviewUpsertRequest,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> ReviewResponse:
    with transaction_scope(session_factory) as db:
        return insights_service.upsert_review_reflection(
            db,
            period_type=period_type,
            period_key=period_key,
            payload=payload,
        )
