"""Claim analysis orchestration combining embeddings, NLI, context, temporal, and structured channels."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.canonical import compute_text_sha256
from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.db.session import sqlite_write_lock
from app.models.analysis import AnalysisCandidateComparison, ClaimAnalysis
from app.models.audit_event import AuditEvent
from app.models.enums import (
    AnalysisClassification,
    AnalysisStatus,
    ContextRelationship,
    NLILabel,
    StructuredComparisonOutcome,
    TemporalRelationship,
)
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.services.ai.context_service import ContextComparisonResult, compare_contexts
from app.services.ai.embedding_service import (
    format_canonical_claim_text,
    generate_embedding_payload,
    get_valid_stored_embedding,
    upsert_memory_embedding,
)
from app.services.ai.model_registry import EmbeddingBackend, ModelRegistry, NLIBackend
from app.services.ai.nli_service import BidirectionalNLIResult, evaluate_directional_nli
from app.services.ai.retrieval_service import (
    RetrievedCandidate,
    retrieve_candidate_memories,
)
from app.services.ai.structured_service import (
    StructuredComparisonResult,
    compare_structured_claims,
)
from app.services.ai.temporal_service import (
    TemporalComparisonResult,
    compare_temporal_intervals,
)


def classify_candidate_pair(
    *,
    same_entity: bool,
    semantic_similarity: float,
    nli: BidirectionalNLIResult,
    context: ContextComparisonResult,
    temporal: TemporalComparisonResult,
    structured: StructuredComparisonResult,
) -> tuple[AnalysisClassification, str]:
    """Derive an explainable Phase 2 classification from all evidence channels.

    Note: This classifies relationships ONLY. It never mutates memory lifecycle,
    never executes reconciliation, and never fabricates truth confidence.
    """
    if context.relationship == ContextRelationship.DIFFERENT_CONTEXT:
        return (
            AnalysisClassification.DIFFERENT_CONTEXT,
            f"Distinct contexts detected: {context.reason}",
        )

    if not same_entity:
        if nli.has_contradiction:
            return (
                AnalysisClassification.MODEL_DISAGREEMENT,
                "NLI predicted contradiction across distinct entities; entities are not automatically merged.",
            )
        return (
            AnalysisClassification.UNRELATED,
            "Claims refer to distinct entities; kept isolated without cross-entity conflict.",
        )

    # Same entity from here on
    if (
        structured.outcome == StructuredComparisonOutcome.EXACT_EQUAL
        and (nli.mutual_entailment or semantic_similarity >= 0.85)
        and not nli.has_contradiction
    ):
        return (
            AnalysisClassification.POTENTIAL_DUPLICATE,
            "Same entity, predicate, and canonical value supported by semantic/NLI agreement.",
        )

    if (
        structured.outcome == StructuredComparisonOutcome.EXACT_EQUAL
        and nli.has_contradiction
    ):
        return (
            AnalysisClassification.MODEL_DISAGREEMENT,
            "NLI predicted contradiction despite identical structured canonical values.",
        )

    if structured.outcome == StructuredComparisonOutcome.UNEQUAL_SINGLE_VALUED:
        if temporal.relationship in (
            TemporalRelationship.NON_OVERLAPPING,
            TemporalRelationship.ADJACENT,
            TemporalRelationship.OPEN_ENDED_PROPOSED_TRANSITION,
        ):
            if not nli.has_contradiction and nli.forward.predicted_label == NLILabel.ENTAILMENT:
                return (
                    AnalysisClassification.MODEL_DISAGREEMENT,
                    "Structured single-valued comparison detected unequal values across temporal boundary while NLI predicted entailment.",
                )
            return (
                AnalysisClassification.POTENTIAL_TEMPORAL_UPDATE,
                f"Single-valued predicate changed across valid time ({temporal.reason})",
            )

        if context.relationship == ContextRelationship.UNKNOWN_CONTEXT:
            return (
                AnalysisClassification.INSUFFICIENT_INFORMATION,
                f"Values differ on single-valued predicate, but context scope is unknown/partial ({context.reason}).",
            )

        if not nli.has_contradiction and nli.forward.predicted_label == NLILabel.ENTAILMENT:
            return (
                AnalysisClassification.MODEL_DISAGREEMENT,
                "Structured single-valued comparison detected conflicting values while NLI predicted entailment.",
            )

        return (
            AnalysisClassification.POTENTIAL_CONFLICT,
            f"Single-valued predicate conflict in compatible context and overlapping valid time ({structured.reason}).",
        )

    if structured.outcome == StructuredComparisonOutcome.UNEQUAL_MULTI_VALUED:
        return (
            AnalysisClassification.UNRELATED,
            f"Multi-valued predicate permits coexistence ({structured.reason}).",
        )

    if nli.mutual_entailment and structured.outcome == StructuredComparisonOutcome.AMBIGUOUS:
        return (
            AnalysisClassification.POTENTIAL_DUPLICATE,
            "Bidirectional NLI mutual entailment indicates likely semantic paraphrase.",
        )

    if nli.has_contradiction:
        if temporal.relationship in (
            TemporalRelationship.NON_OVERLAPPING,
            TemporalRelationship.ADJACENT,
            TemporalRelationship.OPEN_ENDED_PROPOSED_TRANSITION,
        ):
            return (
                AnalysisClassification.POTENTIAL_TEMPORAL_UPDATE,
                f"NLI detected contradiction across sequential or open-ended valid time ({temporal.reason}).",
            )
        if context.relationship == ContextRelationship.UNKNOWN_CONTEXT:
            return (
                AnalysisClassification.INSUFFICIENT_INFORMATION,
                "NLI detected contradiction, but context scope is missing/unknown.",
            )
        return (
            AnalysisClassification.POTENTIAL_CONFLICT,
            f"NLI classified statements as contradictory ({nli.forward.predicted_label.value}/{nli.reverse.predicted_label.value}).",
        )

    if context.relationship == ContextRelationship.UNKNOWN_CONTEXT:
        return (
            AnalysisClassification.INSUFFICIENT_INFORMATION,
            "Insufficient context overlap or neutral NLI signal; cannot confirm conflict or equivalence.",
        )

    return (
        AnalysisClassification.UNRELATED,
        "No structured conflict or semantic contradiction detected.",
    )


def _select_overall_classification(
    candidate_classifications: list[AnalysisClassification],
) -> AnalysisClassification:
    if not candidate_classifications:
        return AnalysisClassification.NO_EXISTING_CANDIDATE
    priority = [
        AnalysisClassification.POTENTIAL_CONFLICT,
        AnalysisClassification.MODEL_DISAGREEMENT,
        AnalysisClassification.POTENTIAL_TEMPORAL_UPDATE,
        AnalysisClassification.POTENTIAL_DUPLICATE,
        AnalysisClassification.INSUFFICIENT_INFORMATION,
        AnalysisClassification.DIFFERENT_CONTEXT,
        AnalysisClassification.UNRELATED,
    ]
    for cls in priority:
        if cls in candidate_classifications:
            return cls
    return candidate_classifications[0]


def _serialize_nli(nli: BidirectionalNLIResult) -> dict[str, Any]:
    return {
        "forward": {
            "premise": nli.forward.premise,
            "hypothesis": nli.forward.hypothesis,
            "predicted_label": nli.forward.predicted_label.value,
            "scores": nli.forward.scores,
            "raw_logits": nli.forward.raw_logits,
            "label_mapping": {str(k): v for k, v in nli.forward.label_mapping.items()},
            "model_id": nli.forward.model_id,
            "model_revision": nli.forward.model_revision,
            "latency_ms": nli.forward.latency_ms,
            "truncated": nli.forward.truncated,
            "truncation_detail": nli.forward.truncation_detail,
        },
        "reverse": {
            "premise": nli.reverse.premise,
            "hypothesis": nli.reverse.hypothesis,
            "predicted_label": nli.reverse.predicted_label.value,
            "scores": nli.reverse.scores,
            "raw_logits": nli.reverse.raw_logits,
            "label_mapping": {str(k): v for k, v in nli.reverse.label_mapping.items()},
            "model_id": nli.reverse.model_id,
            "model_revision": nli.reverse.model_revision,
            "latency_ms": nli.reverse.latency_ms,
            "truncated": nli.reverse.truncated,
            "truncation_detail": nli.reverse.truncation_detail,
        },
        "mutual_entailment": nli.mutual_entailment,
        "has_contradiction": nli.has_contradiction,
        "total_latency_ms": nli.total_latency_ms,
    }


@dataclass(frozen=True, slots=True)
class _EntitySnapshot:
    canonical_name: str
    entity_type: str


@dataclass(frozen=True, slots=True)
class _MemorySnapshot:
    """Detached value snapshot so NLI inference never touches SQLAlchemy ORM state."""

    id: str
    entity_id: str
    entity: _EntitySnapshot | None
    normalized_predicate: str
    value_json: Any
    statement: str
    context_json: dict[str, Any]
    valid_from: datetime
    valid_to: datetime | None
    recorded_from: datetime
    version_number: int
    status: str


def _snapshot_memory(mem: MemoryFact) -> _MemorySnapshot:
    entity_snap = (
        _EntitySnapshot(
            canonical_name=mem.entity.canonical_name,
            entity_type=mem.entity.entity_type,
        )
        if mem.entity is not None
        else None
    )
    return _MemorySnapshot(
        id=mem.id,
        entity_id=mem.entity_id,
        entity=entity_snap,
        normalized_predicate=mem.normalized_predicate,
        value_json=mem.value_json,
        statement=mem.statement,
        context_json=dict(mem.context_json or {}),
        valid_from=mem.valid_from,
        valid_to=mem.valid_to,
        recorded_from=mem.recorded_from,
        version_number=mem.version_number,
        status=mem.status,
    )


def _compute_analysis_artifacts(
    *,
    incoming: _MemorySnapshot,
    incoming_embedding_payload: dict[str, object] | None,
    incoming_vector: Any,
    retrieved_candidates: list[RetrievedCandidate],
    embedding_backend: EmbeddingBackend,
    nli_backend: NLIBackend,
    settings: Settings,
) -> dict[str, Any]:
    """Run CPU-bound NLI inference over bounded retrieved candidates (no DB lock held)."""
    candidate_records: list[dict[str, Any]] = []
    classifications: list[AnalysisClassification] = []
    explanations: list[str] = []

    for rank, item in enumerate(retrieved_candidates, start=1):
        cand = item.memory
        nli_res = evaluate_directional_nli(
            existing_statement=cand.statement,
            incoming_statement=incoming.statement,
            backend=nli_backend,
            settings=settings,
        )
        ctx_res = compare_contexts(incoming.context_json, cand.context_json)
        temp_res = compare_temporal_intervals(
            incoming_valid_from=incoming.valid_from,
            incoming_valid_to=incoming.valid_to,
            candidate_valid_from=cand.valid_from,
            candidate_valid_to=cand.valid_to,
            incoming_recorded_from=incoming.recorded_from,
            candidate_recorded_from=cand.recorded_from,
        )
        struct_res = compare_structured_claims(incoming, cand)

        classification, explanation = classify_candidate_pair(
            same_entity=item.same_entity,
            semantic_similarity=item.semantic_similarity,
            nli=nli_res,
            context=ctx_res,
            temporal=temp_res,
            structured=struct_res,
        )
        classifications.append(classification)
        explanations.append(
            f"Candidate {cand.id} ({cand.entity.canonical_name} · {cand.normalized_predicate}): "
            f"{classification.value} — {explanation}"
        )

        cand_hash = compute_text_sha256(format_canonical_claim_text(cand))
        candidate_records.append(
            {
                "candidate_memory_id": cand.id,
                "candidate_version_number": cand.version_number,
                "candidate_content_hash": cand_hash,
                "rank_order": rank,
                "selection_reasons": item.selection_reasons,
                "semantic_similarity": item.semantic_similarity,
                "nli_result": _serialize_nli(nli_res),
                "context_comparison": {
                    "relationship": ctx_res.relationship.value,
                    "incoming_context": ctx_res.incoming_context,
                    "candidate_context": ctx_res.candidate_context,
                    "shared_matching_keys": ctx_res.shared_matching_keys,
                    "conflicting_keys": ctx_res.conflicting_keys,
                    "reason": ctx_res.reason,
                },
                "temporal_comparison": {
                    "relationship": temp_res.relationship.value,
                    "valid_time_overlaps": temp_res.valid_time_overlaps,
                    "is_open_ended_involved": temp_res.is_open_ended_involved,
                    "incoming_starts_after_candidate": temp_res.incoming_starts_after_candidate,
                    "recorded_time_relation": temp_res.recorded_time_relation,
                    "reason": temp_res.reason,
                },
                "structured_comparison": {
                    "outcome": struct_res.outcome.value,
                    "same_entity": struct_res.same_entity,
                    "same_predicate": struct_res.same_predicate,
                    "predicate_cardinality": struct_res.predicate_cardinality,
                    "values_equal": struct_res.values_equal,
                    "incoming_value": struct_res.incoming_value,
                    "candidate_value": struct_res.candidate_value,
                    "reason": struct_res.reason,
                },
                "classification": classification.value,
                "explanation": explanation,
            }
        )

    overall = _select_overall_classification(classifications)
    if overall == AnalysisClassification.NO_EXISTING_CANDIDATE:
        explanations = [
            "No existing candidate memories matched entity/predicate or semantic similarity threshold."
        ]

    return {
        "overall_classification": overall.value,
        "explanations": explanations,
        "candidate_records": candidate_records,
        "incoming_embedding_payload": incoming_embedding_payload,
        "embedding_model_id": embedding_backend.model_id,
        "embedding_model_revision": embedding_backend.model_revision,
        "nli_model_id": nli_backend.model_id,
        "nli_model_revision": nli_backend.model_revision,
    }


def analyze_memory_claim_sync(
    db: Session,
    *,
    memory_id: UUID,
    registry: ModelRegistry,
    settings: Settings,
    request_id: str | None = None,
) -> ClaimAnalysis:
    """Synchronous implementation of Phase 2 claim analysis (callable from threadpool)."""
    start_time = perf_counter()

    # 1. Retrieve incoming memory & evidence (short read)
    incoming = db.scalar(
        select(MemoryFact)
        .options(
            selectinload(MemoryFact.entity),
            selectinload(MemoryFact.evidences).selectinload(Evidence.source),
        )
        .where(MemoryFact.id == str(memory_id))
    )
    if incoming is None:
        raise NotFoundError(
            f"Memory '{memory_id}' was not found.",
            code="memory_not_found",
        )

    # 2. Validate model availability (raises ServiceUnavailableError 503 if unavailable)
    embedding_backend, nli_backend = registry.ensure_models_ready(allow_download=False)

    # 3. Obtain or generate incoming semantic embedding
    stored_incoming = get_valid_stored_embedding(
        db,
        incoming,
        model_id=embedding_backend.model_id,
        model_revision=embedding_backend.model_revision,
    )
    if stored_incoming is not None:
        _, incoming_vector = stored_incoming
        incoming_emb_payload = None
    else:
        incoming_emb_payload = generate_embedding_payload(
            incoming, embedding_backend, settings
        )
        incoming_vector = incoming_emb_payload["vector"]

    # 4. Retrieve bounded candidate memories
    retrieved_candidates, candidate_emb_payloads = retrieve_candidate_memories(
        db,
        incoming=incoming,
        incoming_vector=incoming_vector,
        embedding_backend=embedding_backend,
        settings=settings,
    )

    # Materialize plain snapshots before ending the read transaction so CPU-bound
    # NLI inference never triggers lazy reloads or holds a stale SQLite snapshot.
    incoming_snap = _snapshot_memory(incoming)
    incoming_hash = compute_text_sha256(format_canonical_claim_text(incoming_snap))  # type: ignore[arg-type]
    candidate_snaps = [
        RetrievedCandidate(
            memory=_snapshot_memory(item.memory),  # type: ignore[arg-type]
            semantic_similarity=item.semantic_similarity,
            selection_reasons=item.selection_reasons,
            exact_entity_predicate=item.exact_entity_predicate,
            same_entity=item.same_entity,
        )
        for item in retrieved_candidates
    ]
    db.rollback()

    # 5-10. Execute directional NLI, context, temporal, and structured evaluation
    try:
        computed = _compute_analysis_artifacts(
            incoming=incoming_snap,
            incoming_embedding_payload=incoming_emb_payload,
            incoming_vector=incoming_vector,
            retrieved_candidates=candidate_snaps,
            embedding_backend=embedding_backend,
            nli_backend=nli_backend,
            settings=settings,
        )
    except AppError:
        raise
    except Exception as exc:
        raise AppError(
            "Local AI inference failed while analyzing claim.",
            code="ai_inference_failed",
            status_code=500,
        ) from exc

    duration_ms = round((perf_counter() - start_time) * 1000, 2)
    now = datetime.now(UTC)

    # 11-12. Persist embedding updates, ClaimAnalysis, candidate comparisons, and AuditEvent in short txn
    with sqlite_write_lock(db):
        try:
            if incoming_emb_payload is not None:
                upsert_memory_embedding(db, incoming_emb_payload)
            for cand_payload in candidate_emb_payloads:
                upsert_memory_embedding(db, cand_payload)

            analysis = ClaimAnalysis(
                incoming_memory_id=incoming_snap.id,
                incoming_version_number=incoming_snap.version_number,
                incoming_content_hash=incoming_hash,
                embedding_model_id=computed["embedding_model_id"],
                embedding_model_revision=computed["embedding_model_revision"],
                nli_model_id=computed["nli_model_id"],
                nli_model_revision=computed["nli_model_revision"],
                analysis_config_version=settings.ai_analysis_config_version,
                overall_classification=computed["overall_classification"],
                explanations_json=computed["explanations"],
                candidate_count=len(computed["candidate_records"]),
                duration_ms=duration_ms,
                status=AnalysisStatus.COMPLETED.value,
                error_detail=None,
                created_at=now,
            )
            db.add(analysis)
            db.flush()

            for cand_rec in computed["candidate_records"]:
                db.add(
                    AnalysisCandidateComparison(
                        analysis_id=analysis.id,
                        candidate_memory_id=cand_rec["candidate_memory_id"],
                        candidate_version_number=cand_rec["candidate_version_number"],
                        candidate_content_hash=cand_rec["candidate_content_hash"],
                        rank_order=cand_rec["rank_order"],
                        selection_reasons_json=cand_rec["selection_reasons"],
                        semantic_similarity=cand_rec["semantic_similarity"],
                        nli_result_json=cand_rec["nli_result"],
                        context_comparison_json=cand_rec["context_comparison"],
                        temporal_comparison_json=cand_rec["temporal_comparison"],
                        structured_comparison_json=cand_rec["structured_comparison"],
                        classification=cand_rec["classification"],
                        explanation=cand_rec["explanation"],
                    )
                )

            db.add(
                AuditEvent(
                    event_type="claim_analyzed",
                    memory_id=incoming_snap.id,
                    request_id=request_id,
                    created_at=now,
                    event_data={
                        "analysis_id": analysis.id,
                        "overall_classification": analysis.overall_classification,
                        "candidate_count": analysis.candidate_count,
                        "embedding_model_id": analysis.embedding_model_id,
                        "nli_model_id": analysis.nli_model_id,
                        "duration_ms": duration_ms,
                        "memory_status_unchanged": incoming_snap.status,
                    },
                )
            )
            db.commit()
        except Exception:
            db.rollback()
            raise

        loaded = db.scalar(
            select(ClaimAnalysis)
            .options(
                selectinload(ClaimAnalysis.incoming_memory).selectinload(MemoryFact.entity),
                selectinload(ClaimAnalysis.candidate_results)
                .selectinload(AnalysisCandidateComparison.candidate_memory)
                .selectinload(MemoryFact.entity),
                selectinload(ClaimAnalysis.candidate_results)
                .selectinload(AnalysisCandidateComparison.candidate_memory)
                .selectinload(MemoryFact.evidences)
                .selectinload(Evidence.source),
            )
            .where(ClaimAnalysis.id == analysis.id)
        )
        assert loaded is not None
        return loaded


def get_analysis_by_id(db: Session, analysis_id: UUID) -> ClaimAnalysis:
    """Retrieve a persisted ClaimAnalysis report by UUID or raise 404."""
    analysis = db.scalar(
        select(ClaimAnalysis)
        .options(
            selectinload(ClaimAnalysis.incoming_memory).selectinload(MemoryFact.entity),
            selectinload(ClaimAnalysis.candidate_results)
            .selectinload(AnalysisCandidateComparison.candidate_memory)
            .selectinload(MemoryFact.entity),
            selectinload(ClaimAnalysis.candidate_results)
            .selectinload(AnalysisCandidateComparison.candidate_memory)
            .selectinload(MemoryFact.evidences)
            .selectinload(Evidence.source),
        )
        .where(ClaimAnalysis.id == str(analysis_id))
    )
    if analysis is None:
        raise NotFoundError(
            f"Analysis '{analysis_id}' was not found.",
            code="analysis_not_found",
        )
    return analysis


def list_analyses_for_memory(
    db: Session,
    memory_id: UUID,
    *,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[ClaimAnalysis], int]:
    """List bounded historical analyses for a given incoming memory fact."""
    exists_mem = db.scalar(select(MemoryFact.id).where(MemoryFact.id == str(memory_id)))
    if exists_mem is None:
        raise NotFoundError(
            f"Memory '{memory_id}' was not found.",
            code="memory_not_found",
        )

    from sqlalchemy import func

    total = (
        db.scalar(
            select(func.count())
            .select_from(ClaimAnalysis)
            .where(ClaimAnalysis.incoming_memory_id == str(memory_id))
        )
        or 0
    )
    items = list(
        db.scalars(
            select(ClaimAnalysis)
            .options(
                selectinload(ClaimAnalysis.incoming_memory).selectinload(
                    MemoryFact.entity
                ),
                selectinload(ClaimAnalysis.candidate_results)
                .selectinload(AnalysisCandidateComparison.candidate_memory)
                .selectinload(MemoryFact.entity),
                selectinload(ClaimAnalysis.candidate_results)
                .selectinload(AnalysisCandidateComparison.candidate_memory)
                .selectinload(MemoryFact.evidences)
                .selectinload(Evidence.source),
            )
            .where(ClaimAnalysis.incoming_memory_id == str(memory_id))
            .order_by(ClaimAnalysis.created_at.desc(), ClaimAnalysis.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, int(total)
