"""MemoryRelationship ORM model for directed dependency and conflict edges."""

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
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime


class MemoryRelationship(Base):
    """Directed relationship edge between two memory facts.

    Direction convention for `depends_on`:
    `from_memory_id = A`, `to_memory_id = B`, `relationship_type = "depends_on"`
    means **A depends_on B**: memory A may require review when memory B changes.
    """

    __tablename__ = "memory_relationships"
    __table_args__ = (
        CheckConstraint(
            "relationship_type IN ('supports','contradicts','supersedes','depends_on','duplicates','related_to')",
            name="ck_memory_relationships_type",
        ),
        CheckConstraint(
            "from_memory_id != to_memory_id",
            name="ck_memory_relationships_no_self_ref",
        ),
        UniqueConstraint(
            "from_memory_id",
            "to_memory_id",
            "relationship_type",
            name="uq_memory_relationships_edge",
        ),
        Index("ix_memory_relationships_from", "from_memory_id"),
        Index("ix_memory_relationships_to", "to_memory_id"),
        Index("ix_memory_relationships_type", "relationship_type"),
        Index("ix_memory_relationships_from_group", "from_version_group_id"),
        Index("ix_memory_relationships_to_group", "to_version_group_id"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    from_memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    to_memory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("memory_facts.id", ondelete="RESTRICT"),
        nullable=False,
    )
    relationship_type: Mapped[str] = mapped_column(String(32), nullable=False)
    from_version_group_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    to_version_group_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    version_pinned: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("0")
    )
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )

    from_memory: Mapped["MemoryFact"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        foreign_keys=[from_memory_id],
        back_populates="outgoing_relationships",
    )
    to_memory: Mapped["MemoryFact"] = relationship(  # type: ignore[name-defined]  # noqa: F821
        foreign_keys=[to_memory_id],
        back_populates="incoming_relationships",
    )
