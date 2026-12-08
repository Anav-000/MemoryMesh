"""Transactional, idempotent structured memory ingestion service."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.canonical import (
    canonicalize_context,
    compute_canonical_hash,
    compute_text_sha256,
    normalize_entity_name,
    normalize_predicate,
)
from app.core.exceptions import ConflictError, NotFoundError
from app.db.session import sqlite_write_lock
from app.models.audit_event import AuditEvent
from app.models.entity import Entity
from app.models.enums import IngestionStatus, MemoryStatus
from app.models.evidence import Evidence
from app.models.ingestion_record import IngestionRecord
from app.models.memory import MemoryFact
from app.models.source import Source
from app.schemas.memory import MemoryIngestRequest, MemoryIngestResponse
from app.services.mappers import to_evidence_response, to_memory_response


def _compute_ingestion_request_hash(
    payload: MemoryIngestRequest,
    *,
    normalized_entity: str,
    normalized_entity_type: str,
    normalized_pred: str,
    canonical_context_key: str,
) -> str:
    """Compute canonical request hash for idempotency conflict detection."""
    canonical_request = {
        "entity_name_normalized": normalized_entity,
        "entity_type": normalized_entity_type,
        "predicate_normalized": normalized_pred,
        "value": payload.value,
        "statement": payload.statement,
        "canonical_context_key": canonical_context_key,
        "valid_from": payload.valid_from.isoformat() if payload.valid_from else None,
        "valid_to": payload.valid_to.isoformat() if payload.valid_to else None,
        "source_id": str(payload.source_id),
        "original_text": payload.original_text,
        "source_ref": payload.source_ref,
        "source_event_at": (
            payload.source_event_at.isoformat() if payload.source_event_at else None
        ),
        "metadata": payload.metadata,
    }
    return compute_canonical_hash(canonical_request)


def _load_replay_response(
    db: Session, record: IngestionRecord
) -> MemoryIngestResponse:
    """Load persisted memory and evidence for an idempotent retry response."""
    memory = db.scalar(
        select(MemoryFact)
        .options(
            selectinload(MemoryFact.entity),
            selectinload(MemoryFact.evidences).selectinload(Evidence.source),
        )
        .where(MemoryFact.id == record.memory_id)
    )
    evidence = db.scalar(
        select(Evidence)
        .options(selectinload(Evidence.source))
        .where(Evidence.id == record.evidence_id)
    )
    if memory is None or evidence is None:
        raise NotFoundError(
            "Idempotency record references missing memory or evidence.",
            code="ingestion_record_corrupt",
        )
    return MemoryIngestResponse(
        ingestion_record_id=UUID(record.id),
        idempotency_key=record.idempotency_key,
        ingestion_status=IngestionStatus(record.ingestion_status),
        idempotent_replay=True,
        memory=to_memory_response(memory),
        evidence=to_evidence_response(evidence),
    )


def _resolve_or_create_entity(
    db: Session,
    *,
    canonical_name: str,
    normalized_name: str,
    entity_type: str,
    now: datetime,
) -> Entity:
    """Find an exact (normalized_name, entity_type) entity or create one safely."""
    existing = db.scalar(
        select(Entity).where(
            Entity.normalized_name == normalized_name,
            Entity.entity_type == entity_type,
        )
    )
    if existing is not None:
        return existing

    entity = Entity(
        canonical_name=canonical_name,
        normalized_name=normalized_name,
        entity_type=entity_type,
        created_at=now,
    )
    try:
        with db.begin_nested():
            db.add(entity)
            db.flush()
        return entity
    except IntegrityError:
        existing_after_race = db.scalar(
            select(Entity).where(
                Entity.normalized_name == normalized_name,
                Entity.entity_type == entity_type,
            )
        )
        if existing_after_race is not None:
            return existing_after_race
        raise


def ingest_memory_claim(
    db: Session,
    payload: MemoryIngestRequest,
    *,
    idempotency_key: str | None = None,
    request_id: str | None = None,
) -> MemoryIngestResponse:
    """Ingest a structured memory claim atomically with provenance and audit trail.

    New claims always enter as `status='pending'` with `confidence_score=None`
    and `confidence_method=None`. No semantic deduplication or AI contradiction
    resolution is performed in Phase 1.
    """
    with sqlite_write_lock(db):
        return _ingest_memory_claim_tx(
            db,
            payload,
            idempotency_key=idempotency_key,
            request_id=request_id,
        )


def _ingest_memory_claim_tx(
    db: Session,
    payload: MemoryIngestRequest,
    *,
    idempotency_key: str | None = None,
    request_id: str | None = None,
) -> MemoryIngestResponse:
    """Execute transactional ingestion inside the SQLite write lock."""
    # 1-2. Verify registered provenance source exists without altering trust_weight.
    source = db.scalar(select(Source).where(Source.id == str(payload.source_id)))
    if source is None:
        raise NotFoundError(
            f"Source '{payload.source_id}' does not exist.",
            code="source_not_found",
        )

    # 3-4. Normalize identifiers and canonicalize context.
    normalized_entity = normalize_entity_name(payload.entity_name)
    normalized_entity_type = payload.entity_type.strip().lower()
    normalized_pred = normalize_predicate(payload.predicate)
    canonical_context, canonical_context_key = canonicalize_context(payload.context)

    # 5. Compute deterministic canonical request hash for idempotency checks.
    effective_key = idempotency_key or payload.idempotency_key or str(uuid4())
    request_hash = _compute_ingestion_request_hash(
        payload,
        normalized_entity=normalized_entity,
        normalized_entity_type=normalized_entity_type,
        normalized_pred=normalized_pred,
        canonical_context_key=canonical_context_key,
    )

    # 6. Check idempotency record prior to mutation.
    existing_record = db.scalar(
        select(IngestionRecord).where(IngestionRecord.idempotency_key == effective_key)
    )
    if existing_record is not None:
        if existing_record.request_hash == request_hash:
            return _load_replay_response(db, existing_record)
        raise ConflictError(
            "Idempotency key was already used with a different ingestion payload.",
            code="idempotency_conflict",
            details={"idempotency_key": effective_key},
        )

    now = datetime.now(UTC)
    valid_from = payload.valid_from or now
    if payload.valid_to is not None and payload.valid_to <= valid_from:
        raise ConflictError(
            "valid_to must be strictly greater than valid_from.",
            code="invalid_temporal_interval",
        )

    try:
        # 7. Resolve or create exact normalized entity.
        entity = _resolve_or_create_entity(
            db,
            canonical_name=payload.entity_name.strip(),
            normalized_name=normalized_entity,
            entity_type=normalized_entity_type,
            now=now,
        )

        # 8. Create pending memory claim (server controls internal lifecycle fields).
        memory = MemoryFact(
            entity_id=entity.id,
            normalized_predicate=normalized_pred,
            value_json=payload.value,
            statement=payload.statement,
            context_json=canonical_context,
            canonical_context_key=canonical_context_key,
            status=MemoryStatus.PENDING.value,
            valid_from=valid_from,
            valid_to=payload.valid_to,
            recorded_from=now,
            recorded_to=None,
            confidence_score=None,
            confidence_method=None,
            version_number=1,
            version_group_id=str(uuid4()),
            created_at=now,
        )
        db.add(memory)
        db.flush()

        # 9. Attach original immutable evidence and source provenance.
        evidence = Evidence(
            memory_id=memory.id,
            source_id=source.id,
            original_text=payload.original_text,
            source_ref=payload.source_ref,
            source_event_at=payload.source_event_at,
            ingested_at=now,
            content_hash=compute_text_sha256(payload.original_text),
            metadata_json=payload.metadata,
        )
        db.add(evidence)
        db.flush()

        # 10. Create append-only audit event and ingestion idempotency record.
        audit = AuditEvent(
            event_type="memory_ingested",
            memory_id=memory.id,
            request_id=request_id,
            created_at=now,
            event_data={
                "entity_id": entity.id,
                "normalized_entity": normalized_entity,
                "entity_type": normalized_entity_type,
                "normalized_predicate": normalized_pred,
                "canonical_context_key": canonical_context_key,
                "source_id": source.id,
                "evidence_id": evidence.id,
                "status": MemoryStatus.PENDING.value,
                "idempotency_key": effective_key,
            },
        )
        ingestion_record = IngestionRecord(
            idempotency_key=effective_key,
            request_hash=request_hash,
            ingestion_status=IngestionStatus.COMPLETED.value,
            memory_id=memory.id,
            evidence_id=evidence.id,
            created_at=now,
        )
        db.add(audit)
        db.add(ingestion_record)

        # 11. Commit atomically.
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        race_record = db.scalar(
            select(IngestionRecord).where(
                IngestionRecord.idempotency_key == effective_key
            )
        )
        if race_record is not None:
            if race_record.request_hash == request_hash:
                return _load_replay_response(db, race_record)
            raise ConflictError(
                "Idempotency key was already used with a different ingestion payload.",
                code="idempotency_conflict",
                details={"idempotency_key": effective_key},
            ) from exc
        raise
    except Exception:
        db.rollback()
        raise

    # 12. Reload eager relationships and return structured response.
    loaded_memory = db.scalar(
        select(MemoryFact)
        .options(
            selectinload(MemoryFact.entity),
            selectinload(MemoryFact.evidences).selectinload(Evidence.source),
        )
        .where(MemoryFact.id == memory.id)
    )
    loaded_evidence = db.scalar(
        select(Evidence)
        .options(selectinload(Evidence.source))
        .where(Evidence.id == evidence.id)
    )
    assert loaded_memory is not None and loaded_evidence is not None

    return MemoryIngestResponse(
        ingestion_record_id=UUID(ingestion_record.id),
        idempotency_key=effective_key,
        ingestion_status=IngestionStatus.COMPLETED,
        idempotent_replay=False,
        memory=to_memory_response(loaded_memory),
        evidence=to_evidence_response(loaded_evidence),
    )
