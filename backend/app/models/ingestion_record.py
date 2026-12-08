"""IngestionRecord ORM model for safe idempotent ingestion retries."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.db.types import UTCDateTime
from app.models.enums import IngestionStatus


class IngestionRecord(Base):
    """Tracks idempotency keys and canonical request hashes for memory ingestion."""

    __tablename__ = "ingestion_records"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_ingestion_records_idempotency_key"),
        Index("ix_ingestion_records_memory_id", "memory_id"),
        Index("ix_ingestion_records_created_at", "created_at"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    idempotency_key: Mapped[str] = mapped_column(String(128), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    ingestion_status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=IngestionStatus.COMPLETED.value
    )
    memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    evidence_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("evidences.id", ondelete="RESTRICT"),
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
