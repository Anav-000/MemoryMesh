"""MemoryFact ORM model with bitemporal intervals and version lineage."""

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
from app.models.enums import MemoryStatus


class MemoryFact(Base):
    """Bitemporal, context-scoped memory claim version.

    Temporal semantics use half-open intervals [start, end):
    - Valid time (`valid_from`, `valid_to`): when the claim is asserted true in the world.
    - Recorded time (`recorded_from`, `recorded_to`): transaction-time window when
      this representation was active in MemoryMesh's store.
    """

    __tablename__ = "memory_facts"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending','active','historical','disputed','quarantined','needs_review')",
            name="ck_memory_facts_status",
        ),
        CheckConstraint(
            "valid_to IS NULL OR valid_to > valid_from",
            name="ck_memory_facts_valid_interval",
        ),
        CheckConstraint(
            "recorded_to IS NULL OR recorded_to > recorded_from",
            name="ck_memory_facts_recorded_interval",
        ),
        CheckConstraint(
            "confidence_score IS NULL OR (confidence_score >= 0.0 AND confidence_score <= 1.0)",
            name="ck_memory_facts_confidence_range",
        ),
        CheckConstraint(
            "version_number >= 1",
            name="ck_memory_facts_version_positive",
        ),
        Index("ix_memory_facts_entity_predicate", "entity_id", "normalized_predicate"),
        Index("ix_memory_facts_context_key", "canonical_context_key"),
        Index("ix_memory_facts_status", "status"),
        Index("ix_memory_facts_valid_interval", "valid_from", "valid_to"),
        Index("ix_memory_facts_recorded_interval", "recorded_from", "recorded_to"),
        Index("ix_memory_facts_version_group", "version_group_id", "version_number"),
        Index("ix_memory_facts_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    entity_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("entities.id", ondelete="RESTRICT"),
        nullable=False,
    )
    normalized_predicate: Mapped[str] = mapped_column(String(128), nullable=False)
    value_json: Mapped[Any] = mapped_column(JSON, nullable=False)
    statement: Mapped[str] = mapped_column(Text, nullable=False)
    context_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    canonical_context_key: Mapped[str] = mapped_column(String(1024), nullable=False)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=MemoryStatus.PENDING.value
    )

    valid_from: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    valid_to: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    recorded_from: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
    recorded_to: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    confidence_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    confidence_method: Mapped[str | None] = mapped_column(String(64), nullable=True)

    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    version_group_id: Mapped[str] = mapped_column(
        String(36), nullable=False, default=lambda: str(uuid4())
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    entity: Mapped["Entity"] = relationship(back_populates="memories")  # type: ignore[name-defined]  # noqa: F821
    evidences: Mapped[list["Evidence"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="memory",
        order_by="Evidence.ingested_at.asc()",
        passive_deletes=True,
    )
    outgoing_relationships: Mapped[list["MemoryRelationship"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        foreign_keys="MemoryRelationship.from_memory_id",
        back_populates="from_memory",
        passive_deletes=True,
    )
    incoming_relationships: Mapped[list["MemoryRelationship"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        foreign_keys="MemoryRelationship.to_memory_id",
        back_populates="to_memory",
        passive_deletes=True,
    )
