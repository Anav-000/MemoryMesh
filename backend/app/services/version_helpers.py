"""Shared transaction-time version helpers for reconciliation and impact propagation."""

from __future__ import annotations

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.models.evidence import Evidence
from app.models.memory import MemoryFact


def load_memory_full(db: Session, memory_id: str) -> MemoryFact | None:
    """Load a MemoryFact with entity and evidence->source relations eagerly loaded."""
    return db.scalar(
        select(MemoryFact)
        .options(
            selectinload(MemoryFact.entity),
            selectinload(MemoryFact.evidences).selectinload(Evidence.source),
        )
        .where(MemoryFact.id == memory_id)
    )


def next_version_number(db: Session, version_group_id: str) -> int:
    """Return next monotonically incrementing version_number for a version_group_id."""
    max_v = db.scalar(
        select(func.max(MemoryFact.version_number)).where(
            MemoryFact.version_group_id == version_group_id
        )
    )
    return int(max_v or 0) + 1


def clone_evidence_for_version(
    db: Session,
    *,
    source_evidences: list[Evidence],
    target_memory_id: str,
    note: str | None = None,
) -> list[str]:
    """Preserve immutable original evidence rows onto a successor MemoryFact version."""
    created_ids: list[str] = []
    for ev in source_evidences:
        meta = dict(ev.metadata_json or {})
        if note:
            meta["version_lineage_note"] = note
        new_ev = Evidence(
            memory_id=target_memory_id,
            source_id=ev.source_id,
            original_text=ev.original_text,
            source_ref=ev.source_ref,
            source_event_at=ev.source_event_at,
            ingested_at=ev.ingested_at,
            content_hash=ev.content_hash,
            metadata_json=meta,
        )
        db.add(new_ev)
        db.flush()
        created_ids.append(new_ev.id)
    return created_ids
