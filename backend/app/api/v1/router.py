from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.v1 import (
    attachments,
    backup_status,
    calendar,
    collections,
    databases,
    focus,
    goals,
    graph,
    inbox,
    insights,
    learning,
    lifecycle,
    notes,
    preferences,
    projects,
    resources,
    revisions,
    tags,
    tasks,
)
from app.api.v1.deps import require_api_owner

api_v1_router = APIRouter(
    prefix="/api/v1",
    dependencies=[Depends(require_api_owner)],
)

api_v1_router.include_router(collections.router)
api_v1_router.include_router(tags.router)
api_v1_router.include_router(resources.router)
api_v1_router.include_router(inbox.router)
api_v1_router.include_router(notes.router)
api_v1_router.include_router(graph.router)
api_v1_router.include_router(attachments.router)
api_v1_router.include_router(tasks.router)
api_v1_router.include_router(projects.router)
api_v1_router.include_router(goals.router)
api_v1_router.include_router(calendar.router)
api_v1_router.include_router(focus.router)
api_v1_router.include_router(learning.router)
api_v1_router.include_router(revisions.router)
api_v1_router.include_router(revisions.skills_router)
api_v1_router.include_router(databases.router)
api_v1_router.include_router(preferences.preferences_router)
api_v1_router.include_router(preferences.scratchpad_router)
api_v1_router.include_router(preferences.pinned_router)
api_v1_router.include_router(preferences.saved_views_router)
api_v1_router.include_router(preferences.activity_router)
api_v1_router.include_router(insights.dashboard_router)
api_v1_router.include_router(insights.favorites_router)
api_v1_router.include_router(insights.search_router)
api_v1_router.include_router(insights.analytics_router)
api_v1_router.include_router(insights.reviews_router)
api_v1_router.include_router(lifecycle.trash_router)
api_v1_router.include_router(lifecycle.imports_router)
api_v1_router.include_router(lifecycle.exports_router)
api_v1_router.include_router(lifecycle.workspace_router)
api_v1_router.include_router(lifecycle.deferred_router)
api_v1_router.include_router(backup_status.router)
