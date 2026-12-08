"""Entity ORM model representing a distinct subject in MemoryMesh."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.db.types import UTCDateTime


class Entity(Base):
    """Canonical entity record.

    Different real-world entities are never automatically merged solely due to
    lexical similarity. Uniqueness is enforced strictly on (normalized_name, entity_type).
    """

    __tablename__ = "entities"
    __table_args__ = (
        UniqueConstraint(
            "normalized_name",
            "entity_type",
            name="uq_entities_normalized_name_type",
        ),
        Index("ix_entities_entity_type", "entity_type"),
    )

    id: Mapped[str] = mapped_column(
        String(36), primary_key=True, default=lambda: str(uuid4())
    )
    canonical_name: Mapped[str] = mapped_column(String(255), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(255), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        UTCDateTime, nullable=False, default=lambda: datetime.now(UTC)
    )

    memories: Mapped[list["MemoryFact"]] = relationship(  # type: ignore[name-defined]  # noqa: F821
        back_populates="entity",
        passive_deletes=True,
    )
