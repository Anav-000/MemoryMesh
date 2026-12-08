"""Shared validation helpers and pagination envelopes for Phase 1 schemas."""

from __future__ import annotations

from datetime import UTC, datetime
import json
import math
from typing import Any


def ensure_trimmed_non_empty(value: str, field_name: str) -> str:
    """Strip outer whitespace and reject blank strings."""
    trimmed = value.strip()
    if not trimmed:
        raise ValueError(f"{field_name} must not be empty or whitespace-only.")
    return trimmed


def ensure_aware_utc(value: datetime, field_name: str) -> datetime:
    """Require a timezone-aware datetime and normalize it to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include a timezone offset (e.g., 'Z').")
    return value.astimezone(UTC)


def validate_json_compatible(
    value: Any,
    *,
    field_name: str,
    max_depth: int = 5,
    max_bytes: int = 16384,
    allow_none: bool = False,
) -> Any:
    """Verify value is finite, JSON-serializable, and within size/depth bounds."""
    if value is None and not allow_none:
        raise ValueError(f"{field_name} must not be null.")

    def _walk(node: Any, depth: int) -> None:
        if depth > max_depth:
            raise ValueError(f"{field_name} exceeds maximum nesting depth of {max_depth}.")
        if node is None or isinstance(node, (bool, str, int)):
            return
        if isinstance(node, float):
            if not math.isfinite(node):
                raise ValueError(f"{field_name} must not contain NaN or Infinity floats.")
            return
        if isinstance(node, list):
            for item in node:
                _walk(item, depth + 1)
            return
        if isinstance(node, dict):
            for k, v in node.items():
                if not isinstance(k, str) or not k.strip():
                    raise ValueError(f"{field_name} object keys must be non-empty strings.")
                _walk(v, depth + 1)
            return
        raise ValueError(f"{field_name} contains non-JSON-compatible type: {type(node).__name__}.")

    _walk(value, 1)
    serialized = json.dumps(value, separators=(",", ":"), ensure_ascii=False)
    if len(serialized.encode("utf-8")) > max_bytes:
        raise ValueError(f"{field_name} exceeds maximum serialized size of {max_bytes} bytes.")
    return value


def validate_context_dict(
    value: dict[str, Any],
    *,
    field_name: str = "context",
    max_keys: int = 32,
    max_depth: int = 3,
    max_canonical_chars: int = 1024,
) -> dict[str, Any]:
    """Validate structured context object bounds and canonical key length."""
    if len(value) > max_keys:
        raise ValueError(f"{field_name} may contain at most {max_keys} top-level keys.")
    validate_json_compatible(
        value,
        field_name=field_name,
        max_depth=max_depth,
        max_bytes=4096,
        allow_none=False,
    )
    for k in value:
        if len(k) > 64:
            raise ValueError(f"{field_name} key '{k[:20]}...' exceeds 64 characters.")
    canonical = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    if len(canonical) > max_canonical_chars:
        raise ValueError(
            f"{field_name} canonical representation exceeds {max_canonical_chars} characters."
        )
    return value
