"""Evidence ORM model preserving immutable submitted text and provenance."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from sqlalchemy import JSON, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime


class Evidence(Base):
    """Original evidence supporting or attesting a memory fact.

    Evidence records are preserved without silent overwriting. `content_hash`
    supports integrity checking and exact-text deduplication, not truth proof.
    """

    __tablename__ = "evidences"
    __table_args__ = (
        Index("ix_evidences_memory_id", "memory_id"),
        Index("ix_evidences_source_id", "source_id"),
        Index("ix_evidences_content_hash", "content_hash"),
        Index("ix_evidences_ingested_at", "ingested_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    source_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("sources.id", ondelete="RESTRICT"),
        nullable=False,
    )
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    source_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_event_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    ingested_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )

    memory: Mapped["MemoryFact"] = relationship(back_populates="evidences")  # type: ignore[name-defined]  # noqa: F821
    source: Mapped["Source"] = relationship(back_populates="evidences")  # type: ignore[name-defined]  # noqa: F821
