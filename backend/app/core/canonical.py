"""Deterministic identifier normalization, context canonicalization, and hashing."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any


def normalize_entity_name(name: str) -> str:
    """Normalize an entity name by trimming, collapsing whitespace, and lowercasing.

    Exact normalized matching preserves distinct real-world entities (e.g.,
    "Server A" and "Server B" remain separate entities).
    """
    collapsed = " ".join(name.strip().split())
    return collapsed.lower()


def normalize_predicate(predicate: str) -> str:
    """Normalize a predicate string into a lowercase snake_case identifier."""
    collapsed = predicate.strip().lower()
    snake = re.sub(r"[\s-]+", "_", collapsed)
    snake = re.sub(r"_+", "_", snake).strip("_")
    return snake


def _canonicalize_json_value(value: Any) -> Any:
    """Recursively sort dictionary keys for deterministic JSON serialization."""
    if isinstance(value, dict):
        return {str(k): _canonicalize_json_value(value[k]) for k in sorted(value.keys(), key=str)}
    if isinstance(value, list):
        return [_canonicalize_json_value(item) for item in value]
    return value


def canonicalize_context(context: dict[str, Any] | None) -> tuple[dict[str, Any], str]:
    """Return a canonically key-sorted context dict and its deterministic JSON key."""
    normalized_dict = _canonicalize_json_value(context or {})
    canonical_key = json.dumps(
        normalized_dict,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return normalized_dict, canonical_key


def compute_canonical_hash(payload: Any) -> str:
    """Compute a SHA-256 hex digest over canonically serialized JSON data."""
    canonical_payload = _canonicalize_json_value(payload)
    serialized = json.dumps(
        canonical_payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def compute_text_sha256(text: str) -> str:
    """Compute a SHA-256 hex digest of raw UTF-8 text."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
