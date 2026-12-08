"""Pydantic schemas for Phase 4 knowledge graph, dependencies, impact reports, and reviews."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import (
    ImpactClassification,
    ImpactItemReviewStatus,
    ImpactReportReviewStatus,
    MemoryStatus,
    RelationshipType,
)
from app.schemas.common import ensure_trimmed_non_empty, validate_json_compatible
from app.schemas.memory import MemoryFactResponse


class DependencyCreateRequest(BaseModel):
    """Register `dependent_memory_id depends_on prerequisite_memory_id`."""

    model_config = ConfigDict(extra="forbid")

    dependent_memory_id: UUID = Field(
        ..., description="Memory A that may require review when prerequisite B changes."
    )
    prerequisite_memory_id: UUID = Field(
        ..., description="Prerequisite memory B upon which dependent A relies."
    )
    version_pinned: bool = Field(
        default=False,
        description=(
            "When False (default), dependency resolves logically across version_group_id "
            "and non-pinned supersedes chains; when True, binds strictly to the referenced version."
        ),
    )
    rationale: str | None = Field(default=None, min_length=1, max_length=500)
    metadata: dict[str, Any] = Field(default_factory=dict)

    @field_validator("rationale")
    @classmethod
    def validate_rationale(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return ensure_trimmed_non_empty(value, "rationale")

    @field_validator("metadata")
    @classmethod
    def validate_metadata(cls, value: dict[str, Any]) -> dict[str, Any]:
        validate_json_compatible(
            value, field_name="metadata", max_depth=4, max_bytes=4096, allow_none=False
        )
        return value


class DependencyEdgeDetailResponse(BaseModel):
    """Registered `depends_on` link with both stored version provenance and resolved current memory."""

    relationship_id: UUID
    from_memory_id: UUID
    to_memory_id: UUID
    from_version_group_id: UUID | None
    to_version_group_id: UUID | None
    version_pinned: bool
    rationale: str | None
    resolved_via: str
    created_at: datetime
    metadata: dict[str, Any]
    related_memory: MemoryFactResponse


class MemoryDependenciesResponse(BaseModel):
    """Prerequisites and dependents for a given memory (resolved across logical versions)."""

    memory: MemoryFactResponse
    prerequisites: list[DependencyEdgeDetailResponse]
    dependents: list[DependencyEdgeDetailResponse]
    total_prerequisites: int
    total_dependents: int


class ImpactPreviewRequest(BaseModel):
    """Non-mutating dependency impact preview for either a decision or hypothetical memory change."""

    model_config = ConfigDict(extra="forbid")

    decision_id: UUID | None = None
    memory_id: UUID | None = None
    max_depth: int | None = Field(default=None, ge=1, le=32)
    max_nodes: int | None = Field(default=None, ge=1, le=2000)


class DependencyPathHopResponse(BaseModel):
    """Single directed dependency hop along a representative propagation path."""

    from_memory_id: str
    to_memory_id: str
    from_group_id: str
    to_group_id: str
    relationship_id: str
    resolved_via: str
    version_pinned: bool
    rationale: str | None = None


class ImpactItemResponse(BaseModel):
    """Impacted dependent memory record with classification, path, and review recommendation."""

    id: str | None = None
    affected_memory_id: UUID
    affected_version_group_id: UUID
    revalidated_memory_id: UUID | None = None
    impact_classification: ImpactClassification
    impact_depth: int
    entity_name: str
    normalized_predicate: str
    current_value: Any
    previous_status: str
    resulting_status: str
    current_memory_status: str | None = None
    dependency_path: list[DependencyPathHopResponse]
    impact_reason: str
    review_recommendation: str
    heuristic_priority_label: str
    review_status: ImpactItemReviewStatus
    resolution_note: str | None = None
    resolved_at: datetime | None = None


class ImpactPreviewResponse(BaseModel):
    """Result of non-mutating dependency impact analysis."""

    triggers_impact: bool
    trigger_decision_type: str | None = None
    trigger_reason: str
    trigger_memory_id: UUID
    trigger_version_group_id: UUID
    directly_affected_count: int
    transitively_affected_count: int
    total_affected_count: int
    traversal_max_depth: int
    traversal_max_nodes: int
    truncated: bool
    cycle_detected: bool
    cycle_paths: list[list[str]]
    affected_items: list[ImpactItemResponse]


class ImpactReportResponse(BaseModel):
    """Persisted reconciliation-triggered dependency impact report."""

    id: UUID
    reconciliation_decision_id: UUID | None = None
    trigger_memory_group_id: UUID
    old_version_id: UUID | None = None
    new_version_id: UUID
    trigger_decision_type: str
    trigger_reason: str
    old_value: Any = None
    new_value: Any
    directly_affected_count: int
    transitively_affected_count: int
    total_affected_count: int
    traversal_max_depth: int
    traversal_max_nodes: int
    truncated: bool
    cycle_detected: bool
    cycle_paths: list[list[str]]
    review_status: ImpactReportReviewStatus
    created_at: datetime
    items: list[ImpactItemResponse]


class ImpactReportListResponse(BaseModel):
    """Paginated list of persisted impact reports."""

    items: list[ImpactReportResponse]
    total: int
    limit: int
    offset: int


class OutstandingReviewItemResponse(BaseModel):
    """Single impacted dependent memory requiring revalidation alongside triggering context."""

    report_id: UUID
    report_created_at: datetime
    trigger_decision_id: UUID | None = None
    trigger_decision_type: str
    trigger_reason: str
    trigger_old_value: Any = None
    trigger_new_value: Any
    item: ImpactItemResponse
    current_memory: MemoryFactResponse


class OutstandingReviewListResponse(BaseModel):
    """Paginated outstanding memory reviews."""

    items: list[OutstandingReviewItemResponse]
    total: int
    limit: int
    offset: int


class ResolveImpactReviewRequest(BaseModel):
    """Resolve an impacted `needs_review` memory with reconciling evidence or explicit human review."""

    model_config = ConfigDict(extra="forbid")

    review_outcome: Literal[
        "confirmed_still_valid",
        "resolved_by_reconciliation",
        "retracted_historical",
    ]
    resolution_rationale: str = Field(..., min_length=12, max_length=1000)
    reconciling_memory_id: UUID | None = None
    human_review_confirmed: bool = False

    @field_validator("resolution_rationale")
    @classmethod
    def validate_rationale_text(cls, value: str) -> str:
        return ensure_trimmed_non_empty(value, "resolution_rationale")


class ResolveImpactReviewResponse(BaseModel):
    """Outcome of resolving an impacted memory review non-destructively."""

    report_item_id: UUID
    previous_memory_id: UUID
    resulting_memory: MemoryFactResponse
    review_status: ImpactItemReviewStatus
    report_review_status: ImpactReportReviewStatus
    audit_event_id: UUID


class GraphNodeResponse(BaseModel):
    """Deterministic node inside the dynamic MemoryMesh knowledge graph."""

    id: str
    node_type: Literal["memory", "memory_version", "entity", "source", "decision"]
    label: str
    status: MemoryStatus | None = None
    entity_id: str | None = None
    entity_name: str | None = None
    predicate: str | None = None
    value: Any = None
    statement: str | None = None
    version_number: int | None = None
    version_group_id: str | None = None
    source_type: str | None = None
    trust_weight: float | None = None
    decision_type: str | None = None
    memory_id: str | None = None
    recorded_from: datetime | None = None
    recorded_to: datetime | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphEdgeResponse(BaseModel):
    """Directed edge in the knowledge graph distinguishing persisted vs derived origin."""

    id: str
    source: str
    target: str
    edge_type: str
    edge_origin: Literal["persisted", "derived"]
    relationship_id: str | None = None
    from_memory_id: str | None = None
    to_memory_id: str | None = None
    version_pinned: bool = False
    resolved_via: str | None = None
    rationale: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class GraphResponse(BaseModel):
    """Complete bounded knowledge graph projection backed by persisted SQLite & NetworkX."""

    nodes: list[GraphNodeResponse]
    edges: list[GraphEdgeResponse]
    node_count: int
    edge_count: int
    persisted_edge_count: int
    derived_edge_count: int
    relationship_type_counts: dict[str, int]
    status_counts: dict[str, int]
    truncated: bool
