"""Context-aware, bitemporal semantic retrieval with graceful structured fallback."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import numpy as np
from sqlalchemy import exists, not_, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.canonical import normalize_entity_name, normalize_predicate
from app.core.config import Settings
from app.models.entity import Entity
from app.models.enums import ContextRelationship, MemoryStatus, RelationshipType
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.services.ai.context_service import compare_contexts
from app.services.ai.embedding_service import (
    cosine_similarity,
    generate_embedding_payload,
    get_valid_stored_embedding,
    upsert_memory_embedding,
)
from app.services.ai.model_registry import EmbeddingBackend, ModelRegistry

AUTHORITATIVE_RETRIEVAL_STATUSES = (
    MemoryStatus.ACTIVE.value,
    MemoryStatus.HISTORICAL.value,
)
ABSORBED_RELATIONSHIP_TYPES = (
    RelationshipType.DUPLICATES.value,
    RelationshipType.SUPPORTS.value,
)


def non_absorbed_memory_clause() -> Any:
    """Exclude historical memory claims absorbed via MERGE or MODIFY."""
    absorbed_exists = exists(
        select(MemoryRelationship.id).where(
            MemoryRelationship.from_memory_id == MemoryFact.id,
            MemoryRelationship.relationship_type.in_(ABSORBED_RELATIONSHIP_TYPES),
        )
    )
    return or_(
        MemoryFact.status != MemoryStatus.HISTORICAL.value,
        not_(absorbed_exists),
    )


@dataclass(frozen=True, slots=True)
class RetrievedMemoryHit:
    """Single memory result from context-aware retrieval with rationale."""

    memory: MemoryFact
    semantic_similarity: float | None
    context_relationship: str
    retrieval_reason: str


@dataclass(frozen=True, slots=True)
class ContextRetrievalResult:
    """Result bundle from context-aware semantic/structured retrieval."""

    retrieval_mode: str
    valid_at: datetime
    known_at: datetime
    items: list[RetrievedMemoryHit]
    disputed_items: list[RetrievedMemoryHit]
    excluded_counts: dict[str, int]


def _encode_query_and_missing(
    *,
    query_text: str,
    memories_needing_embeddings: list[MemoryFact],
    backend: EmbeddingBackend,
    settings: Settings,
) -> tuple[np.ndarray, list[dict[str, object]]]:
    query_out = backend.encode(query_text, max_input_chars=settings.ai_max_input_chars)
    generated_payloads = [
        generate_embedding_payload(mem, backend, settings)
        for mem in memories_needing_embeddings
    ]
    return query_out.vector, generated_payloads


def _normalize_effective_timestamps(
    valid_at: datetime | None,
    known_at: datetime | None,
) -> tuple[datetime, datetime]:
    eff_valid_at = (
        valid_at.astimezone(UTC)
        if valid_at and valid_at.tzinfo
        else (valid_at.replace(tzinfo=UTC) if valid_at else datetime.now(UTC))
    )
    eff_known_at = (
        known_at.astimezone(UTC)
        if known_at and known_at.tzinfo
        else (known_at.replace(tzinfo=UTC) if known_at else datetime.now(UTC))
    )
    return eff_valid_at, eff_known_at


def _query_and_filter_candidates(
    db: Session,
    *,
    entity_name: str | None,
    predicate: str | None,
    context: dict[str, Any] | None,
    eff_valid_at: datetime,
    eff_known_at: datetime,
) -> tuple[
    list[tuple[MemoryFact, str]],
    list[tuple[MemoryFact, str]],
    dict[str, int],
]:
    filters = [
        MemoryFact.recorded_from <= eff_known_at,
        or_(MemoryFact.recorded_to.is_(None), MemoryFact.recorded_to > eff_known_at),
        MemoryFact.valid_from <= eff_valid_at,
        or_(MemoryFact.valid_to.is_(None), MemoryFact.valid_to > eff_valid_at),
        non_absorbed_memory_clause(),
    ]
    if entity_name is not None and entity_name.strip():
        norm_ent = normalize_entity_name(entity_name)
        filters.append(
            MemoryFact.entity_id.in_(
                select(Entity.id).where(Entity.normalized_name == norm_ent)
            )
        )
    if predicate is not None and predicate.strip():
        filters.append(
            MemoryFact.normalized_predicate == normalize_predicate(predicate)
        )

    rows = list(
        db.scalars(
            select(MemoryFact)
            .options(
                selectinload(MemoryFact.entity),
                selectinload(MemoryFact.evidences).selectinload(Evidence.source),
            )
            .where(*filters)
            .order_by(MemoryFact.recorded_from.desc(), MemoryFact.id.asc())
        ).all()
    )

    excluded_counts = {
        "pending": 0,
        "quarantined": 0,
        "needs_review": 0,
        "context_mismatch": 0,
    }
    eligible_auth: list[tuple[MemoryFact, str]] = []
    eligible_disputed: list[tuple[MemoryFact, str]] = []

    for row in rows:
        if row.status == MemoryStatus.PENDING.value:
            excluded_counts["pending"] += 1
            continue
        if row.status == MemoryStatus.QUARANTINED.value:
            excluded_counts["quarantined"] += 1
            continue
        if row.status == MemoryStatus.NEEDS_REVIEW.value:
            excluded_counts["needs_review"] += 1
            continue

        if context:
            ctx_cmp = compare_contexts(context, row.context_json)
            if ctx_cmp.relationship == ContextRelationship.DIFFERENT_CONTEXT:
                excluded_counts["context_mismatch"] += 1
                continue
            ctx_rel = ctx_cmp.relationship.value
        else:
            ctx_rel = (
                ContextRelationship.SAME_CONTEXT.value
                if row.context_json
                else ContextRelationship.UNKNOWN_CONTEXT.value
            )

        if row.status == MemoryStatus.DISPUTED.value:
            eligible_disputed.append((row, ctx_rel))
        elif row.status in AUTHORITATIVE_RETRIEVAL_STATUSES:
            eligible_auth.append((row, ctx_rel))

    return eligible_auth, eligible_disputed, excluded_counts


def _resolve_embedding_backend(registry: ModelRegistry | None) -> EmbeddingBackend | None:
    if registry is None:
        return None
    try:
        return registry.get_embedding_backend(allow_download=False)
    except Exception:
        return None


def _collect_cached_vectors(
    db: Session,
    all_eligible: list[tuple[MemoryFact, str]],
    embedding_backend: EmbeddingBackend,
) -> tuple[dict[str, np.ndarray], list[MemoryFact]]:
    vectors_by_mem_id: dict[str, np.ndarray] = {}
    missing_mems: list[MemoryFact] = []
    for mem, _ in all_eligible:
        stored = get_valid_stored_embedding(
            db,
            mem,
            model_id=embedding_backend.model_id,
            model_revision=embedding_backend.model_revision,
        )
        if stored is not None:
            vectors_by_mem_id[mem.id] = stored[1]
        else:
            missing_mems.append(mem)
    return vectors_by_mem_id, missing_mems


def _persist_new_vectors(
    db: Session,
    new_payloads: list[dict[str, object]],
    vectors_by_mem_id: dict[str, np.ndarray],
) -> None:
    if not new_payloads:
        return
    try:
        for p in new_payloads:
            vectors_by_mem_id[str(p["memory_id"])] = p["vector"]  # type: ignore[assignment]
            upsert_memory_embedding(db, p)
        db.commit()
    except Exception:
        db.rollback()


def _finalize_retrieval_result(
    *,
    query_text: str,
    eligible_auth: list[tuple[MemoryFact, str]],
    eligible_disputed: list[tuple[MemoryFact, str]],
    query_vector: np.ndarray | None,
    vectors_by_mem_id: dict[str, np.ndarray],
    retrieval_mode: str,
    eff_valid_at: datetime,
    eff_known_at: datetime,
    limit: int,
    excluded_counts: dict[str, int],
) -> ContextRetrievalResult:
    def _score_list(
        pairs: list[tuple[MemoryFact, str]], is_disputed: bool
    ) -> list[RetrievedMemoryHit]:
        hits: list[tuple[tuple, RetrievedMemoryHit]] = []
        q_tokens = set(query_text.lower().split())
        for mem, ctx_rel in pairs:
            sim: float | None = None
            if query_vector is not None and mem.id in vectors_by_mem_id:
                sim = cosine_similarity(query_vector, vectors_by_mem_id[mem.id])
                score_key = -sim
                reason = (
                    f"Semantic similarity {sim:.3f} within valid/recorded window ({ctx_rel})."
                    if not is_disputed
                    else f"Disputed claim (cos_sim={sim:.3f}) surfaced separately."
                )
            else:
                stmt_tokens = set(mem.statement.lower().split())
                overlap = len(q_tokens & stmt_tokens)
                score_key = -float(overlap)
                reason = (
                    f"Structured match ({ctx_rel}); ML model unavailable so ranked by token overlap ({overlap})."
                )
            sort_key = (
                0 if mem.status == MemoryStatus.ACTIVE.value else 1,
                0 if ctx_rel == ContextRelationship.SAME_CONTEXT.value else 1,
                score_key,
                mem.id,
            )
            hits.append(
                (
                    sort_key,
                    RetrievedMemoryHit(
                        memory=mem,
                        semantic_similarity=sim,
                        context_relationship=ctx_rel,
                        retrieval_reason=reason,
                    ),
                )
            )
        hits.sort(key=lambda item: item[0])
        return [item[1] for item in hits[:limit]]

    return ContextRetrievalResult(
        retrieval_mode=retrieval_mode,
        valid_at=eff_valid_at,
        known_at=eff_known_at,
        items=_score_list(eligible_auth, False),
        disputed_items=_score_list(eligible_disputed, True),
        excluded_counts=excluded_counts,
    )


def retrieve_context_aware_memories_sync(
    db: Session,
    *,
    query_text: str,
    entity_name: str | None = None,
    predicate: str | None = None,
    context: dict[str, Any] | None = None,
    valid_at: datetime | None = None,
    known_at: datetime | None = None,
    include_disputed: bool = False,
    limit: int = 10,
    registry: ModelRegistry | None = None,
    settings: Settings,
) -> ContextRetrievalResult:
    """Synchronous execution path for isolated CLI and worker-thread callers."""
    eff_valid_at, eff_known_at = _normalize_effective_timestamps(valid_at, known_at)
    eligible_auth, eligible_disputed, excluded_counts = _query_and_filter_candidates(
        db,
        entity_name=entity_name,
        predicate=predicate,
        context=context,
        eff_valid_at=eff_valid_at,
        eff_known_at=eff_known_at,
    )
    embedding_backend = _resolve_embedding_backend(registry)
    all_eligible = eligible_auth + (eligible_disputed if include_disputed else [])
    vectors_by_mem_id: dict[str, np.ndarray] = {}
    query_vector: np.ndarray | None = None
    retrieval_mode = "structured_fallback"

    if embedding_backend is not None:
        vectors_by_mem_id, missing_mems = _collect_cached_vectors(
            db, all_eligible, embedding_backend
        )
        query_vector, new_payloads = _encode_query_and_missing(
            query_text=query_text,
            memories_needing_embeddings=missing_mems,
            backend=embedding_backend,
            settings=settings,
        )
        retrieval_mode = "semantic_and_structured"
        _persist_new_vectors(db, new_payloads, vectors_by_mem_id)

    return _finalize_retrieval_result(
        query_text=query_text,
        eligible_auth=eligible_auth,
        eligible_disputed=eligible_disputed,
        query_vector=query_vector,
        vectors_by_mem_id=vectors_by_mem_id,
        retrieval_mode=retrieval_mode,
        eff_valid_at=eff_valid_at,
        eff_known_at=eff_known_at,
        limit=limit,
        excluded_counts=excluded_counts,
    )


async def retrieve_context_aware_memories(
    db: Session,
    *,
    query_text: str,
    entity_name: str | None = None,
    predicate: str | None = None,
    context: dict[str, Any] | None = None,
    valid_at: datetime | None = None,
    known_at: datetime | None = None,
    include_disputed: bool = False,
    limit: int = 10,
    registry: ModelRegistry | None = None,
    settings: Settings,
) -> ContextRetrievalResult:
    """Retrieve authoritative memories respecting context, valid_at, and known_at.

    - Excludes `pending`, `quarantined`, and `needs_review` from authoritative answers.
    - Separates `disputed` memories cleanly.
    - Uses local embedding similarity when available; falls back cleanly to
      structured matching if ML models are unavailable.
    """
    eff_valid_at, eff_known_at = _normalize_effective_timestamps(valid_at, known_at)
    eligible_auth, eligible_disputed, excluded_counts = _query_and_filter_candidates(
        db,
        entity_name=entity_name,
        predicate=predicate,
        context=context,
        eff_valid_at=eff_valid_at,
        eff_known_at=eff_known_at,
    )
    embedding_backend = _resolve_embedding_backend(registry)
    all_eligible = eligible_auth + (eligible_disputed if include_disputed else [])
    vectors_by_mem_id: dict[str, np.ndarray] = {}
    query_vector: np.ndarray | None = None
    retrieval_mode = "structured_fallback"

    if embedding_backend is not None:
        vectors_by_mem_id, missing_mems = _collect_cached_vectors(
            db, all_eligible, embedding_backend
        )
        # End read transaction cleanly before model inference
        db.rollback()

        query_vector, new_payloads = await registry.run_in_inference_pool(  # type: ignore[union-attr]
            _encode_query_and_missing,
            query_text=query_text,
            memories_needing_embeddings=missing_mems,
            backend=embedding_backend,
            settings=settings,
        )
        retrieval_mode = "semantic_and_structured"
        _persist_new_vectors(db, new_payloads, vectors_by_mem_id)

    return _finalize_retrieval_result(
        query_text=query_text,
        eligible_auth=eligible_auth,
        eligible_disputed=eligible_disputed,
        query_vector=query_vector,
        vectors_by_mem_id=vectors_by_mem_id,
        retrieval_mode=retrieval_mode,
        eff_valid_at=eff_valid_at,
        eff_known_at=eff_known_at,
        limit=limit,
        excluded_counts=excluded_counts,
    )
