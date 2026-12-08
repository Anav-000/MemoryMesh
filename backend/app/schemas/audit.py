"""Pydantic schemas for AuditEvent retrieval."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class AuditEventResponse(BaseModel):
    """Append-only audit event entry."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    event_type: str
    memory_id: UUID | None
    request_id: str | None
    created_at: datetime
    event_data: dict[str, Any]


class AuditEventListResponse(BaseModel):
    """Bounded paginated list of audit events."""

    items: list[AuditEventResponse]
    total: int
    limit: int
    offset: int
