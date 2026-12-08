"""Source registration and provenance lookup services."""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError, NotFoundError
from app.db.session import sqlite_write_lock
from app.models.audit_event import AuditEvent
from app.models.source import Source
from app.schemas.source import SourceCreateRequest


def create_source(
    db: Session,
    payload: SourceCreateRequest,
    *,
    request_id: str | None = None,
) -> Source:
    """Register a new provenance source with configured heuristic trust weight."""
    with sqlite_write_lock(db):
        return _create_source_tx(db, payload, request_id=request_id)


def _create_source_tx(
    db: Session,
    payload: SourceCreateRequest,
    *,
    request_id: str | None = None,
) -> Source:
    existing = db.scalar(select(Source).where(Source.name == payload.name))
    if existing is not None:
        raise ConflictError(
            f"Source '{payload.name}' already exists.",
            code="source_already_exists",
            details={"source_id": existing.id, "name": existing.name},
        )

    now = datetime.now(UTC)
    source = Source(
        name=payload.name,
        source_type=payload.source_type.value,
        description=payload.description,
        trust_weight=payload.trust_weight,
        created_at=now,
    )
    audit = AuditEvent(
        event_type="source_registered",
        memory_id=None,
        request_id=request_id,
        created_at=now,
        event_data={
            "source_name": payload.name,
            "source_type": payload.source_type.value,
            "trust_weight": payload.trust_weight,
        },
    )

    try:
        db.add(source)
        db.flush()
        audit.event_data["source_id"] = source.id
        db.add(audit)
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise ConflictError(
            f"Source '{payload.name}' already exists.",
            code="source_already_exists",
        ) from exc
    except Exception:
        db.rollback()
        raise

    db.refresh(source)
    return source


def list_sources(
    db: Session, *, limit: int = 50, offset: int = 0
) -> tuple[list[Source], int]:
    """Return bounded, deterministically ordered provenance sources and total count."""
    total = db.scalar(select(func.count()).select_from(Source)) or 0
    items = list(
        db.scalars(
            select(Source)
            .order_by(Source.created_at.asc(), Source.name.asc(), Source.id.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return items, int(total)


def get_source_by_id(db: Session, source_id: UUID) -> Source:
    """Retrieve a registered source by UUID or raise 404."""
    source = db.scalar(select(Source).where(Source.id == str(source_id)))
    if source is None:
        raise NotFoundError(
            f"Source '{source_id}' was not found.",
            code="source_not_found",
        )
    return source
