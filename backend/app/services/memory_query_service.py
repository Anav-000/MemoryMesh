"""Query services for memories, evidence, relationships, and audit events."""

from __future__ import annotations

import json
from uuid import UUID

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session, selectinload

from app.core.canonical import (
    canonicalize_context,
    normalize_entity_name,
    normalize_predicate,
)
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.audit_event import AuditEvent
from app.models.entity import Entity
from app.models.enums import MemoryStatus
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.models.source import Source
from app.schemas.memory import MemoryStatusSummary


def get_inventory_summary(db: Session) -> MemoryStatusSummary:
    """Compute real database counts across memories, sources, and entities.

    Distinguishes total stored version rows from current recorded versions
    (`recorded_to IS NULL`) so superseded closed transaction rows never inflate
    active or pending counts.
    """
    from app.services.graph.impact_service import list_outstanding_reviews

    total_memories = db.scalar(select(func.count()).select_from(MemoryFact)) or 0
    logical_facts = (
        db.scalar(select(func.count(func.distinct(MemoryFact.version_group_id)))) or 0
    )
    current_recorded_versions = (
        db.scalar(
            select(func.count())
            .select_from(MemoryFact)
            .where(MemoryFact.recorded_to.is_(None))
        )
        or 0
    )
    open_status_rows = db.execute(
        select(MemoryFact.status, func.count())
        .where(MemoryFact.recorded_to.is_(None))
        .group_by(MemoryFact.status)
    ).all()
    open_counts = {str(s): int(c) for s, c in open_status_rows}

    total_sources = db.scalar(select(func.count()).select_from(Source)) or 0
    total_entities = db.scalar(select(func.count()).select_from(Entity)) or 0
    _, outstanding_reviews = list_outstanding_reviews(db, limit=1, offset=0)

    return MemoryStatusSummary(
        total_memories=int(total_memories),
        pending_memories=open_counts.get(MemoryStatus.PENDING.value, 0),
        active_memories=open_counts.get(MemoryStatus.ACTIVE.value, 0),
        total_sources=int(total_sources),
        total_entities=int(total_entities),
        logical_facts=int(logical_facts),
        current_recorded_versions=int(current_recorded_versions),
        historical_memories=open_counts.get(MemoryStatus.HISTORICAL.value, 0),
        outstanding_reviews=int(outstanding_reviews),
    )


def list_memories(
    db: Session,
    *,
    entity_id: UUID | None = None,
    entity_name: str | None = None,
    predicate: str | None = None,
    status: MemoryStatus | None = None,
    context: str | None = None,
    context_key: str | None = None,
    source_id: UUID | None = None,
    limit: int = 20,
    offset: int = 0,
) -> tuple[list[MemoryFact], int, MemoryStatusSummary]:
    """List memory facts with filters, bounded pagination, and deterministic sorting."""
    filters = []

    if entity_id is not None:
        filters.append(MemoryFact.entity_id == str(entity_id))

    if entity_name is not None and entity_name.strip():
        norm_name = normalize_entity_name(entity_name)
        entity_subquery = select(Entity.id).where(Entity.normalized_name == norm_name)
        filters.append(MemoryFact.entity_id.in_(entity_subquery))

    if predicate is not None and predicate.strip():
        filters.append(
            MemoryFact.normalized_predicate == normalize_predicate(predicate)
        )

    if status is not None:
        filters.append(MemoryFact.status == status.value)

    if context is not None and context.strip():
        try:
            parsed_ctx = json.loads(context)
        except json.JSONDecodeError as exc:
            raise BadRequestError(
                "Query parameter 'context' must be valid JSON.",
                code="invalid_context_filter",
            ) from exc
        if not isinstance(parsed_ctx, dict):
            raise BadRequestError(
                "Query parameter 'context' must decode to a JSON object.",
                code="invalid_context_filter",
            )
        _, canonical_key = canonicalize_context(parsed_ctx)
        filters.append(MemoryFact.canonical_context_key == canonical_key)
    elif context_key is not None and context_key.strip():
        filters.append(MemoryFact.canonical_context_key == context_key.strip())

    if source_id is not None:
        filters.append(
            exists().where(
                Evidence.memory_id == MemoryFact.id,
                Evidence.source_id == str(source_id),
            )
        )

    count_stmt = select(func.count()).select_from(MemoryFact)
    query_stmt = select(MemoryFact).options(
        selectinload(MemoryFact.entity),
        selectinload(MemoryFact.evidences).selectinload(Evidence.source),
    )

    if filters:
        count_stmt = count_stmt.where(*filters)
        query_stmt = query_stmt.where(*filters)

    total = db.scalar(count_stmt) or 0
    items = list(
        db.scalars(
            query_stmt.order_by(
                MemoryFact.recorded_from.desc(),
                MemoryFact.created_at.desc(),
                MemoryFact.id.asc(),
            )
            .limit(limit)
            .offset(offset)
        ).all()
    )
    summary = get_inventory_summary(db)
    return items, int(total), summary


def get_memory_by_id(db: Session, memory_id: UUID) -> MemoryFact:
    """Retrieve a single MemoryFact with entity and evidence provenance."""
    memory = db.scalar(
        select(MemoryFact)
        .options(
            selectinload(MemoryFact.entity),
            selectinload(MemoryFact.evidences).selectinload(Evidence.source),
        )
        .where(MemoryFact.id == str(memory_id))
    )
    if memory is None:
        raise NotFoundError(
            f"Memory '{memory_id}' was not found.",
            code="memory_not_found",
        )
    return memory


def get_memory_evidence(db: Session, memory_id: UUID) -> list[Evidence]:
    """Retrieve preserved evidence records for an existing memory fact."""
    _ = get_memory_by_id(db, memory_id)
    return list(
        db.scalars(
            select(Evidence)
            .options(selectinload(Evidence.source))
            .where(Evidence.memory_id == str(memory_id))
            .order_by(Evidence.ingested_at.asc(), Evidence.id.asc())
        ).all()
    )


def get_memory_relationships(
    db: Session, memory_id: UUID
) -> tuple[list[MemoryRelationship], list[MemoryRelationship]]:
    """Retrieve outgoing and incoming relationships for an existing memory fact."""
    _ = get_memory_by_id(db, memory_id)
    mem_str = str(memory_id)
    outgoing = list(
        db.scalars(
            select(MemoryRelationship)
            .where(MemoryRelationship.from_memory_id == mem_str)
            .order_by(MemoryRelationship.created_at.asc(), MemoryRelationship.id.asc())
        ).all()
    )
    incoming = list(
        db.scalars(
            select(MemoryRelationship)
            .where(MemoryRelationship.to_memory_id == mem_str)
            .order_by(MemoryRelationship.created_at.asc(), MemoryRelationship.id.asc())
        ).all()
    )
    return outgoing, incoming


def list_audit_events(
    db: Session,
    *,
    event_type: str | None = None,
    memory_id: UUID | None = None,
    request_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditEvent], int]:
    """Retrieve bounded paginated append-only audit events."""
    filters = []
    if event_type is not None and event_type.strip():
        filters.append(AuditEvent.event_type == event_type.strip())
    if memory_id is not None:
        filters.append(AuditEvent.memory_id == str(memory_id))
    if request_id is not None and request_id.strip():
        filters.append(AuditEvent.request_id == request_id.strip())

    count_stmt = select(func.count()).select_from(AuditEvent)
    query_stmt = select(AuditEvent)
    if filters:
        count_stmt = count_stmt.where(*filters)
        query_stmt = query_stmt.where(*filters)

    total = db.scalar(count_stmt) or 0
    items = list(
        db.scalars(
            query_stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, int(total)
