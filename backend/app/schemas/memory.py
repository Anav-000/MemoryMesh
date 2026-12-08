"""Pydantic schemas for memory ingestion, facts, evidence, and relationships."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import IngestionStatus, MemoryStatus, RelationshipType
from app.schemas.common import (
    ensure_aware_utc,
    ensure_trimmed_non_empty,
    validate_context_dict,
    validate_json_compatible,
)
from app.schemas.entity import EntityResponse
from app.schemas.source import SourceResponse


class MemoryIngestRequest(BaseModel):
    """Structured memory ingestion payload.

    Internal lifecycle fields (status, recorded_from, recorded_to, confidence,
    version identifiers, and audit entries) are strictly server-controlled and
    rejected if provided by clients.
    """

    model_config = ConfigDict(extra="forbid")

    entity_name: str = Field(..., min_length=1, max_length=255, examples=["Server A"])
    entity_type: str = Field(..., min_length=1, max_length=64, examples=["server"])
    predicate: str = Field(..., min_length=1, max_length=128, examples=["python_version"])
    value: Any = Field(..., examples=["3.10"])
    statement: str = Field(
        ...,
        min_length=1,
        max_length=2000,
        examples=["Server A uses Python 3.10."],
    )
    context: dict[str, Any] = Field(
        default_factory=dict,
        examples=[{"environment": "production"}],
    )
    valid_from: datetime | None = Field(
        default=None,
        description="Start of half-open validity interval [valid_from, valid_to) in UTC.",
        examples=["2026-01-01T00:00:00Z"],
    )
    valid_to: datetime | None = Field(
        default=None,
        description="Optional exclusive end of validity interval in UTC.",
    )
    source_id: UUID = Field(..., description="Registered provenance source UUID.")
    original_text: str = Field(
        ...,
        min_length=1,
        max_length=10000,
        examples=["Production inventory confirms Server A runs Python 3.10."],
    )
    source_ref: str | None = Field(
        default=None,
        max_length=255,
        examples=["inv-report-2026-01"],
    )
    source_event_at: datetime | None = Field(
        default=None,
        description="Optional UTC timestamp when the source observed or emitted the claim.",
    )
    metadata: dict[str, Any] = Field(
        default_factory=dict,
        description="Optional bounded metadata attached to the evidence record.",
    )
    idempotency_key: str | None = Field(
        default=None,
        min_length=1,
        max_length=128,
        description="Optional idempotency key (can also be sent via Idempotency-Key header).",
    )

    @field_validator("entity_name", "entity_type", "predicate", "statement", "original_text")
    @classmethod
    def validate_required_strings(cls, value: str, info: Any) -> str:
        return ensure_trimmed_non_empty(value, info.field_name)

    @field_validator("source_ref", "idempotency_key")
    @classmethod
    def validate_optional_strings(cls, value: str | None, info: Any) -> str | None:
        if value is None:
            return None
        return ensure_trimmed_non_empty(value, info.field_name)

    @field_validator("value")
    @classmethod
    def validate_value_field(cls, value: Any) -> Any:
        return validate_json_compatible(value, field_name="value", allow_none=False)

    @field_validator("context")
    @classmethod
    def validate_context_field(cls, value: dict[str, Any]) -> dict[str, Any]:
        return validate_context_dict(value, field_name="context")

    @field_validator("metadata")
    @classmethod
    def validate_metadata_field(cls, value: dict[str, Any]) -> dict[str, Any]:
        validate_json_compatible(
            value, field_name="metadata", max_depth=4, max_bytes=4096, allow_none=False
        )
        return value

    @field_validator("valid_from", "valid_to", "source_event_at")
    @classmethod
    def validate_datetimes(cls, value: datetime | None, info: Any) -> datetime | None:
        if value is None:
            return None
        return ensure_aware_utc(value, info.field_name)

    @model_validator(mode="after")
    def validate_temporal_interval(self) -> "MemoryIngestRequest":
        if (
            self.valid_from is not None
            and self.valid_to is not None
            and self.valid_to <= self.valid_from
        ):
            raise ValueError(
                "valid_to must be strictly greater than valid_from for half-open [valid_from, valid_to) intervals."
            )
        return self


class EvidenceResponse(BaseModel):
    """Preserved original evidence and provenance details."""

    id: UUID
    memory_id: UUID
    source_id: UUID
    source: SourceResponse
    original_text: str
    source_ref: str | None
    source_event_at: datetime | None
    ingested_at: datetime
    content_hash: str
    metadata: dict[str, Any]


class MemoryRelationshipResponse(BaseModel):
    """Directed relationship edge linking two memory facts."""

    id: UUID
    from_memory_id: UUID
    to_memory_id: UUID
    relationship_type: RelationshipType
    created_at: datetime
    metadata: dict[str, Any]


class MemoryFactResponse(BaseModel):
    """Detailed representation of a stored bitemporal memory fact."""

    id: UUID
    entity: EntityResponse
    normalized_predicate: str
    value: Any
    statement: str
    context: dict[str, Any]
    canonical_context_key: str
    status: MemoryStatus
    valid_from: datetime
    valid_to: datetime | None
    recorded_from: datetime
    recorded_to: datetime | None
    confidence_score: float | None
    confidence_method: str | None
    version_number: int
    version_group_id: UUID
    created_at: datetime
    primary_source: SourceResponse | None = None
    evidence_count: int = 0


class MemoryIngestResponse(BaseModel):
    """Result of transactional memory ingestion (or idempotent replay)."""

    ingestion_record_id: UUID
    idempotency_key: str
    ingestion_status: IngestionStatus
    idempotent_replay: bool
    memory: MemoryFactResponse
    evidence: EvidenceResponse


class MemoryStatusSummary(BaseModel):
    """Real database inventory counts across stored memories and provenance."""

    total_memories: int
    pending_memories: int
    active_memories: int
    total_sources: int
    total_entities: int
    logical_facts: int = 0
    current_recorded_versions: int = 0
    historical_memories: int = 0
    outstanding_reviews: int = 0


class MemoryListResponse(BaseModel):
    """Paginated listing of memory facts with live status summary."""

    items: list[MemoryFactResponse]
    total: int
    limit: int
    offset: int
    summary: MemoryStatusSummary


class MemoryEvidenceListResponse(BaseModel):
    """Evidence records attached to a memory fact."""

    memory_id: UUID
    items: list[EvidenceResponse]
    total: int


class MemoryRelationshipListResponse(BaseModel):
    """Outgoing and incoming relationships for a memory fact."""

    memory_id: UUID
    outgoing: list[MemoryRelationshipResponse]
    incoming: list[MemoryRelationshipResponse]
    total: int
