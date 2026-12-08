"""Persistent ClaimAnalysis and candidate comparison ORM models."""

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
    Integer,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime


class ClaimAnalysis(Base):
    """Persisted Phase 2 semantic & NLI analysis report for an incoming claim.

    Analyses are non-mutating: they never change MemoryFact status or intervals.
    Because underlying memories or policies may change later, `incoming_content_hash`
    and `analysis_config_version` allow Phase 3 to detect stale analyses.
    """

    __tablename__ = "claim_analyses"
    __table_args__ = (
        CheckConstraint(
            "status IN ('completed','failed','model_unavailable')",
            name="ck_claim_analyses_status",
        ),
        CheckConstraint("duration_ms >= 0.0", name="ck_claim_analyses_duration_nonneg"),
        Index("ix_claim_analyses_incoming_memory", "incoming_memory_id"),
        Index("ix_claim_analyses_classification", "overall_classification"),
        Index("ix_claim_analyses_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    incoming_memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    incoming_version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    incoming_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    embedding_model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    embedding_model_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    nli_model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    nli_model_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    analysis_config_version: Mapped[str] = mapped_column(String(64), nullable=False)
    overall_classification: Mapped[str] = mapped_column(String(64), nullable=False)
    explanations_json: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    candidate_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")
    error_detail: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    incoming_memory: Mapped["MemoryFact"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        foreign_keys=[incoming_memory_id]
    )
    candidate_results: Mapped[list["AnalysisCandidateComparison"]] = relationship(
        back_populates="analysis",
        order_by="AnalysisCandidateComparison.rank_order.asc()",
        cascade="all, delete-orphan",
    )


class AnalysisCandidateComparison(Base):
    """Per-candidate comparison details persisted under a ClaimAnalysis."""

    __tablename__ = "analysis_candidate_comparisons"
    __table_args__ = (
        Index("ix_analysis_candidates_analysis_id", "analysis_id"),
        Index("ix_analysis_candidates_candidate_memory", "candidate_memory_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    analysis_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("claim_analyses.id", ondelete="CASCADE"),
        nullable=False,
    )
    candidate_memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    candidate_version_number: Mapped[int] = mapped_column(Integer, nullable=False)
    candidate_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    rank_order: Mapped[int] = mapped_column(Integer, nullable=False)
    selection_reasons_json: Mapped[list[str]] = mapped_column(
        JSON, nullable=False, default=list
    )
    semantic_similarity: Mapped[float] = mapped_column(Float, nullable=False)
    nli_result_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    context_comparison_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    temporal_comparison_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    structured_comparison_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    classification: Mapped[str] = mapped_column(String(64), nullable=False)
    explanation: Mapped[str] = mapped_column(Text, nullable=False)

    analysis: Mapped["ClaimAnalysis"] = relationship(back_populates="candidate_results")
    candidate_memory: Mapped["MemoryFact"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        foreign_keys=[candidate_memory_id]
    )
