"""Bitemporal half-open interval relationship analysis (non-mutating)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime

from app.models.enums import TemporalRelationship


@dataclass(frozen=True, slots=True)
class TemporalComparisonResult:
    """Comparison of valid-time and recorded-time intervals between two claims."""

    relationship: TemporalRelationship
    valid_time_overlaps: bool
    is_open_ended_involved: bool
    incoming_starts_after_candidate: bool
    recorded_time_relation: str
    reason: str


def _as_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def compare_temporal_intervals(
    *,
    incoming_valid_from: datetime | None,
    incoming_valid_to: datetime | None,
    candidate_valid_from: datetime | None,
    candidate_valid_to: datetime | None,
    incoming_recorded_from: datetime | None = None,
    candidate_recorded_from: datetime | None = None,
) -> TemporalComparisonResult:
    """Compare half-open valid-time intervals [start, end) without mutating records."""
    inc_from = _as_utc(incoming_valid_from)
    inc_to = _as_utc(incoming_valid_to)
    cand_from = _as_utc(candidate_valid_from)
    cand_to = _as_utc(candidate_valid_to)

    inc_rec = _as_utc(incoming_recorded_from)
    cand_rec = _as_utc(candidate_recorded_from)
    if inc_rec and cand_rec:
        if inc_rec > cand_rec:
            rec_relation = "incoming_recorded_after_candidate"
        elif inc_rec < cand_rec:
            rec_relation = "incoming_recorded_before_candidate"
        else:
            rec_relation = "same_recorded_timestamp"
    else:
        rec_relation = "recorded_time_unavailable"

    if inc_from is None or cand_from is None:
        return TemporalComparisonResult(
            relationship=TemporalRelationship.AMBIGUOUS,
            valid_time_overlaps=False,
            is_open_ended_involved=inc_to is None or cand_to is None,
            incoming_starts_after_candidate=False,
            recorded_time_relation=rec_relation,
            reason="Missing valid_from boundary prevents deterministic temporal comparison.",
        )

    open_ended = inc_to is None or cand_to is None
    incoming_starts_after = inc_from > cand_from

    # Adjacent half-open intervals: [a, b) and [b, c)
    if (cand_to is not None and cand_to == inc_from) or (
        inc_to is not None and inc_to == cand_from
    ):
        return TemporalComparisonResult(
            relationship=TemporalRelationship.ADJACENT,
            valid_time_overlaps=False,
            is_open_ended_involved=open_ended,
            incoming_starts_after_candidate=incoming_starts_after,
            recorded_time_relation=rec_relation,
            reason="Valid-time intervals are adjacent with zero half-open overlap.",
        )

    # Strictly disjoint half-open intervals
    if (cand_to is not None and cand_to <= inc_from) or (
        inc_to is not None and inc_to <= cand_from
    ):
        return TemporalComparisonResult(
            relationship=TemporalRelationship.NON_OVERLAPPING,
            valid_time_overlaps=False,
            is_open_ended_involved=open_ended,
            incoming_starts_after_candidate=incoming_starts_after,
            recorded_time_relation=rec_relation,
            reason="Valid-time intervals are strictly non-overlapping.",
        )

    # Overlap exists; check whether candidate is open-ended and incoming starts strictly later
    if cand_to is None and incoming_starts_after:
        return TemporalComparisonResult(
            relationship=TemporalRelationship.OPEN_ENDED_PROPOSED_TRANSITION,
            valid_time_overlaps=True,
            is_open_ended_involved=True,
            incoming_starts_after_candidate=True,
            recorded_time_relation=rec_relation,
            reason=(
                "Candidate fact is open-ended (valid_to=null) and incoming claim begins "
                "later; may represent a proposed temporal transition (candidate valid_to unchanged in Phase 2)."
            ),
        )

    return TemporalComparisonResult(
        relationship=TemporalRelationship.OVERLAPPING,
        valid_time_overlaps=True,
        is_open_ended_involved=open_ended,
        incoming_starts_after_candidate=incoming_starts_after,
        recorded_time_relation=rec_relation,
        reason="Valid-time intervals overlap on [max(start), min(end)).",
    )
