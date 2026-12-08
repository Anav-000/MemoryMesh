"""Pydantic schemas for Entity retrieval."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class EntityResponse(BaseModel):
    """Serialized canonical entity record."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    canonical_name: str
    normalized_name: str
    entity_type: str
    created_at: datetime


class EntityListResponse(BaseModel):
    """Paginated list of registered entities."""

    items: list[EntityResponse]
    total: int
    limit: int
    offset: int
