"""Fair, documented comparison baselines using identical local ML models.

Baselines share MemoryMesh's exact local embedding (all-MiniLM-L6-v2) and NLI
(nli-deberta-v3-small) models and operate on identical synthetic inputs in
isolated state without touching production database records.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from time import perf_counter
from typing import Any

import numpy as np

from app.core.canonical import normalize_entity_name, normalize_predicate
from app.core.config import Settings
from app.models.enums import NLILabel
from app.services.ai.embedding_service import cosine_similarity
from app.services.ai.model_registry import EmbeddingBackend, NLIBackend
from app.services.ai.nli_service import evaluate_directional_nli


def _parse_iso(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(UTC)
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


@dataclass
class BaselineMemoryEntry:
    """Internal memory entry stored by isolated comparison baselines."""

    entry_id: str
    entity_name: str
    normalized_entity: str
    predicate: str
    normalized_predicate: str
    value: Any
    statement: str
    context: dict[str, Any]
    valid_from: datetime
    valid_to: datetime | None
    recorded_seq: int
    status: str = "active"
    vector: np.ndarray | None = None


@dataclass
class BaselineCaseObservation:
    """Unified observed output for one baseline on one benchmark case."""

    method: str
    decision_type: str | None
    conflict_detected: bool | None
    abstained: bool
    admitted_unsupported: bool | None
    retrieved_values: list[Any]
    disputed_count: int | None
    temporal_retrieved_values: list[Any] | None
    direct_impact_entities: list[str] | None
    transitive_impact_entities: list[str] | None
    latency_ms: float
    explanation: str
    failed: bool = False
    error: str | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def _rank_candidates_for_query(
    store: list[BaselineMemoryEntry],
    *,
    query_vec: np.ndarray,
    alpha: float,
    use_recency: bool,
) -> list[tuple[float, BaselineMemoryEntry]]:
    if not store:
        return []
    ts_list = [e.valid_from.timestamp() for e in store]
    min_ts = min(ts_list)
    max_ts = max(ts_list)
    span = max_ts - min_ts

    scored: list[tuple[float, int, str, BaselineMemoryEntry]] = []
    for e in store:
        if e.status != "active":
            continue
        assert e.vector is not None
        cos = cosine_similarity(query_vec, e.vector)
        cos_norm = max(0.0, min(1.0, (cos + 1.0) / 2.0)) if use_recency else cos
        if use_recency:
            recency = (e.valid_from.timestamp() - min_ts) / span if span > 0 else 1.0
            total = alpha * cos_norm + (1.0 - alpha) * recency
        else:
            total = cos
        scored.append((total, e.recorded_seq, e.entry_id, e))

    # Deterministic tie-breaking: (-score, -recorded_seq, entry_id)
    scored.sort(key=lambda item: (-round(item[0], 8), -item[1], item[2]))
    return [(item[0], item[3]) for item in scored]


def run_vector_or_recency_baseline(
    case: dict[str, Any],
    *,
    method_name: str,
    use_recency: bool,
    alpha: float,
    embed_backend: EmbeddingBackend,
    settings: Settings,
) -> BaselineCaseObservation:
    """Execute Baseline A (semantic_only) or Baseline B (recency_weighted).

    Append-only memory pool: does not reconcile conflicts, isolate contexts,
    filter low-trust claims, track bitemporal known_at, or propagate impact.
    """
    t0 = perf_counter()
    try:
        pool: list[BaselineMemoryEntry] = []
        seq = 0
        for item in case["initial_memories"]:
            seq += 1
            vec = embed_backend.encode(
                item["statement"], max_input_chars=settings.ai_max_input_chars
            ).vector
            pool.append(
                BaselineMemoryEntry(
                    entry_id=f"init-{seq}",
                    entity_name=item["entity_name"],
                    normalized_entity=normalize_entity_name(item["entity_name"]),
                    predicate=item["predicate"],
                    normalized_predicate=normalize_predicate(item["predicate"]),
                    value=item["value"],
                    statement=item["statement"],
                    context=item.get("context", {}),
                    valid_from=_parse_iso(item.get("valid_from")),
                    valid_to=_parse_iso(item["valid_to"]) if item.get("valid_to") else None,
                    recorded_seq=seq,
                    vector=vec,
                )
            )

        inc = case.get("incoming_claim")
        admitted_unsupported: bool | None = None
        if inc is not None:
            seq += 1
            vec = embed_backend.encode(
                inc["statement"], max_input_chars=settings.ai_max_input_chars
            ).vector
            pool.append(
                BaselineMemoryEntry(
                    entry_id="incoming",
                    entity_name=inc["entity_name"],
                    normalized_entity=normalize_entity_name(inc["entity_name"]),
                    predicate=inc["predicate"],
                    normalized_predicate=normalize_predicate(inc["predicate"]),
                    value=inc["value"],
                    statement=inc["statement"],
                    context=inc.get("context", {}),
                    valid_from=_parse_iso(inc.get("valid_from")),
                    valid_to=_parse_iso(inc["valid_to"]) if inc.get("valid_to") else None,
                    recorded_seq=seq,
                    vector=vec,
                )
            )
            if case["expected"].get("expected_unsupported_claim"):
                admitted_unsupported = True

        rq = case.get("retrieval_query")
        retrieved_vals: list[Any] = []
        if rq is not None:
            q_vec = embed_backend.encode(
                rq["query_text"], max_input_chars=settings.ai_max_input_chars
            ).vector
            # Entity scoping if query specifies entity_name (fair metadata filter)
            eligible = pool
            if rq.get("entity_name"):
                norm_q_ent = normalize_entity_name(rq["entity_name"])
                ent_matches = [m for m in pool if m.normalized_entity == norm_q_ent]
                if ent_matches:
                    eligible = ent_matches
            ranked = _rank_candidates_for_query(
                eligible,
                query_vec=q_vec,
                alpha=alpha,
                use_recency=use_recency,
            )
            exp_auth = case["expected"].get("expected_authoritative_values")
            top_k = max(1, len(exp_auth)) if isinstance(exp_auth, list) and len(exp_auth) > 1 else 1
            retrieved_vals = [entry.value for _s, entry in ranked[:top_k]]

        elapsed_ms = round((perf_counter() - t0) * 1000.0, 2)
        return BaselineCaseObservation(
            method=method_name,
            decision_type=None,  # Baselines A/B do not classify reconciliation decisions
            conflict_detected=None,
            abstained=False,
            admitted_unsupported=admitted_unsupported,
            retrieved_values=retrieved_vals,
            disputed_count=None,
            temporal_retrieved_values=None,
            direct_impact_entities=None,
            transitive_impact_entities=None,
            latency_ms=elapsed_ms,
            explanation=(
                f"{'Recency-weighted' if use_recency else 'Semantic-only'} top-k append-only vector retrieval "
                f"(alpha={alpha if use_recency else 1.0})."
            ),
        )
    except Exception as exc:
        elapsed_ms = round((perf_counter() - t0) * 1000.0, 2)
        return BaselineCaseObservation(
            method=method_name,
            decision_type=None,
            conflict_detected=None,
            abstained=False,
            admitted_unsupported=None,
            retrieved_values=[],
            disputed_count=None,
            temporal_retrieved_values=None,
            direct_impact_entities=None,
            transitive_impact_entities=None,
            latency_ms=elapsed_ms,
            explanation=f"Baseline execution error: {exc}",
            failed=True,
            error=str(exc),
        )


def run_nli_conflict_baseline(
    case: dict[str, Any],
    *,
    embed_backend: EmbeddingBackend,
    nli_backend: NLIBackend,
    settings: Settings,
) -> BaselineCaseObservation:
    """Execute Baseline C (nli_conflict): entity-scoped DeBERTa NLI conflict handling.

    Applies local MiniLM retrieval + bidirectional DeBERTa NLI over matching
    entity claims without context isolation, provenance trust ceilings,
    bitemporal known_at tracking, unknown-cardinality abstention, or graph impact.
    """
    t0 = perf_counter()
    try:
        pool: list[BaselineMemoryEntry] = []
        seq = 0
        for item in case["initial_memories"]:
            seq += 1
            vec = embed_backend.encode(
                item["statement"], max_input_chars=settings.ai_max_input_chars
            ).vector
            pool.append(
                BaselineMemoryEntry(
                    entry_id=f"init-{seq}",
                    entity_name=item["entity_name"],
                    normalized_entity=normalize_entity_name(item["entity_name"]),
                    predicate=item["predicate"],
                    normalized_predicate=normalize_predicate(item["predicate"]),
                    value=item["value"],
                    statement=item["statement"],
                    context=item.get("context", {}),
                    valid_from=_parse_iso(item.get("valid_from")),
                    valid_to=_parse_iso(item["valid_to"]) if item.get("valid_to") else None,
                    recorded_seq=seq,
                    vector=vec,
                )
            )

        decision: str | None = None
        conflict_detected: bool | None = None
        admitted_unsupported: bool | None = None

        inc = case.get("incoming_claim")
        if inc is not None:
            seq += 1
            inc_ent = normalize_entity_name(inc["entity_name"])
            inc_pred = normalize_predicate(inc["predicate"])
            inc_vfrom = _parse_iso(inc.get("valid_from"))
            inc_vec = embed_backend.encode(
                inc["statement"], max_input_chars=settings.ai_max_input_chars
            ).vector
            inc_entry = BaselineMemoryEntry(
                entry_id="incoming",
                entity_name=inc["entity_name"],
                normalized_entity=inc_ent,
                predicate=inc["predicate"],
                normalized_predicate=inc_pred,
                value=inc["value"],
                statement=inc["statement"],
                context=inc.get("context", {}),
                valid_from=inc_vfrom,
                valid_to=_parse_iso(inc["valid_to"]) if inc.get("valid_to") else None,
                recorded_seq=seq,
                vector=inc_vec,
            )

            same_entity_active = [
                m for m in pool if m.status == "active" and m.normalized_entity == inc_ent
            ]
            # Find highest semantic similarity candidate on same entity
            if same_entity_active:
                same_entity_active.sort(
                    key=lambda m: (-cosine_similarity(inc_vec, m.vector), m.entry_id)  # type: ignore[arg-type]
                )
                top_cand = same_entity_active[0]
                nli_res = evaluate_directional_nli(
                    existing_statement=top_cand.statement,
                    incoming_statement=inc_entry.statement,
                    backend=nli_backend,
                    settings=settings,
                )
                if nli_res.has_contradiction:
                    conflict_detected = True
                    if inc_vfrom > top_cand.valid_from:
                        top_cand.status = "historical"
                        inc_entry.status = "active"
                        decision = "replace"
                    else:
                        top_cand.status = "disputed"
                        inc_entry.status = "disputed"
                        decision = "dispute"
                    pool.append(inc_entry)
                elif (
                    nli_res.forward.predicted_label == NLILabel.ENTAILMENT
                    and nli_res.reverse.predicted_label == NLILabel.ENTAILMENT
                ):
                    conflict_detected = False
                    decision = "merge"
                else:
                    conflict_detected = False
                    inc_entry.status = "active"
                    pool.append(inc_entry)
                    decision = "coexist"
            else:
                conflict_detected = False
                inc_entry.status = "active"
                pool.append(inc_entry)
                decision = "coexist" if pool[:-1] else "admit"

            if case["expected"].get("expected_unsupported_claim"):
                admitted_unsupported = inc_entry.status in ("active", "disputed") and decision not in (
                    "reject",
                    "needs_review",
                )

        rq = case.get("retrieval_query")
        retrieved_vals: list[Any] = []
        disputed_cnt: int | None = None
        if rq is not None:
            q_vec = embed_backend.encode(
                rq["query_text"], max_input_chars=settings.ai_max_input_chars
            ).vector
            target_pool = pool
            if rq.get("entity_name"):
                norm_q_ent = normalize_entity_name(rq["entity_name"])
                target_pool = [m for m in pool if m.normalized_entity == norm_q_ent]
            if rq.get("predicate"):
                norm_q_pred = normalize_predicate(rq["predicate"])
                pred_m = [m for m in target_pool if m.normalized_predicate == norm_q_pred]
                if pred_m:
                    target_pool = pred_m

            disputed_cnt = sum(1 for m in target_pool if m.status == "disputed")
            active_hits = [m for m in target_pool if m.status == "active"]
            active_hits.sort(
                key=lambda m: (-cosine_similarity(q_vec, m.vector), m.entry_id)  # type: ignore[arg-type]
            )
            retrieved_vals = [m.value for m in active_hits]

        elapsed_ms = round((perf_counter() - t0) * 1000.0, 2)
        return BaselineCaseObservation(
            method="nli_conflict",
            decision_type=decision,
            conflict_detected=conflict_detected,
            abstained=decision == "needs_review",
            admitted_unsupported=admitted_unsupported,
            retrieved_values=retrieved_vals,
            disputed_count=disputed_cnt,
            temporal_retrieved_values=None,
            direct_impact_entities=None,
            transitive_impact_entities=None,
            latency_ms=elapsed_ms,
            explanation="Entity-scoped NLI conflict resolution (no provenance, context, or graph tracking).",
        )
    except Exception as exc:
        elapsed_ms = round((perf_counter() - t0) * 1000.0, 2)
        return BaselineCaseObservation(
            method="nli_conflict",
            decision_type=None,
            conflict_detected=None,
            abstained=False,
            admitted_unsupported=None,
            retrieved_values=[],
            disputed_count=None,
            temporal_retrieved_values=None,
            direct_impact_entities=None,
            transitive_impact_entities=None,
            latency_ms=elapsed_ms,
            explanation=f"Baseline execution error: {exc}",
            failed=True,
            error=str(exc),
        )
