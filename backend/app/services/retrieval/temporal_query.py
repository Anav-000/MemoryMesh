"""Bitemporal Memory Time Machine and version-lineage query service."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from typing import Any
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, selectinload

from app.core.canonical import (
    canonicalize_context,
    normalize_entity_name,
    normalize_predicate,
)
from app.core.exceptions import BadRequestError, NotFoundError
from app.models.decision import ReconciliationDecision
from app.models.entity import Entity
from app.models.enums import MemoryStatus, TemporalOutcomeState
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.services.ai.structured_service import get_predicate_cardinality
from app.services.retrieval.context_retrieval import non_absorbed_memory_clause

AUTHORITATIVE_STATUSES = (MemoryStatus.ACTIVE.value, MemoryStatus.HISTORICAL.value)


@dataclass(frozen=True, slots=True)
class TemporalQueryResult:
    """Structured bitemporal query result separating valid_at and known_at."""

    outcome_state: TemporalOutcomeState
    valid_at: datetime
    known_at: datetime
    authoritative_items: list[MemoryFact]
    disputed_items: list[MemoryFact]
    decision_refs_by_memory: dict[str, list[str]]
    conflicts: list[str]
    total_authoritative: int
    total_disputed: int


def _as_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now(UTC)
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _find_decision_refs(db: Session, memory_ids: list[str]) -> dict[str, list[str]]:
    if not memory_ids:
        return {}
    id_set = set(memory_ids)
    decisions = list(
        db.scalars(
            select(ReconciliationDecision)
            .where(ReconciliationDecision.decision_status == "applied")
            .order_by(ReconciliationDecision.created_at.desc())
        ).all()
    )
    mapping: dict[str, list[str]] = {mid: [] for mid in memory_ids}
    for dec in decisions:
        applied_res = dec.applied_result_json or {}
        created_ids = set(applied_res.get("created_version_ids", []))
        closed_ids = set(applied_res.get("closed_version_ids", []))
        touched = created_ids | closed_ids | {dec.incoming_memory_id}
        for mid in touched & id_set:
            mapping[mid].append(dec.id)
    return mapping


def _detect_incompatible_authoritative(items: list[MemoryFact]) -> list[str]:
    """Detect if multiple incompatible authoritative facts match at (valid_at, known_at)."""
    grouped: dict[tuple[str, str, str], list[MemoryFact]] = {}
    for mem in items:
        key = (mem.entity_id, mem.normalized_predicate, mem.canonical_context_key)
        grouped.setdefault(key, []).append(mem)

    conflicts: list[str] = []
    for (_eid, pred, ctx_key), facts in grouped.items():
        if len(facts) <= 1:
            continue
        if get_predicate_cardinality(pred) != "single_valued":
            continue
        distinct_vals = {
            json.dumps(f.value_json, sort_keys=True, separators=(",", ":"))
            for f in facts
        }
        if len(distinct_vals) > 1:
            conflicts.append(
                f"Multiple incompatible authoritative values detected for '{pred}' in context {ctx_key}."
            )
    return conflicts


def query_temporal_memories(
    db: Session,
    *,
    entity_id: UUID | None = None,
    entity_name: str | None = None,
    predicate: str | None = None,
    context: dict[str, Any] | str | None = None,
    valid_at: datetime | None = None,
    known_at: datetime | None = None,
    include_disputed: bool = False,
    limit: int = 50,
    offset: int = 0,
) -> TemporalQueryResult:
    """Reconstruct MemoryMesh's bitemporal state at (valid_at, known_at).

    - `known_at` filters transaction time: `recorded_from <= known_at < recorded_to`.
    - `valid_at` filters real-world valid time: `valid_from <= valid_at < valid_to`.
    - Never filters historical queries solely by current lifecycle status;
      excludes `pending`, `quarantined`, and `needs_review` from authoritative results.
    """
    eff_valid_at = _as_utc(valid_at)
    eff_known_at = _as_utc(known_at)

    scope_filters = []
    if entity_id is not None:
        scope_filters.append(MemoryFact.entity_id == str(entity_id))
    elif entity_name is not None and entity_name.strip():
        norm_name = normalize_entity_name(entity_name)
        ent_sub = select(Entity.id).where(Entity.normalized_name == norm_name)
        scope_filters.append(MemoryFact.entity_id.in_(ent_sub))

    if predicate is not None and predicate.strip():
        scope_filters.append(
            MemoryFact.normalized_predicate == normalize_predicate(predicate)
        )

    if context is not None:
        if isinstance(context, str):
            if context.strip():
                try:
                    parsed = json.loads(context)
                except json.JSONDecodeError as exc:
                    raise BadRequestError(
                        "Temporal context filter must be valid JSON.",
                        code="invalid_context_filter",
                    ) from exc
                if not isinstance(parsed, dict):
                    raise BadRequestError(
                        "Temporal context filter must be a JSON object.",
                        code="invalid_context_filter",
                    )
                _, ctx_key = canonicalize_context(parsed)
                scope_filters.append(MemoryFact.canonical_context_key == ctx_key)
        elif isinstance(context, dict):
            _, ctx_key = canonicalize_context(context)
            scope_filters.append(MemoryFact.canonical_context_key == ctx_key)

    # Transaction-time filter (known_at)
    tx_filter = [
        MemoryFact.recorded_from <= eff_known_at,
        or_(MemoryFact.recorded_to.is_(None), MemoryFact.recorded_to > eff_known_at),
    ]
    # Valid-time filter (valid_at)
    vt_filter = [
        MemoryFact.valid_from <= eff_valid_at,
        or_(MemoryFact.valid_to.is_(None), MemoryFact.valid_to > eff_valid_at),
    ]

    auth_stmt = (
        select(MemoryFact)
        .options(
            selectinload(MemoryFact.entity),
            selectinload(MemoryFact.evidences).selectinload(Evidence.source),
        )
        .where(
            *scope_filters,
            *tx_filter,
            *vt_filter,
            MemoryFact.status.in_(AUTHORITATIVE_STATUSES),
            non_absorbed_memory_clause(),
        )
        .order_by(
            MemoryFact.valid_from.desc(),
            MemoryFact.recorded_from.desc(),
            MemoryFact.id.asc(),
        )
    )
    all_auth = list(db.scalars(auth_stmt).all())

    disputed_stmt = (
        select(MemoryFact)
        .options(
            selectinload(MemoryFact.entity),
            selectinload(MemoryFact.evidences).selectinload(Evidence.source),
        )
        .where(
            *scope_filters,
            *tx_filter,
            *vt_filter,
            MemoryFact.status == MemoryStatus.DISPUTED.value,
        )
        .order_by(MemoryFact.recorded_from.desc(), MemoryFact.id.asc())
    )
    all_disputed = list(db.scalars(disputed_stmt).all())

    conflicts = _detect_incompatible_authoritative(all_auth)
    if all_disputed:
        conflicts.append(
            f"{len(all_disputed)} disputed memory version(s) exist at this bitemporal coordinate."
        )

    # Determine semantic outcome state
    if conflicts:
        outcome = TemporalOutcomeState.UNRESOLVED_CONFLICT
    elif all_auth:
        has_current_active = any(
            m.status == MemoryStatus.ACTIVE.value and m.recorded_to is None
            for m in all_auth
        )
        outcome = (
            TemporalOutcomeState.CURRENTLY_AUTHORITATIVE_FACT
            if has_current_active
            else TemporalOutcomeState.HISTORICALLY_VALID_FACT
        )
    else:
        # Distinguish NO_MATCHING_MEMORY vs UNKNOWN_FACT
        any_known_in_scope = (
            db.scalar(
                select(func.count())
                .select_from(MemoryFact)
                .where(*scope_filters, *tx_filter)
            )
            or 0
        )
        outcome = (
            TemporalOutcomeState.UNKNOWN_FACT
            if any_known_in_scope > 0
            else TemporalOutcomeState.NO_MATCHING_MEMORY
        )

    paged_auth = all_auth[offset : offset + limit]
    paged_disputed = all_disputed if include_disputed else all_disputed[:limit]
    all_returned_ids = [m.id for m in paged_auth] + [m.id for m in paged_disputed]
    decision_refs = _find_decision_refs(db, all_returned_ids)

    return TemporalQueryResult(
        outcome_state=outcome,
        valid_at=eff_valid_at,
        known_at=eff_known_at,
        authoritative_items=paged_auth,
        disputed_items=paged_disputed if include_disputed else all_disputed,
        decision_refs_by_memory=decision_refs,
        conflicts=conflicts,
        total_authoritative=len(all_auth),
        total_disputed=len(all_disputed),
    )


def get_memory_version_lineage(
    db: Session, memory_id: UUID
) -> tuple[str, list[MemoryFact], dict[str, list[str]]]:
    """Return ordered version lineage across a memory's logical version_group_id."""
    target = db.scalar(select(MemoryFact).where(MemoryFact.id == str(memory_id)))
    if target is None:
        raise NotFoundError(
            f"Memory '{memory_id}' was not found.",
            code="memory_not_found",
        )

    versions = list(
        db.scalars(
            select(MemoryFact)
            .options(
                selectinload(MemoryFact.entity),
                selectinload(MemoryFact.evidences).selectinload(Evidence.source),
            )
            .where(MemoryFact.version_group_id == target.version_group_id)
            .order_by(
                MemoryFact.version_number.asc(),
                MemoryFact.recorded_from.asc(),
                MemoryFact.id.asc(),
            )
        ).all()
    )
    refs = _find_decision_refs(db, [v.id for v in versions])
    return target.version_group_id, versions, refs
