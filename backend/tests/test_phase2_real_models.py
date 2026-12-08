"""Real-model integration tests exercising cached SentenceTransformer and DeBERTa NLI.

Runs automatically when models are cached in backend/.model_cache (or fails
explicitly when RUN_REAL_MODEL_TESTS=1 and models are missing).
"""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.main import create_app
from app.models.enums import AnalysisClassification, NLILabel
from app.services.ai.model_registry import ModelRegistry, _is_model_cached


def _models_prepared() -> bool:
    settings = get_settings()
    cache_dir = Path(settings.model_cache_dir)
    return _is_model_cached(cache_dir, settings.embedding_model_id) and _is_model_cached(
        cache_dir, settings.nli_model_id
    )


pytestmark = pytest.mark.skipif(
    not _models_prepared() and os.environ.get("RUN_REAL_MODEL_TESTS") != "1",
    reason="Local AI models not prepared in backend/.model_cache",
)


def test_real_models_end_to_end_compare_and_analyze(
    db_session_factory,
) -> None:
    database_url, _engine, session_factory = db_session_factory
    base_settings = get_settings()
    settings = Settings(
        environment="test",
        database_url=database_url,
        model_cache_dir=base_settings.model_cache_dir,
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
    app.state.model_registry = ModelRegistry(settings)

    with TestClient(app) as client:
        status_res = client.get("/api/v1/ai/status")
        assert status_res.status_code == 200
        assert status_res.json()["ready"] is True

        # 1. Stateless real-model comparison: contradiction vs paraphrase
        contra = client.post(
            "/api/v1/ai/compare",
            json={
                "text_a": "Telemetry agent is enabled in production.",
                "text_b": "Telemetry agent is disabled in production.",
            },
        )
        assert contra.status_code == 200
        assert contra.json()["nli"]["forward"]["predicted_label"] == NLILabel.CONTRADICTION.value

        para = client.post(
            "/api/v1/ai/compare",
            json={
                "text_a": "Server A runs Python 3.10 in production.",
                "text_b": "In production, Server A runs Python 3.10.",
            },
        )
        assert para.status_code == 200
        assert para.json()["semantic_similarity"] > 0.7

        # 2. Full stored claim analysis with real models
        src = client.post(
            "/api/v1/sources",
            json={
                "name": "real-model-test-src",
                "source_type": "system",
                "trust_weight": 0.9,
            },
        ).json()

        m1 = client.post(
            "/api/v1/memories/ingest",
            json={
                "entity_name": "Server A",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.10",
                "statement": "Server A runs Python 3.10 in production.",
                "context": {"environment": "production"},
                "valid_from": "2026-01-01T00:00:00Z",
                "valid_to": "2026-12-31T00:00:00Z",
                "source_id": src["id"],
                "original_text": "Production inventory shows Python 3.10.",
            },
        ).json()["memory"]["id"]

        m2 = client.post(
            "/api/v1/memories/ingest",
            json={
                "entity_name": "Server A",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.9",
                "statement": "Server A runs Python 3.9 in production.",
                "context": {"environment": "production"},
                "valid_from": "2026-01-01T00:00:00Z",
                "valid_to": "2026-12-31T00:00:00Z",
                "source_id": src["id"],
                "original_text": "Unverified report claims Python 3.9.",
            },
        ).json()["memory"]["id"]

        analyze_res = client.post(f"/api/v1/memories/{m2}/analyze")
        assert analyze_res.status_code == 201, analyze_res.text
        body = analyze_res.json()
        assert body["overall_classification"] == AnalysisClassification.POTENTIAL_CONFLICT.value
        assert body["candidate_count"] == 1
        assert body["candidates"][0]["candidate_memory_id"] == m1
        assert body["incoming_status"] == "pending"
