"""ReconciliationDecision ORM model for versioned preview and applied decisions."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime
from app.models.enums import DecisionStatus


class ReconciliationDecision(Base):
    """Persistent preview and applied trace for Phase 3 memory reconciliation.

    Stores the server-constructed change plan, evidence scoring breakdown,
    policy version, and state fingerprint so stale previews are rejected (HTTP 409)
    and repeated applications remain idempotent.
    """

    __tablename__ = "reconciliation_decisions"
    __table_args__ = (
        CheckConstraint(
            "decision_type IN ('replace','modify','coexist','reject','merge','dispute','needs_review','admit')",
            name="ck_reconciliation_decisions_type",
        ),
        CheckConstraint(
            "decision_status IN ('preview','applied','stale','superseded')",
            name="ck_reconciliation_decisions_status",
        ),
        CheckConstraint(
            "evidence_score IS NULL OR (evidence_score >= 0.0 AND evidence_score <= 1.0)",
            name="ck_reconciliation_decisions_evidence_score_range",
        ),
        Index("ix_reconciliation_decisions_incoming", "incoming_memory_id"),
        Index("ix_reconciliation_decisions_analysis", "analysis_id"),
        Index("ix_reconciliation_decisions_status", "decision_status"),
        Index("ix_reconciliation_decisions_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    incoming_memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("claim_analyses.id", ondelete="RESTRICT"),
        nullable=False,
    )
    policy_version: Mapped[str] = mapped_column(String(64), nullable=False)
    decision_type: Mapped[str] = mapped_column(String(32), nullable=False)
    decision_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=DecisionStatus.PREVIEW.value
    )
    candidate_memory_ids_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    evidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    evidence_method: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence_breakdown_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    explanation: Mapped[str] = mapped_column(Text, nullable=False)
    reason_codes_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    proposed_changes_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    state_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
    applied_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    applied_result_json: Mapped[dict[str, Any] | None] = mapped_column(
        JSON, nullable=True
    )

    incoming_memory: Mapped["MemoryFact"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        foreign_keys=[incoming_memory_id]
    )
    analysis: Mapped["ClaimAnalysis"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        foreign_keys=[analysis_id]
    )
