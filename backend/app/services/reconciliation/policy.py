"""Evidence-aware Phase 3 reconciliation policy engine (non-mutating evaluation)."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

from app.core.config import Settings
from app.models.analysis import AnalysisCandidateComparison, ClaimAnalysis
from app.models.enums import (
    ContextRelationship,
    MemoryStatus,
    NLILabel,
    ReconciliationDecisionType,
    RelationshipType,
    StructuredComparisonOutcome,
    TemporalRelationship,
)
from app.models.memory import MemoryFact
from app.services.reconciliation.scoring import (
    EvidenceStrengthReport,
    compute_evidence_strength,
)

AUTHORITATIVE_OR_HISTORICAL = (
    MemoryStatus.ACTIVE.value,
    MemoryStatus.HISTORICAL.value,
    MemoryStatus.DISPUTED.value,
)


@dataclass(frozen=True, slots=True)
class ReconciliationPolicyOptions:
    """Explicit ablation controls used ONLY by isolated benchmark evaluations.

    Production code invokes evaluate_reconciliation_policy with all flags enabled.
    """

    enable_context: bool = True
    enable_temporal: bool = True
    enable_provenance: bool = True
    enable_structured: bool = True


@dataclass(frozen=True, slots=True)
class PolicyEvaluationResult:
    """Complete reconciliation recommendation and server-constructed action plan."""

    decision_type: ReconciliationDecisionType
    candidate_memory_ids: list[str]
    evidence_score: float | None
    evidence_method: str
    evidence_report: EvidenceStrengthReport
    explanation: str
    reason_codes: list[str]
    proposed_changes: dict[str, Any]


def _can_modify_dict_values(
    incoming_val: Any, candidate_val: Any
) -> tuple[bool, dict[str, Any] | None, list[str]]:
    """Determine if two JSON objects can merge non-conflicting attributes safely.

    Missing keys in incoming are NEVER treated as deletions; conflicting shared
    subfields reject MODIFY in favor of conflict evaluation.
    """
    if not isinstance(incoming_val, dict) or not isinstance(candidate_val, dict):
        return False, None, []

    shared = sorted(set(incoming_val.keys()) & set(candidate_val.keys()))
    conflicting = [
        k
        for k in shared
        if json.dumps(incoming_val[k], sort_keys=True)
        != json.dumps(candidate_val[k], sort_keys=True)
    ]
    if conflicting:
        return False, None, conflicting

    new_keys = sorted(set(incoming_val.keys()) - set(candidate_val.keys()))
    if not new_keys:
        return False, None, []

    merged = {**candidate_val, **incoming_val}
    return True, merged, []


def _primary_trust(memory: MemoryFact) -> float:
    weights = [ev.source.trust_weight for ev in (memory.evidences or []) if ev.source is not None]
    return max(weights) if weights else 0.0


def evaluate_reconciliation_policy(
    *,
    incoming: MemoryFact,
    analysis: ClaimAnalysis,
    candidates_by_id: dict[str, MemoryFact],
    settings: Settings,
    options: ReconciliationPolicyOptions | None = None,
) -> PolicyEvaluationResult:
    """Evaluate persisted Phase 2 analysis + provenance under documented precedence.

    Precedence:
      1. Entity identity and predicate eligibility
      2. Context compatibility
      3. Temporal compatibility
      4. Structured value semantics (incl. MODIFY object enrichment & MERGE)
      5. NLI & semantic relationship (guards against NLI false positives)
      6. Source reliability & independent evidence strength
      7. Reconciliation decision or conservative abstention
    """
    opts = options or ReconciliationPolicyOptions()
    inc_trust = _primary_trust(incoming) if opts.enable_provenance else 0.80
    reason_codes: list[str] = []

    # Filter analyzed candidates to current (recorded_to is None) authoritative/disputed/historical rows
    relevant_comparisons: list[tuple[AnalysisCandidateComparison, MemoryFact]] = []
    for comp in analysis.candidate_results:
        cand_mem = candidates_by_id.get(comp.candidate_memory_id)
        if cand_mem is None:
            continue
        if cand_mem.recorded_to is not None:
            continue
        if cand_mem.status not in AUTHORITATIVE_OR_HISTORICAL:
            continue
        if cand_mem.entity_id == incoming.entity_id and cand_mem.normalized_predicate == incoming.normalized_predicate:
            relevant_comparisons.append((comp, cand_mem))

    # Precedence 1 & 2: No same-entity, same-predicate authoritative/historical candidates
    if not relevant_comparisons:
        has_any_diff_ctx_or_entity = len(analysis.candidate_results) > 0
        evidence_report = compute_evidence_strength(
            incoming,
            settings=settings,
            context_relationship=(
                ContextRelationship.SAME_CONTEXT.value
                if incoming.context_json
                else ContextRelationship.UNKNOWN_CONTEXT.value
            ),
            supporting_notes=[
                f"Primary source trust weight: {inc_trust:.2f} (configured heuristic)."
            ],
        )

        if opts.enable_provenance and inc_trust < settings.reconciliation_reject_trust_ceiling:
            reason_codes.extend(["NO_AUTHORITATIVE_CANDIDATE", "LOW_SOURCE_TRUST", "CONSERVATIVE_REJECT"])
            return PolicyEvaluationResult(
                decision_type=ReconciliationDecisionType.REJECT,
                candidate_memory_ids=[],
                evidence_score=None,
                evidence_method=evidence_report.method,
                evidence_report=evidence_report,
                explanation=(
                    f"Incoming claim quarantined: source trust weight ({inc_trust:.2f}) is below "
                    f"reject ceiling ({settings.reconciliation_reject_trust_ceiling:.2f}) with no corroboration."
                ),
                reason_codes=reason_codes,
                proposed_changes={
                    "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.QUARANTINED.value},
                    "candidates": [],
                    "relationships": [],
                },
            )

        missing_context_guard = opts.enable_context and not incoming.context_json
        low_admit_guard = opts.enable_provenance and inc_trust < settings.reconciliation_min_admit_trust
        if missing_context_guard or low_admit_guard:
            reason_codes.extend(["NO_AUTHORITATIVE_CANDIDATE", "INSUFFICIENT_CONTEXT_OR_TRUST"])
            return PolicyEvaluationResult(
                decision_type=ReconciliationDecisionType.NEEDS_REVIEW,
                candidate_memory_ids=[],
                evidence_score=None,
                evidence_method=evidence_report.method,
                evidence_report=evidence_report,
                explanation=(
                    "Conservative abstention: missing structured context or moderate source trust "
                    "prevents automatic authoritative activation."
                ),
                reason_codes=reason_codes,
                proposed_changes={
                    "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.NEEDS_REVIEW.value},
                    "candidates": [],
                    "relationships": [],
                },
            )

        # Conservative admission (COEXIST if distinct-context/entity peers exist, else ADMIT)
        decision = (
            ReconciliationDecisionType.COEXIST
            if has_any_diff_ctx_or_entity
            else ReconciliationDecisionType.ADMIT
        )
        reason_codes.append(
            "COEXIST_DISTINCT_SCOPE" if has_any_diff_ctx_or_entity else "CONSERVATIVE_FIRST_ADMISSION"
        )
        return PolicyEvaluationResult(
            decision_type=decision,
            candidate_memory_ids=[],
            evidence_score=evidence_report.score,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                "No conflicting same-entity/predicate/context claim exists; admitting incoming claim "
                "as active with auditable heuristic evidence strength."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {
                    "from_status": incoming.status,
                    "to_status": MemoryStatus.ACTIVE.value,
                    "valid_from": incoming.valid_from.isoformat(),
                    "valid_to": incoming.valid_to.isoformat() if incoming.valid_to else None,
                },
                "candidates": [],
                "relationships": [],
            },
        )

    # Filter to compatible/unknown context candidates
    compatible_pairs = (
        [
            (comp, cand)
            for comp, cand in relevant_comparisons
            if comp.context_comparison_json.get("relationship")
            != ContextRelationship.DIFFERENT_CONTEXT.value
        ]
        if opts.enable_context
        else list(relevant_comparisons)
    )
    if opts.enable_context and not compatible_pairs:
        # All same-(entity, predicate) candidates are in DIFFERENT_CONTEXT (e.g. prod vs testing)
        cand_ids = [cand.id for _, cand in relevant_comparisons]
        evidence_report = compute_evidence_strength(
            incoming,
            settings=settings,
            context_relationship=ContextRelationship.DIFFERENT_CONTEXT.value,
            supporting_notes=["Claims occupy distinct canonical context scopes."],
        )
        if inc_trust < settings.reconciliation_reject_trust_ceiling:
            reason_codes.extend(["DIFFERENT_CONTEXT", "LOW_SOURCE_TRUST"])
            return PolicyEvaluationResult(
                decision_type=ReconciliationDecisionType.REJECT,
                candidate_memory_ids=cand_ids,
                evidence_score=None,
                evidence_method=evidence_report.method,
                evidence_report=evidence_report,
                explanation="Distinct context, but incoming source trust is below minimum admission ceiling.",
                reason_codes=reason_codes,
                proposed_changes={
                    "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.QUARANTINED.value},
                    "candidates": [],
                    "relationships": [],
                },
            )
        reason_codes.append("COEXIST_DIFFERENT_CONTEXT")
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.COEXIST,
            candidate_memory_ids=cand_ids,
            evidence_score=evidence_report.score,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                "Incoming claim operates in a different structured context from existing claims; "
                "both may coexist authoritatively."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.ACTIVE.value},
                "candidates": [],
                "relationships": [
                    {
                        "from": "incoming",
                        "to": cand_ids[0],
                        "type": RelationshipType.RELATED_TO.value,
                    }
                ],
            },
        )

    # Precedence 3: Unknown context guard
    unknown_ctx_pairs = (
        [
            (comp, cand)
            for comp, cand in compatible_pairs
            if comp.context_comparison_json.get("relationship")
            == ContextRelationship.UNKNOWN_CONTEXT.value
        ]
        if opts.enable_context
        else []
    )
    if unknown_ctx_pairs and len(unknown_ctx_pairs) == len(compatible_pairs):
        cand_ids = [cand.id for _, cand in unknown_ctx_pairs]
        evidence_report = compute_evidence_strength(
            incoming,
            settings=settings,
            context_relationship=ContextRelationship.UNKNOWN_CONTEXT.value,
            conflicting_notes=["Missing or disjoint context prevents safe automated reconciliation."],
        )
        reason_codes.extend(["UNKNOWN_CONTEXT", "ABSTAIN_NEEDS_REVIEW"])
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.NEEDS_REVIEW,
            candidate_memory_ids=cand_ids,
            evidence_score=None,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                "Context scope is missing or unknown; abstaining rather than unsafely "
                "replacing or rejecting existing claims."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.NEEDS_REVIEW.value},
                "candidates": [],
                "relationships": [],
            },
        )

    # Precedence 4: Temporal compatibility — separate overlapping/transition from non-overlapping
    overlapping_pairs = (
        [
            (comp, cand)
            for comp, cand in compatible_pairs
            if comp.temporal_comparison_json.get("relationship")
            in (
                TemporalRelationship.OVERLAPPING.value,
                TemporalRelationship.OPEN_ENDED_PROPOSED_TRANSITION.value,
            )
        ]
        if opts.enable_temporal
        else list(compatible_pairs)
    )

    if opts.enable_temporal and not overlapping_pairs:
        # Non-overlapping / adjacent temporal windows (including delayed historical insertion)
        cand_ids = [cand.id for _, cand in compatible_pairs]
        earliest_active_from = min(
            (cand.valid_from for _, cand in compatible_pairs if cand.status == MemoryStatus.ACTIVE.value),
            default=None,
        )
        is_delayed_historical = bool(
            incoming.valid_to is not None
            and earliest_active_from is not None
            and incoming.valid_to <= earliest_active_from
        )
        target_status = (
            MemoryStatus.HISTORICAL.value if is_delayed_historical else MemoryStatus.ACTIVE.value
        )
        evidence_report = compute_evidence_strength(
            incoming,
            settings=settings,
            context_relationship=ContextRelationship.SAME_CONTEXT.value,
            supporting_notes=["Valid-time window is non-overlapping with existing claims."],
        )
        reason_codes.append(
            "DELAYED_HISTORICAL_INSERTION" if is_delayed_historical else "COEXIST_NON_OVERLAPPING_TIME"
        )
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.COEXIST,
            candidate_memory_ids=cand_ids,
            evidence_score=evidence_report.score,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                "Delayed historical claim occupies a non-overlapping past valid-time interval; "
                "stored as historical without altering current active facts."
                if is_delayed_historical
                else "Valid-time intervals are non-overlapping; claims coexist across distinct timeframes."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": target_status},
                "candidates": [],
                "relationships": [
                    {
                        "from": "incoming",
                        "to": cand_ids[0],
                        "type": RelationshipType.RELATED_TO.value,
                    }
                ],
            },
        )

    # Select primary overlapping candidate (prefer active/disputed over historical)
    overlapping_pairs.sort(
        key=lambda pair: (
            0 if pair[1].status == MemoryStatus.ACTIVE.value else (1 if pair[1].status == MemoryStatus.DISPUTED.value else 2),
            pair[0].rank_order,
        )
    )
    primary_comp, primary_cand = overlapping_pairs[0]
    cand_trust = _primary_trust(primary_cand) if opts.enable_provenance else 0.80
    ctx_rel = (
        str(primary_comp.context_comparison_json.get("relationship", ContextRelationship.SAME_CONTEXT.value))
        if opts.enable_context
        else ContextRelationship.SAME_CONTEXT.value
    )
    temp_rel = (
        str(primary_comp.temporal_comparison_json.get("relationship", TemporalRelationship.OVERLAPPING.value))
        if opts.enable_temporal
        else TemporalRelationship.OVERLAPPING.value
    )
    struct_outcome = str(primary_comp.structured_comparison_json.get("outcome", StructuredComparisonOutcome.AMBIGUOUS.value))
    cardinality = str(primary_comp.structured_comparison_json.get("predicate_cardinality", "unknown"))
    nli_fwd_label = str(primary_comp.nli_result_json["forward"]["predicted_label"])
    nli_rev_label = str(primary_comp.nli_result_json["reverse"]["predicted_label"])
    has_nli_contra = bool(primary_comp.nli_result_json.get("has_contradiction"))

    # Precedence 4b: Ambiguous historical start without valid_to earlier than active fact
    if (
        opts.enable_temporal
        and incoming.valid_from < primary_cand.valid_from
        and incoming.valid_to is None
        and primary_cand.status == MemoryStatus.ACTIVE.value
    ):
        evidence_report = compute_evidence_strength(
            incoming,
            settings=settings,
            context_relationship=ctx_rel,
            nli_label=nli_fwd_label,
            structured_outcome=struct_outcome,
            conflicting_notes=["Incoming valid_from precedes active claim without a valid_to bound."],
        )
        reason_codes.extend(["AMBIGUOUS_HISTORICAL_INTERVAL", "ABSTAIN_NEEDS_REVIEW"])
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.NEEDS_REVIEW,
            candidate_memory_ids=[primary_cand.id],
            evidence_score=None,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                "Incoming claim starts before an active fact without an explicit valid_to boundary; "
                "abstaining rather than inferring an unsupported interval split."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.NEEDS_REVIEW.value},
                "candidates": [],
                "relationships": [],
            },
        )

    # Precedence 5a: Multi-valued predicate coexistence
    if opts.enable_structured and struct_outcome == StructuredComparisonOutcome.UNEQUAL_MULTI_VALUED.value:
        evidence_report = compute_evidence_strength(
            incoming,
            settings=settings,
            context_relationship=ctx_rel,
            nli_label=nli_fwd_label,
            structured_outcome=struct_outcome,
            supporting_notes=[f"Predicate '{incoming.normalized_predicate}' is multi-valued."],
        )
        reason_codes.append("COEXIST_MULTI_VALUED_PREDICATE")
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.COEXIST,
            candidate_memory_ids=[primary_cand.id],
            evidence_score=evidence_report.score,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                f"Multi-valued predicate '{incoming.normalized_predicate}' allows multiple distinct "
                "values to coexist in the same context."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.ACTIVE.value},
                "candidates": [],
                "relationships": [
                    {
                        "from": "incoming",
                        "to": primary_cand.id,
                        "type": RelationshipType.RELATED_TO.value,
                    }
                ],
            },
        )

    # Precedence 5b: MERGE equivalent values
    if opts.enable_structured and struct_outcome == StructuredComparisonOutcome.EXACT_EQUAL.value:
        if has_nli_contra:
            # NLI false-positive disagreement on identical structured values
            evidence_report = compute_evidence_strength(
                incoming,
                settings=settings,
                context_relationship=ctx_rel,
                nli_label=nli_fwd_label,
                structured_outcome=struct_outcome,
                conflicting_notes=["NLI predicted contradiction despite exact structured equality."],
            )
            reason_codes.extend(["MODEL_DISAGREEMENT_ON_EQUAL_VALUE", "ABSTAIN_NEEDS_REVIEW"])
            return PolicyEvaluationResult(
                decision_type=ReconciliationDecisionType.NEEDS_REVIEW,
                candidate_memory_ids=[primary_cand.id],
                evidence_score=None,
                evidence_method=evidence_report.method,
                evidence_report=evidence_report,
                explanation=(
                    "NLI flagged contradiction despite identical canonical JSON values; "
                    "marked for review rather than automated merge."
                ),
                reason_codes=reason_codes,
                proposed_changes={
                    "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.NEEDS_REVIEW.value},
                    "candidates": [],
                    "relationships": [],
                },
            )

        cand_source_ids = {ev.source_id for ev in (primary_cand.evidences or [])}
        evidence_report = compute_evidence_strength(
            primary_cand,
            settings=settings,
            context_relationship=ctx_rel,
            nli_label=nli_fwd_label,
            structured_outcome=struct_outcome,
            extra_supporting_source_ids={ev.source_id for ev in (incoming.evidences or [])},
            supporting_notes=[
                f"Equivalent value confirmed by NLI ({nli_fwd_label}/{nli_rev_label}).",
                "Original evidence from incoming claim will be preserved on authoritative fact.",
            ],
        )
        same_src = {ev.source_id for ev in (incoming.evidences or [])}.issubset(cand_source_ids)
        reason_codes.append("MERGE_EQUIVALENT_EVIDENCE")
        if same_src:
            reason_codes.append("SAME_SOURCE_NON_INFLATING")

        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.MERGE,
            candidate_memory_ids=[primary_cand.id],
            evidence_score=evidence_report.score,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                "Incoming claim is semantically and structurally equivalent to an existing "
                "authoritative claim; merging evidence without duplicating authoritative facts."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.HISTORICAL.value},
                "candidates": [
                    {
                        "memory_id": primary_cand.id,
                        "action": "attach_evidence_and_refresh_score",
                        "new_confidence_score": evidence_report.score,
                    }
                ],
                "relationships": [
                    {
                        "from": "incoming",
                        "to": primary_cand.id,
                        "type": RelationshipType.DUPLICATES.value,
                    }
                ],
            },
        )

    # Precedence 5c: MODIFY structured object attribute enrichment (no conflicting subfields)
    can_modify, merged_dict, _conflicting_keys = (
        _can_modify_dict_values(incoming.value_json, primary_cand.value_json)
        if opts.enable_structured
        else (False, None, [])
    )
    if can_modify and merged_dict is not None and inc_trust >= settings.reconciliation_min_admit_trust:
        evidence_report = compute_evidence_strength(
            incoming,
            settings=settings,
            context_relationship=ctx_rel,
            nli_label=nli_fwd_label,
            structured_outcome=struct_outcome,
            extra_supporting_source_ids={ev.source_id for ev in (primary_cand.evidences or [])},
            supporting_notes=[
                "Structured object enrichment adds new attributes without conflicting shared keys."
            ],
        )
        reason_codes.append("MODIFY_STRUCTURED_OBJECT_ENRICHMENT")
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.MODIFY,
            candidate_memory_ids=[primary_cand.id],
            evidence_score=evidence_report.score,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                "Incoming structured object contributes additional non-conflicting attributes; "
                "merging into a new authoritative version while preserving prior transaction history."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.HISTORICAL.value},
                "candidates": [
                    {
                        "memory_id": primary_cand.id,
                        "action": "create_modified_version",
                        "from_status": primary_cand.status,
                        "to_status": MemoryStatus.ACTIVE.value,
                        "merged_value": merged_dict,
                    }
                ],
                "relationships": [
                    {
                        "from": "incoming",
                        "to": "candidate_new_version",
                        "type": RelationshipType.SUPPORTS.value,
                    },
                    {
                        "from": "candidate_new_version",
                        "to": primary_cand.id,
                        "type": RelationshipType.SUPERSEDES.value,
                    },
                ],
            },
        )

    # Precedence 5d: Unknown predicate cardinality cannot safely replace/reject
    if opts.enable_structured and cardinality == "unknown":
        evidence_report = compute_evidence_strength(
            incoming,
            settings=settings,
            context_relationship=ctx_rel,
            nli_label=nli_fwd_label,
            structured_outcome=struct_outcome,
            conflicting_notes=["Predicate cardinality (single vs multi-valued) is unknown."],
        )
        reason_codes.extend(["UNKNOWN_PREDICATE_CARDINALITY", "ABSTAIN_NEEDS_REVIEW"])
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.NEEDS_REVIEW,
            candidate_memory_ids=[primary_cand.id],
            evidence_score=None,
            evidence_method=evidence_report.method,
            evidence_report=evidence_report,
            explanation=(
                f"Predicate '{incoming.normalized_predicate}' has unconfigured cardinality; "
                "abstaining rather than assuming single-valued replacement."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.NEEDS_REVIEW.value},
                "candidates": [],
                "relationships": [],
            },
        )

    # Precedence 6 & 7: Single-valued conflict resolution (REJECT vs REPLACE vs DISPUTE vs NEEDS_REVIEW)
    # An open-ended proposed transition (newer valid_from against an unclosed older claim)
    # carries partial conflict pressure rather than full simultaneous-contradiction penalty.
    effective_contradicting_trust = (
        cand_trust * 0.45
        if temp_rel == TemporalRelationship.OPEN_ENDED_PROPOSED_TRANSITION.value
        else cand_trust
    )
    # Bidirectional NLI detects contradiction in either premise/hypothesis direction.
    # Mirror `has_nli_contra` symmetrically here just as Phase 2 classification and
    # Precedence 5b already do, so directional phrasing asymmetry does not penalize incoming.
    effective_nli_fwd = (
        NLILabel.CONTRADICTION.value if has_nli_contra else nli_fwd_label
    )
    effective_nli_rev = (
        NLILabel.CONTRADICTION.value if has_nli_contra else nli_rev_label
    )
    inc_report = compute_evidence_strength(
        incoming,
        settings=settings,
        context_relationship=ctx_rel,
        nli_label=effective_nli_fwd,
        structured_outcome=struct_outcome,
        contradicting_trust_max=effective_contradicting_trust,
        supporting_notes=[
            f"Incoming primary source trust: {inc_trust:.2f}",
            f"NLI forward/reverse: {nli_fwd_label}/{nli_rev_label}",
        ],
        conflicting_notes=[
            f"Conflicts with {primary_cand.id} (value={primary_cand.value_json!r}, trust={cand_trust:.2f})."
        ],
    )
    cand_report = compute_evidence_strength(
        primary_cand,
        settings=settings,
        context_relationship=ctx_rel,
        nli_label=effective_nli_rev,
        structured_outcome=struct_outcome,
        contradicting_trust_max=inc_trust,
    )

    # 6a. REJECT significantly weaker conflicting claim
    if opts.enable_provenance and (
        (
            inc_trust <= settings.reconciliation_reject_trust_ceiling
            and cand_trust >= settings.reconciliation_min_admit_trust
        )
        or (cand_trust - inc_trust >= 0.30)
    ):
        reason_codes.extend(["LOW_TRUST_CONFLICTING_CLAIM", "REJECT_QUARANTINE"])
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.REJECT,
            candidate_memory_ids=[primary_cand.id],
            evidence_score=inc_report.score,
            evidence_method=inc_report.method,
            evidence_report=inc_report,
            explanation=(
                f"Incoming claim quarantined: source trust ({inc_trust:.2f}) and evidence strength "
                f"({inc_report.score:.2f}) are significantly weaker than existing evidence "
                f"(trust {cand_trust:.2f}, strength {cand_report.score:.2f})."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.QUARANTINED.value},
                "candidates": [],
                "relationships": [
                    {
                        "from": "incoming",
                        "to": primary_cand.id,
                        "type": RelationshipType.CONTRADICTS.value,
                    }
                ],
            },
        )

    # 6b. REPLACE on justified temporal transition with sufficient source & evidence support
    effective_score = inc_report.score if opts.enable_provenance else 0.80
    temporal_replace_ok = (
        temp_rel == TemporalRelationship.OPEN_ENDED_PROPOSED_TRANSITION.value
        if opts.enable_temporal
        else True
    )
    if (
        temporal_replace_ok
        and inc_trust >= settings.reconciliation_min_replace_trust
        and effective_score >= settings.reconciliation_min_replace_evidence
        and (
            not opts.enable_provenance
            or inc_trust >= cand_trust - 0.15
            or inc_report.distinct_supporting_sources >= 2
        )
    ):
        reason_codes.extend(["VALID_TEMPORAL_TRANSITION", "SUFFICIENT_REPLACE_EVIDENCE"])
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.REPLACE,
            candidate_memory_ids=[primary_cand.id],
            evidence_score=inc_report.score,
            evidence_method=inc_report.method,
            evidence_report=inc_report,
            explanation=(
                f"Credible incoming claim (trust {inc_trust:.2f}, strength {inc_report.score:.2f}) "
                f"proposes a valid-time transition starting {incoming.valid_from.isoformat()}, "
                f"superseding {primary_cand.id} while preserving its historical representation."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {
                    "from_status": incoming.status,
                    "to_status": MemoryStatus.ACTIVE.value,
                    "valid_from": incoming.valid_from.isoformat(),
                    "valid_to": incoming.valid_to.isoformat() if incoming.valid_to else None,
                },
                "candidates": [
                    {
                        "memory_id": primary_cand.id,
                        "action": "close_valid_time_and_preserve_history",
                        "from_status": primary_cand.status,
                        "to_status": MemoryStatus.HISTORICAL.value,
                        "new_valid_to": incoming.valid_from.isoformat(),
                    }
                ],
                "relationships": [
                    {
                        "from": "incoming",
                        "to": "candidate_new_version",
                        "type": RelationshipType.SUPERSEDES.value,
                    }
                ],
            },
        )

    # 6c. DISPUTE when credible claims conflict incompatibly without clear resolution
    if (
        inc_trust >= 0.60
        and cand_trust >= 0.60
        and abs(inc_report.score - cand_report.score) <= settings.reconciliation_dispute_margin
    ):
        reason_codes.extend(["CREDIBLE_INCOMPATIBLE_CLAIMS", "MARK_DISPUTED"])
        return PolicyEvaluationResult(
            decision_type=ReconciliationDecisionType.DISPUTE,
            candidate_memory_ids=[primary_cand.id],
            evidence_score=inc_report.score,
            evidence_method=inc_report.method,
            evidence_report=inc_report,
            explanation=(
                f"Incompatible claims have comparable credible support (incoming trust {inc_trust:.2f} "
                f"vs candidate trust {cand_trust:.2f}); marking both as disputed without arbitrary selection."
            ),
            reason_codes=reason_codes,
            proposed_changes={
                "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.DISPUTED.value},
                "candidates": [
                    {
                        "memory_id": primary_cand.id,
                        "action": "mark_disputed_version",
                        "from_status": primary_cand.status,
                        "to_status": MemoryStatus.DISPUTED.value,
                    }
                ],
                "relationships": [
                    {
                        "from": "incoming",
                        "to": "candidate_new_version",
                        "type": RelationshipType.CONTRADICTS.value,
                    }
                ],
            },
        )

    # 6d. Fallback abstention: NEEDS_REVIEW
    reason_codes.extend(["INSUFFICIENT_DOMINANCE", "ABSTAIN_NEEDS_REVIEW"])
    return PolicyEvaluationResult(
        decision_type=ReconciliationDecisionType.NEEDS_REVIEW,
        candidate_memory_ids=[primary_cand.id],
        evidence_score=None,
        evidence_method=inc_report.method,
        evidence_report=inc_report,
        explanation=(
            "Evidence is insufficient to safely supersede or reject the existing claim; "
            "incoming claim marked needs_review while preserving existing authoritative state."
        ),
        reason_codes=reason_codes,
        proposed_changes={
            "incoming": {"from_status": incoming.status, "to_status": MemoryStatus.NEEDS_REVIEW.value},
            "candidates": [],
            "relationships": [],
        },
    )
