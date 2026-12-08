"""Directional Natural Language Inference (NLI) service."""

from __future__ import annotations

from dataclasses import dataclass

from app.core.config import Settings
from app.models.enums import NLILabel
from app.services.ai.model_registry import NLIBackend, NLIInferenceOutput


@dataclass(frozen=True, slots=True)
class BidirectionalNLIResult:
    """Bidirectional NLI result (candidate -> incoming and incoming -> candidate)."""

    forward: NLIInferenceOutput
    reverse: NLIInferenceOutput
    mutual_entailment: bool
    has_contradiction: bool
    total_latency_ms: float


def evaluate_directional_nli(
    *,
    existing_statement: str,
    incoming_statement: str,
    backend: NLIBackend,
    settings: Settings,
) -> BidirectionalNLIResult:
    """Evaluate both directions: existing -> incoming and incoming -> existing.

    Mutual entailment requires BOTH directions to predict `entailment`.
    One-direction entailment alone never establishes semantic equivalence.
    """
    forward = backend.predict(
        existing_statement,
        incoming_statement,
        max_input_chars=settings.ai_max_input_chars,
    )
    reverse = backend.predict(
        incoming_statement,
        existing_statement,
        max_input_chars=settings.ai_max_input_chars,
    )
    mutual = (
        forward.predicted_label == NLILabel.ENTAILMENT
        and reverse.predicted_label == NLILabel.ENTAILMENT
    )
    has_contra = (
        forward.predicted_label == NLILabel.CONTRADICTION
        or reverse.predicted_label == NLILabel.CONTRADICTION
    )
    return BidirectionalNLIResult(
        forward=forward,
        reverse=reverse,
        mutual_entailment=mutual,
        has_contradiction=has_contra,
        total_latency_ms=round(forward.latency_ms + reverse.latency_ms, 2),
    )
