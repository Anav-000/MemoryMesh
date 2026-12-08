"""Reproducible, idempotent embedding backfill script for stored MemoryFact claims.

Usage:
    cd d:\\MemoryMesh\\backend
    .\\.venv\\Scripts\\python.exe -m scripts.backfill_embeddings
"""

from __future__ import annotations

import sys

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings, ensure_sqlite_directory, get_settings
from app.db.session import SessionLocal
from app.models.memory import MemoryFact
from app.services.ai.embedding_service import (
    generate_embedding_payload,
    get_valid_stored_embedding,
    upsert_memory_embedding,
)
from app.services.ai.model_registry import ModelRegistry


def backfill_embeddings(
    db: Session,
    *,
    registry: ModelRegistry,
    settings: Settings,
) -> dict[str, int]:
    """Generate missing or stale embeddings and skip valid existing vectors."""
    backend = registry.get_embedding_backend(allow_download=False)
    memories = list(
        db.scalars(
            select(MemoryFact)
            .options(selectinload(MemoryFact.entity))
            .order_by(MemoryFact.created_at.asc(), MemoryFact.id.asc())
        ).all()
    )

    created_or_updated = 0
    skipped_valid = 0
    failed = 0

    for memory in memories:
        try:
            existing = get_valid_stored_embedding(
                db,
                memory,
                model_id=backend.model_id,
                model_revision=backend.model_revision,
            )
            if existing is not None:
                skipped_valid += 1
                continue

            payload = generate_embedding_payload(memory, backend, settings)
            upsert_memory_embedding(db, payload)
            db.commit()
            created_or_updated += 1
        except Exception as exc:
            db.rollback()
            failed += 1
            print(
                f"[Backfill ERROR] memory={memory.id}: {exc.__class__.__name__}: {exc}",
                file=sys.stderr,
            )

    return {
        "total_memories": len(memories),
        "generated_or_refreshed": created_or_updated,
        "skipped_valid": skipped_valid,
        "failed": failed,
    }


def main() -> int:
    settings = get_settings()
    ensure_sqlite_directory(settings.database_url)
    registry = ModelRegistry(settings)
    db = SessionLocal()
    try:
        summary = backfill_embeddings(db, registry=registry, settings=settings)
        print(f"MemoryMesh embedding backfill complete: {summary}")
        return 0 if summary["failed"] == 0 else 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
