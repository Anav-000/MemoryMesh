"""Phase 2 unit tests using injected AI test doubles and isolated SQLite DBs."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import numpy as np
import pytest
from sqlalchemy import select

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.models.analysis import ClaimAnalysis
from app.models.audit_event import AuditEvent
from app.models.embedding import MemoryEmbedding
from app.models.enums import (
    AnalysisClassification,
    ContextRelationship,
    MemoryStatus,
    NLILabel,
    StructuredComparisonOutcome,
    TemporalRelationship,
)
from app.models.memory import MemoryFact
from app.services.ai.context_service import compare_contexts
from app.services.ai.embedding_service import (
    cosine_similarity,
    deserialize_vector,
    serialize_vector,
)
from app.services.ai.model_registry import (
    EmbeddingInferenceOutput,
    ModelRegistry,
    NLIInferenceOutput,
    _extract_verified_nli_mapping,
)
from app.services.ai.nli_service import evaluate_directional_nli
from app.services.ai.structured_service import (
    compare_structured_claims,
    get_predicate_cardinality,
)
from app.services.ai.temporal_service import compare_temporal_intervals


class FakeEmbeddingBackend:
    """Deterministic lightweight embedding test double for unit tests."""

    def __init__(self, *, dim: int = 8) -> None:
        self.model_id = "test-double/minilm"
        self.model_revision = "rev-test-emb-1"
        self.dimension = dim

    def encode(self, text: str, *, max_input_chars: int) -> EmbeddingInferenceOutput:
        truncated = len(text) > max_input_chars
        bounded = text[:max_input_chars]
        lower = bounded.lower()
        vec = np.zeros(self.dimension, dtype=np.float32)
        # Deterministic semantic features for test assertions
        if "python" in lower or "server" in lower:
            vec[0] = 1.0
        if "3.10" in lower:
            vec[1] = 0.4
        if "3.12" in lower:
            vec[1] = 0.35
            vec[2] = 0.2
        if "unrelated" in lower or "coffee" in lower:
            vec[5] = 1.0
        if float(np.linalg.norm(vec)) == 0.0:
            vec[0] = 0.5
        vec = (vec / np.linalg.norm(vec)).astype(np.float32)
        return EmbeddingInferenceOutput(
            vector=vec,
            model_id=self.model_id,
            model_revision=self.model_revision,
            dimension=self.dimension,
            latency_ms=1.2,
            truncated=truncated,
            truncation_detail="truncated" if truncated else None,
        )


class FakeNLIBackend:
    """Configurable directional NLI test double."""

    def __init__(
        self,
        *,
        mode: str = "auto",
        raise_on_predict: Exception | None = None,
    ) -> None:
        self.model_id = "test-double/nli"
        self.model_revision = "rev-test-nli-1"
        self.label_mapping = {0: "contradiction", 1: "entailment", 2: "neutral"}
        self.mode = mode
        self.raise_on_predict = raise_on_predict

    def predict(
        self, premise: str, hypothesis: str, *, max_input_chars: int
    ) -> NLIInferenceOutput:
        if self.raise_on_predict is not None:
            raise self.raise_on_predict

        truncated = len(premise) > max_input_chars or len(hypothesis) > max_input_chars
        p = premise[:max_input_chars].lower()
        h = hypothesis[:max_input_chars].lower()

        if self.mode == "one_way_entailment":
            # Forward: entailment, Reverse: neutral
            label = NLILabel.ENTAILMENT if "3.10" in p and "3.10" in h and len(p) <= len(h) else NLILabel.NEUTRAL
        elif self.mode == "force_entailment":
            label = NLILabel.ENTAILMENT
        elif ("3.10" in p and "3.12" in h) or ("3.12" in p and "3.10" in h) or ("3.10" in p and "3.9" in h):
            label = NLILabel.CONTRADICTION
        elif "3.10" in p and "3.10" in h:
            label = NLILabel.ENTAILMENT
        else:
            label = NLILabel.NEUTRAL

        scores = {
            "entailment": 0.9 if label == NLILabel.ENTAILMENT else 0.05,
            "contradiction": 0.9 if label == NLILabel.CONTRADICTION else 0.05,
            "neutral": 0.9 if label == NLILabel.NEUTRAL else 0.05,
        }
        return NLIInferenceOutput(
            premise=premise[:max_input_chars],
            hypothesis=hypothesis[:max_input_chars],
            predicted_label=label,
            scores=scores,
            raw_logits={k: round(v * 2.0, 4) for k, v in scores.items()},
            label_mapping=dict(self.label_mapping),
            model_id=self.model_id,
            model_revision=self.model_revision,
            latency_ms=2.5,
            truncated=truncated,
            truncation_detail="truncated" if truncated else None,
        )


def _build_client_with_registry(
    db_session_factory,
    tmp_path: Path,
    *,
    embedding_backend=None,
    nli_backend=None,
) -> TestClient:
    database_url, _engine, session_factory = db_session_factory
    settings = Settings(
        environment="test",
        database_url=database_url,
        model_cache_dir=str(tmp_path / "empty_cache"),
        ai_offline_only=True,
    )

    def override_get_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app = create_app(settings=settings)
    app.dependency_overrides[get_db] = override_get_db
    app.state.model_registry = ModelRegistry(
        settings,
        embedding_backend=embedding_backend,
        nli_backend=nli_backend,
    )
    return TestClient(app)


def _seed_source_and_claim(
    client: TestClient,
    *,
    source_name: str,
    entity_name: str = "Server A",
    predicate: str = "python_version",
    value="3.10",
    statement: str = "Server A runs Python 3.10.",
    context: dict | None = None,
    valid_from: str = "2026-01-01T00:00:00Z",
    valid_to: str | None = None,
) -> tuple[str, str]:
    sources = client.get("/api/v1/sources").json()["items"]
    existing = next((s for s in sources if s["name"] == source_name), None)
    if existing is None:
        existing = client.post(
            "/api/v1/sources",
            json={
                "name": source_name,
                "source_type": "system",
                "trust_weight": 0.9,
            },
        ).json()

    resp = client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": entity_name,
            "entity_type": "server",
            "predicate": predicate,
            "value": value,
            "statement": statement,
            "context": context if context is not None else {"environment": "production"},
            "valid_from": valid_from,
            "valid_to": valid_to,
            "source_id": existing["id"],
            "original_text": f"Evidence: {statement}",
        },
    )
    assert resp.status_code == 201, resp.text
    return existing["id"], resp.json()["memory"]["id"]


def test_embedding_serialization_dimension_validation_and_cosine() -> None:
    v1 = np.array([1.0, 0.0, 0.0], dtype=np.float32)
    v2 = np.array([0.0, 1.0, 0.0], dtype=np.float32)
    v3 = np.array([2.0, 0.0, 0.0], dtype=np.float32)

    blob = serialize_vector(v1)
    restored = deserialize_vector(blob, 3)
    assert np.allclose(v1, restored)

    with pytest.raises(ValueError, match="byte length mismatch"):
        deserialize_vector(blob, 4)

    with pytest.raises(ValueError, match="NaN or Inf"):
        serialize_vector(np.array([np.nan, 1.0], dtype=np.float32))

    assert cosine_similarity(v1, v3) == 1.0
    assert cosine_similarity(v1, v2) == 0.0


def test_nli_label_mapping_validation() -> None:
    mapped = _extract_verified_nli_mapping({0: "CONTRADICTION", 1: "ENTAILMENT", 2: "NEUTRAL"})
    assert mapped == {0: "contradiction", 1: "entailment", 2: "neutral"}

    with pytest.raises(Exception, match="missing required labels"):
        _extract_verified_nli_mapping({0: "entailment", 1: "neutral"})


def test_mutual_entailment_requires_both_directions(tmp_path: Path) -> None:
    settings = Settings(model_cache_dir=str(tmp_path))
    backend = FakeNLIBackend(mode="one_way_entailment")
    res = evaluate_directional_nli(
        existing_statement="Server A runs Python 3.10.",
        incoming_statement="Server A runs Python 3.10 in production.",
        backend=backend,
        settings=settings,
    )
    assert res.forward.predicted_label == NLILabel.ENTAILMENT
    assert res.reverse.predicted_label == NLILabel.NEUTRAL
    assert res.mutual_entailment is False


def test_context_comparison_outcomes() -> None:
    same = compare_contexts({"environment": "production"}, {"environment": "production"})
    assert same.relationship == ContextRelationship.SAME_CONTEXT

    diff = compare_contexts({"environment": "production"}, {"environment": "testing"})
    assert diff.relationship == ContextRelationship.DIFFERENT_CONTEXT
    assert diff.conflicting_keys == ["environment"]

    partial = compare_contexts(
        {"environment": "production"}, {"environment": "production", "region": "eu"}
    )
    assert partial.relationship == ContextRelationship.PARTIALLY_OVERLAPPING

    unknown_missing = compare_contexts({}, {"environment": "production"})
    assert unknown_missing.relationship == ContextRelationship.UNKNOWN_CONTEXT


def test_temporal_interval_comparisons() -> None:
    t1 = datetime(2026, 1, 1, tzinfo=UTC)
    t2 = datetime(2026, 6, 1, tzinfo=UTC)
    t3 = datetime(2026, 11, 1, tzinfo=UTC)

    adjacent = compare_temporal_intervals(
        incoming_valid_from=t2,
        incoming_valid_to=None,
        candidate_valid_from=t1,
        candidate_valid_to=t2,
    )
    assert adjacent.relationship == TemporalRelationship.ADJACENT
    assert adjacent.valid_time_overlaps is False

    disjoint = compare_temporal_intervals(
        incoming_valid_from=t3,
        incoming_valid_to=None,
        candidate_valid_from=t1,
        candidate_valid_to=t2,
    )
    assert disjoint.relationship == TemporalRelationship.NON_OVERLAPPING

    open_transition = compare_temporal_intervals(
        incoming_valid_from=t2,
        incoming_valid_to=None,
        candidate_valid_from=t1,
        candidate_valid_to=None,
    )
    assert open_transition.relationship == TemporalRelationship.OPEN_ENDED_PROPOSED_TRANSITION

    overlap = compare_temporal_intervals(
        incoming_valid_from=t1,
        incoming_valid_to=t3,
        candidate_valid_from=t2,
        candidate_valid_to=None,
    )
    assert overlap.relationship == TemporalRelationship.OVERLAPPING


def test_structured_comparison_and_predicate_cardinality() -> None:
    assert get_predicate_cardinality("python_version") == "single_valued"
    assert get_predicate_cardinality("installed_package") == "multi_valued"
    assert get_predicate_cardinality("custom_note") == "unknown"

    def _fact(eid: str, pred: str, val) -> MemoryFact:
        return MemoryFact(
            id=str(uuid4()),
            entity_id=eid,
            normalized_predicate=pred,
            value_json=val,
            statement="s",
            context_json={},
            canonical_context_key="{}",
            valid_from=datetime.now(UTC),
            recorded_from=datetime.now(UTC),
        )

    assert (
        compare_structured_claims(
            _fact("e1", "python_version", "3.12"),
            _fact("e1", "python_version", "3.10"),
        ).outcome
        == StructuredComparisonOutcome.UNEQUAL_SINGLE_VALUED
    )
    assert (
        compare_structured_claims(
            _fact("e1", "installed_package", "uvicorn"),
            _fact("e1", "installed_package", "fastapi"),
        ).outcome
        == StructuredComparisonOutcome.UNEQUAL_MULTI_VALUED
    )


def test_analyze_persists_embeddings_audit_and_preserves_pending_lifecycle(
    db_session_factory, tmp_path: Path
) -> None:
    with _build_client_with_registry(
        db_session_factory,
        tmp_path,
        embedding_backend=FakeEmbeddingBackend(),
        nli_backend=FakeNLIBackend(),
    ) as client:
        _, m1 = _seed_source_and_claim(
            client,
            source_name="s1",
            value="3.10",
            statement="Server A runs Python 3.10.",
            valid_from="2026-01-01T00:00:00Z",
            valid_to="2026-12-31T00:00:00Z",
        )
        _, m2 = _seed_source_and_claim(
            client,
            source_name="s1",
            value="3.9",
            statement="Server A runs Python 3.9.",
            valid_from="2026-01-01T00:00:00Z",
            valid_to="2026-12-31T00:00:00Z",
        )

        resp = client.post(f"/api/v1/memories/{m2}/analyze")
        assert resp.status_code == 201, resp.text
        data = resp.json()

        assert data["overall_classification"] == AnalysisClassification.POTENTIAL_CONFLICT.value
        assert data["candidate_count"] == 1
        assert data["candidates"][0]["candidate_memory_id"] == m1
        assert data["candidates"][0]["structured_comparison"]["outcome"] == "unequal_single_valued"
        assert data["incoming_status"] == "pending"

        # Verify incoming & candidate remain pending with null confidence
        m2_after = client.get(f"/api/v1/memories/{m2}").json()
        assert m2_after["status"] == "pending"
        assert m2_after["confidence_score"] is None
        assert m2_after["valid_to"] == "2026-12-31T00:00:00Z"

        # Verify analysis retrieval and history endpoints
        by_id = client.get(f"/api/v1/analyses/{data['id']}")
        assert by_id.status_code == 200
        assert by_id.json()["id"] == data["id"]

        history = client.get(f"/api/v1/memories/{m2}/analyses")
        assert history.status_code == 200
        assert history.json()["total"] == 1

    # Verify DB rows directly (embeddings + analysis + claim_analyzed audit event)
    _, _, session_factory = db_session_factory
    with session_factory() as db:
        assert len(db.scalars(select(MemoryEmbedding)).all()) == 2
        assert len(db.scalars(select(ClaimAnalysis)).all()) == 1
        events = db.scalars(
            select(AuditEvent).where(AuditEvent.event_type == "claim_analyzed")
        ).all()
        assert len(events) == 1


def test_exact_candidate_inclusion_even_with_low_similarity_and_distinct_entity_isolation(
    db_session_factory, tmp_path: Path
) -> None:
    class LowSimEmbeddingBackend(FakeEmbeddingBackend):
        def encode(self, text: str, *, max_input_chars: int) -> EmbeddingInferenceOutput:
            vec = np.zeros(self.dimension, dtype=np.float32)
            # Orthogonal vectors between 3.10 and 3.12 so cosine similarity == 0.0
            if "3.10" in text:
                vec[0] = 1.0
            elif "3.12" in text:
                vec[1] = 1.0
            else:
                vec[2] = 1.0
            return EmbeddingInferenceOutput(
                vector=vec,
                model_id=self.model_id,
                model_revision=self.model_revision,
                dimension=self.dimension,
                latency_ms=1.0,
                truncated=False,
            )

    with _build_client_with_registry(
        db_session_factory,
        tmp_path,
        embedding_backend=LowSimEmbeddingBackend(),
        nli_backend=FakeNLIBackend(),
    ) as client:
        _, m1 = _seed_source_and_claim(
            client,
            source_name="s1",
            entity_name="Server A",
            value="3.10",
            statement="Server A runs Python 3.10.",
        )
        # Different entity should NOT trigger single-valued conflict
        _seed_source_and_claim(
            client,
            source_name="s1",
            entity_name="Server B",
            value="3.11",
            statement="Server B runs Python 3.11.",
        )
        _, m3 = _seed_source_and_claim(
            client,
            source_name="s1",
            entity_name="Server A",
            value="3.12",
            statement="Server A runs Python 3.12.",
            valid_from="2026-06-01T00:00:00Z",
        )

        res = client.post(f"/api/v1/memories/{m3}/analyze").json()
        cand_ids = [c["candidate_memory_id"] for c in res["candidates"]]
        assert m1 in cand_ids
        cand1 = next(c for c in res["candidates"] if c["candidate_memory_id"] == m1)
        assert cand1["semantic_similarity"] == 0.0
        assert "exact_entity_predicate_match" in cand1["selection_reasons"]
        assert cand1["classification"] == AnalysisClassification.POTENTIAL_TEMPORAL_UPDATE.value


def test_no_candidate_model_unavailable_and_inference_failure(
    db_session_factory, tmp_path: Path
) -> None:
    # 1. No candidate result
    with _build_client_with_registry(
        db_session_factory,
        tmp_path,
        embedding_backend=FakeEmbeddingBackend(),
        nli_backend=FakeNLIBackend(),
    ) as client:
        _, m1 = _seed_source_and_claim(
            client,
            source_name="s1",
            entity_name="Isolated Host",
            statement="Isolated Host uses Debian.",
        )
        res = client.post(f"/api/v1/memories/{m1}/analyze")
        assert res.status_code == 201
        assert res.json()["overall_classification"] == AnalysisClassification.NO_EXISTING_CANDIDATE.value
        assert res.json()["candidate_count"] == 0

    # 2. Model unavailable returns HTTP 503 and status.ready == False
    with _build_client_with_registry(
        db_session_factory,
        tmp_path,
        embedding_backend=None,
        nli_backend=None,
    ) as unavail_client:
        status_resp = unavail_client.get("/api/v1/ai/status")
        assert status_resp.status_code == 200
        assert status_resp.json()["ready"] is False

        analyze_resp = unavail_client.post(f"/api/v1/memories/{m1}/analyze")
        assert analyze_resp.status_code == 503
        assert analyze_resp.json()["error"]["code"] == "ai_model_unavailable"

        compare_resp = unavail_client.post(
            "/api/v1/ai/compare",
            json={"text_a": "Hello", "text_b": "World"},
        )
        assert compare_resp.status_code == 503

    # 3. Inference failure returns structured 500 without leaking fake labels
    with _build_client_with_registry(
        db_session_factory,
        tmp_path,
        embedding_backend=FakeEmbeddingBackend(),
        nli_backend=FakeNLIBackend(raise_on_predict=RuntimeError("inference boom")),
    ) as fail_client:
        _, m2 = _seed_source_and_claim(
            client=fail_client,
            source_name="s1",
            entity_name="Isolated Host",
            statement="Isolated Host uses Ubuntu.",
        )
        err_resp = fail_client.post(f"/api/v1/memories/{m2}/analyze")
        assert err_resp.status_code == 500
        assert err_resp.json()["error"]["code"] == "ai_inference_failed"
