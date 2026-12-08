"""Cycle-safe dependency impact traversal, reconciliation propagation, and revalidation."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import networkx as nx
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.core.exceptions import BadRequestError, ConflictError, NotFoundError
from app.db.session import sqlite_write_lock
from app.models.audit_event import AuditEvent
from app.models.decision import ReconciliationDecision
from app.models.enums import (
    ImpactClassification,
    ImpactItemReviewStatus,
    ImpactReportReviewStatus,
    MemoryStatus,
    ReconciliationDecisionType,
    RelationshipType,
)
from app.models.impact import ImpactReport, ImpactReportItem
from app.models.memory import MemoryFact
from app.services.graph.dependency_service import (
    LogicalGroupResolution,
    collect_lineage_groups,
    resolve_logical_groups,
)
from app.services.version_helpers import (
    clone_evidence_for_version,
    next_version_number,
)

TRIGGERING_DECISION_TYPES: frozenset[str] = frozenset(
    {
        ReconciliationDecisionType.REPLACE.value,
        ReconciliationDecisionType.MODIFY.value,
        ReconciliationDecisionType.DISPUTE.value,
    }
)


def should_decision_trigger_impact(decision_type: str) -> bool:
    """Only material authoritative changes (replace/modify/dispute) propagate review impact."""
    return decision_type in TRIGGERING_DECISION_TYPES


@dataclass(frozen=True, slots=True)
class TraversedImpact:
    affected_memory: MemoryFact
    affected_group_id: str
    impact_depth: int
    classification: ImpactClassification
    heuristic_priority: str
    dependency_path: list[dict[str, Any]]
    impact_reason: str
    review_recommendation: str
    requires_review_transition: bool


@dataclass(frozen=True, slots=True)
class ImpactTraversalResult:
    triggers_impact: bool
    trigger_decision_type: str | None
    trigger_reason: str
    trigger_memory_id: str
    trigger_version_group_id: str
    max_depth: int
    max_nodes: int
    truncated: bool
    cycle_detected: bool
    cycle_paths: list[list[str]]
    affected_items: list[TraversedImpact]


def _build_impact_propagation_graph(
    res: LogicalGroupResolution,
) -> nx.MultiDiGraph:
    """Construct NetworkX MultiDiGraph where edge `u -> v` means change in `u` affects `v`."""
    graph = nx.MultiDiGraph()
    for gid in res.group_reps:
        graph.add_node(gid)

    for rel in res.relationships:
        if rel.relationship_type != RelationshipType.DEPENDS_ON.value:
            continue
        dep_group = rel.from_version_group_id or res.mem_to_group.get(rel.from_memory_id)
        prereq_group = rel.to_version_group_id or res.mem_to_group.get(rel.to_memory_id)
        if not dep_group or not prereq_group:
            continue

        # Primary group/pinned edge: prereq_group -> dep_group
        graph.add_edge(
            prereq_group,
            dep_group,
            relationship_id=rel.id,
            from_memory_id=rel.from_memory_id,
            to_memory_id=rel.to_memory_id,
            from_group_id=dep_group,
            to_group_id=prereq_group,
            version_pinned=rel.version_pinned,
            pinned_to_memory_id=rel.to_memory_id if rel.version_pinned else None,
            rationale=rel.rationale or rel.metadata_json.get("rationale"),
            resolved_via="pinned_version" if rel.version_pinned else "version_group",
        )

        # Unpinned dependencies stay traversable across subsequent supersedes successors
        if not rel.version_pinned:
            for succ_group in collect_lineage_groups(res.superseded_by, prereq_group):
                if succ_group == dep_group:
                    continue
                graph.add_edge(
                    succ_group,
                    dep_group,
                    relationship_id=rel.id,
                    from_memory_id=rel.from_memory_id,
                    to_memory_id=rel.to_memory_id,
                    from_group_id=dep_group,
                    to_group_id=succ_group,
                    version_pinned=False,
                    pinned_to_memory_id=None,
                    rationale=rel.rationale or rel.metadata_json.get("rationale"),
                    resolved_via="supersedes_successor",
                )
    return graph


def _run_cycle_safe_bfs(
    graph: nx.MultiDiGraph,
    res: LogicalGroupResolution,
    *,
    start_groups: list[str],
    trigger_old_version_id: str | None,
    trigger_reason: str,
    trigger_decision_type: str | None,
    trigger_memory_id: str,
    trigger_group_id: str,
    max_depth: int,
    max_nodes: int,
) -> ImpactTraversalResult:
    """Deterministic BFS with visited tracking, shortest-path preservation, and cycle reporting."""
    visited: set[str] = set(start_groups)
    # Track active ancestor chains for explicit cycle reporting
    queue: deque[tuple[str, int, list[dict[str, Any]], set[str]]] = deque(
        (g, 0, [], set(start_groups)) for g in sorted(set(start_groups)) if graph.has_node(g)
    )

    affected: list[TraversedImpact] = []
    truncated = False
    cycle_detected = False
    cycle_paths: list[list[str]] = []

    while queue:
        cur_group, depth, path_hops, path_set = queue.popleft()
        if depth >= max_depth:
            # Check if there were unvisited neighbors we had to skip due to depth limit
            for nxt in sorted(graph.successors(cur_group)):
                if nxt not in visited:
                    truncated = True
                    break
            continue

        # Sort outgoing (neighbor_group, edge_data) deterministically
        outgoing: list[tuple[str, dict[str, Any]]] = []
        for nxt in sorted(graph.successors(cur_group)):
            edge_bundle = graph.get_edge_data(cur_group, nxt) or {}
            # Choose lowest relationship_id deterministically if multiple edges exist
            best_edge = min(
                edge_bundle.values(),
                key=lambda d: (0 if d.get("resolved_via") == "version_group" else 1, str(d.get("relationship_id", ""))),
            )
            outgoing.append((nxt, best_edge))

        for nxt_group, edata in outgoing:
            # Respect version_pinned constraints
            if edata.get("version_pinned") and trigger_old_version_id is not None:
                if edata.get("pinned_to_memory_id") != trigger_old_version_id:
                    continue

            if nxt_group in path_set:
                cycle_detected = True
                cycle_paths.append([h["from_group_id"] for h in path_hops] + [cur_group, nxt_group])
                continue

            if nxt_group in visited:
                continue

            if len(affected) >= max_nodes:
                truncated = True
                break

            mem = res.group_reps.get(nxt_group)
            if mem is None:
                continue

            visited.add(nxt_group)
            hop = {
                "from_memory_id": str(edata["from_memory_id"]),
                "to_memory_id": str(edata["to_memory_id"]),
                "from_group_id": str(edata["from_group_id"]),
                "to_group_id": str(edata["to_group_id"]),
                "relationship_id": str(edata["relationship_id"]),
                "resolved_via": str(edata["resolved_via"]),
                "version_pinned": bool(edata["version_pinned"]),
                "rationale": edata.get("rationale"),
            }
            next_path = path_hops + [hop]
            next_depth = depth + 1

            # Classify honestly based on depth + target lifecycle status
            status = mem.status
            requires_transition = status == MemoryStatus.ACTIVE.value
            if status in (MemoryStatus.QUARANTINED.value, MemoryStatus.HISTORICAL.value):
                # Quarantined/historical claims are not activated; record informatively
                classification = (
                    ImpactClassification.DIRECT_IMPACT
                    if next_depth == 1
                    else ImpactClassification.TRANSITIVE_IMPACT
                )
                heuristic_priority = "informational"
                rec = (
                    f"Memory is currently '{status}'; preserved untouched (no reactivation)."
                )
            elif status == MemoryStatus.DISPUTED.value:
                classification = ImpactClassification.REQUIRES_REVIEW
                heuristic_priority = "high_direct" if next_depth == 1 else "medium_transitive"
                rec = (
                    "Dependent memory is already disputed; include updated prerequisite context in dispute resolution."
                )
            else:
                classification = (
                    ImpactClassification.DIRECT_IMPACT
                    if next_depth == 1
                    else ImpactClassification.TRANSITIVE_IMPACT
                )
                heuristic_priority = "high_direct" if next_depth == 1 else "medium_transitive"
                rec = (
                    "Revalidate claim against updated prerequisite evidence via ingestion + reconciliation."
                )

            via_desc = (
                "direct dependency"
                if next_depth == 1
                else f"transitive dependency chain of length {next_depth}"
            )
            reason = (
                f"{mem.entity.canonical_name if mem.entity else 'Entity'}.{mem.normalized_predicate} "
                f"is affected via {via_desc} ({hop['resolved_via']}) because prerequisite changed ({trigger_reason})."
            )

            affected.append(
                TraversedImpact(
                    affected_memory=mem,
                    affected_group_id=nxt_group,
                    impact_depth=next_depth,
                    classification=classification,
                    heuristic_priority=heuristic_priority,
                    dependency_path=next_path,
                    impact_reason=reason,
                    review_recommendation=rec,
                    requires_review_transition=requires_transition,
                )
            )
            queue.append((nxt_group, next_depth, next_path, path_set | {nxt_group}))

        if truncated:
            break

    # Deterministic output ordering: depth asc, entity/predicate/id asc
    affected.sort(
        key=lambda item: (
            item.impact_depth,
            item.affected_memory.entity.canonical_name if item.affected_memory.entity else "",
            item.affected_memory.normalized_predicate,
            item.affected_memory.id,
        )
    )

    return ImpactTraversalResult(
        triggers_impact=True,
        trigger_decision_type=trigger_decision_type,
        trigger_reason=trigger_reason,
        trigger_memory_id=trigger_memory_id,
        trigger_version_group_id=trigger_group_id,
        max_depth=max_depth,
        max_nodes=max_nodes,
        truncated=truncated,
        cycle_detected=cycle_detected,
        cycle_paths=cycle_paths,
        affected_items=affected,
    )


def preview_dependency_impact(
    db: Session,
    *,
    settings: Settings,
    decision_id: UUID | None = None,
    memory_id: UUID | None = None,
    max_depth: int | None = None,
    max_nodes: int | None = None,
) -> ImpactTraversalResult:
    """Non-mutating dependency impact analysis for a decision or hypothetical memory change."""
    if (decision_id is None and memory_id is None) or (
        decision_id is not None and memory_id is not None
    ):
        raise BadRequestError(
            "Provide exactly one of 'decision_id' or 'memory_id' for impact preview.",
            code="invalid_impact_preview_request",
        )

    eff_depth = max_depth or settings.impact_max_depth
    eff_nodes = max_nodes or settings.impact_max_nodes
    res = resolve_logical_groups(db)
    graph = _build_impact_propagation_graph(res)

    if decision_id is not None:
        dec = db.scalar(
            select(ReconciliationDecision).where(
                ReconciliationDecision.id == str(decision_id)
            )
        )
        if dec is None:
            raise NotFoundError(
                f"Decision '{decision_id}' was not found.",
                code="decision_not_found",
            )
        incoming = res.mem_by_id.get(dec.incoming_memory_id)
        if incoming is None:
            raise NotFoundError(
                "Decision incoming memory not found.",
                code="memory_not_found",
            )

        if not should_decision_trigger_impact(dec.decision_type):
            return ImpactTraversalResult(
                triggers_impact=False,
                trigger_decision_type=dec.decision_type,
                trigger_reason=(
                    f"Decision type '{dec.decision_type}' does not materially invalidate existing authoritative dependencies."
                ),
                trigger_memory_id=incoming.id,
                trigger_version_group_id=incoming.version_group_id,
                max_depth=eff_depth,
                max_nodes=eff_nodes,
                truncated=False,
                cycle_detected=False,
                cycle_paths=[],
                affected_items=[],
            )

        target_cands = [
            res.mem_by_id[cid]
            for cid in (dec.candidate_memory_ids_json or [])
            if cid in res.mem_by_id
        ]
        if target_cands:
            primary_cand = target_cands[0]
            start_groups = sorted(
                {c.version_group_id for c in target_cands} | {incoming.version_group_id}
            )
            trigger_old_id = primary_cand.id
            trigger_group_id = primary_cand.version_group_id
            reason = f"{dec.decision_type} of {primary_cand.normalized_predicate} ({primary_cand.value_json!r} -> {incoming.value_json!r})"
        else:
            start_groups = [incoming.version_group_id]
            trigger_old_id = incoming.id
            trigger_group_id = incoming.version_group_id
            reason = f"{dec.decision_type} on {incoming.normalized_predicate}"

        return _run_cycle_safe_bfs(
            graph,
            res,
            start_groups=start_groups,
            trigger_old_version_id=trigger_old_id,
            trigger_reason=reason,
            trigger_decision_type=dec.decision_type,
            trigger_memory_id=incoming.id,
            trigger_group_id=trigger_group_id,
            max_depth=eff_depth,
            max_nodes=eff_nodes,
        )

    # Hypothetical simulation from memory_id
    mem = res.mem_by_id.get(str(memory_id))
    if mem is None:
        raise NotFoundError(
            f"Memory '{memory_id}' was not found.",
            code="memory_not_found",
        )

    # Include any successor groups too so queries on historical IDs find dependencies
    start_groups = [mem.version_group_id] + collect_lineage_groups(
        res.superseded_by, mem.version_group_id
    )
    return _run_cycle_safe_bfs(
        graph,
        res,
        start_groups=start_groups,
        trigger_old_version_id=mem.id,
        trigger_reason=f"hypothetical change to {mem.normalized_predicate}={mem.value_json!r}",
        trigger_decision_type=None,
        trigger_memory_id=mem.id,
        trigger_group_id=mem.version_group_id,
        max_depth=eff_depth,
        max_nodes=eff_nodes,
    )


def preview_impact_summary_for_decision(
    db: Session,
    *,
    incoming: MemoryFact,
    decision_type: str,
    candidate_memories: list[MemoryFact],
    settings: Settings,
) -> dict[str, Any]:
    """Build non-mutating dependency impact summary for a ReconciliationDecision preview."""
    if not should_decision_trigger_impact(decision_type):
        return {
            "triggers_impact": False,
            "reason": f"Decision type '{decision_type}' does not invalidate existing authoritative dependencies.",
            "directly_affected_count": 0,
            "transitively_affected_count": 0,
            "total_affected_count": 0,
            "truncated": False,
            "cycle_detected": False,
            "affected_summary": [],
        }

    res = resolve_logical_groups(db)
    graph = _build_impact_propagation_graph(res)
    if candidate_memories:
        primary_cand = candidate_memories[0]
        start_groups = sorted(
            {c.version_group_id for c in candidate_memories} | {incoming.version_group_id}
        )
        old_id = primary_cand.id
        group_id = primary_cand.version_group_id
        reason = f"{decision_type} of {primary_cand.normalized_predicate} ({primary_cand.value_json!r} -> {incoming.value_json!r})"
    else:
        start_groups = [incoming.version_group_id]
        old_id = incoming.id
        group_id = incoming.version_group_id
        reason = f"{decision_type} on {incoming.normalized_predicate}"

    trav = _run_cycle_safe_bfs(
        graph,
        res,
        start_groups=start_groups,
        trigger_old_version_id=old_id,
        trigger_reason=reason,
        trigger_decision_type=decision_type,
        trigger_memory_id=incoming.id,
        trigger_group_id=group_id,
        max_depth=settings.impact_max_depth,
        max_nodes=settings.impact_max_nodes,
    )
    direct = sum(1 for item in trav.affected_items if item.impact_depth == 1)
    transitive = sum(1 for item in trav.affected_items if item.impact_depth >= 2)
    return {
        "triggers_impact": True,
        "reason": trav.trigger_reason,
        "directly_affected_count": direct,
        "transitively_affected_count": transitive,
        "total_affected_count": len(trav.affected_items),
        "truncated": trav.truncated,
        "cycle_detected": trav.cycle_detected,
        "affected_summary": [
            {
                "affected_memory_id": item.affected_memory.id,
                "affected_version_group_id": item.affected_group_id,
                "entity_name": item.affected_memory.entity.canonical_name if item.affected_memory.entity else "",
                "normalized_predicate": item.affected_memory.normalized_predicate,
                "current_value": item.affected_memory.value_json,
                "current_status": item.affected_memory.status,
                "impact_classification": item.classification.value,
                "impact_depth": item.impact_depth,
                "dependency_path": item.dependency_path,
                "impact_reason": item.impact_reason,
            }
            for item in trav.affected_items
        ],
    }


def execute_reconciliation_impact_propagation(
    db: Session,
    *,
    decision: ReconciliationDecision,
    trigger_old_version: MemoryFact | None,
    trigger_new_version: MemoryFact,
    now: datetime,
    settings: Settings,
    request_id: str | None = None,
) -> ImpactReport | None:
    """Persist ImpactReport and flag affected active dependents within caller's atomic txn.

    Does NOT call `db.commit()` so atomic rollback protects reconciliation + impact together.
    """
    existing = db.scalar(
        select(ImpactReport).where(
            ImpactReport.reconciliation_decision_id == decision.id
        )
    )
    if existing is not None:
        return existing

    if not should_decision_trigger_impact(decision.decision_type):
        return None

    res = resolve_logical_groups(db)
    graph = _build_impact_propagation_graph(res)

    trigger_group = (
        trigger_old_version.version_group_id
        if trigger_old_version is not None
        else trigger_new_version.version_group_id
    )
    start_groups = sorted(
        {trigger_group, trigger_new_version.version_group_id}
    )
    old_val = trigger_old_version.value_json if trigger_old_version is not None else None
    new_val = trigger_new_version.value_json
    trigger_reason = (
        f"{decision.decision_type}: {trigger_new_version.normalized_predicate} changed "
        f"from {old_val!r} to {new_val!r}"
        if trigger_old_version is not None
        else f"{decision.decision_type}: {trigger_new_version.normalized_predicate} -> {new_val!r}"
    )

    traversal = _run_cycle_safe_bfs(
        graph,
        res,
        start_groups=start_groups,
        trigger_old_version_id=trigger_old_version.id if trigger_old_version else None,
        trigger_reason=trigger_reason,
        trigger_decision_type=decision.decision_type,
        trigger_memory_id=trigger_new_version.id,
        trigger_group_id=trigger_group,
        max_depth=settings.impact_max_depth,
        max_nodes=settings.impact_max_nodes,
    )

    direct_count = sum(1 for item in traversal.affected_items if item.impact_depth == 1)
    transitive_count = sum(1 for item in traversal.affected_items if item.impact_depth >= 2)
    total_count = len(traversal.affected_items)

    any_actionable_review = False
    report = ImpactReport(
        reconciliation_decision_id=decision.id,
        trigger_memory_group_id=trigger_group,
        old_version_id=trigger_old_version.id if trigger_old_version else None,
        new_version_id=trigger_new_version.id,
        trigger_decision_type=decision.decision_type,
        trigger_reason=trigger_reason,
        old_value_json=old_val,
        new_value_json=new_val,
        directly_affected_count=direct_count,
        transitively_affected_count=transitive_count,
        total_affected_count=total_count,
        traversal_max_depth=traversal.max_depth,
        traversal_max_nodes=traversal.max_nodes,
        truncated=traversal.truncated,
        cycle_detected=traversal.cycle_detected,
        cycle_paths_json=traversal.cycle_paths,
        review_status=(
            ImpactReportReviewStatus.NO_IMPACT.value
            if total_count == 0
            else ImpactReportReviewStatus.OPEN.value
        ),
        created_at=now,
    )
    db.add(report)
    db.flush()

    for trav in traversal.affected_items:
        dep_mem = trav.affected_memory
        prev_status = dep_mem.status
        resulting_status = prev_status
        snapshot_mem_id = dep_mem.id
        item_review_status = ImpactItemReviewStatus.INFORMATIONAL.value

        # Only ACTIVE dependent memories transition to NEEDS_REVIEW cleanly
        # Never disturb historical/quarantined/disputed claims!
        if trav.requires_review_transition and dep_mem.recorded_to is None:
            dep_mem.recorded_to = now
            nxt_ver = next_version_number(db, dep_mem.version_group_id)
            review_version = MemoryFact(
                entity_id=dep_mem.entity_id,
                normalized_predicate=dep_mem.normalized_predicate,
                value_json=dep_mem.value_json,
                statement=dep_mem.statement,
                context_json=dep_mem.context_json,
                canonical_context_key=dep_mem.canonical_context_key,
                status=MemoryStatus.NEEDS_REVIEW.value,
                valid_from=dep_mem.valid_from,
                valid_to=dep_mem.valid_to,
                recorded_from=now,
                recorded_to=None,
                confidence_score=None,
                confidence_method="flagged_for_dependency_review",
                version_number=nxt_ver,
                version_group_id=dep_mem.version_group_id,
                created_at=now,
            )
            db.add(review_version)
            db.flush()
            clone_evidence_for_version(
                db,
                source_evidences=dep_mem.evidences or [],
                target_memory_id=review_version.id,
                note=f"Flagged needs_review by ImpactReport {report.id} ({trigger_reason})",
            )
            db.add(
                AuditEvent(
                    event_type="memory_flagged_for_review",
                    memory_id=review_version.id,
                    request_id=request_id,
                    created_at=now,
                    event_data={
                        "impact_report_id": report.id,
                        "reconciliation_decision_id": decision.id,
                        "previous_memory_id": dep_mem.id,
                        "previous_status": prev_status,
                        "new_status": MemoryStatus.NEEDS_REVIEW.value,
                        "impact_depth": trav.impact_depth,
                    },
                )
            )
            resulting_status = MemoryStatus.NEEDS_REVIEW.value
            snapshot_mem_id = review_version.id
            item_review_status = ImpactItemReviewStatus.PENDING_REVIEW.value
            any_actionable_review = True
        elif prev_status in (MemoryStatus.NEEDS_REVIEW.value, MemoryStatus.DISPUTED.value):
            item_review_status = ImpactItemReviewStatus.PENDING_REVIEW.value
            any_actionable_review = True

        db.add(
            ImpactReportItem(
                report_id=report.id,
                affected_memory_id=snapshot_mem_id,
                affected_version_group_id=trav.affected_group_id,
                impact_classification=trav.classification.value,
                impact_depth=trav.impact_depth,
                entity_name=dep_mem.entity.canonical_name if dep_mem.entity else "",
                normalized_predicate=dep_mem.normalized_predicate,
                current_value_json=dep_mem.value_json,
                previous_status=prev_status,
                resulting_status=resulting_status,
                dependency_path_json=trav.dependency_path,
                impact_reason=trav.impact_reason,
                review_recommendation=trav.review_recommendation,
                heuristic_priority_label=trav.heuristic_priority,
                review_status=item_review_status,
            )
        )

    if total_count > 0 and not any_actionable_review:
        report.review_status = ImpactReportReviewStatus.RESOLVED.value

    db.add(
        AuditEvent(
            event_type="impact_report_created",
            memory_id=trigger_new_version.id,
            request_id=request_id,
            created_at=now,
            event_data={
                "impact_report_id": report.id,
                "reconciliation_decision_id": decision.id,
                "directly_affected_count": direct_count,
                "transitively_affected_count": transitive_count,
                "total_affected_count": total_count,
                "truncated": traversal.truncated,
                "cycle_detected": traversal.cycle_detected,
            },
        )
    )
    db.flush()
    return report


def get_current_statuses_by_group(
    db: Session, reports: list[ImpactReport]
) -> dict[str, str]:
    """Return current open (recorded_to IS NULL) status for every group referenced in reports."""
    group_ids = {
        item.affected_version_group_id
        for rep in reports
        for item in (rep.items or [])
        if item.affected_version_group_id
    }
    if not group_ids:
        return {}
    rows = list(
        db.scalars(
            select(MemoryFact)
            .where(
                MemoryFact.version_group_id.in_(group_ids),
                MemoryFact.recorded_to.is_(None),
            )
            .order_by(MemoryFact.version_number.asc(), MemoryFact.created_at.asc())
        ).all()
    )
    return {row.version_group_id: row.status for row in rows}


def list_impact_reports(
    db: Session, *, limit: int = 20, offset: int = 0
) -> tuple[list[ImpactReport], int]:
    total = db.scalar(select(func.count()).select_from(ImpactReport)) or 0
    items = list(
        db.scalars(
            select(ImpactReport)
            .options(selectinload(ImpactReport.items))
            .order_by(ImpactReport.created_at.desc(), ImpactReport.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, int(total)


def get_impact_report_by_id(db: Session, report_id: UUID) -> ImpactReport:
    report = db.scalar(
        select(ImpactReport)
        .options(selectinload(ImpactReport.items))
        .where(ImpactReport.id == str(report_id))
    )
    if report is None:
        raise NotFoundError(
            f"Impact report '{report_id}' was not found.",
            code="impact_report_not_found",
        )
    return report


def list_outstanding_reviews(
    db: Session, *, limit: int = 50, offset: int = 0
) -> tuple[list[tuple[ImpactReport, ImpactReportItem, MemoryFact]], int]:
    stmt = (
        select(ImpactReportItem)
        .options(selectinload(ImpactReportItem.report))
        .where(ImpactReportItem.review_status == ImpactItemReviewStatus.PENDING_REVIEW.value)
        .order_by(ImpactReportItem.impact_depth.asc(), ImpactReportItem.id.asc())
    )
    all_pending = list(db.scalars(stmt).all())
    res = resolve_logical_groups(db)

    matched: list[tuple[ImpactReport, ImpactReportItem, MemoryFact]] = []
    for item in all_pending:
        cur_mem = res.group_reps.get(item.affected_version_group_id) or res.mem_by_id.get(
            item.affected_memory_id
        )
        if cur_mem is None:
            continue
        # Only expose reviews whose logical group still needs attention
        if cur_mem.status not in (
            MemoryStatus.NEEDS_REVIEW.value,
            MemoryStatus.DISPUTED.value,
        ):
            continue
        matched.append((item.report, item, cur_mem))

    total = len(matched)
    return matched[offset : offset + limit], total


def resolve_impact_review(
    db: Session,
    *,
    report_item_id: UUID,
    review_outcome: str,
    resolution_rationale: str,
    reconciling_memory_id: UUID | None = None,
    human_review_confirmed: bool = False,
    request_id: str | None = None,
) -> tuple[ImpactReportItem, MemoryFact, MemoryFact, AuditEvent]:
    """Resolve an outstanding impacted review with verified evidence or audited human review."""
    with sqlite_write_lock(db):
        return _resolve_impact_review_tx(
            db,
            report_item_id=report_item_id,
            review_outcome=review_outcome,
            resolution_rationale=resolution_rationale,
            reconciling_memory_id=reconciling_memory_id,
            human_review_confirmed=human_review_confirmed,
            request_id=request_id,
        )


def _resolve_impact_review_tx(
    db: Session,
    *,
    report_item_id: UUID,
    review_outcome: str,
    resolution_rationale: str,
    reconciling_memory_id: UUID | None = None,
    human_review_confirmed: bool = False,
    request_id: str | None = None,
) -> tuple[ImpactReportItem, MemoryFact, MemoryFact, AuditEvent]:
    item = db.scalar(
        select(ImpactReportItem)
        .options(selectinload(ImpactReportItem.report))
        .where(ImpactReportItem.id == str(report_item_id))
    )
    if item is None:
        raise NotFoundError(
            f"Impact report item '{report_item_id}' was not found.",
            code="impact_item_not_found",
        )

    if item.review_status != ImpactItemReviewStatus.PENDING_REVIEW.value:
        raise ConflictError(
            f"Impact item is already in review status '{item.review_status}'.",
            code="review_already_resolved",
        )

    res = resolve_logical_groups(db)
    target_mem = res.group_reps.get(item.affected_version_group_id) or res.mem_by_id.get(
        item.affected_memory_id
    )
    if target_mem is None:
        raise NotFoundError("Impacted memory version not found.", code="memory_not_found")

    if target_mem.status in (MemoryStatus.QUARANTINED.value, MemoryStatus.DISPUTED.value):
        raise ConflictError(
            f"Cannot blindly restore '{target_mem.status}' claim via review resolution; reconcile via normal pipeline.",
            code="invalid_review_target_status",
        )

    if review_outcome == "resolved_by_reconciliation":
        if reconciling_memory_id is None:
            raise BadRequestError(
                "'reconciling_memory_id' is required for 'resolved_by_reconciliation'.",
                code="missing_reconciling_memory",
            )
        rec_mem = res.mem_by_id.get(str(reconciling_memory_id))
        if rec_mem is None or rec_mem.status != MemoryStatus.ACTIVE.value:
            raise BadRequestError(
                "Referenced 'reconciling_memory_id' must be an ACTIVE reconciled memory.",
                code="invalid_reconciling_memory",
            )
        new_status = MemoryStatus.HISTORICAL.value
        new_conf = target_mem.confidence_score
        new_method = "superseded_by_revalidated_claim"
        next_item_status = ImpactItemReviewStatus.RESOLVED_BY_RECONCILIATION.value
        revalidated_id = rec_mem.id
    elif review_outcome == "confirmed_still_valid":
        if not human_review_confirmed:
            raise BadRequestError(
                "Explicit 'human_review_confirmed=true' and audit rationale are required to confirm without replacement.",
                code="human_review_confirmation_required",
            )
        unresolved_other_reports = list(
            db.scalars(
                select(ImpactReportItem).where(
                    ImpactReportItem.affected_version_group_id == target_mem.version_group_id,
                    ImpactReportItem.review_status == ImpactItemReviewStatus.PENDING_REVIEW.value,
                    ImpactReportItem.report_id != item.report_id,
                )
            ).all()
        )
        if unresolved_other_reports:
            new_status = MemoryStatus.NEEDS_REVIEW.value
            new_method = "partially_confirmed_pending_other_impacts"
        else:
            new_status = MemoryStatus.ACTIVE.value
            new_method = "human_review_confirmation"
        new_conf = None
        next_item_status = ImpactItemReviewStatus.CONFIRMED_BY_HUMAN_REVIEW.value
        revalidated_id = None
    else:  # retracted_historical
        if not human_review_confirmed:
            raise BadRequestError(
                "Explicit 'human_review_confirmed=true' is required to retract impacted claim to historical.",
                code="human_review_confirmation_required",
            )
        new_status = MemoryStatus.HISTORICAL.value
        new_conf = None
        new_method = "human_review_retraction"
        next_item_status = ImpactItemReviewStatus.RETRACTED_HISTORICAL.value
        revalidated_id = None

    now = datetime.now(UTC)
    try:
        if target_mem.recorded_to is not None:
            raise ConflictError(
                "Target memory version changed concurrently.",
                code="concurrent_review_conflict",
            )
        target_mem.recorded_to = now
        nxt_ver = next_version_number(db, target_mem.version_group_id)
        resolved_mem = MemoryFact(
            entity_id=target_mem.entity_id,
            normalized_predicate=target_mem.normalized_predicate,
            value_json=target_mem.value_json,
            statement=target_mem.statement,
            context_json=target_mem.context_json,
            canonical_context_key=target_mem.canonical_context_key,
            status=new_status,
            valid_from=target_mem.valid_from,
            valid_to=now if new_status == MemoryStatus.HISTORICAL.value and target_mem.valid_from < now and target_mem.valid_to is None else target_mem.valid_to,
            recorded_from=now,
            recorded_to=None,
            confidence_score=new_conf,
            confidence_method=new_method,
            version_number=nxt_ver,
            version_group_id=target_mem.version_group_id,
            created_at=now,
        )
        db.add(resolved_mem)
        db.flush()
        clone_evidence_for_version(
            db,
            source_evidences=target_mem.evidences or [],
            target_memory_id=resolved_mem.id,
            note=f"Review resolved ({review_outcome}): {resolution_rationale}",
        )

        item.review_status = next_item_status
        item.revalidated_memory_id = revalidated_id or resolved_mem.id
        item.resolution_note = resolution_rationale
        item.resolved_at = now

        # Update sibling pending items:
        # - For confirmed_still_valid, ONLY resolve items within THIS report so other
        #   independent impact reports keep the dependent claim gated until reviewed.
        # - For resolved_by_reconciliation / retracted_historical, the target logical
        #   claim itself is replaced or retired, so sibling pending items resolve too.
        sibling_query = (
            select(ImpactReportItem)
            .options(selectinload(ImpactReportItem.report))
            .where(
                ImpactReportItem.affected_version_group_id == target_mem.version_group_id,
                ImpactReportItem.review_status == ImpactItemReviewStatus.PENDING_REVIEW.value,
                ImpactReportItem.id != item.id,
            )
        )
        if review_outcome == "confirmed_still_valid":
            sibling_query = sibling_query.where(
                ImpactReportItem.report_id == item.report_id
            )
        other_items = list(db.scalars(sibling_query).all())
        touched_reports = {item.report}
        for oi in other_items:
            oi.review_status = next_item_status
            oi.revalidated_memory_id = revalidated_id or resolved_mem.id
            oi.resolution_note = resolution_rationale
            oi.resolved_at = now
            touched_reports.add(oi.report)

        for rpt in touched_reports:
            db.flush()
            rpt_items = list(
                db.scalars(
                    select(ImpactReportItem).where(ImpactReportItem.report_id == rpt.id)
                ).all()
            )
            pending_left = sum(
                1 for x in rpt_items if x.review_status == ImpactItemReviewStatus.PENDING_REVIEW.value
            )
            if pending_left == 0:
                rpt.review_status = ImpactReportReviewStatus.RESOLVED.value
            elif pending_left < len(rpt_items):
                rpt.review_status = ImpactReportReviewStatus.PARTIALLY_RESOLVED.value

        audit = AuditEvent(
            event_type="impact_review_resolved",
            memory_id=resolved_mem.id,
            request_id=request_id,
            created_at=now,
            event_data={
                "impact_report_id": item.report_id,
                "report_item_id": item.id,
                "previous_memory_id": target_mem.id,
                "review_outcome": review_outcome,
                "human_review_confirmed": human_review_confirmed,
                "reconciling_memory_id": str(reconciling_memory_id) if reconciling_memory_id else None,
                "resolution_rationale": resolution_rationale,
            },
        )
        db.add(audit)
        db.commit()
    except Exception:
        db.rollback()
        raise

    db.refresh(item)
    db.refresh(resolved_mem)
    db.refresh(audit)
    return item, target_mem, resolved_mem, audit
