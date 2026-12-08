"""Real-model integration test linking Phase 2 ML analysis, Phase 3 reconciliation, and Phase 4 impact."""

from __future__ import annotations

import os
from pathlib import Path
from uuid import uuid4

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


def test_real_models_phase4_dependency_propagation_and_revalidation(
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
            json={"name": "real-p4-prod", "source_type": "system", "trust_weight": 0.92},
        ).json()
        deploy = client.post(
            "/api/v1/sources",
            json={"name": "real-p4-deploy", "source_type": "document", "trust_weight": 0.85},
        ).json()

        def establish(entity: str, etype: str, pred: str, val: object, stmt: str) -> str:
            mem = client.post(
                "/api/v1/memories/ingest",
                headers={"Idempotency-Key": f"real-p4-{uuid4()}"},
                json={
                    "entity_name": entity,
                    "entity_type": etype,
                    "predicate": pred,
                    "value": val,
                    "statement": stmt,
                    "context": {"environment": "production"},
                    "valid_from": "2026-01-01T00:00:00Z",
                    "source_id": prod["id"],
                    "original_text": stmt,
                    "source_ref": "real-p4",
                    "source_event_at": "2026-01-01T00:30:00Z",
                },
            ).json()["memory"]
            an = client.post(f"/api/v1/memories/{mem['id']}/analyze").json()
            prev = client.post(
                f"/api/v1/memories/{mem['id']}/reconcile/preview",
                json={"analysis_id": an["id"]},
            ).json()
            app_res = client.post(f"/api/v1/decisions/{prev['id']}/apply")
            assert app_res.status_code == 200, app_res.text
            return app_res.json()["decision"]["applied_result"]["incoming_new_version_id"]

        py310 = establish(
            "Server Real P4",
            "server",
            "python_version",
            "3.10",
            "Server Real P4 runs Python 3.10 in production.",
        )
        compat = establish(
            "Core Compat P4",
            "assessment",
            "runtime_compatibility",
            "verified_310",
            "Core Compat P4 compatibility verified for Python 3.10.",
        )
        readiness = establish(
            "Service Readiness P4",
            "assessment",
            "status",
            "ready",
            "Service Readiness P4 cleared via Core Compat P4.",
        )
        assert (
            client.post(
                "/api/v1/dependencies",
                json={"dependent_memory_id": compat, "prerequisite_memory_id": py310},
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/dependencies",
                json={"dependent_memory_id": readiness, "prerequisite_memory_id": compat},
            ).status_code
            == 201
        )

        # Ingest upgrade to Python 3.12 and analyze with REAL MiniLM + DeBERTa models
        inc_312 = client.post(
            "/api/v1/memories/ingest",
            json={
                "entity_name": "Server Real P4",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.12",
                "statement": "Server Real P4 upgraded to Python 3.12 in production.",
                "context": {"environment": "production"},
                "valid_from": "2026-11-20T00:00:00Z",
                "source_id": deploy["id"],
                "original_text": "Deployment runbook confirms Server Real P4 upgraded to Python 3.12.",
                "source_ref": "real-p4-upg",
                "source_event_at": "2026-11-20T09:00:00Z",
            },
        ).json()["memory"]
        an_312 = client.post(f"/api/v1/memories/{inc_312['id']}/analyze").json()
        prev_312 = client.post(
            f"/api/v1/memories/{inc_312['id']}/reconcile/preview",
            json={"analysis_id": an_312["id"]},
        ).json()
        assert prev_312["decision_type"] == "replace"
        assert prev_312["proposed_changes"]["impact_preview"]["directly_affected_count"] == 1
        assert prev_312["proposed_changes"]["impact_preview"]["transitively_affected_count"] == 1

        applied = client.post(f"/api/v1/decisions/{prev_312['id']}/apply").json()
        assert applied["decision"]["applied_result"]["total_affected_count"] == 2

        # Graph & retrieval checks
        graph = client.get("/api/v1/graph?include_sources=true").json()
        assert graph["node_count"] >= 6
        assert graph["persisted_edge_count"] >= 3

        ret = client.post(
            "/api/v1/memories/retrieve",
            json={
                "query_text": "Service Readiness P4 status",
                "entity_name": "Service Readiness P4",
                "context": {"environment": "production"},
            },
        ).json()
        assert len(ret["items"]) == 0
        assert ret["excluded_counts"]["needs_review"] >= 1
