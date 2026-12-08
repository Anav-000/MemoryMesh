"""Real-model integration test exercising Phase 3 reconciliation and temporal retrieval."""

from __future__ import annotations

import os
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings, get_settings
from app.db.session import get_db
from app.main import create_app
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


def test_real_models_phase3_replace_reject_coexist_and_time_machine(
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
        prod = client.post(
            "/api/v1/sources",
            json={
                "name": "real-prod-inv",
                "source_type": "system",
                "trust_weight": 0.92,
            },
        ).json()
        deploy = client.post(
            "/api/v1/sources",
            json={
                "name": "real-deploy-rb",
                "source_type": "document",
                "trust_weight": 0.80,
            },
        ).json()
        rumor = client.post(
            "/api/v1/sources",
            json={
                "name": "real-chat-rumor",
                "source_type": "human",
                "trust_weight": 0.35,
            },
        ).json()

        def flow(payload: dict) -> dict:
            mem_res = client.post("/api/v1/memories/ingest", json=payload)
            assert mem_res.status_code in (200, 201), mem_res.text
            mem = mem_res.json()["memory"]
            an = client.post(f"/api/v1/memories/{mem['id']}/analyze").json()
            prev = client.post(
                f"/api/v1/memories/{mem['id']}/reconcile/preview",
                json={"analysis_id": an["id"]},
            ).json()
            app_res = client.post(f"/api/v1/decisions/{prev['id']}/apply")
            assert app_res.status_code == 200, app_res.text
            return app_res.json()["decision"]

        d1 = flow(
            {
                "entity_name": "Server Real",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.10",
                "statement": "Server Real runs Python 3.10 in production.",
                "context": {"environment": "production"},
                "valid_from": "2026-01-01T00:00:00Z",
                "source_id": prod["id"],
                "original_text": "Production inventory states Server Real runs Python 3.10.",
                "source_ref": "real-1",
                "source_event_at": "2026-01-01T01:00:00Z",
            }
        )
        assert d1["decision_type"] == "admit"

        d2 = flow(
            {
                "entity_name": "Server Real",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.12",
                "statement": "Server Real upgraded to Python 3.12 in production.",
                "context": {"environment": "production"},
                "valid_from": "2026-11-20T00:00:00Z",
                "source_id": deploy["id"],
                "original_text": "Runbook confirms Server Real upgraded to Python 3.12.",
                "source_ref": "real-2",
                "source_event_at": "2026-11-20T09:00:00Z",
            }
        )
        assert d2["decision_type"] == "replace"

        d3 = flow(
            {
                "entity_name": "Server Real",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.9",
                "statement": "Server Real runs Python 3.9 in production.",
                "context": {"environment": "production"},
                "valid_from": "2026-11-25T00:00:00Z",
                "source_id": rumor["id"],
                "original_text": "Chat message claims Python 3.9.",
            }
        )
        assert d3["decision_type"] == "reject"

        d4 = flow(
            {
                "entity_name": "Server Real",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.11",
                "statement": "Server Real runs Python 3.11 in staging.",
                "context": {"environment": "staging"},
                "valid_from": "2026-11-22T00:00:00Z",
                "source_id": deploy["id"],
                "original_text": "Staging hosts Python 3.11.",
                "source_ref": "real-4",
                "source_event_at": "2026-11-22T10:00:00Z",
            }
        )
        assert d4["decision_type"] == "coexist"

        # Real semantic retrieval
        ret = client.post(
            "/api/v1/memories/retrieve",
            json={
                "query_text": "What Python version does Server Real use in production?",
                "entity_name": "Server Real",
                "context": {"environment": "production"},
            },
        )
        assert ret.status_code == 200
        body = ret.json()
        assert body["retrieval_mode"] == "semantic_and_structured"
        assert body["items"][0]["memory"]["value"] == "3.12"
