"""Pydantic schemas for Phase 2 AI model status, claim analysis, and text comparison."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import (
    AnalysisClassification,
    AnalysisStatus,
    ContextRelationship,
    NLILabel,
    StructuredComparisonOutcome,
    TemporalRelationship,
)
from app.schemas.common import ensure_trimmed_non_empty
from app.schemas.source import SourceResponse


class ModelSlotStatusResponse(BaseModel):
    """Availability and snapshot revision metadata for one local AI model."""

    role: str
    model_id: str
    revision: str
    loaded: bool
    cached_locally: bool
    offline_only: bool
    detail: str | None = None


class AIStatusResponse(BaseModel):
    """System-wide Phase 2 local AI readiness and model diagnostics."""

    ready: bool
    offline_only: bool
    analysis_config_version: str
    max_input_chars: int
    max_candidates: int
    semantic_threshold: float
    inference_concurrency: int
    embedding_model: ModelSlotStatusResponse
    nli_model: ModelSlotStatusResponse
    disclaimer: str = Field(
        default=(
            "NLI scores and semantic similarity measure linguistic classification and "
            "embedding proximity, not calibrated probabilities of factual truth."
        )
    )


class NLIDirectionResponse(BaseModel):
    """Directional NLI inference output for (premise -> hypothesis)."""

    premise: str
    hypothesis: str
    predicted_label: NLILabel
    scores: dict[str, float]
    raw_logits: dict[str, float]
    label_mapping: dict[str, str]
    model_id: str
    model_revision: str
    latency_ms: float
    truncated: bool
    truncation_detail: str | None = None


class BidirectionalNLIResponse(BaseModel):
    """Forward (existing -> incoming) and reverse (incoming -> existing) NLI output."""

    forward: NLIDirectionResponse
    reverse: NLIDirectionResponse
    mutual_entailment: bool
    has_contradiction: bool
    total_latency_ms: float


class ContextComparisonResponse(BaseModel):
    """Structured context scope comparison."""

    relationship: ContextRelationship
    incoming_context: dict[str, Any]
    candidate_context: dict[str, Any]
    shared_matching_keys: list[str]
    conflicting_keys: list[str]
    reason: str


class TemporalComparisonResponse(BaseModel):
    """Half-open valid-time and recorded-time comparison."""

    relationship: TemporalRelationship
    valid_time_overlaps: bool
    is_open_ended_involved: bool
    incoming_starts_after_candidate: bool
    recorded_time_relation: str
    reason: str


class StructuredComparisonResponse(BaseModel):
    """Deterministic structured value comparison separate from NLI output."""

    outcome: StructuredComparisonOutcome
    same_entity: bool
    same_predicate: bool
    predicate_cardinality: str
    values_equal: bool | None
    incoming_value: Any
    candidate_value: Any
    reason: str


class CandidateSnapshotResponse(BaseModel):
    """Summary of the compared existing candidate memory and its provenance."""

    id: UUID
    entity_name: str
    entity_type: str
    normalized_predicate: str
    value: Any
    statement: str
    context: dict[str, Any]
    status: str
    valid_from: datetime
    valid_to: datetime | None
    recorded_from: datetime
    primary_source: SourceResponse | None = None
    original_evidence_text: str | None = None


class CandidateComparisonResponse(BaseModel):
    """Full multi-channel comparison between incoming claim and one candidate."""

    id: UUID
    candidate_memory_id: UUID
    candidate_version_number: int
    candidate_content_hash: str
    rank_order: int
    selection_reasons: list[str]
    semantic_similarity: float
    nli_result: BidirectionalNLIResponse
    context_comparison: ContextComparisonResponse
    temporal_comparison: TemporalComparisonResponse
    structured_comparison: StructuredComparisonResponse
    classification: AnalysisClassification
    explanation: str
    candidate: CandidateSnapshotResponse | None = None


class ClaimAnalysisResponse(BaseModel):
    """Persisted Phase 2 analysis report (reconciliation is NOT yet applied)."""

    id: UUID
    incoming_memory_id: UUID
    incoming_version_number: int
    incoming_content_hash: str
    incoming_status: str
    embedding_model_id: str
    embedding_model_revision: str
    nli_model_id: str
    nli_model_revision: str
    analysis_config_version: str
    overall_classification: AnalysisClassification
    explanations: list[str]
    candidate_count: int
    duration_ms: float
    status: AnalysisStatus
    error_detail: str | None = None
    created_at: datetime
    candidates: list[CandidateComparisonResponse]
    disclaimer: str = Field(
        default=(
            "Analysis identifies potential relationships using local ML inference and "
            "structured evidence. Memory reconciliation is not yet applied."
        )
    )


class ClaimAnalysisListResponse(BaseModel):
    """Bounded paginated analysis history for a memory fact."""

    memory_id: UUID
    items: list[ClaimAnalysisResponse]
    total: int
    limit: int
    offset: int


class AICompareRequest(BaseModel):
    """Stateless text-pair comparison input (does not modify stored memories)."""

    model_config = ConfigDict(extra="forbid")

    text_a: str = Field(..., min_length=1, max_length=2000)
    text_b: str = Field(..., min_length=1, max_length=2000)

    @field_validator("text_a", "text_b")
    @classmethod
    def validate_texts(cls, value: str, info: Any) -> str:
        return ensure_trimmed_non_empty(value, info.field_name)


class AICompareResponse(BaseModel):
    """Stateless embedding cosine similarity and bidirectional NLI comparison."""

    text_a: str
    text_b: str
    semantic_similarity: float
    embedding_model_id: str
    embedding_model_revision: str
    embedding_truncated: bool
    nli: BidirectionalNLIResponse
    disclaimer: str = Field(
        default=(
            "NLI scores and semantic similarity measure linguistic classification and "
            "embedding proximity, not factual truth."
        )
    )
