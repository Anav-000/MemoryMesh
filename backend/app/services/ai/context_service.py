"""Structured context-aware comparison service."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.core.canonical import canonicalize_context
from app.models.enums import ContextRelationship


@dataclass(frozen=True, slots=True)
class ContextComparisonResult:
    """Structured explanation of how two memory contexts relate."""

    relationship: ContextRelationship
    incoming_context: dict[str, Any]
    candidate_context: dict[str, Any]
    shared_matching_keys: list[str]
    conflicting_keys: list[str]
    reason: str


def compare_contexts(
    incoming_context: dict[str, Any] | None,
    candidate_context: dict[str, Any] | None,
) -> ContextComparisonResult:
    """Compare two structured contexts without treating missing context as conflict."""
    inc_norm, inc_key = canonicalize_context(incoming_context)
    cand_norm, cand_key = canonicalize_context(candidate_context)

    if not inc_norm and not cand_norm:
        return ContextComparisonResult(
            relationship=ContextRelationship.UNKNOWN_CONTEXT,
            incoming_context=inc_norm,
            candidate_context=cand_norm,
            shared_matching_keys=[],
            conflicting_keys=[],
            reason="Both claims lack structured context; scope equivalence cannot be verified.",
        )

    if not inc_norm or not cand_norm:
        return ContextComparisonResult(
            relationship=ContextRelationship.UNKNOWN_CONTEXT,
            incoming_context=inc_norm,
            candidate_context=cand_norm,
            shared_matching_keys=[],
            conflicting_keys=[],
            reason="One claim lacks context metadata; missing context is not treated as proof of conflict.",
        )

    if inc_key == cand_key:
        return ContextComparisonResult(
            relationship=ContextRelationship.SAME_CONTEXT,
            incoming_context=inc_norm,
            candidate_context=cand_norm,
            shared_matching_keys=sorted(inc_norm.keys()),
            conflicting_keys=[],
            reason="Both claims share identical canonical context keys and values.",
        )

    shared_keys = sorted(set(inc_norm.keys()) & set(cand_norm.keys()))
    conflicting_keys = [k for k in shared_keys if inc_norm[k] != cand_norm[k]]
    matching_keys = [k for k in shared_keys if inc_norm[k] == cand_norm[k]]

    if conflicting_keys:
        details = ", ".join(
            f"{k}: {inc_norm[k]!r} vs {cand_norm[k]!r}" for k in conflicting_keys
        )
        return ContextComparisonResult(
            relationship=ContextRelationship.DIFFERENT_CONTEXT,
            incoming_context=inc_norm,
            candidate_context=cand_norm,
            shared_matching_keys=matching_keys,
            conflicting_keys=conflicting_keys,
            reason=f"Claims target distinct context scopes ({details}).",
        )

    if matching_keys:
        return ContextComparisonResult(
            relationship=ContextRelationship.PARTIALLY_OVERLAPPING,
            incoming_context=inc_norm,
            candidate_context=cand_norm,
            shared_matching_keys=matching_keys,
            conflicting_keys=[],
            reason=(
                f"Contexts match on {matching_keys} but differ in additional qualifier keys."
            ),
        )

    return ContextComparisonResult(
        relationship=ContextRelationship.UNKNOWN_CONTEXT,
        incoming_context=inc_norm,
        candidate_context=cand_norm,
        shared_matching_keys=[],
        conflicting_keys=[],
        reason="Contexts contain disjoint non-overlapping attribute keys.",
    )
