"""Transactional preview, staleness detection, and bitemporal apply service."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.canonical import compute_text_sha256
from app.core.config import Settings
from app.core.exceptions import ConflictError, NotFoundError
from app.db.session import sqlite_write_lock
from app.models.analysis import ClaimAnalysis
from app.models.audit_event import AuditEvent
from app.models.decision import ReconciliationDecision
from app.models.enums import (
    DecisionStatus,
    MemoryStatus,
    ReconciliationDecisionType,
    RelationshipType,
)
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.services.ai.embedding_service import format_canonical_claim_text
from app.services.ai.structured_service import get_predicate_cardinality
from app.services.graph.impact_service import (
    execute_reconciliation_impact_propagation,
    preview_impact_summary_for_decision,
)
from app.services.reconciliation.fingerprint import compute_reconciliation_fingerprint
from app.services.reconciliation.policy import (
    ReconciliationPolicyOptions,
    evaluate_reconciliation_policy,
)
from app.services.version_helpers import (
    clone_evidence_for_version as _clone_evidence_for_version,
    load_memory_full as _load_memory_full,
    next_version_number as _next_version_number,
)


def _create_relationship_safe(
    db: Session,
    *,
    from_memory_id: str,
    to_memory_id: str,
    relationship_type: str,
    now: datetime,
    metadata: dict[str, object],
) -> str | None:
    if from_memory_id == to_memory_id:
        return None
    existing = db.scalar(
        select(MemoryRelationship).where(
            MemoryRelationship.from_memory_id == from_memory_id,
            MemoryRelationship.to_memory_id == to_memory_id,
            MemoryRelationship.relationship_type == relationship_type,
        )
    )
    if existing is not None:
        return existing.id
    from_mem = db.get(MemoryFact, from_memory_id)
    to_mem = db.get(MemoryFact, to_memory_id)
    rel = MemoryRelationship(
        from_memory_id=from_memory_id,
        to_memory_id=to_memory_id,
        relationship_type=relationship_type,
        from_version_group_id=from_mem.version_group_id if from_mem else None,
        to_version_group_id=to_mem.version_group_id if to_mem else None,
        created_at=now,
        metadata_json=metadata,
    )
    db.add(rel)
    db.flush()
    return rel.id


def preview_reconciliation_decision(
    db: Session,
    *,
    memory_id: UUID,
    analysis_id: UUID,
    settings: Settings,
    request_id: str | None = None,
    policy_options: ReconciliationPolicyOptions | None = None,
) -> ReconciliationDecision:
    """Create a persistent, non-mutating reconciliation decision preview."""
    with sqlite_write_lock(db):
        return _preview_reconciliation_decision_tx(
            db,
            memory_id=memory_id,
            analysis_id=analysis_id,
            settings=settings,
            request_id=request_id,
            policy_options=policy_options,
        )


def _preview_reconciliation_decision_tx(
    db: Session,
    *,
    memory_id: UUID,
    analysis_id: UUID,
    settings: Settings,
    request_id: str | None = None,
    policy_options: ReconciliationPolicyOptions | None = None,
) -> ReconciliationDecision:
    incoming = _load_memory_full(db, str(memory_id))
    if incoming is None:
        raise NotFoundError(
            f"Memory '{memory_id}' was not found.",
            code="memory_not_found",
        )

    if incoming.recorded_to is not None:
        raise ConflictError(
            "Cannot preview reconciliation for a closed transaction-time memory version.",
            code="stale_memory_version",
        )

    analysis = db.scalar(
        select(ClaimAnalysis)
        .options(selectinload(ClaimAnalysis.candidate_results))
        .where(ClaimAnalysis.id == str(analysis_id))
    )
    if analysis is None or analysis.incoming_memory_id != incoming.id:
        raise NotFoundError(
            f"Analysis '{analysis_id}' for memory '{memory_id}' was not found.",
            code="analysis_not_found",
        )

    # Verify analysis freshness against current incoming content & config
    current_incoming_hash = compute_text_sha256(format_canonical_claim_text(incoming))
    if (
        analysis.incoming_content_hash != current_incoming_hash
        or analysis.incoming_version_number != incoming.version_number
        or analysis.analysis_config_version != settings.ai_analysis_config_version
    ):
        raise ConflictError(
            "Persisted analysis is stale relative to the current memory version or analysis config. Run fresh analysis first.",
            code="stale_analysis",
        )

    cand_ids = [c.candidate_memory_id for c in analysis.candidate_results]
    candidates_by_id: dict[str, MemoryFact] = {}
    for cid in cand_ids:
        cm = _load_memory_full(db, cid)
        if cm is not None:
            candidates_by_id[cid] = cm

    # Verify analyzed candidate hashes still match current representations
    for comp in analysis.candidate_results:
        cm = candidates_by_id.get(comp.candidate_memory_id)
        if cm is None:
            raise ConflictError(
                "Analyzed candidate memory is no longer available.",
                code="stale_analysis",
            )
        if compute_text_sha256(format_canonical_claim_text(cm)) != comp.candidate_content_hash:
            raise ConflictError(
                f"Candidate memory '{cm.id}' changed after analysis '{analysis.id}'. Run fresh analysis.",
                code="stale_analysis",
            )

    policy_result = evaluate_reconciliation_policy(
        incoming=incoming,
        analysis=analysis,
        candidates_by_id=candidates_by_id,
        settings=settings,
        options=policy_options,
    )

    fingerprint = compute_reconciliation_fingerprint(
        db,
        incoming=incoming,
        analysis=analysis,
        candidate_ids=cand_ids,
        settings=settings,
    )

    candidate_mems = [
        candidates_by_id[cid]
        for cid in policy_result.candidate_memory_ids
        if cid in candidates_by_id
    ]
    proposed_changes_with_impact = dict(policy_result.proposed_changes)
    proposed_changes_with_impact["impact_preview"] = preview_impact_summary_for_decision(
        db,
        incoming=incoming,
        decision_type=policy_result.decision_type.value,
        candidate_memories=candidate_mems,
        settings=settings,
    )

    now = datetime.now(UTC)
    decision = ReconciliationDecision(
        incoming_memory_id=incoming.id,
        analysis_id=analysis.id,
        policy_version=settings.reconciliation_policy_version,
        decision_type=policy_result.decision_type.value,
        decision_status=DecisionStatus.PREVIEW.value,
        candidate_memory_ids_json=policy_result.candidate_memory_ids,
        evidence_score=policy_result.evidence_score,
        evidence_method=policy_result.evidence_method,
        evidence_breakdown_json=policy_result.evidence_report.to_dict(),
        explanation=policy_result.explanation,
        reason_codes_json=policy_result.reason_codes,
        proposed_changes_json=proposed_changes_with_impact,
        state_fingerprint=fingerprint,
        created_at=now,
    )

    try:
        db.add(decision)
        db.flush()
        db.add(
            AuditEvent(
                event_type="reconciliation_previewed",
                memory_id=incoming.id,
                request_id=request_id,
                created_at=now,
                event_data={
                    "decision_id": decision.id,
                    "analysis_id": analysis.id,
                    "decision_type": decision.decision_type,
                    "policy_version": decision.policy_version,
                    "state_fingerprint": fingerprint,
                },
            )
        )
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(decision)
    return decision


def _assert_no_incompatible_active_overlap(
    db: Session,
    *,
    new_active: MemoryFact,
) -> None:
    """Validate that single-valued active facts in identical context do not overlap incompatibly."""
    if new_active.status != MemoryStatus.ACTIVE.value:
        return
    if get_predicate_cardinality(new_active.normalized_predicate) != "single_valued":
        return

    siblings = list(
        db.scalars(
            select(MemoryFact).where(
                MemoryFact.id != new_active.id,
                MemoryFact.entity_id == new_active.entity_id,
                MemoryFact.normalized_predicate == new_active.normalized_predicate,
                MemoryFact.canonical_context_key == new_active.canonical_context_key,
                MemoryFact.recorded_to.is_(None),
                MemoryFact.status == MemoryStatus.ACTIVE.value,
            )
        ).all()
    )
    for sib in siblings:
        # Half-open [a, b) and [c, d) overlap unless b <= c or d <= a
        disjoint = (sib.valid_to is not None and sib.valid_to <= new_active.valid_from) or (
            new_active.valid_to is not None and new_active.valid_to <= sib.valid_from
        )
        if not disjoint:
            raise ConflictError(
                (
                    f"Cannot activate memory '{new_active.id}': overlaps incompatibly with "
                    f"active single-valued memory '{sib.id}' in context {new_active.canonical_context_key}."
                ),
                code="incompatible_active_overlap",
            )


def apply_reconciliation_decision(
    db: Session,
    *,
    decision_id: UUID,
    settings: Settings,
    request_id: str | None = None,
) -> tuple[ReconciliationDecision, bool]:
    """Atomically apply a fresh decision preview with bitemporal preservation.

    Returns `(decision, idempotent_replay)`.
    """
    with sqlite_write_lock(db):
        return _apply_reconciliation_decision_tx(
            db,
            decision_id=decision_id,
            settings=settings,
            request_id=request_id,
        )


def _apply_reconciliation_decision_tx(
    db: Session,
    *,
    decision_id: UUID,
    settings: Settings,
    request_id: str | None = None,
) -> tuple[ReconciliationDecision, bool]:
    decision = db.scalar(
        select(ReconciliationDecision).where(
            ReconciliationDecision.id == str(decision_id)
        )
    )
    if decision is None:
        raise NotFoundError(
            f"Decision '{decision_id}' was not found.",
            code="decision_not_found",
        )

    # Idempotent replay if already applied
    if decision.decision_status == DecisionStatus.APPLIED.value:
        return decision, True

    if decision.decision_status == DecisionStatus.STALE.value:
        raise ConflictError(
            "Decision preview is already marked stale. Generate a fresh analysis and preview.",
            code="stale_reconciliation_preview",
            details={"decision_id": decision.id},
        )

    if decision.decision_status != DecisionStatus.PREVIEW.value:
        raise ConflictError(
            f"Decision cannot be applied from status '{decision.decision_status}'.",
            code="invalid_decision_status",
        )

    incoming = _load_memory_full(db, decision.incoming_memory_id)
    analysis = db.scalar(
        select(ClaimAnalysis)
        .options(selectinload(ClaimAnalysis.candidate_results))
        .where(ClaimAnalysis.id == decision.analysis_id)
    )
    if incoming is None or analysis is None:
        raise NotFoundError(
            "Referenced memory or analysis for decision no longer exists.",
            code="decision_reference_missing",
        )

    cand_ids = [c.candidate_memory_id for c in analysis.candidate_results]
    current_fingerprint = compute_reconciliation_fingerprint(
        db,
        incoming=incoming,
        analysis=analysis,
        candidate_ids=cand_ids,
        settings=settings,
    )

    if (
        current_fingerprint != decision.state_fingerprint
        or decision.policy_version != settings.reconciliation_policy_version
    ):
        decision.decision_status = DecisionStatus.STALE.value
        db.add(
            AuditEvent(
                event_type="reconciliation_marked_stale",
                memory_id=incoming.id,
                request_id=request_id,
                created_at=datetime.now(UTC),
                event_data={
                    "decision_id": decision.id,
                    "expected_fingerprint": decision.state_fingerprint,
                    "actual_fingerprint": current_fingerprint,
                },
            )
        )
        db.commit()
        raise ConflictError(
            "Memory state, candidates, source trust, or policy changed after preview creation. Preview marked stale.",
            code="stale_reconciliation_preview",
            details={
                "decision_id": decision.id,
                "expected_fingerprint": decision.state_fingerprint,
                "actual_fingerprint": current_fingerprint,
            },
        )

    now = datetime.now(UTC)
    decision_type = ReconciliationDecisionType(decision.decision_type)
    incoming_target_status = decision.proposed_changes_json["incoming"]["to_status"]
    created_version_ids: list[str] = []
    closed_version_ids: list[str] = []
    created_relationship_ids: list[str] = []
    attached_evidence_ids: list[str] = []

    try:
        # 1. Close incoming pending transaction-time representation without deleting/overwriting it
        incoming.recorded_to = now
        closed_version_ids.append(incoming.id)

        inc_next_ver = _next_version_number(db, incoming.version_group_id)
        incoming_new_conf = (
            decision.evidence_score
            if incoming_target_status in (MemoryStatus.ACTIVE.value, MemoryStatus.HISTORICAL.value)
            and decision.evidence_score is not None
            else None
        )
        incoming_new_method = (
            decision.evidence_method if incoming_new_conf is not None else None
        )

        incoming_new_version = MemoryFact(
            entity_id=incoming.entity_id,
            normalized_predicate=incoming.normalized_predicate,
            value_json=incoming.value_json,
            statement=incoming.statement,
            context_json=incoming.context_json,
            canonical_context_key=incoming.canonical_context_key,
            status=incoming_target_status,
            valid_from=incoming.valid_from,
            valid_to=incoming.valid_to,
            recorded_from=now,
            recorded_to=None,
            confidence_score=incoming_new_conf,
            confidence_method=incoming_new_method,
            version_number=inc_next_ver,
            version_group_id=incoming.version_group_id,
            created_at=now,
        )
        db.add(incoming_new_version)
        db.flush()
        created_version_ids.append(incoming_new_version.id)
        _clone_evidence_for_version(
            db,
            source_evidences=incoming.evidences or [],
            target_memory_id=incoming_new_version.id,
            note=f"Applied via reconciliation decision {decision.id} ({decision_type.value})",
        )

        # 2. Apply candidate mutations per server-generated plan
        cand_new_versions: dict[str, str] = {}
        primary_cand_old: MemoryFact | None = None
        primary_cand_new: MemoryFact | None = None
        for cand_plan in decision.proposed_changes_json.get("candidates", []):
            cand_id = str(cand_plan["memory_id"])
            cand_mem = _load_memory_full(db, cand_id)
            if cand_mem is None or cand_mem.recorded_to is not None:
                raise ConflictError(
                    f"Candidate memory '{cand_id}' changed concurrently.",
                    code="stale_reconciliation_preview",
                )
            if primary_cand_old is None:
                primary_cand_old = cand_mem

            action = cand_plan["action"]
            if action == "attach_evidence_and_refresh_score":
                # MERGE: preserve single authoritative candidate; attach incoming's evidence
                attached_evidence_ids.extend(
                    _clone_evidence_for_version(
                        db,
                        source_evidences=incoming.evidences or [],
                        target_memory_id=cand_mem.id,
                        note=f"Merged duplicate evidence from memory {incoming.id}",
                    )
                )
                if decision.evidence_score is not None:
                    cand_mem.confidence_score = decision.evidence_score
                    cand_mem.confidence_method = decision.evidence_method
                cand_new_versions[cand_id] = cand_mem.id

            elif action in (
                "close_valid_time_and_preserve_history",
                "create_modified_version",
                "mark_disputed_version",
            ):
                # Preserve prior transaction-time representation untouched; close recorded_to
                cand_mem.recorded_to = now
                closed_version_ids.append(cand_mem.id)

                next_cand_ver = _next_version_number(db, cand_mem.version_group_id)
                new_val = cand_plan.get("merged_value", cand_mem.value_json)
                new_valid_to = (
                    datetime.fromisoformat(cand_plan["new_valid_to"])
                    if cand_plan.get("new_valid_to")
                    else cand_mem.valid_to
                )
                if new_valid_to is not None and new_valid_to <= cand_mem.valid_from:
                    raise ConflictError(
                        "Resulting valid_to must be strictly greater than valid_from.",
                        code="invalid_temporal_interval",
                    )

                new_status = str(cand_plan["to_status"])
                new_conf = (
                    decision.evidence_score
                    if action == "create_modified_version" and decision.evidence_score is not None
                    else (None if new_status == MemoryStatus.DISPUTED.value else cand_mem.confidence_score)
                )
                new_method = (
                    decision.evidence_method
                    if action == "create_modified_version" and new_conf is not None
                    else (None if new_status == MemoryStatus.DISPUTED.value else cand_mem.confidence_method)
                )

                new_statement = cand_mem.statement
                if action == "create_modified_version":
                    new_statement = (
                        f"{cand_mem.statement} [Modified with attributes from {incoming.id}]"
                    )

                cand_new = MemoryFact(
                    entity_id=cand_mem.entity_id,
                    normalized_predicate=cand_mem.normalized_predicate,
                    value_json=new_val,
                    statement=new_statement,
                    context_json=cand_mem.context_json,
                    canonical_context_key=cand_mem.canonical_context_key,
                    status=new_status,
                    valid_from=cand_mem.valid_from,
                    valid_to=new_valid_to,
                    recorded_from=now,
                    recorded_to=None,
                    confidence_score=new_conf,
                    confidence_method=new_method,
                    version_number=next_cand_ver,
                    version_group_id=cand_mem.version_group_id,
                    created_at=now,
                )
                db.add(cand_new)
                db.flush()
                created_version_ids.append(cand_new.id)
                cand_new_versions[cand_id] = cand_new.id
                if primary_cand_new is None:
                    primary_cand_new = cand_new

                _clone_evidence_for_version(
                    db,
                    source_evidences=cand_mem.evidences or [],
                    target_memory_id=cand_new.id,
                    note=f"Carried forward from version {cand_mem.id}",
                )
                if action == "create_modified_version":
                    attached_evidence_ids.extend(
                        _clone_evidence_for_version(
                            db,
                            source_evidences=incoming.evidences or [],
                            target_memory_id=cand_new.id,
                            note=f"Enriched via MODIFY from memory {incoming.id}",
                        )
                    )
                    _assert_no_incompatible_active_overlap(db, new_active=cand_new)

        # 3. Validate non-overlapping active invariant for newly activated incoming claim
        _assert_no_incompatible_active_overlap(db, new_active=incoming_new_version)

        # 4. Create documented relationship edges
        primary_cand_id = (
            decision.candidate_memory_ids_json[0]
            if decision.candidate_memory_ids_json
            else None
        )
        for rel_plan in decision.proposed_changes_json.get("relationships", []):
            src_ref = rel_plan["from"]
            dst_ref = rel_plan["to"]

            from_id = (
                incoming_new_version.id
                if src_ref == "incoming"
                else (
                    cand_new_versions.get(primary_cand_id or "", primary_cand_id or "")
                    if src_ref == "candidate_new_version"
                    else src_ref
                )
            )
            to_id = (
                incoming_new_version.id
                if dst_ref == "incoming"
                else (
                    cand_new_versions.get(primary_cand_id or "", primary_cand_id or "")
                    if dst_ref == "candidate_new_version"
                    else dst_ref
                )
            )
            if from_id and to_id:
                rid = _create_relationship_safe(
                    db,
                    from_memory_id=from_id,
                    to_memory_id=to_id,
                    relationship_type=rel_plan["type"],
                    now=now,
                    metadata={"decision_id": decision.id, "decision_type": decision_type.value},
                )
                if rid:
                    created_relationship_ids.append(rid)

        # 5. Propagate Phase 4 dependency impact analysis atomically before committing
        trigger_new = (
            primary_cand_new
            if decision_type == ReconciliationDecisionType.MODIFY and primary_cand_new is not None
            else incoming_new_version
        )
        impact_report = execute_reconciliation_impact_propagation(
            db,
            decision=decision,
            trigger_old_version=primary_cand_old,
            trigger_new_version=trigger_new,
            now=now,
            settings=settings,
            request_id=request_id,
        )

        # 6. Mark decision applied & append audit event
        applied_result = {
            "incoming_new_version_id": incoming_new_version.id,
            "created_version_ids": created_version_ids,
            "closed_version_ids": closed_version_ids,
            "created_relationship_ids": created_relationship_ids,
            "attached_evidence_ids": attached_evidence_ids,
            "impact_triggered": impact_report is not None,
            "impact_report_id": impact_report.id if impact_report is not None else None,
            "directly_affected_count": impact_report.directly_affected_count if impact_report is not None else 0,
            "transitively_affected_count": impact_report.transitively_affected_count if impact_report is not None else 0,
            "total_affected_count": impact_report.total_affected_count if impact_report is not None else 0,
        }
        decision.decision_status = DecisionStatus.APPLIED.value
        decision.applied_at = now
        decision.applied_result_json = applied_result

        db.add(
            AuditEvent(
                event_type="reconciliation_applied",
                memory_id=incoming_new_version.id,
                request_id=request_id,
                created_at=now,
                event_data={
                    "decision_id": decision.id,
                    "original_incoming_memory_id": incoming.id,
                    "decision_type": decision.decision_type,
                    **applied_result,
                },
            )
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            "Concurrent database constraint conflict while applying decision.",
            code="concurrent_reconciliation_conflict",
        ) from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(decision)
    return decision, False


def get_decision_by_id(db: Session, decision_id: UUID) -> ReconciliationDecision:
    decision = db.scalar(
        select(ReconciliationDecision).where(
            ReconciliationDecision.id == str(decision_id)
        )
    )
    if decision is None:
        raise NotFoundError(
            f"Decision '{decision_id}' was not found.",
            code="decision_not_found",
        )
    return decision


def list_decisions(
    db: Session,
    *,
    incoming_memory_id: UUID | None = None,
    decision_type: str | None = None,
    decision_status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[ReconciliationDecision], int]:
    filters = []
    if incoming_memory_id is not None:
        filters.append(ReconciliationDecision.incoming_memory_id == str(incoming_memory_id))
    if decision_type is not None and decision_type.strip():
        filters.append(ReconciliationDecision.decision_type == decision_type.strip())
    if decision_status is not None and decision_status.strip():
        filters.append(ReconciliationDecision.decision_status == decision_status.strip())

    count_stmt = select(func.count()).select_from(ReconciliationDecision)
    query_stmt = select(ReconciliationDecision)
    if filters:
        count_stmt = count_stmt.where(*filters)
        query_stmt = query_stmt.where(*filters)

    total = db.scalar(count_stmt) or 0
    items = list(
        db.scalars(
            query_stmt.order_by(
                ReconciliationDecision.created_at.desc(),
                ReconciliationDecision.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, int(total)
