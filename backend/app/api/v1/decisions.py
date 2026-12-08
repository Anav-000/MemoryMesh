"""Reconciliation decision preview, apply, and history endpoints."""

from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.models.enums import DecisionStatus, ReconciliationDecisionType
from app.schemas.health import ErrorResponse
from app.schemas.reconciliation import (
    DecisionApplyResponse,
    DecisionListResponse,
    ReconciliationDecisionResponse,
)
from app.services.mappers import to_decision_response
from app.services.reconciliation.service import (
    apply_reconciliation_decision,
    get_decision_by_id,
    list_decisions,
)

router = APIRouter(prefix="/decisions", tags=["Reconciliation"])


def _resolve_settings(request: Request) -> Settings:
    app_settings = getattr(request.app.state, "settings", None)
    return app_settings if isinstance(app_settings, Settings) else get_settings()


@router.get(
    "",
    response_model=DecisionListResponse,
    status_code=status.HTTP_200_OK,
    summary="List reconciliation decision previews and applied records",
)
def get_decisions(
    incoming_memory_id: UUID | None = Query(default=None),
    decision_type: ReconciliationDecisionType | None = Query(default=None),
    decision_status: DecisionStatus | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> DecisionListResponse:
    items, total = list_decisions(
        db,
        incoming_memory_id=incoming_memory_id,
        decision_type=decision_type.value if decision_type else None,
        decision_status=decision_status.value if decision_status else None,
        limit=limit,
        offset=offset,
    )
    return DecisionListResponse(
        items=[to_decision_response(item) for item in items],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{decision_id}",
    response_model=ReconciliationDecisionResponse,
    status_code=status.HTTP_200_OK,
    responses={404: {"model": ErrorResponse, "description": "Decision not found"}},
    summary="Get reconciliation decision details by ID",
)
def get_decision(
    decision_id: UUID,
    db: Session = Depends(get_db),
) -> ReconciliationDecisionResponse:
    decision = get_decision_by_id(db, decision_id)
    return to_decision_response(decision)


@router.post(
    "/{decision_id}/apply",
    response_model=DecisionApplyResponse,
    status_code=status.HTTP_200_OK,
    responses={
        404: {"model": ErrorResponse, "description": "Decision not found"},
        409: {"model": ErrorResponse, "description": "Stale preview or conflicting state"},
    },
    summary="Atomically apply a valid reconciliation decision preview",
    description=(
        "Validates state fingerprint freshness, executes the server-generated bitemporal "
        "change plan, preserves prior recorded-time representations, records relationships "
        "and audit events, and safely replays if already applied."
    ),
)
def apply_decision(
    request: Request,
    response: Response,
    decision_id: UUID,
    db: Session = Depends(get_db),
    settings: Settings = Depends(_resolve_settings),
) -> DecisionApplyResponse:
    request_id = getattr(request.state, "request_id", None)
    decision, replayed = apply_reconciliation_decision(
        db,
        decision_id=decision_id,
        settings=settings,
        request_id=request_id,
    )
    if not replayed:
        response.status_code = status.HTTP_200_OK
    return DecisionApplyResponse(
        idempotent_replay=replayed,
        decision=to_decision_response(decision),
    )
