"""Pydantic schemas for Phase 3 reconciliation, version lineage, and bitemporal retrieval."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import (
    DecisionStatus,
    ReconciliationDecisionType,
    TemporalOutcomeState,
)
from app.schemas.common import (
    ensure_aware_utc,
    ensure_trimmed_non_empty,
    validate_context_dict,
)
from app.schemas.memory import EvidenceResponse, MemoryFactResponse


class ReconcilePreviewRequest(BaseModel):
    """Request to generate a persistent, non-mutating reconciliation preview."""

    model_config = ConfigDict(extra="forbid")

    analysis_id: UUID = Field(
        ..., description="Persisted Phase 2 ClaimAnalysis UUID to evaluate."
    )


class ReconciliationDecisionResponse(BaseModel):
    """Preview or applied reconciliation decision record with auditable evidence."""

    id: UUID
    incoming_memory_id: UUID
    analysis_id: UUID
    policy_version: str
    decision_type: ReconciliationDecisionType
    decision_status: DecisionStatus
    candidate_memory_ids: list[UUID]
    evidence_score: float | None
    evidence_method: str | None
    evidence_breakdown: dict[str, Any]
    explanation: str
    reason_codes: list[str]
    proposed_changes: dict[str, Any]
    state_fingerprint: str
    created_at: datetime
    applied_at: datetime | None = None
    applied_result: dict[str, Any] | None = None


class DecisionApplyResponse(BaseModel):
    """Result of applying (or idempotently replaying) a reconciliation decision."""

    idempotent_replay: bool
    decision: ReconciliationDecisionResponse


class DecisionListResponse(BaseModel):
    """Bounded paginated decision history."""

    items: list[ReconciliationDecisionResponse]
    total: int
    limit: int
    offset: int


class MemoryVersionLineageItem(BaseModel):
    """Single version entry within a memory fact's transaction/valid-time lineage."""

    memory: MemoryFactResponse
    evidences: list[EvidenceResponse]
    decision_references: list[UUID]


class MemoryVersionLineageResponse(BaseModel):
    """Ordered version lineage across a memory's logical version_group_id."""

    memory_id: UUID
    version_group_id: UUID
    versions: list[MemoryVersionLineageItem]
    total: int


class TemporalQueryRequest(BaseModel):
    """Bitemporal Time Machine query payload."""

    model_config = ConfigDict(extra="forbid")

    entity_id: UUID | None = None
    entity_name: str | None = Field(default=None, max_length=255)
    predicate: str | None = Field(default=None, max_length=128)
    context: dict[str, Any] | None = None
    valid_at: datetime | None = Field(
        default=None,
        description="Real-world validity timestamp in UTC (defaults to current UTC time).",
    )
    known_at: datetime | None = Field(
        default=None,
        description="Recorded knowledge timestamp in UTC (defaults to current UTC time).",
    )
    include_disputed: bool = False
    limit: int = Field(default=50, ge=1, le=100)
    offset: int = Field(default=0, ge=0)

    @field_validator("entity_name", "predicate")
    @classmethod
    def validate_opt_str(cls, value: str | None, info: Any) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed if trimmed else None

    @field_validator("context")
    @classmethod
    def validate_ctx(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        return validate_context_dict(value, field_name="context")

    @field_validator("valid_at", "known_at")
    @classmethod
    def validate_ts(cls, value: datetime | None, info: Any) -> datetime | None:
        if value is None:
            return None
        return ensure_aware_utc(value, info.field_name)


class TemporalMemoryItem(BaseModel):
    """Authoritative or disputed memory version reconstructed at (valid_at, known_at)."""

    memory: MemoryFactResponse
    evidences: list[EvidenceResponse]
    decision_references: list[UUID]


class TemporalQueryResponse(BaseModel):
    """Bitemporal Memory Time Machine response."""

    outcome_state: TemporalOutcomeState
    valid_at: datetime
    known_at: datetime
    items: list[TemporalMemoryItem]
    disputed_items: list[TemporalMemoryItem]
    conflicts: list[str]
    total_authoritative: int
    total_disputed: int


class MemoryRetrieveRequest(BaseModel):
    """Context-aware semantic & bitemporal retrieval query."""

    model_config = ConfigDict(extra="forbid")

    query_text: str = Field(..., min_length=1, max_length=2000)
    entity_name: str | None = Field(default=None, max_length=255)
    predicate: str | None = Field(default=None, max_length=128)
    context: dict[str, Any] | None = None
    valid_at: datetime | None = None
    known_at: datetime | None = None
    include_disputed: bool = False
    limit: int = Field(default=10, ge=1, le=50)

    @field_validator("query_text")
    @classmethod
    def validate_q(cls, value: str) -> str:
        return ensure_trimmed_non_empty(value, "query_text")

    @field_validator("entity_name", "predicate")
    @classmethod
    def validate_opt_str(cls, value: str | None, info: Any) -> str | None:
        if value is None:
            return None
        trimmed = value.strip()
        return trimmed if trimmed else None

    @field_validator("context")
    @classmethod
    def validate_ctx(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        if value is None:
            return None
        return validate_context_dict(value, field_name="context")

    @field_validator("valid_at", "known_at")
    @classmethod
    def validate_ts(cls, value: datetime | None, info: Any) -> datetime | None:
        if value is None:
            return None
        return ensure_aware_utc(value, info.field_name)


class RetrievedMemoryHitResponse(BaseModel):
    """Single ranked retrieval hit with context/temporal/provenance explanation."""

    memory: MemoryFactResponse
    evidences: list[EvidenceResponse]
    semantic_similarity: float | None
    context_relationship: str
    retrieval_reason: str


class MemoryRetrieveResponse(BaseModel):
    """Context-aware retrieval response separating authoritative vs disputed results."""

    retrieval_mode: str
    valid_at: datetime
    known_at: datetime
    items: list[RetrievedMemoryHitResponse]
    disputed_items: list[RetrievedMemoryHitResponse]
    excluded_counts: dict[str, int]
