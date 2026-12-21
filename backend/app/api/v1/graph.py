from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import (
    PreBodyGuardedRoute,
    get_idempotency_key,
    get_session_factory_dep,
    get_settings_dep,
    require_api_mutation,
)
from app.core.config import AppSecuritySettings
from app.database.session import transaction_scope
from app.domains import graph_service
from app.schemas.common import HardDeleteResponse
from app.schemas.notes_library import (
    BacklinksResponse,
    GraphEntityTypeLiteral,
    KnowledgeGraphResponse,
    RelationCreateRequest,
    RelationRead,
)

router = APIRouter(prefix="/graph", tags=["graph"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=KnowledgeGraphResponse, response_model_by_alias=True)
def get_knowledge_graph_endpoint(
    entity_types: list[GraphEntityTypeLiteral] | None = Query(default=None, alias="entityTypes"),
    focus_entity_type: GraphEntityTypeLiteral | None = Query(default=None, alias="focusEntityType"),
    focus_entity_id: uuid.UUID | None = Query(default=None, alias="focusEntityId"),
    depth: int = Query(default=1, ge=1, le=3),
    search: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=250, ge=1, le=500),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> KnowledgeGraphResponse:
    with transaction_scope(session_factory) as db:
        return graph_service.get_knowledge_graph(
            db,
            entity_types=list(entity_types) if entity_types else None,
            focus_entity_type=focus_entity_type,
            focus_entity_id=focus_entity_id,
            depth=depth,
            search=search,
            limit=limit,
        )


@router.get(
    "/backlinks/{entity_type}/{entity_id}",
    response_model=BacklinksResponse,
    response_model_by_alias=True,
)
def get_backlinks_endpoint(
    entity_type: GraphEntityTypeLiteral,
    entity_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> BacklinksResponse:
    with transaction_scope(session_factory) as db:
        return graph_service.get_backlinks_for_entity(
            db,
            target_type=entity_type,
            target_id=entity_id,
        )


@router.post(
    "/relations",
    response_model=RelationRead,
    response_model_by_alias=True,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_api_mutation)],
)
def create_relation_endpoint(
    payload: RelationCreateRequest,
    idempotency_key: str | None = Depends(get_idempotency_key),
    settings: AppSecuritySettings = Depends(get_settings_dep),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> JSONResponse:
    with transaction_scope(session_factory) as db:
        body, status_code, replayed = graph_service.create_relation_edge(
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


@router.delete(
    "/relations/{relation_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_relation_endpoint(
    relation_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        graph_service.delete_relation_edge(db, relation_id)
    return HardDeleteResponse(id=relation_id, deleted=True)


@router.delete(
    "/note-links/{source_note_id}/{target_note_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_note_link_endpoint(
    source_note_id: uuid.UUID,
    target_note_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        graph_service.delete_note_wiki_link(
            db,
            source_note_id=source_note_id,
            target_note_id=target_note_id,
        )
    return HardDeleteResponse(id=target_note_id, deleted=True)
