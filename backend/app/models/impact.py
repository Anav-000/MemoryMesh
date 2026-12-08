"""ImpactReport and ImpactReportItem ORM models for Phase 4 dependency impact analysis."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime
from app.models.enums import ImpactItemReviewStatus, ImpactReportReviewStatus


class ImpactReport(Base):
    """Immutable snapshot of downstream impact detected when authoritative memory changed."""

    __tablename__ = "impact_reports"
    __table_args__ = (
        CheckConstraint(
            "review_status IN ('no_impact','open','partially_resolved','resolved')",
            name="ck_impact_reports_review_status",
        ),
        CheckConstraint(
            "directly_affected_count >= 0 AND transitively_affected_count >= 0 AND total_affected_count >= 0",
            name="ck_impact_reports_counts_non_negative",
        ),
        CheckConstraint(
            "traversal_max_depth >= 1 AND traversal_max_nodes >= 1",
            name="ck_impact_reports_limits_positive",
        ),
        Index("ix_impact_reports_trigger_group", "trigger_memory_group_id"),
        Index("ix_impact_reports_review_status", "review_status"),
        Index("ix_impact_reports_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    reconciliation_decision_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("reconciliation_decisions.id", ondelete="RESTRICT"),
        nullable=True,
        unique=True,
    )
    trigger_memory_group_id: Mapped[str] = mapped_column(String(36), nullable=False)
    old_version_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    new_version_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    trigger_decision_type: Mapped[str] = mapped_column(String(32), nullable=False)
    trigger_reason: Mapped[str] = mapped_column(Text, nullable=False)
    old_value_json: Mapped[Any] = mapped_column(JSON, nullable=True)
    new_value_json: Mapped[Any] = mapped_column(JSON, nullable=False)

    directly_affected_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    transitively_affected_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    total_affected_count: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0
    )
    traversal_max_depth: Mapped[int] = mapped_column(Integer, nullable=False)
    traversal_max_nodes: Mapped[int] = mapped_column(Integer, nullable=False)
    truncated: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    cycle_detected: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    cycle_paths_json: Mapped[list[Any]] = mapped_column(
        JSON, nullable=False, default=list
    )
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ImpactReportReviewStatus.OPEN.value
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    items: Mapped[list["ImpactReportItem"]] = relationship(
        back_populates="report",
        cascade="all, delete-orphan",
        order_by="ImpactReportItem.impact_depth.asc(), ImpactReportItem.id.asc()",
    )


class ImpactReportItem(Base):
    """Per-dependent-memory snapshot captured at impact report execution time."""

    __tablename__ = "impact_report_items"
    __table_args__ = (
        CheckConstraint(
            "impact_classification IN ('direct_impact','transitive_impact','no_impact','requires_review','unresolved_or_truncated')",
            name="ck_impact_report_items_classification",
        ),
        CheckConstraint(
            "review_status IN ('pending_review','resolved_by_reconciliation','confirmed_by_human_review','retracted_historical','informational')",
            name="ck_impact_report_items_review_status",
        ),
        CheckConstraint("impact_depth >= 1", name="ck_impact_report_items_depth"),
        Index("ix_impact_report_items_report", "report_id"),
        Index("ix_impact_report_items_affected_group", "affected_version_group_id"),
        Index("ix_impact_report_items_review_status", "review_status"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    report_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("impact_reports.id", ondelete="CASCADE"),
        nullable=False,
    )
    affected_memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    affected_version_group_id: Mapped[str] = mapped_column(String(36), nullable=False)
    revalidated_memory_id: Mapped[str | None] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=True,
    )
    impact_classification: Mapped[str] = mapped_column(String(32), nullable=False)
    impact_depth: Mapped[int] = mapped_column(Integer, nullable=False)
    entity_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_predicate: Mapped[str] = mapped_column(String(128), nullable=False)
    current_value_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    previous_status: Mapped[str] = mapped_column(String(32), nullable=False)
    resulting_status: Mapped[str] = mapped_column(String(32), nullable=False)
    dependency_path_json: Mapped[list[dict[str, Any]]] = mapped_column(
        JSON, nullable=False, default=list
    )
    impact_reason: Mapped[str] = mapped_column(Text, nullable=False)
    review_recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    heuristic_priority_label: Mapped[str] = mapped_column(String(32), nullable=False)
    review_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ImpactItemReviewStatus.PENDING_REVIEW.value
    )
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    report: Mapped["ImpactReport"] = relationship(back_populates="items")
