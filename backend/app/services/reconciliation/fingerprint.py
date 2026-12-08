"""Deterministic state fingerprinting for stale analysis & preview detection."""

from __future__ import annotations

from sqlalchemy import or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.canonical import compute_canonical_hash, compute_text_sha256
from app.core.config import Settings
from app.models.analysis import ClaimAnalysis
from app.models.enums import MemoryStatus, RelationshipType
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.services.ai.embedding_service import format_canonical_claim_text

ACTIVE_RELEVANT_STATUSES = (
    MemoryStatus.ACTIVE.value,
    MemoryStatus.DISPUTED.value,
    MemoryStatus.HISTORICAL.value,
)


def compute_reconciliation_fingerprint(
    db: Session,
    *,
    incoming: MemoryFact,
    analysis: ClaimAnalysis,
    candidate_ids: list[str],
    settings: Settings,
) -> str:
    """Compute a deterministic fingerprint over all state relevant to a decision preview.

    Detects mutations to incoming memory, analyzed candidates, newly activated
    conflicting claims for the same (entity, predicate), source trust changes,
    or policy/analysis configuration version changes.
    """
    incoming_hash = compute_text_sha256(format_canonical_claim_text(incoming))
    incoming_sources = sorted(
        (ev.source_id, round(ev.source.trust_weight, 6))
        for ev in (incoming.evidences or [])
        if ev.source is not None
    )

    # All tracked candidates from the analysis
    tracked_ids = sorted(set(candidate_ids))
    tracked_rows = (
        list(
            db.scalars(
                select(MemoryFact)
                .options(
                    selectinload(MemoryFact.entity),
                    selectinload(MemoryFact.evidences).selectinload(Evidence.source),
                )
                .where(MemoryFact.id.in_(tracked_ids))
                .order_by(MemoryFact.id.asc())
            ).all()
        )
        if tracked_ids
        else []
    )
    tracked_snapshot = [
        {
            "id": row.id,
            "version_number": row.version_number,
            "status": row.status,
            "content_hash": compute_text_sha256(format_canonical_claim_text(row)),
            "valid_from": row.valid_from.isoformat(),
            "valid_to": row.valid_to.isoformat() if row.valid_to else None,
            "recorded_to": row.recorded_to.isoformat() if row.recorded_to else None,
            "sources": sorted(
                (ev.source_id, round(ev.source.trust_weight, 6))
                for ev in (row.evidences or [])
                if ev.source is not None
            ),
        }
        for row in tracked_rows
    ]

    # Current relevant active/disputed/historical set for (entity_id, predicate)
    # Catches newly activated conflicting claims that appeared AFTER the preview!
    current_ep_rows = list(
        db.scalars(
            select(MemoryFact)
            .where(
                MemoryFact.id != incoming.id,
                MemoryFact.entity_id == incoming.entity_id,
                MemoryFact.normalized_predicate == incoming.normalized_predicate,
                MemoryFact.recorded_to.is_(None),
                MemoryFact.status.in_(ACTIVE_RELEVANT_STATUSES),
            )
            .order_by(MemoryFact.id.asc())
        ).all()
    )
    current_ep_snapshot = [
        {
            "id": row.id,
            "version_number": row.version_number,
            "status": row.status,
            "recorded_to": row.recorded_to.isoformat() if row.recorded_to else None,
        }
        for row in current_ep_rows
    ]

    # Dependency edges touching incoming or tracked candidates' logical version groups
    watched_groups = sorted(
        {incoming.version_group_id} | {row.version_group_id for row in tracked_rows}
    )
    dep_rows = list(
        db.scalars(
            select(MemoryRelationship)
            .where(
                MemoryRelationship.relationship_type == RelationshipType.DEPENDS_ON.value,
                or_(
                    MemoryRelationship.to_version_group_id.in_(watched_groups),
                    MemoryRelationship.from_version_group_id.in_(watched_groups),
                    MemoryRelationship.to_memory_id.in_(tracked_ids + [incoming.id]),
                    MemoryRelationship.from_memory_id.in_(tracked_ids + [incoming.id]),
                ),
            )
            .order_by(MemoryRelationship.id.asc())
        ).all()
    )
    dep_snapshot = [
        {
            "id": d.id,
            "from_memory_id": d.from_memory_id,
            "to_memory_id": d.to_memory_id,
            "from_group": d.from_version_group_id,
            "to_group": d.to_version_group_id,
            "version_pinned": d.version_pinned,
        }
        for d in dep_rows
    ]

    fingerprint_payload = {
        "policy_version": settings.reconciliation_policy_version,
        "impact_policy_version": settings.impact_policy_version,
        "analysis_id": analysis.id,
        "analysis_config_version": analysis.analysis_config_version,
        "analysis_incoming_hash": analysis.incoming_content_hash,
        "incoming": {
            "id": incoming.id,
            "version_number": incoming.version_number,
            "status": incoming.status,
            "content_hash": incoming_hash,
            "valid_from": incoming.valid_from.isoformat(),
            "valid_to": incoming.valid_to.isoformat() if incoming.valid_to else None,
            "recorded_to": incoming.recorded_to.isoformat() if incoming.recorded_to else None,
            "sources": incoming_sources,
        },
        "tracked_candidates": tracked_snapshot,
        "current_entity_predicate_set": current_ep_snapshot,
        "dependencies": dep_snapshot,
    }
    return compute_canonical_hash(fingerprint_payload)
