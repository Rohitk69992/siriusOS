from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session, sessionmaker

from app.api.v1.deps import PreBodyGuardedRoute, get_session_factory_dep, require_api_mutation
from app.database.session import transaction_scope
from app.domains import knowledge_service
from app.schemas.common import HardDeleteResponse
from app.schemas.knowledge import TagCreate, TagRead, TagUpdate

router = APIRouter(prefix="/tags", tags=["tags"], route_class=PreBodyGuardedRoute)


@router.get("", response_model=list[TagRead], response_model_by_alias=True)
def list_tags_endpoint(
    search: str | None = Query(default=None, max_length=80),
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> list[TagRead]:
    with transaction_scope(session_factory) as db:
        return knowledge_service.list_tags(db, search=search)


@router.post(
    "",
    response_model=TagRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def create_tag_endpoint(
    payload: TagCreate,
    response: Response,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> TagRead:
    with transaction_scope(session_factory) as db:
        tag, created = knowledge_service.create_or_get_tag(db, payload)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return tag


@router.patch(
    "/{tag_id}",
    response_model=TagRead,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def update_tag_endpoint(
    tag_id: uuid.UUID,
    payload: TagUpdate,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> TagRead:
    with transaction_scope(session_factory) as db:
        return knowledge_service.update_tag(db, tag_id, payload)


@router.delete(
    "/{tag_id}",
    response_model=HardDeleteResponse,
    response_model_by_alias=True,
    dependencies=[Depends(require_api_mutation)],
)
def delete_tag_endpoint(
    tag_id: uuid.UUID,
    session_factory: sessionmaker[Session] = Depends(get_session_factory_dep),
) -> HardDeleteResponse:
    with transaction_scope(session_factory) as db:
        knowledge_service.delete_tag(db, tag_id)
    return HardDeleteResponse(id=tag_id, deleted=True)
