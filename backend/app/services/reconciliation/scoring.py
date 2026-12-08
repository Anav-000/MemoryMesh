"""Auditable heuristic evidence-strength scoring for Phase 3 reconciliation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.config import Settings
from app.models.enums import ContextRelationship, NLILabel, StructuredComparisonOutcome
from app.models.evidence import Evidence
from app.models.memory import MemoryFact

EVIDENCE_SCORING_METHOD = "weighted_evidence_heuristic_v1"

SCORING_WEIGHTS: dict[str, float] = {
    "source_trust": 0.35,
    "independent_support": 0.15,
    "evidence_completeness": 0.15,
    "context_compatibility": 0.15,
    "temporal_specificity": 0.10,
    "ai_structured_agreement": 0.10,
}


@dataclass(frozen=True, slots=True)
class EvidenceStrengthReport:
    """Transparent heuristic breakdown (NOT a calibrated probability of factual truth)."""

    score: float
    method: str
    policy_version: str
    primary_source_trust: float
    distinct_supporting_sources: int
    component_scores: dict[str, float]
    weights: dict[str, float]
    thresholds: dict[str, float]
    supporting_evidence: list[str]
    conflicting_evidence: list[str]
    missing_information: list[str]
    uncertainty_notes: list[str]
    truth_disclaimer: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "method": self.method,
            "policy_version": self.policy_version,
            "primary_source_trust": self.primary_source_trust,
            "distinct_supporting_sources": self.distinct_supporting_sources,
            "component_scores": self.component_scores,
            "weights": self.weights,
            "thresholds": self.thresholds,
            "supporting_evidence": self.supporting_evidence,
            "conflicting_evidence": self.conflicting_evidence,
            "missing_information": self.missing_information,
            "uncertainty_notes": self.uncertainty_notes,
            "truth_disclaimer": self.truth_disclaimer,
        }


def _compute_completeness(memory: MemoryFact) -> tuple[float, list[str]]:
    evidences: list[Evidence] = memory.evidences or []
    missing: list[str] = []
    if not evidences:
        return 0.0, ["No attached evidence records."]

    has_text = any(bool(ev.original_text and ev.original_text.strip()) for ev in evidences)
    has_ctx = bool(memory.context_json)
    has_event_time = any(ev.source_event_at is not None for ev in evidences)
    has_ref = any(bool(ev.source_ref and ev.source_ref.strip()) for ev in evidences)

    if not has_ctx:
        missing.append("Structured context is empty.")
    if not has_event_time:
        missing.append("Source event timestamp (source_event_at) not provided.")
    if not has_ref:
        missing.append("External source reference (source_ref) not provided.")

    score = (
        (0.35 if has_text else 0.0)
        + (0.25 if has_ctx else 0.0)
        + (0.20 if has_event_time else 0.0)
        + (0.20 if has_ref else 0.0)
    )
    return round(score, 4), missing


def compute_evidence_strength(
    memory: MemoryFact,
    *,
    settings: Settings,
    context_relationship: str = ContextRelationship.SAME_CONTEXT.value,
    nli_label: str | None = None,
    structured_outcome: str | None = None,
    extra_supporting_source_ids: set[str] | None = None,
    contradicting_trust_max: float = 0.0,
    supporting_notes: list[str] | None = None,
    conflicting_notes: list[str] | None = None,
) -> EvidenceStrengthReport:
    """Compute an auditable heuristic evidence-strength score in [0.0, 1.0].

    Repeated evidence from the same `source_id` never inflates independent support.
    Source names containing words like 'verified' confer zero automatic boost.
    """
    evidences = memory.evidences or []
    source_weights = [
        ev.source.trust_weight for ev in evidences if ev.source is not None
    ]
    primary_trust = max(source_weights) if source_weights else 0.0

    # Distinct supporting source_ids across memory's own evidence + corroborating claims
    distinct_sources: set[str] = {ev.source_id for ev in evidences}
    if extra_supporting_source_ids:
        distinct_sources |= extra_supporting_source_ids
    support_count = len(distinct_sources)
    independent_support = min(1.0, max(0, support_count - 1) * 0.35)

    completeness, missing_info = _compute_completeness(memory)

    ctx_map = {
        ContextRelationship.SAME_CONTEXT.value: 1.0,
        ContextRelationship.PARTIALLY_OVERLAPPING.value: 0.7,
        ContextRelationship.UNKNOWN_CONTEXT.value: 0.3,
        ContextRelationship.DIFFERENT_CONTEXT.value: 0.2,
    }
    ctx_score = ctx_map.get(context_relationship, 0.3)

    if memory.valid_to is not None:
        temporal_score = 1.0
    elif memory.valid_from is not None:
        temporal_score = 0.7
    else:
        temporal_score = 0.2

    if structured_outcome == StructuredComparisonOutcome.EXACT_EQUAL.value and nli_label == NLILabel.ENTAILMENT.value:
        agreement_score = 1.0
    elif structured_outcome == StructuredComparisonOutcome.UNEQUAL_SINGLE_VALUED.value and nli_label == NLILabel.CONTRADICTION.value:
        agreement_score = 0.9
    elif structured_outcome == StructuredComparisonOutcome.EXACT_EQUAL.value and nli_label == NLILabel.CONTRADICTION.value:
        agreement_score = 0.2
    elif structured_outcome == StructuredComparisonOutcome.UNEQUAL_SINGLE_VALUED.value and nli_label == NLILabel.ENTAILMENT.value:
        agreement_score = 0.2
    else:
        agreement_score = 0.6

    contradiction_penalty = min(0.30, max(0.0, contradicting_trust_max) * 0.30)

    raw = (
        SCORING_WEIGHTS["source_trust"] * primary_trust
        + SCORING_WEIGHTS["independent_support"] * independent_support
        + SCORING_WEIGHTS["evidence_completeness"] * completeness
        + SCORING_WEIGHTS["context_compatibility"] * ctx_score
        + SCORING_WEIGHTS["temporal_specificity"] * temporal_score
        + SCORING_WEIGHTS["ai_structured_agreement"] * agreement_score
        - contradiction_penalty
    )
    final_score = round(max(0.0, min(1.0, raw)), 4)

    uncertainty: list[str] = []
    if primary_trust < settings.reconciliation_min_admit_trust:
        uncertainty.append(
            f"Primary source trust weight ({primary_trust:.2f}) is below admission threshold ({settings.reconciliation_min_admit_trust:.2f})."
        )
    if support_count <= 1:
        uncertainty.append("Supported by only a single distinct source.")
    if contradicting_trust_max > 0.0:
        uncertainty.append(
            f"Contradicting claim exists with source trust weight {contradicting_trust_max:.2f}."
        )

    thresholds = {
        "min_admit_trust": settings.reconciliation_min_admit_trust,
        "min_replace_trust": settings.reconciliation_min_replace_trust,
        "min_replace_evidence": settings.reconciliation_min_replace_evidence,
        "reject_trust_ceiling": settings.reconciliation_reject_trust_ceiling,
        "dispute_margin": settings.reconciliation_dispute_margin,
    }

    return EvidenceStrengthReport(
        score=final_score,
        method=EVIDENCE_SCORING_METHOD,
        policy_version=settings.reconciliation_policy_version,
        primary_source_trust=round(primary_trust, 4),
        distinct_supporting_sources=support_count,
        component_scores={
            "source_trust": round(primary_trust, 4),
            "independent_support": round(independent_support, 4),
            "evidence_completeness": completeness,
            "context_compatibility": ctx_score,
            "temporal_specificity": temporal_score,
            "ai_structured_agreement": agreement_score,
            "contradiction_penalty": round(contradiction_penalty, 4),
        },
        weights=dict(SCORING_WEIGHTS),
        thresholds=thresholds,
        supporting_evidence=list(supporting_notes or []),
        conflicting_evidence=list(conflicting_notes or []),
        missing_information=missing_info,
        uncertainty_notes=uncertainty,
        truth_disclaimer=(
            "Heuristic evidence strength combines configured source trust, completeness, "
            "context, temporal specificity, and AI/structured consistency. It is NOT a "
            "calibrated probability of factual truth."
        ),
    )
