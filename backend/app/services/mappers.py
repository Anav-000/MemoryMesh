"""Mappers converting ORM objects into Phase 1 Pydantic response schemas."""

from __future__ import annotations

from uuid import UUID

from app.models.analysis import ClaimAnalysis
from app.models.decision import ReconciliationDecision
from app.models.entity import Entity
from app.models.enums import (
    AnalysisClassification,
    AnalysisStatus,
    DecisionStatus,
    ImpactClassification,
    ImpactItemReviewStatus,
    ImpactReportReviewStatus,
    MemoryStatus,
    ReconciliationDecisionType,
    RelationshipType,
)
from app.models.evidence import Evidence
from app.models.impact import ImpactReport, ImpactReportItem
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.models.source import Source
from app.schemas.analysis import (
    BidirectionalNLIResponse,
    CandidateComparisonResponse,
    CandidateSnapshotResponse,
    ClaimAnalysisResponse,
    ContextComparisonResponse,
    StructuredComparisonResponse,
    TemporalComparisonResponse,
)
from app.schemas.entity import EntityResponse
from app.schemas.graph import (
    DependencyEdgeDetailResponse,
    DependencyPathHopResponse,
    GraphEdgeResponse,
    GraphNodeResponse,
    GraphResponse,
    ImpactItemResponse,
    ImpactPreviewResponse,
    ImpactReportResponse,
)
from app.schemas.memory import (
    EvidenceResponse,
    MemoryFactResponse,
    MemoryRelationshipResponse,
)
from app.schemas.reconciliation import ReconciliationDecisionResponse
from app.schemas.source import SourceResponse


def to_source_response(source: Source) -> SourceResponse:
    """Serialize a Source ORM instance."""
    return SourceResponse.model_validate(source)


def to_entity_response(entity: Entity) -> EntityResponse:
    """Serialize an Entity ORM instance."""
    return EntityResponse.model_validate(entity)


def to_evidence_response(evidence: Evidence) -> EvidenceResponse:
    """Serialize an Evidence ORM instance with its Source provenance."""
    return EvidenceResponse(
        id=UUID(evidence.id),
        memory_id=UUID(evidence.memory_id),
        source_id=UUID(evidence.source_id),
        source=to_source_response(evidence.source),
        original_text=evidence.original_text,
        source_ref=evidence.source_ref,
        source_event_at=evidence.source_event_at,
        ingested_at=evidence.ingested_at,
        content_hash=evidence.content_hash,
        metadata=evidence.metadata_json,
    )


def to_memory_response(memory: MemoryFact) -> MemoryFactResponse:
    """Serialize a MemoryFact ORM instance with entity and primary source."""
    evidences = memory.evidences or []
    primary_source = to_source_response(evidences[0].source) if evidences else None
    return MemoryFactResponse(
        id=UUID(memory.id),
        entity=to_entity_response(memory.entity),
        normalized_predicate=memory.normalized_predicate,
        value=memory.value_json,
        statement=memory.statement,
        context=memory.context_json,
        canonical_context_key=memory.canonical_context_key,
        status=MemoryStatus(memory.status),
        valid_from=memory.valid_from,
        valid_to=memory.valid_to,
        recorded_from=memory.recorded_from,
        recorded_to=memory.recorded_to,
        confidence_score=memory.confidence_score,
        confidence_method=memory.confidence_method,
        version_number=memory.version_number,
        version_group_id=UUID(memory.version_group_id),
        created_at=memory.created_at,
        primary_source=primary_source,
        evidence_count=len(evidences),
    )


def to_relationship_response(rel: MemoryRelationship) -> MemoryRelationshipResponse:
    """Serialize a MemoryRelationship ORM instance."""
    return MemoryRelationshipResponse(
        id=UUID(rel.id),
        from_memory_id=UUID(rel.from_memory_id),
        to_memory_id=UUID(rel.to_memory_id),
        relationship_type=RelationshipType(rel.relationship_type),
        created_at=rel.created_at,
        metadata=rel.metadata_json,
    )


def to_analysis_response(analysis: ClaimAnalysis) -> ClaimAnalysisResponse:
    """Serialize a persisted ClaimAnalysis ORM record and its candidate comparisons."""
    candidate_items: list[CandidateComparisonResponse] = []
    for comp in analysis.candidate_results:
        cand_mem = comp.candidate_memory
        cand_snapshot = None
        if cand_mem is not None:
            evidences = cand_mem.evidences or []
            primary_src = to_source_response(evidences[0].source) if evidences else None
            ev_text = evidences[0].original_text if evidences else None
            cand_snapshot = CandidateSnapshotResponse(
                id=UUID(cand_mem.id),
                entity_name=cand_mem.entity.canonical_name if cand_mem.entity else cand_mem.entity_id,
                entity_type=cand_mem.entity.entity_type if cand_mem.entity else "unknown",
                normalized_predicate=cand_mem.normalized_predicate,
                value=cand_mem.value_json,
                statement=cand_mem.statement,
                context=cand_mem.context_json,
                status=cand_mem.status,
                valid_from=cand_mem.valid_from,
                valid_to=cand_mem.valid_to,
                recorded_from=cand_mem.recorded_from,
                primary_source=primary_src,
                original_evidence_text=ev_text,
            )

        candidate_items.append(
            CandidateComparisonResponse(
                id=UUID(comp.id),
                candidate_memory_id=UUID(comp.candidate_memory_id),
                candidate_version_number=comp.candidate_version_number,
                candidate_content_hash=comp.candidate_content_hash,
                rank_order=comp.rank_order,
                selection_reasons=comp.selection_reasons_json,
                semantic_similarity=comp.semantic_similarity,
                nli_result=BidirectionalNLIResponse.model_validate(comp.nli_result_json),
                context_comparison=ContextComparisonResponse.model_validate(
                    comp.context_comparison_json
                ),
                temporal_comparison=TemporalComparisonResponse.model_validate(
                    comp.temporal_comparison_json
                ),
                structured_comparison=StructuredComparisonResponse.model_validate(
                    comp.structured_comparison_json
                ),
                classification=AnalysisClassification(comp.classification),
                explanation=comp.explanation,
                candidate=cand_snapshot,
            )
        )

    incoming_status = (
        analysis.incoming_memory.status if analysis.incoming_memory else MemoryStatus.PENDING.value
    )
    return ClaimAnalysisResponse(
        id=UUID(analysis.id),
        incoming_memory_id=UUID(analysis.incoming_memory_id),
        incoming_version_number=analysis.incoming_version_number,
        incoming_content_hash=analysis.incoming_content_hash,
        incoming_status=incoming_status,
        embedding_model_id=analysis.embedding_model_id,
        embedding_model_revision=analysis.embedding_model_revision,
        nli_model_id=analysis.nli_model_id,
        nli_model_revision=analysis.nli_model_revision,
        analysis_config_version=analysis.analysis_config_version,
        overall_classification=AnalysisClassification(analysis.overall_classification),
        explanations=analysis.explanations_json,
        candidate_count=analysis.candidate_count,
        duration_ms=analysis.duration_ms,
        status=AnalysisStatus(analysis.status),
        error_detail=analysis.error_detail,
        created_at=analysis.created_at,
        candidates=candidate_items,
    )


def to_decision_response(
    decision: ReconciliationDecision,
) -> ReconciliationDecisionResponse:
    """Serialize a persisted ReconciliationDecision ORM record."""
    return ReconciliationDecisionResponse(
        id=UUID(decision.id),
        incoming_memory_id=UUID(decision.incoming_memory_id),
        analysis_id=UUID(decision.analysis_id),
        policy_version=decision.policy_version,
        decision_type=ReconciliationDecisionType(decision.decision_type),
        decision_status=DecisionStatus(decision.decision_status),
        candidate_memory_ids=[UUID(cid) for cid in (decision.candidate_memory_ids_json or [])],
        evidence_score=decision.evidence_score,
        evidence_method=decision.evidence_method,
        evidence_breakdown=decision.evidence_breakdown_json,
        explanation=decision.explanation,
        reason_codes=decision.reason_codes_json,
        proposed_changes=decision.proposed_changes_json,
        state_fingerprint=decision.state_fingerprint,
        created_at=decision.created_at,
        applied_at=decision.applied_at,
        applied_result=decision.applied_result_json,
    )


def to_dependency_edge_response(
    entry,
) -> DependencyEdgeDetailResponse:
    """Serialize a ResolvedDependencyEntry."""
    rel = entry.relationship
    return DependencyEdgeDetailResponse(
        relationship_id=UUID(rel.id),
        from_memory_id=UUID(rel.from_memory_id),
        to_memory_id=UUID(rel.to_memory_id),
        from_version_group_id=UUID(rel.from_version_group_id) if rel.from_version_group_id else None,
        to_version_group_id=UUID(rel.to_version_group_id) if rel.to_version_group_id else None,
        version_pinned=bool(rel.version_pinned),
        rationale=rel.rationale or rel.metadata_json.get("rationale"),
        resolved_via=entry.resolved_via,
        created_at=rel.created_at,
        metadata=dict(rel.metadata_json or {}),
        related_memory=to_memory_response(entry.related_memory),
    )


def _to_hops(raw_hops: list[dict]) -> list[DependencyPathHopResponse]:
    return [DependencyPathHopResponse(**h) for h in raw_hops]


def to_impact_item_response(
    item: ImpactReportItem,
    *,
    current_statuses_by_group: dict[str, str] | None = None,
) -> ImpactItemResponse:
    """Serialize a persisted ImpactReportItem."""
    current_status = (
        current_statuses_by_group.get(item.affected_version_group_id)
        if current_statuses_by_group is not None
        else None
    )
    return ImpactItemResponse(
        id=item.id,
        affected_memory_id=UUID(item.affected_memory_id),
        affected_version_group_id=UUID(item.affected_version_group_id),
        revalidated_memory_id=UUID(item.revalidated_memory_id) if item.revalidated_memory_id else None,
        impact_classification=ImpactClassification(item.impact_classification),
        impact_depth=item.impact_depth,
        entity_name=item.entity_name,
        normalized_predicate=item.normalized_predicate,
        current_value=item.current_value_json,
        previous_status=item.previous_status,
        resulting_status=item.resulting_status,
        current_memory_status=current_status,
        dependency_path=_to_hops(item.dependency_path_json or []),
        impact_reason=item.impact_reason,
        review_recommendation=item.review_recommendation,
        heuristic_priority_label=item.heuristic_priority_label,
        review_status=ImpactItemReviewStatus(item.review_status),
        resolution_note=item.resolution_note,
        resolved_at=item.resolved_at,
    )


def to_impact_report_response(
    report: ImpactReport,
    *,
    current_statuses_by_group: dict[str, str] | None = None,
) -> ImpactReportResponse:
    """Serialize a persisted ImpactReport and its item snapshots."""
    return ImpactReportResponse(
        id=UUID(report.id),
        reconciliation_decision_id=(
            UUID(report.reconciliation_decision_id)
            if report.reconciliation_decision_id
            else None
        ),
        trigger_memory_group_id=UUID(report.trigger_memory_group_id),
        old_version_id=UUID(report.old_version_id) if report.old_version_id else None,
        new_version_id=UUID(report.new_version_id),
        trigger_decision_type=report.trigger_decision_type,
        trigger_reason=report.trigger_reason,
        old_value=report.old_value_json,
        new_value=report.new_value_json,
        directly_affected_count=report.directly_affected_count,
        transitively_affected_count=report.transitively_affected_count,
        total_affected_count=report.total_affected_count,
        traversal_max_depth=report.traversal_max_depth,
        traversal_max_nodes=report.traversal_max_nodes,
        truncated=report.truncated,
        cycle_detected=report.cycle_detected,
        cycle_paths=report.cycle_paths_json or [],
        review_status=ImpactReportReviewStatus(report.review_status),
        created_at=report.created_at,
        items=[
            to_impact_item_response(
                x, current_statuses_by_group=current_statuses_by_group
            )
            for x in (report.items or [])
        ],
    )


def to_impact_preview_response(result) -> ImpactPreviewResponse:
    """Serialize non-mutating ImpactTraversalResult."""
    items = [
        ImpactItemResponse(
            id=None,
            affected_memory_id=UUID(t.affected_memory.id),
            affected_version_group_id=UUID(t.affected_group_id),
            revalidated_memory_id=None,
            impact_classification=t.classification,
            impact_depth=t.impact_depth,
            entity_name=t.affected_memory.entity.canonical_name if t.affected_memory.entity else "",
            normalized_predicate=t.affected_memory.normalized_predicate,
            current_value=t.affected_memory.value_json,
            previous_status=t.affected_memory.status,
            resulting_status=(
                MemoryStatus.NEEDS_REVIEW.value
                if t.requires_review_transition
                else t.affected_memory.status
            ),
            current_memory_status=t.affected_memory.status,
            dependency_path=_to_hops(t.dependency_path),
            impact_reason=t.impact_reason,
            review_recommendation=t.review_recommendation,
            heuristic_priority_label=t.heuristic_priority,
            review_status=(
                ImpactItemReviewStatus.PENDING_REVIEW
                if t.requires_review_transition
                else ImpactItemReviewStatus.INFORMATIONAL
            ),
            resolution_note=None,
            resolved_at=None,
        )
        for t in result.affected_items
    ]
    direct = sum(1 for i in items if i.impact_depth == 1)
    trans = sum(1 for i in items if i.impact_depth >= 2)
    return ImpactPreviewResponse(
        triggers_impact=result.triggers_impact,
        trigger_decision_type=result.trigger_decision_type,
        trigger_reason=result.trigger_reason,
        trigger_memory_id=UUID(result.trigger_memory_id),
        trigger_version_group_id=UUID(result.trigger_version_group_id),
        directly_affected_count=direct,
        transitively_affected_count=trans,
        total_affected_count=len(items),
        traversal_max_depth=result.max_depth,
        traversal_max_nodes=result.max_nodes,
        truncated=result.truncated,
        cycle_detected=result.cycle_detected,
        cycle_paths=result.cycle_paths,
        affected_items=items,
    )


def to_graph_response(result) -> GraphResponse:
    """Serialize NetworkX-backed KnowledgeGraphResult."""
    nodes = [
        GraphNodeResponse(
            id=n.id,
            node_type=n.node_type,  # type: ignore[arg-type]
            label=n.label,
            status=MemoryStatus(n.status) if n.status else None,
            entity_id=n.entity_id,
            entity_name=n.entity_name,
            predicate=n.predicate,
            value=n.value,
            statement=n.statement,
            version_number=n.version_number,
            version_group_id=n.version_group_id,
            source_type=n.source_type,
            trust_weight=n.trust_weight,
            decision_type=n.decision_type,
            memory_id=n.memory_id,
            recorded_from=n.recorded_from,
            recorded_to=n.recorded_to,
            valid_from=n.valid_from,
            valid_to=n.valid_to,
            metadata=n.metadata,
        )
        for n in result.nodes
    ]
    edges = [
        GraphEdgeResponse(
            id=e.id,
            source=e.source,
            target=e.target,
            edge_type=e.edge_type,
            edge_origin=e.edge_origin,  # type: ignore[arg-type]
            relationship_id=e.relationship_id,
            from_memory_id=e.from_memory_id,
            to_memory_id=e.to_memory_id,
            version_pinned=e.version_pinned,
            resolved_via=e.resolved_via,
            rationale=e.rationale,
            metadata=e.metadata,
        )
        for e in result.edges
    ]
    return GraphResponse(
        nodes=nodes,
        edges=edges,
        node_count=len(nodes),
        edge_count=len(edges),
        persisted_edge_count=result.persisted_edge_count,
        derived_edge_count=result.derived_edge_count,
        relationship_type_counts=result.relationship_type_counts,
        status_counts=result.status_counts,
        truncated=result.truncated,
    )
