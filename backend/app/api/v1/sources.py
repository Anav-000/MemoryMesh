"""Provenance Source endpoints for MemoryMesh API v1."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.health import ErrorResponse
from app.schemas.source import SourceCreateRequest, SourceListResponse, SourceResponse
from app.services.mappers import to_source_response
from app.services.source_service import create_source, get_source_by_id, list_sources

router = APIRouter(prefix="/sources", tags=["Sources"])


@router.post(
    "",
    response_model=SourceResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse, "description": "Duplicate source name"}},
    summary="Register provenance source",
    description=(
        "Register a named provenance source with a configured heuristic trust weight in [0.0, 1.0]. "
        "Trust weights are administrative heuristics, not verified probabilities of truth."
    ),
)
def register_source(
    request: Request,
    payload: SourceCreateRequest,
    db: Session = Depends(get_db),
) -> SourceResponse:
    request_id = getattr(request.state, "request_id", None)
    source = create_source(db, payload, request_id=request_id)
    return to_source_response(source)


@router.get(
    "",
    response_model=SourceListResponse,
    status_code=status.HTTP_200_OK,
    summary="List registered provenance sources",
)
def get_sources(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> SourceListResponse:
    items, total = list_sources(db, limit=limit, offset=offset)
    return SourceListResponse(
        items=[to_source_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{source_id}",
    response_model=SourceResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Source not found"}},
    summary="Get provenance source by ID",
)
def get_source(
    source_id: UUID,
    db: Session = Depends(get_db),
) -> SourceResponse:
    source = get_source_by_id(db, source_id)
    return to_source_response(source)
