"""Persistent semantic embedding generation, serialization, and cosine similarity."""

from __future__ import annotations

from datetime import UTC, datetime
import json

import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.canonical import compute_text_sha256
from app.core.config import Settings
from app.models.embedding import MemoryEmbedding
from app.models.memory import MemoryFact
from app.services.ai.model_registry import EmbeddingBackend


def format_canonical_claim_text(memory: MemoryFact) -> str:
    """Build canonical semantic claim string from structured claim fields.

    Uses canonical entity, predicate, statement, and value while intentionally
    excluding arbitrary source instructions or environmental context so
    cross-context semantic similarity remains discoverable.
    """
    entity_name = memory.entity.canonical_name if memory.entity else memory.entity_id
    entity_type = memory.entity.entity_type if memory.entity else "unknown"
    serialized_val = json.dumps(
        memory.value_json, sort_keys=True, separators=(",", ":"), ensure_ascii=False
    )
    return (
        f"{entity_name} ({entity_type}) | {memory.normalized_predicate}: "
        f"{memory.statement} | value={serialized_val}"
    )


def serialize_vector(vector: np.ndarray) -> bytes:
    """Serialize a 1-D finite float32 vector to raw bytes."""
    arr = np.asarray(vector, dtype=np.float32)
    if arr.ndim != 1 or arr.size == 0:
        raise ValueError("Embedding vector must be a non-empty 1-D array.")
    if not np.all(np.isfinite(arr)):
        raise ValueError("Embedding vector contains NaN or Inf values.")
    return arr.tobytes()


def deserialize_vector(blob: bytes, expected_dim: int) -> np.ndarray:
    """Deserialize and validate a stored float32 embedding vector."""
    if expected_dim <= 0:
        raise ValueError("expected_dim must be positive.")
    expected_bytes = expected_dim * 4
    if len(blob) != expected_bytes:
        raise ValueError(
            f"Embedding byte length mismatch: got {len(blob)}, expected {expected_bytes}."
        )
    arr = np.frombuffer(blob, dtype=np.float32).copy()
    if not np.all(np.isfinite(arr)):
        raise ValueError("Deserialized embedding vector contains NaN or Inf.")
    return arr


def cosine_similarity(vec_a: np.ndarray, vec_b: np.ndarray) -> float:
    """Compute exact cosine similarity: dot(A, B) / (norm(A) * norm(B))."""
    if vec_a.shape != vec_b.shape:
        raise ValueError(
            f"Cannot compute cosine similarity across mismatched dimensions: "
            f"{vec_a.shape} vs {vec_b.shape}."
        )
    norm_a = float(np.linalg.norm(vec_a))
    norm_b = float(np.linalg.norm(vec_b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    score = float(np.dot(vec_a, vec_b) / (norm_a * norm_b))
    return max(-1.0, min(1.0, round(score, 6)))


def get_valid_stored_embedding(
    db: Session,
    memory: MemoryFact,
    *,
    model_id: str,
    model_revision: str,
) -> tuple[MemoryEmbedding, np.ndarray] | None:
    """Fetch a stored embedding if and only if model, revision, and input hash match."""
    canonical_text = format_canonical_claim_text(memory)
    expected_hash = compute_text_sha256(canonical_text)

    stored = db.scalar(
        select(MemoryEmbedding).where(
            MemoryEmbedding.memory_id == memory.id,
            MemoryEmbedding.model_id == model_id,
            MemoryEmbedding.model_revision == model_revision,
        )
    )
    if stored is None:
        return None
    if stored.input_content_hash != expected_hash:
        return None
    vec = deserialize_vector(stored.vector_blob, stored.vector_dim)
    return stored, vec


def generate_embedding_payload(
    memory: MemoryFact,
    backend: EmbeddingBackend,
    settings: Settings,
) -> dict[str, object]:
    """Run embedding inference without holding a database write lock."""
    canonical_text = format_canonical_claim_text(memory)
    content_hash = compute_text_sha256(canonical_text)
    result = backend.encode(
        canonical_text, max_input_chars=settings.ai_max_input_chars
    )
    return {
        "memory_id": memory.id,
        "model_id": result.model_id,
        "model_revision": result.model_revision,
        "vector_dim": result.dimension,
        "vector": result.vector,
        "vector_blob": serialize_vector(result.vector),
        "input_text": canonical_text,
        "input_content_hash": content_hash,
        "latency_ms": result.latency_ms,
        "truncated": result.truncated,
        "truncation_detail": result.truncation_detail,
    }


def upsert_memory_embedding(db: Session, payload: dict[str, object]) -> MemoryEmbedding:
    """Persist or refresh a MemoryEmbedding row inside an active session."""
    memory_id = str(payload["memory_id"])
    model_id = str(payload["model_id"])
    model_revision = str(payload["model_revision"])

    existing = db.scalar(
        select(MemoryEmbedding).where(
            MemoryEmbedding.memory_id == memory_id,
            MemoryEmbedding.model_id == model_id,
            MemoryEmbedding.model_revision == model_revision,
        )
    )
    now = datetime.now(UTC)
    if existing is not None:
        existing.vector_dim = int(payload["vector_dim"])  # type: ignore[arg-type]
        existing.vector_blob = bytes(payload["vector_blob"])  # type: ignore[arg-type]
        existing.input_text = str(payload["input_text"])
        existing.input_content_hash = str(payload["input_content_hash"])
        existing.created_at = now
        return existing

    record = MemoryEmbedding(
        memory_id=memory_id,
        model_id=model_id,
        model_revision=model_revision,
        vector_dim=int(payload["vector_dim"]),  # type: ignore[arg-type]
        vector_blob=bytes(payload["vector_blob"]),  # type: ignore[arg-type]
        input_text=str(payload["input_text"]),
        input_content_hash=str(payload["input_content_hash"]),
        created_at=now,
    )
    db.add(record)
    return record
