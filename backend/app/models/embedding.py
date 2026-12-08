"""Persistent semantic embedding ORM model."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime


class MemoryEmbedding(Base):
    """Persistent float32 embedding vector for a MemoryFact's canonical claim text."""

    __tablename__ = "memory_embeddings"
    __table_args__ = (
        UniqueConstraint(
            "memory_id",
            "model_id",
            "model_revision",
            name="uq_memory_embeddings_mem_model_rev",
        ),
        CheckConstraint("vector_dim > 0", name="ck_memory_embeddings_dim_positive"),
        Index("ix_memory_embeddings_memory_id", "memory_id"),
        Index("ix_memory_embeddings_model", "model_id", "model_revision"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    model_id: Mapped[str] = mapped_column(String(200), nullable=False)
    model_revision: Mapped[str] = mapped_column(String(64), nullable=False)
    vector_dim: Mapped[int] = mapped_column(Integer, nullable=False)
    vector_blob: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    input_text: Mapped[str] = mapped_column(Text, nullable=False)
    input_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    memory: Mapped["MemoryFact"] = relationship()  # type: ignore[name-defined]  # noqa: F821
