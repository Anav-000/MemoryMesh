"""Append-only Audit Event query endpoints for MemoryMesh API v1."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.schemas.audit import AuditEventListResponse, AuditEventResponse
from app.services.memory_query_service import list_audit_events

router = APIRouter(prefix="/audit", tags=["Audit"])


@router.get(
    "/events",
    response_model=AuditEventListResponse,
    status_code=status.HTTP_200_OK,
    summary="List append-only audit events",
)
def get_audit_events(
    event_type: str | None = Query(default=None, max_length=64),
    memory_id: UUID | None = Query(default=None),
    request_id: str | None = Query(default=None, max_length=64),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> AuditEventListResponse:
    items, total = list_audit_events(
        db,
        event_type=event_type,
        memory_id=memory_id,
        request_id=request_id,
        limit=limit,
        offset=offset,
    )
    return AuditEventListResponse(
        items=[AuditEventResponse.model_validate(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )
