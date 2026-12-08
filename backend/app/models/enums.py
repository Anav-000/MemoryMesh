"""Domain enumerations for MemoryMesh persistence and Phase 2 analysis."""

from enum import StrEnum


class SourceType(StrEnum):
    """Categories of memory provenance sources."""

    HUMAN = "human"
    DOCUMENT = "document"
    TELEMETRY = "telemetry"
    AGENT = "agent"
    API = "api"
    MANUAL = "manual"
    SYSTEM = "system"
    SYNTHETIC_DEMO = "synthetic_demo"


class MemoryStatus(StrEnum):
    """Lifecycle states for a memory fact version."""

    PENDING = "pending"
    ACTIVE = "active"
    HISTORICAL = "historical"
    DISPUTED = "disputed"
    QUARANTINED = "quarantined"
    NEEDS_REVIEW = "needs_review"


class RelationshipType(StrEnum):
    """Directed edge types connecting two memory facts."""

    SUPPORTS = "supports"
    CONTRADICTS = "contradicts"
    SUPERSEDES = "supersedes"
    DEPENDS_ON = "depends_on"
    DUPLICATES = "duplicates"
    RELATED_TO = "related_to"


class IngestionStatus(StrEnum):
    """Outcome state recorded for idempotent ingestion tracking."""

    COMPLETED = "completed"


class NLILabel(StrEnum):
    """Canonical Natural Language Inference classification labels."""

    ENTAILMENT = "entailment"
    CONTRADICTION = "contradiction"
    NEUTRAL = "neutral"


class ContextRelationship(StrEnum):
    """Structured context comparison outcomes."""

    SAME_CONTEXT = "same_context"
    DIFFERENT_CONTEXT = "different_context"
    PARTIALLY_OVERLAPPING = "partially_overlapping"
    UNKNOWN_CONTEXT = "unknown_context"


class TemporalRelationship(StrEnum):
    """Bitemporal valid-time interval comparison outcomes."""

    OVERLAPPING = "overlapping"
    NON_OVERLAPPING = "non_overlapping"
    ADJACENT = "adjacent"
    OPEN_ENDED_PROPOSED_TRANSITION = "open_ended_proposed_transition"
    AMBIGUOUS = "ambiguous"


class StructuredComparisonOutcome(StrEnum):
    """Deterministic structured value comparison outcomes."""

    EXACT_EQUAL = "exact_equal"
    UNEQUAL_SINGLE_VALUED = "unequal_single_valued"
    UNEQUAL_MULTI_VALUED = "unequal_multi_valued"
    DIFFERENT_PREDICATE_OR_ENTITY = "different_predicate_or_entity"
    INCOMPARABLE_TYPE = "incomparable_type"
    AMBIGUOUS = "ambiguous"


class AnalysisClassification(StrEnum):
    """Phase 2 non-mutating claim analysis classifications."""

    POTENTIAL_DUPLICATE = "potential_duplicate"
    POTENTIAL_CONFLICT = "potential_conflict"
    POTENTIAL_TEMPORAL_UPDATE = "potential_temporal_update"
    DIFFERENT_CONTEXT = "different_context"
    UNRELATED = "unrelated"
    INSUFFICIENT_INFORMATION = "insufficient_information"
    MODEL_DISAGREEMENT = "model_disagreement"
    NO_EXISTING_CANDIDATE = "no_existing_candidate"


class AnalysisStatus(StrEnum):
    """Completion state of a persisted ClaimAnalysis run."""

    COMPLETED = "completed"
    FAILED = "failed"
    MODEL_UNAVAILABLE = "model_unavailable"


class ReconciliationDecisionType(StrEnum):
    """Supported Phase 3 evidence-aware reconciliation decision types."""

    REPLACE = "replace"
    MODIFY = "modify"
    COEXIST = "coexist"
    REJECT = "reject"
    MERGE = "merge"
    DISPUTE = "dispute"
    NEEDS_REVIEW = "needs_review"
    ADMIT = "admit"


class DecisionStatus(StrEnum):
    """Lifecycle states of a persisted ReconciliationDecision."""

    PREVIEW = "preview"
    APPLIED = "applied"
    STALE = "stale"
    SUPERSEDED = "superseded"


class TemporalOutcomeState(StrEnum):
    """Semantic classification of a bitemporal Time Machine query result."""

    CURRENTLY_AUTHORITATIVE_FACT = "currently_authoritative_fact"
    HISTORICALLY_VALID_FACT = "historically_valid_fact"
    UNRESOLVED_CONFLICT = "unresolved_conflict"
    UNKNOWN_FACT = "unknown_fact"
    NO_MATCHING_MEMORY = "no_matching_memory"


class ImpactClassification(StrEnum):
    """Phase 4 classification for dependent memories affected by a change."""

    DIRECT_IMPACT = "direct_impact"
    TRANSITIVE_IMPACT = "transitive_impact"
    NO_IMPACT = "no_impact"
    REQUIRES_REVIEW = "requires_review"
    UNRESOLVED_OR_TRUNCATED = "unresolved_or_truncated"


class ImpactReportReviewStatus(StrEnum):
    """Aggregate resolution status for a persisted ImpactReport."""

    NO_IMPACT = "no_impact"
    OPEN = "open"
    PARTIALLY_RESOLVED = "partially_resolved"
    RESOLVED = "resolved"


class ImpactItemReviewStatus(StrEnum):
    """Lifecycle/review state for an individual impacted dependent memory item."""

    PENDING_REVIEW = "pending_review"
    RESOLVED_BY_RECONCILIATION = "resolved_by_reconciliation"
    CONFIRMED_BY_HUMAN_REVIEW = "confirmed_by_human_review"
    RETRACTED_HISTORICAL = "retracted_historical"
    INFORMATIONAL = "informational"
