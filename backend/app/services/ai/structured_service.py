"""Deterministic structured claim value comparison & predicate cardinality policy."""

from __future__ import annotations

from dataclasses import dataclass
import json
from typing import Any

from app.core.canonical import normalize_predicate
from app.models.enums import StructuredComparisonOutcome
from app.models.memory import MemoryFact

# Documented predicate cardinality policy for Phase 2 structured evidence.
# Single-valued predicates assert at most one canonical value for a given
# (entity, predicate, context, overlapping valid-time) tuple.
SINGLE_VALUED_PREDICATES: frozenset[str] = frozenset(
    {
        "python_version",
        "os_release",
        "os_version",
        "primary_region",
        "status",
        "owner",
        "port",
        "runtime_compatibility",
        "version",
        "sdk_version",
        "database_engine",
        "memory_limit_gb",
    }
)

# Multi-valued predicates legitimately allow multiple distinct values to coexist.
MULTI_VALUED_PREDICATES: frozenset[str] = frozenset(
    {
        "installed_package",
        "tag",
        "dependency",
        "capability",
        "supported_language",
        "allowed_region",
        "alert_channel",
    }
)


@dataclass(frozen=True, slots=True)
class StructuredComparisonResult:
    """Explicit deterministic value comparison evidence separate from NLI output."""

    outcome: StructuredComparisonOutcome
    same_entity: bool
    same_predicate: bool
    predicate_cardinality: str
    values_equal: bool | None
    incoming_value: Any
    candidate_value: Any
    reason: str


def get_predicate_cardinality(normalized_predicate: str) -> str:
    """Return 'single_valued', 'multi_valued', or 'unknown'."""
    pred = normalize_predicate(normalized_predicate)
    if pred in SINGLE_VALUED_PREDICATES:
        return "single_valued"
    if pred in MULTI_VALUED_PREDICATES:
        return "multi_valued"
    return "unknown"


def _canonical_value_key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def compare_structured_claims(
    incoming: MemoryFact,
    candidate: MemoryFact,
) -> StructuredComparisonResult:
    """Compare entity, predicate, and canonical JSON values deterministically."""
    same_entity = incoming.entity_id == candidate.entity_id
    same_predicate = incoming.normalized_predicate == candidate.normalized_predicate
    cardinality = get_predicate_cardinality(incoming.normalized_predicate)

    if not same_entity or not same_predicate:
        return StructuredComparisonResult(
            outcome=StructuredComparisonOutcome.DIFFERENT_PREDICATE_OR_ENTITY,
            same_entity=same_entity,
            same_predicate=same_predicate,
            predicate_cardinality=cardinality,
            values_equal=None,
            incoming_value=incoming.value_json,
            candidate_value=candidate.value_json,
            reason="Claims target different entities or different normalized predicates.",
        )

    inc_type_group = "structured" if isinstance(incoming.value_json, (dict, list)) else "scalar"
    cand_type_group = "structured" if isinstance(candidate.value_json, (dict, list)) else "scalar"
    if inc_type_group != cand_type_group:
        return StructuredComparisonResult(
            outcome=StructuredComparisonOutcome.INCOMPARABLE_TYPE,
            same_entity=True,
            same_predicate=True,
            predicate_cardinality=cardinality,
            values_equal=False,
            incoming_value=incoming.value_json,
            candidate_value=candidate.value_json,
            reason="Same entity and predicate, but scalar vs. structured JSON value shapes differ.",
        )

    values_equal = _canonical_value_key(incoming.value_json) == _canonical_value_key(
        candidate.value_json
    )
    if values_equal:
        return StructuredComparisonResult(
            outcome=StructuredComparisonOutcome.EXACT_EQUAL,
            same_entity=True,
            same_predicate=True,
            predicate_cardinality=cardinality,
            values_equal=True,
            incoming_value=incoming.value_json,
            candidate_value=candidate.value_json,
            reason="Canonical JSON values are identical.",
        )

    if cardinality == "single_valued":
        return StructuredComparisonResult(
            outcome=StructuredComparisonOutcome.UNEQUAL_SINGLE_VALUED,
            same_entity=True,
            same_predicate=True,
            predicate_cardinality=cardinality,
            values_equal=False,
            incoming_value=incoming.value_json,
            candidate_value=candidate.value_json,
            reason=(
                f"Single-valued predicate '{incoming.normalized_predicate}' has unequal values "
                f"({candidate.value_json!r} vs {incoming.value_json!r})."
            ),
        )

    if cardinality == "multi_valued":
        return StructuredComparisonResult(
            outcome=StructuredComparisonOutcome.UNEQUAL_MULTI_VALUED,
            same_entity=True,
            same_predicate=True,
            predicate_cardinality=cardinality,
            values_equal=False,
            incoming_value=incoming.value_json,
            candidate_value=candidate.value_json,
            reason=(
                f"Multi-valued predicate '{incoming.normalized_predicate}' differs in value; "
                "multiple values may legitimately coexist."
            ),
        )

    return StructuredComparisonResult(
        outcome=StructuredComparisonOutcome.AMBIGUOUS,
        same_entity=True,
        same_predicate=True,
        predicate_cardinality="unknown",
        values_equal=False,
        incoming_value=incoming.value_json,
        candidate_value=candidate.value_json,
        reason=(
            f"Values differ for predicate '{incoming.normalized_predicate}', whose cardinality "
            "(single vs. multi-valued) is not explicitly configured."
        ),
    )
