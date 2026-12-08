"""Entity query services."""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.canonical import normalize_entity_name
from app.core.exceptions import NotFoundError
from app.models.entity import Entity


def list_entities(
    db: Session,
    *,
    entity_type: str | None = None,
    name: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Entity], int]:
    """List canonical entities with optional exact normalized filters."""
    stmt = select(Entity)
    count_stmt = select(func.count()).select_from(Entity)

    if entity_type is not None:
        norm_type = entity_type.strip().lower()
        stmt = stmt.where(Entity.entity_type == norm_type)
        count_stmt = count_stmt.where(Entity.entity_type == norm_type)

    if name is not None:
        norm_name = normalize_entity_name(name)
        stmt = stmt.where(Entity.normalized_name == norm_name)
        count_stmt = count_stmt.where(Entity.normalized_name == norm_name)

    total = db.scalar(count_stmt) or 0
    items = list(
        db.scalars(
            stmt.order_by(Entity.created_at.asc(), Entity.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, int(total)


def get_entity_by_id(db: Session, entity_id: UUID) -> Entity:
    """Retrieve an entity by UUID or raise 404."""
    entity = db.scalar(select(Entity).where(Entity.id == str(entity_id)))
    if entity is None:
        raise NotFoundError(
            f"Entity '{entity_id}' was not found.",
            code="entity_not_found",
        )
    return entity
