"""Pydantic schemas for Source creation and retrieval."""

from __future__ import annotations

from datetime import datetime
import math
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import SourceType
from app.schemas.common import ensure_trimmed_non_empty


class SourceCreateRequest(BaseModel):
    """Request payload for registering a provenance source."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=150, examples=["production-inventory"])
    source_type: SourceType = Field(..., examples=[SourceType.SYSTEM])
    description: str | None = Field(
        default=None,
        max_length=1000,
        examples=["Automated production host inventory collector."],
    )
    trust_weight: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description=(
            "Configured heuristic reliability weight in [0.0, 1.0]. "
            "Not a verified probability of factual truth."
        ),
        examples=[0.85],
    )

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        return ensure_trimmed_non_empty(value, "name")

    @field_validator("description")
    @classmethod
    def validate_description(cls, value: str | None) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed if trimmed else None

    @field_validator("trust_weight")
    @classmethod
    def validate_trust_weight(cls, value: float) -> float:
        if not math.isfinite(value):
            raise ValueError("trust_weight must be a finite number between 0.0 and 1.0.")
        return value


class SourceResponse(BaseModel):
    """Serialized provenance source metadata."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    source_type: SourceType
    description: str | None
    trust_weight: float
    created_at: datetime


class SourceListResponse(BaseModel):
    """Paginated collection of registered sources."""

    items: list[SourceResponse]
    total: int
    limit: int
    offset: int
