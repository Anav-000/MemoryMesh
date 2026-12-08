"""Canonical Entity query endpoints for MemoryMesh API v1."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.entity import EntityListResponse, EntityResponse
from app.schemas.health import ErrorResponse
from app.services.entity_service import get_entity_by_id, list_entities
from app.services.mappers import to_entity_response

router = APIRouter(prefix="/entities", tags=["Entities"])


@router.get(
    "",
    response_model=EntityListResponse,
    status_code=status.HTTP_200_OK,
    summary="List canonical entities",
)
def get_entities(
    entity_type: str | None = Query(default=None, max_length=64),
    name: str | None = Query(default=None, max_length=255),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> EntityListResponse:
    items, total = list_entities(
        db,
        entity_type=entity_type,
        name=name,
        limit=limit,
        offset=offset,
    )
    return EntityListResponse(
        items=[to_entity_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{entity_id}",
    response_model=EntityResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Entity not found"}},
    summary="Get canonical entity by ID",
)
def get_entity(
    entity_id: UUID,
    db: Session = Depends(get_db),
) -> EntityResponse:
    entity = get_entity_by_id(db, entity_id)
    return to_entity_response(entity)
