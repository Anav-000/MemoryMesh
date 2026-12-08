"""Aggregated Phase 5 Overview endpoint backed strictly by persisted SQLite state."""

from fastapi import APIRouter, Depends, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.session import get_db
from app.models.entity import Entity
from app.models.enums import MemoryStatus
from app.models.impact import ImpactReport
from app.models.memory import MemoryFact
from app.models.decision import ReconciliationDecision
from app.models.source import Source
from app.schemas.audit import AuditEventResponse
from app.schemas.overview import (
    LifecycleDistributionResponse,
    OverviewMetricsResponse,
)
from app.services.graph.impact_service import (
    get_current_statuses_by_group,
    list_impact_reports,
    list_outstanding_reviews,
)
from app.services.mappers import to_decision_response, to_impact_report_response
from app.services.memory_query_service import list_audit_events
from app.services.reconciliation.service import list_decisions

router = APIRouter(prefix="/overview", tags=["Overview"])


@router.get(
    "",
    response_model=OverviewMetricsResponse,
    status_code=status.HTTP_200_OK,
    summary="Aggregated real database inventory, lifecycle distribution, and activity feed",
)
def get_overview_metrics(db: Session = Depends(get_db)) -> OverviewMetricsResponse:
    logical_groups = (
        db.scalar(select(func.count(func.distinct(MemoryFact.version_group_id)))) or 0
    )
    stored_versions = db.scalar(select(func.count()).select_from(MemoryFact)) or 0
    current_open = (
        db.scalar(
            select(func.count())
            .select_from(MemoryFact)
            .where(MemoryFact.recorded_to.is_(None))
        )
        or 0
    )

    open_status_rows = db.execute(
        select(MemoryFact.status, func.count())
        .where(MemoryFact.recorded_to.is_(None))
        .group_by(MemoryFact.status)
    ).all()
    counts_map = {str(s): int(c) for s, c in open_status_rows}

    total_sources = db.scalar(select(func.count()).select_from(Source)) or 0
    total_entities = db.scalar(select(func.count()).select_from(Entity)) or 0
    total_decisions = db.scalar(select(func.count()).select_from(ReconciliationDecision)) or 0
    total_reports = db.scalar(select(func.count()).select_from(ImpactReport)) or 0

    _, outstanding_total = list_outstanding_reviews(db, limit=1, offset=0)
    recent_decisions, _ = list_decisions(db, limit=6, offset=0)
    recent_reports, _ = list_impact_reports(db, limit=5, offset=0)
    statuses_by_group = get_current_statuses_by_group(db, recent_reports)
    recent_audits, _ = list_audit_events(db, limit=6, offset=0)

    return OverviewMetricsResponse(
        logical_memory_groups=int(logical_groups),
        stored_version_records=int(stored_versions),
        current_open_records=int(current_open),
        lifecycle_distribution=LifecycleDistributionResponse(
            active=counts_map.get(MemoryStatus.ACTIVE.value, 0),
            pending=counts_map.get(MemoryStatus.PENDING.value, 0),
            historical=counts_map.get(MemoryStatus.HISTORICAL.value, 0),
            disputed=counts_map.get(MemoryStatus.DISPUTED.value, 0),
            quarantined=counts_map.get(MemoryStatus.QUARANTINED.value, 0),
            needs_review=counts_map.get(MemoryStatus.NEEDS_REVIEW.value, 0),
        ),
        outstanding_review_count=int(outstanding_total),
        total_sources=int(total_sources),
        total_entities=int(total_entities),
        total_decisions=int(total_decisions),
        total_impact_reports=int(total_reports),
        recent_decisions=[to_decision_response(d) for d in recent_decisions],
        recent_impact_reports=[
            to_impact_report_response(r, current_statuses_by_group=statuses_by_group)
            for r in recent_reports
        ],
        recent_audit_events=[AuditEventResponse.model_validate(a) for a in recent_audits],
    )
