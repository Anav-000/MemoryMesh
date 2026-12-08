"""Phase 5 backend tests for aggregated Overview, Audit filter, and Scenario Arena endpoints."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.services.ai.model_registry import ModelRegistry
from tests.test_phase3_reconciliation import (
    Phase3FakeEmbeddingBackend,
    Phase3FakeNLIBackend,
)


def _build_client(db_session_factory, tmp_path: Path) -> TestClient:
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
    app.state.settings = settings
    app.state.model_registry = ModelRegistry(
        settings,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    return TestClient(app)


def test_overview_distinguishes_logical_groups_from_stored_versions_and_filters_audit(
    db_session_factory, tmp_path: Path
) -> None:
    with _build_client(db_session_factory, tmp_path) as client:
        src = client.post(
            "/api/v1/sources",
            json={"name": "p5-src", "source_type": "system", "trust_weight": 0.90},
        ).json()

        # Ingest, analyze, preview, and admit one memory (creates v1 pending closed + v2 active open = 2 rows, 1 group)
        ing = client.post(
            "/api/v1/memories/ingest",
            headers={"X-Request-ID": "req-p5-ingest-1"},
            json={
                "entity_name": "User Prod DB",
                "entity_type": "database",
                "predicate": "database_engine",
                "value": "postgres16",
                "statement": "User Prod DB runs postgres16.",
                "context": {"environment": "production"},
                "valid_from": "2026-01-01T00:00:00Z",
                "source_id": src["id"],
                "original_text": "DB engine is postgres16.",
                "source_ref": "db-1",
                "source_event_at": "2026-01-01T00:00:00Z",
            },
        ).json()["memory"]
        an = client.post(f"/api/v1/memories/{ing['id']}/analyze").json()
        prev = client.post(
            f"/api/v1/memories/{ing['id']}/reconcile/preview",
            json={"analysis_id": an["id"]},
        ).json()
        client.post(f"/api/v1/decisions/{prev['id']}/apply")

        ov = client.get("/api/v1/overview").json()
        assert ov["logical_memory_groups"] == 1
        assert ov["stored_version_records"] == 2
        assert ov["current_open_records"] == 1
        assert ov["lifecycle_distribution"]["active"] == 1
        assert ov["lifecycle_distribution"]["pending"] == 0
        assert ov["total_decisions"] == 1
        assert len(ov["recent_decisions"]) == 1
        assert len(ov["recent_audit_events"]) >= 1

        # Audit filtering by request_id
        aud = client.get("/api/v1/audit/events?request_id=req-p5-ingest-1").json()
        assert aud["total"] >= 1
        assert all(item["request_id"] == "req-p5-ingest-1" for item in aud["items"])


def test_scenario_catalog_isolated_initialization_and_repeated_run_safety(
    db_session_factory, tmp_path: Path
) -> None:
    with _build_client(db_session_factory, tmp_path) as client:
        cat_res = client.get("/api/v1/scenarios")
        assert cat_res.status_code == 200
        ids = {s["scenario_id"] for s in cat_res.json()["items"]}
        assert {
            "A_replace",
            "B_reject",
            "C_coexist",
            "D_merge",
            "E_modify",
            "F_dispute",
            "G_needs_review",
            "H_historical",
            "I_dependency_cascade",
        }.issubset(ids)

        assert client.post("/api/v1/scenarios/nonexistent_scenario/initialize").status_code == 404

        # Seed an unrelated user memory that scenarios must NEVER mutate
        src = client.post(
            "/api/v1/sources",
            json={"name": "user-keep-src", "source_type": "system", "trust_weight": 0.90},
        ).json()
        user_mem = client.post(
            "/api/v1/memories/ingest",
            json={
                "entity_name": "Unrelated Finance Ledger",
                "entity_type": "service",
                "predicate": "status",
                "value": "healthy",
                "statement": "Unrelated Finance Ledger status is healthy.",
                "context": {"environment": "production"},
                "valid_from": "2026-01-01T00:00:00Z",
                "source_id": src["id"],
                "original_text": "Finance ledger is healthy.",
            },
        ).json()["memory"]

        # Initialize Scenario I twice -> distinct run tags & isolated entities
        run1 = client.post("/api/v1/scenarios/I_dependency_cascade/initialize")
        assert run1.status_code == 201, run1.text
        d1 = run1.json()
        assert len(d1["baseline_memories"]) == 1
        assert len(d1["dependent_memories"]) == 3

        run2 = client.post("/api/v1/scenarios/I_dependency_cascade/initialize")
        assert run2.status_code == 201
        d2 = run2.json()
        assert d1["run_tag"] != d2["run_tag"]
        assert d1["challenger_claim"]["entity_name"] != d2["challenger_claim"]["entity_name"]

        # Execute full real pipeline on run1's challenger_claim -> replace + 2 direct + 1 transitive impact
        ingest_payload = {
            k: v for k, v in d1["challenger_claim"].items() if k != "natural_language_example"
        }
        ing = client.post(
            "/api/v1/memories/ingest",
            headers={"Idempotency-Key": f"arena-exec-{uuid4()}"},
            json=ingest_payload,
        )
        assert ing.status_code == 201, ing.text
        m_id = ing.json()["memory"]["id"]
        an = client.post(f"/api/v1/memories/{m_id}/analyze").json()
        prev = client.post(
            f"/api/v1/memories/{m_id}/reconcile/preview",
            json={"analysis_id": an["id"]},
        ).json()
        assert prev["decision_type"] == "replace"
        assert prev["proposed_changes"]["impact_preview"]["directly_affected_count"] == 2
        assert prev["proposed_changes"]["impact_preview"]["transitively_affected_count"] == 1
        app = client.post(f"/api/v1/decisions/{prev['id']}/apply").json()
        assert app["decision"]["applied_result"]["total_affected_count"] == 3

        # Confirm run2's isolated baseline and unrelated user memory stayed completely untouched!
        run2_base = client.get(f"/api/v1/memories/{d2['baseline_memories'][0]['id']}/versions").json()["versions"][-1]["memory"]
        assert run2_base["status"] == "active"
        assert run2_base["value"] == "3.10"

        user_latest = client.get(f"/api/v1/memories/{user_mem['id']}/versions").json()["versions"][-1]["memory"]
        assert user_latest["status"] == "pending"
        assert user_latest["value"] == "healthy"
