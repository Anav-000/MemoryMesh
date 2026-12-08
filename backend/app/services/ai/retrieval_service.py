"""Bounded, deterministic candidate retrieval combining exact structure and cosine similarity."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.config import Settings
from app.models.enums import ContextRelationship, MemoryStatus
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.services.ai.context_service import compare_contexts
from app.services.ai.embedding_service import (
    cosine_similarity,
    generate_embedding_payload,
    get_valid_stored_embedding,
)
from app.services.ai.model_registry import EmbeddingBackend

ELIGIBLE_CANDIDATE_STATUSES = (
    MemoryStatus.ACTIVE.value,
    MemoryStatus.PENDING.value,
    MemoryStatus.HISTORICAL.value,
    MemoryStatus.DISPUTED.value,
    MemoryStatus.NEEDS_REVIEW.value,
)


@dataclass(frozen=True, slots=True)
class RetrievedCandidate:
    """Candidate memory paired with cosine similarity and selection rationale."""

    memory: MemoryFact
    semantic_similarity: float
    selection_reasons: list[str]
    exact_entity_predicate: bool
    same_entity: bool


def retrieve_candidate_memories(
    db: Session,
    *,
    incoming: MemoryFact,
    incoming_vector: np.ndarray,
    embedding_backend: EmbeddingBackend,
    settings: Settings,
) -> tuple[list[RetrievedCandidate], list[dict[str, object]]]:
    """Retrieve bounded candidate memories without dropping low-similarity exact matches.

    Returns `(ranked_candidates, new_embedding_payloads_to_persist)`.
    """
    candidates = list(
        db.scalars(
            select(MemoryFact)
            .options(
                selectinload(MemoryFact.entity),
                selectinload(MemoryFact.evidences).selectinload(Evidence.source),
            )
            .where(
                MemoryFact.id != incoming.id,
                MemoryFact.recorded_to.is_(None),
                MemoryFact.status.in_(ELIGIBLE_CANDIDATE_STATUSES),
            )
            .order_by(MemoryFact.recorded_from.desc(), MemoryFact.id.asc())
        ).all()
    )

    new_embedding_payloads: list[dict[str, object]] = []
    scored: list[tuple[tuple, RetrievedCandidate]] = []

    for cand in candidates:
        stored = get_valid_stored_embedding(
            db,
            cand,
            model_id=embedding_backend.model_id,
            model_revision=embedding_backend.model_revision,
        )
        if stored is not None:
            _emb_row, cand_vec = stored
        else:
            payload = generate_embedding_payload(cand, embedding_backend, settings)
            cand_vec = payload["vector"]  # type: ignore[assignment]
            new_embedding_payloads.append(payload)

        sim = cosine_similarity(incoming_vector, cand_vec)
        same_entity = cand.entity_id == incoming.entity_id
        exact_ep = same_entity and (cand.normalized_predicate == incoming.normalized_predicate)
        ctx_cmp = compare_contexts(incoming.context_json, cand.context_json)

        reasons: list[str] = []
        if exact_ep:
            reasons.append("exact_entity_predicate_match")
        if sim >= settings.ai_semantic_threshold:
            reasons.append("semantic_similarity")
        if cand.status == MemoryStatus.HISTORICAL.value:
            reasons.append("historical_related_claim")
        if ctx_cmp.relationship == ContextRelationship.DIFFERENT_CONTEXT:
            reasons.append("different_context")
        if sim >= 0.90:
            reasons.append("potential_duplicate")

        # Include if exact (entity, predicate) match OR semantic similarity meets threshold.
        if not exact_ep and sim < settings.ai_semantic_threshold:
            continue

        same_or_overlap_ctx = ctx_cmp.relationship in (
            ContextRelationship.SAME_CONTEXT,
            ContextRelationship.PARTIALLY_OVERLAPPING,
            ContextRelationship.UNKNOWN_CONTEXT,
        )
        # Deterministic sort key:
        # 1) exact_ep + compatible/unknown context
        # 2) exact_ep (even if different context)
        # 3) current active/disputed/needs_review before historical versions
        # 4) semantic similarity descending
        # 5) recorded_from descending, id ascending
        is_non_historical = cand.status in (
            MemoryStatus.ACTIVE.value,
            MemoryStatus.DISPUTED.value,
            MemoryStatus.NEEDS_REVIEW.value,
        )
        sort_key = (
            0 if (exact_ep and same_or_overlap_ctx) else 1,
            0 if exact_ep else 1,
            0 if is_non_historical else 1,
            -sim,
            -cand.recorded_from.timestamp(),
            cand.id,
        )

        scored.append(
            (
                sort_key,
                RetrievedCandidate(
                    memory=cand,
                    semantic_similarity=sim,
                    selection_reasons=reasons,
                    exact_entity_predicate=exact_ep,
                    same_entity=same_entity,
                ),
            )
        )

    scored.sort(key=lambda item: item[0])
    bounded = [item[1] for item in scored[: settings.ai_max_candidates]]
    return bounded, new_embedding_payloads
