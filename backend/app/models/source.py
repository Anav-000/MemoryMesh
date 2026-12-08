"""Source ORM model capturing provenance and configured trust weights."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, Float, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime


class Source(Base):
    """Provenance source record.

    Note: `trust_weight` is a configured heuristic in [0.0, 1.0], NOT a verified
    probability of factual truth. Ordinary ingestion requests cannot modify an
    existing source's trust_weight.
    """

    __tablename__ = "sources"
    __table_args__ = (
        UniqueConstraint("name", name="uq_sources_name"),
        CheckConstraint(
            "trust_weight >= 0.0 AND trust_weight <= 1.0",
            name="ck_sources_trust_weight_range",
        ),
        Index("ix_sources_source_type", "source_type"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    name: Mapped[str] = mapped_column(String(150), nullable=False)
    source_type: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    trust_weight: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    evidences: Mapped[list["Evidence"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="source",
        passive_deletes=True,
    )
