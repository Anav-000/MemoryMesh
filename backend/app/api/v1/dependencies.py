"""Dependency registration endpoints (`dependent depends_on prerequisite`)."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.graph import (
    DependencyCreateRequest,
    DependencyEdgeDetailResponse,
)
from app.schemas.health import ErrorResponse
from app.services.graph.dependency_service import (
    ResolvedDependencyEntry,
    register_dependency,
)
from app.services.mappers import to_dependency_edge_response

router = APIRouter(prefix="/dependencies", tags=["Dependencies"])


@router.post(
    "",
    response_model=DependencyEdgeDetailResponse,
    status_code=status.HTTP_201_CREATED,
    responses={
        400: {"model": ErrorResponse, "description": "Self-dependency rejected"},
        404: {"model": ErrorResponse, "description": "Referenced memory not found"},
        409: {"model": ErrorResponse, "description": "Duplicate or cyclic dependency"},
    },
    summary="Register a validated version-aware memory dependency",
    description=(
        "Creates `dependent_memory_id depends_on prerequisite_memory_id`, meaning "
        "dependent memory A may require review when prerequisite B changes."
    ),
)
def create_dependency(
    request: Request,
    payload: DependencyCreateRequest,
    db: Session = Depends(get_db),
) -> DependencyEdgeDetailResponse:
    request_id = getattr(request.state, "request_id", None)
    rel, _dep_mem, prereq_mem = register_dependency(
        db,
        dependent_memory_id=payload.dependent_memory_id,
        prerequisite_memory_id=payload.prerequisite_memory_id,
        version_pinned=payload.version_pinned,
        rationale=payload.rationale,
        metadata=payload.metadata,
        request_id=request_id,
    )
    return to_dependency_edge_response(
        ResolvedDependencyEntry(
            relationship=rel,
            related_memory=prereq_mem,
            resolved_via="pinned_version" if rel.version_pinned else "version_group",
        )
    )
