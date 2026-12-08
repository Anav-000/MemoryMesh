"""Pydantic schema for Phase 5 aggregated Intelligence Operations Overview."""

from __future__ import annotations

from pydantic import BaseModel

from app.schemas.audit import AuditEventResponse
from app.schemas.graph import ImpactReportResponse
from app.schemas.reconciliation import ReconciliationDecisionResponse


class LifecycleDistributionResponse(BaseModel):
    """Open (current recorded_to IS NULL) counts per lifecycle status across logical claims."""

    active: int
    pending: int
    historical: int
    disputed: int
    quarantined: int
    needs_review: int


class OverviewMetricsResponse(BaseModel):
    """Real database telemetry distinguishing logical facts from stored version records."""

    logical_memory_groups: int
    stored_version_records: int
    current_open_records: int
    lifecycle_distribution: LifecycleDistributionResponse
    outstanding_review_count: int
    total_sources: int
    total_entities: int
    total_decisions: int
    total_impact_reports: int
    recent_decisions: list[ReconciliationDecisionResponse]
    recent_impact_reports: list[ImpactReportResponse]
    recent_audit_events: list[AuditEventResponse]
