"""Knowledge graph API endpoints backed by NetworkX & persisted SQLite data."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.enums import MemoryStatus
from app.schemas.graph import GraphResponse
from app.schemas.health import ErrorResponse
from app.services.graph.graph_builder import (
    build_knowledge_graph,
    build_memory_neighborhood,
)
from app.services.mappers import to_graph_response

router = APIRouter(prefix="/graph", tags=["Knowledge Graph"])


@router.get(
    "",
    response_model=GraphResponse,
    status_code=status.HTTP_200_OK,
    summary="Build bounded knowledge graph over persisted entities, sources, and memories",
)
def get_knowledge_graph(
    entity_id: UUID | None = Query(default=None),
    status_filter: MemoryStatus | None = Query(default=None, alias="status"),
    relationship_type: str | None = Query(default=None, max_length=32),
    include_historical: bool = Query(default=False),
    include_sources: bool = Query(default=True),
    limit: int = Query(default=150, ge=1, le=500),
    db: Session = Depends(get_db),
) -> GraphResponse:
    res = build_knowledge_graph(
        db,
        entity_id=entity_id,
        status_filter=status_filter,
        relationship_type=relationship_type.strip() if relationship_type else None,
        include_historical=include_historical,
        include_sources=include_sources,
        limit=limit,
    )
    return to_graph_response(res)


@router.get(
    "/memories/{memory_id}",
    response_model=GraphResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Memory not found"}},
    summary="Build bounded knowledge graph neighborhood centered around a memory",
)
def get_memory_graph_neighborhood(
    memory_id: UUID,
    depth: int = Query(default=2, ge=1, le=6),
    include_historical: bool = Query(default=True),
    include_sources: bool = Query(default=True),
    limit: int = Query(default=150, ge=1, le=500),
    db: Session = Depends(get_db),
) -> GraphResponse:
    res = build_memory_neighborhood(
        db,
        memory_id=memory_id,
        depth=depth,
        include_historical=include_historical,
        include_sources=include_sources,
        limit=limit,
    )
    return to_graph_response(res)
