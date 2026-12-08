"""Phase 4 comprehensive unit and API tests for graph, dependencies, and impact analysis."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import func, select

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.models.enums import MemoryStatus, RelationshipType
from app.models.impact import ImpactReport
from app.models.relationship import MemoryRelationship
from app.services.ai.model_registry import ModelRegistry
from app.services.reconciliation.service import apply_reconciliation_decision
from tests.test_phase3_reconciliation import (
    Phase3FakeEmbeddingBackend,
    Phase3FakeNLIBackend,
)


def _build_client(
    db_session_factory,
    tmp_path: Path,
    *,
    impact_max_depth: int = 8,
    impact_max_nodes: int = 200,
) -> tuple[TestClient, object, Settings]:
    database_url, _engine, session_factory = db_session_factory
    settings = Settings(
        environment="test",
        database_url=database_url,
        model_cache_dir=str(tmp_path / "empty_cache"),
        ai_offline_only=True,
        impact_max_depth=impact_max_depth,
        impact_max_nodes=impact_max_nodes,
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
    return TestClient(app), session_factory, settings


def _create_source(
    client: TestClient, *, name: str, trust_weight: float = 0.90, stype: str = "system"
) -> dict:
    res = client.post(
        "/api/v1/sources",
        json={"name": name, "source_type": stype, "trust_weight": trust_weight},
    )
    assert res.status_code in (200, 201), res.text
    return res.json()


def _establish_active_memory(
    client: TestClient,
    *,
    source_id: str,
    entity_name: str,
    predicate: str,
    value: object,
    statement: str,
    valid_from: str = "2026-01-01T00:00:00Z",
    entity_type: str = "server",
) -> str:
    ing = client.post(
        "/api/v1/memories/ingest",
        headers={"Idempotency-Key": f"p4-{uuid4()}"},
        json={
            "entity_name": entity_name,
            "entity_type": entity_type,
            "predicate": predicate,
            "value": value,
            "statement": statement,
            "context": {"environment": "production"},
            "valid_from": valid_from,
            "source_id": source_id,
            "original_text": statement,
            "source_ref": "p4-test",
            "source_event_at": valid_from,
        },
    ).json()["memory"]
    an = client.post(f"/api/v1/memories/{ing['id']}/analyze").json()
    prev = client.post(
        f"/api/v1/memories/{ing['id']}/reconcile/preview",
        json={"analysis_id": an["id"]},
    ).json()
    app = client.post(f"/api/v1/decisions/{prev['id']}/apply")
    assert app.status_code == 200, app.text
    return app.json()["decision"]["applied_result"]["incoming_new_version_id"]


def test_graph_generation_filtering_neighborhood_and_no_dangling_edges(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(db_session_factory, tmp_path)
    with client:
        src = _create_source(client, name="g-src")
        b_id = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Host Graph A",
            predicate="python_version",
            value="3.10",
            statement="Host Graph A runs Python 3.10.",
        )
        a_id = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Policy Graph",
            entity_type="policy",
            predicate="status",
            value="approved",
            statement="Policy Graph approved for Python 3.10.",
        )
        dep = client.post(
            "/api/v1/dependencies",
            json={
                "dependent_memory_id": a_id,
                "prerequisite_memory_id": b_id,
                "rationale": "Policy depends on runtime.",
            },
        )
        assert dep.status_code == 201, dep.text

        g = client.get("/api/v1/graph").json()
        node_ids = {n["id"] for n in g["nodes"]}
        assert g["node_count"] == len(g["nodes"])
        assert g["persisted_edge_count"] >= 1
        assert g["derived_edge_count"] >= 2
        # Zero dangling edges invariant
        for e in g["edges"]:
            assert e["source"] in node_ids
            assert e["target"] in node_ids

        # Filter by relationship_type=depends_on preserves deterministic persisted edges
        g_dep = client.get("/api/v1/graph?relationship_type=depends_on&include_sources=false").json()
        assert g_dep["persisted_edge_count"] == 1
        assert g_dep["derived_edge_count"] == 0
        assert all(e["edge_type"] == "depends_on" for e in g_dep["edges"])

        # Filter by entity_id & neighborhood
        ent_id = client.get("/api/v1/entities").json()["items"][0]["id"]
        g_ent = client.get(f"/api/v1/graph?entity_id={ent_id}").json()
        assert g_ent["node_count"] >= 1

        nb = client.get(f"/api/v1/graph/memories/{b_id}?depth=1").json()
        assert nb["node_count"] >= 2
        assert client.get(f"/api/v1/graph/memories/{uuid4()}").status_code == 404


def test_dependency_validation_self_duplicate_cycle_and_missing_refs(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(db_session_factory, tmp_path)
    with client:
        src = _create_source(client, name="val-src")
        a = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Node A",
            predicate="status",
            value="ok",
            statement="Node A status ok.",
        )
        b = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Node B",
            predicate="status",
            value="ok",
            statement="Node B status ok.",
        )

        # Missing memory -> 404
        assert (
            client.post(
                "/api/v1/dependencies",
                json={"dependent_memory_id": str(uuid4()), "prerequisite_memory_id": b},
            ).status_code
            == 404
        )
        # Self dependency -> 400
        self_res = client.post(
            "/api/v1/dependencies",
            json={"dependent_memory_id": a, "prerequisite_memory_id": a},
        )
        assert self_res.status_code == 400
        assert self_res.json()["error"]["code"] == "self_dependency_rejected"

        # Valid registration
        assert (
            client.post(
                "/api/v1/dependencies",
                json={"dependent_memory_id": a, "prerequisite_memory_id": b},
            ).status_code
            == 201
        )
        # Duplicate -> 409
        dup_res = client.post(
            "/api/v1/dependencies",
            json={"dependent_memory_id": a, "prerequisite_memory_id": b},
        )
        assert dup_res.status_code == 409
        assert dup_res.json()["error"]["code"] == "duplicate_dependency"

        # Reverse edge would form cycle B -> A -> B -> 409
        cyc_res = client.post(
            "/api/v1/dependencies",
            json={"dependent_memory_id": b, "prerequisite_memory_id": a},
        )
        assert cyc_res.status_code == 409
        assert cyc_res.json()["error"]["code"] == "dependency_cycle_rejected"


def test_direct_transitive_diamond_cycle_safe_and_limit_truncation(
    db_session_factory, tmp_path: Path
) -> None:
    # Seed chain B -> (A, E) -> C -> D + unrelated U
    client, session_factory, _settings = _build_client(db_session_factory, tmp_path)
    with client:
        src = _create_source(client, name="trav-src", trust_weight=0.92)
        b = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Base B",
            predicate="python_version",
            value="3.10",
            statement="Base B Python 3.10.",
        )
        a = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Dep A",
            predicate="status",
            value="ready",
            statement="Dep A ready.",
        )
        e = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Dep E",
            predicate="status",
            value="ready",
            statement="Dep E ready.",
        )
        c = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Dep C",
            predicate="status",
            value="ready",
            statement="Dep C ready.",
        )
        d = _establish_active_memory(
            client,
            source_id=src["id"],
            entity_name="Dep D",
            predicate="status",
            value="ready",
            statement="Dep D ready.",
        )

        # Diamond + 3-hop chain: A,E depend on B; C depends on BOTH A and E; D depends on C
        for dep_id, pre_id in [(a, b), (e, b), (c, a), (c, e), (d, c)]:
            assert (
                client.post(
                    "/api/v1/dependencies",
                    json={"dependent_memory_id": dep_id, "prerequisite_memory_id": pre_id},
                ).status_code
                == 201
            )

        # Preview hypothetical impact from B: A(d=1), E(d=1), C(d=2 deduplicated), D(d=3)
        prev = client.post("/api/v1/impact/preview", json={"memory_id": b}).json()
        assert prev["directly_affected_count"] == 2
        assert prev["transitively_affected_count"] == 2
        assert prev["total_affected_count"] == 4
        depths = {i["entity_name"]: i["impact_depth"] for i in prev["affected_items"]}
        assert depths == {"Dep A": 1, "Dep E": 1, "Dep C": 2, "Dep D": 3}

        # Depth limit 2 truncates D cleanly
        trunc_d = client.post(
            "/api/v1/impact/preview", json={"memory_id": b, "max_depth": 2}
        ).json()
        assert trunc_d["truncated"] is True
        assert trunc_d["total_affected_count"] == 3

        # Node limit 2 truncates cleanly
        trunc_n = client.post(
            "/api/v1/impact/preview", json={"memory_id": b, "max_nodes": 2}
        ).json()
        assert trunc_n["truncated"] is True
        assert trunc_n["total_affected_count"] == 2

        # Directly insert a cycle edge in DB (`B depends_on D`) and confirm traversal stays finite & reports cycle
        with session_factory() as db:
            b_obj = db.get(
                __import__("app.models.memory", fromlist=["MemoryFact"]).MemoryFact, b
            )
            d_obj = db.get(
                __import__("app.models.memory", fromlist=["MemoryFact"]).MemoryFact, d
            )
            assert b_obj is not None and d_obj is not None
            db.add(
                MemoryRelationship(
                    from_memory_id=b,
                    to_memory_id=d,
                    relationship_type=RelationshipType.DEPENDS_ON.value,
                    from_version_group_id=b_obj.version_group_id,
                    to_version_group_id=d_obj.version_group_id,
                    created_at=datetime.now(UTC),
                    metadata_json={"synthetic_cycle_test": True},
                )
            )
            db.commit()

        cyc_prev = client.post("/api/v1/impact/preview", json={"memory_id": b}).json()
        assert cyc_prev["total_affected_count"] == 4


def test_reconciliation_propagation_idempotency_rollback_stale_and_revalidation(
    db_session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, session_factory, settings = _build_client(db_session_factory, tmp_path)
    with client:
        prod = _create_source(client, name="p4-prod", trust_weight=0.92)
        rb = _create_source(client, name="p4-rb", trust_weight=0.85, stype="document")
        rumor = _create_source(client, name="p4-rumor", trust_weight=0.35, stype="human")

        py310 = _establish_active_memory(
            client,
            source_id=prod["id"],
            entity_name="Server P4",
            predicate="python_version",
            value="3.10",
            statement="Server P4 runs Python 3.10 in production.",
        )
        policy = _establish_active_memory(
            client,
            source_id=rb["id"],
            entity_name="Policy P4",
            entity_type="policy",
            predicate="status",
            value="approved",
            statement="Policy P4 depends on Server P4 Python 3.10.",
        )
        unrelated = _establish_active_memory(
            client,
            source_id=prod["id"],
            entity_name="Server Unrelated",
            predicate="os_release",
            value="Ubuntu 24.04",
            statement="Server Unrelated runs Ubuntu 24.04.",
        )
        client.post(
            "/api/v1/dependencies",
            json={"dependent_memory_id": policy, "prerequisite_memory_id": py310},
        )
        t_before_replace = datetime.now(UTC).isoformat()

        # 1. Duplicate MERGE (same value 3.10) & Rejected low-trust claim must NOT propagate impact
        ing_merge = client.post(
            "/api/v1/memories/ingest",
            json={
                "entity_name": "Server P4",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.10",
                "statement": "Server P4 confirms Python 3.10.",
                "context": {"environment": "production"},
                "valid_from": "2026-02-01T00:00:00Z",
                "source_id": rb["id"],
                "original_text": "Duplicate confirmation.",
                "source_ref": "dup-1",
                "source_event_at": "2026-02-01T00:00:00Z",
            },
        ).json()["memory"]
        an_merge = client.post(f"/api/v1/memories/{ing_merge['id']}/analyze").json()
        prev_merge = client.post(
            f"/api/v1/memories/{ing_merge['id']}/reconcile/preview",
            json={"analysis_id": an_merge["id"]},
        ).json()
        assert prev_merge["decision_type"] == "merge"
        assert prev_merge["proposed_changes"]["impact_preview"]["triggers_impact"] is False
        app_merge = client.post(f"/api/v1/decisions/{prev_merge['id']}/apply").json()
        assert app_merge["decision"]["applied_result"]["impact_triggered"] is False

        ing_rej = client.post(
            "/api/v1/memories/ingest",
            json={
                "entity_name": "Server P4",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.9",
                "statement": "Server P4 runs Python 3.9 in production.",
                "context": {"environment": "production"},
                "valid_from": "2026-03-01T00:00:00Z",
                "source_id": rumor["id"],
                "original_text": "Weak rumor 3.9.",
            },
        ).json()["memory"]
        an_rej = client.post(f"/api/v1/memories/{ing_rej['id']}/analyze").json()
        prev_rej = client.post(
            f"/api/v1/memories/{ing_rej['id']}/reconcile/preview",
            json={"analysis_id": an_rej["id"]},
        ).json()
        assert prev_rej["decision_type"] == "reject"
        assert client.post(f"/api/v1/decisions/{prev_rej['id']}/apply").json()["decision"]["applied_result"]["impact_triggered"] is False
        # Policy still ACTIVE!
        assert client.get(f"/api/v1/memories/{policy}/versions").json()["versions"][-1]["memory"]["status"] == "active"

        # 2. Stale preview detection when dependency changes between preview and apply
        ing_312 = client.post(
            "/api/v1/memories/ingest",
            json={
                "entity_name": "Server P4",
                "entity_type": "server",
                "predicate": "python_version",
                "value": "3.12",
                "statement": "Server P4 upgraded to Python 3.12 in production.",
                "context": {"environment": "production"},
                "valid_from": "2026-11-20T00:00:00Z",
                "source_id": rb["id"],
                "original_text": "Upgrade to 3.12.",
                "source_ref": "upg-1",
                "source_event_at": "2026-11-20T00:00:00Z",
            },
        ).json()["memory"]
        an_312 = client.post(f"/api/v1/memories/{ing_312['id']}/analyze").json()
        prev_stale = client.post(
            f"/api/v1/memories/{ing_312['id']}/reconcile/preview",
            json={"analysis_id": an_312["id"]},
        ).json()
        assert prev_stale["proposed_changes"]["impact_preview"]["total_affected_count"] == 1
        # Preview must NOT have mutated Policy P4
        assert client.get(f"/api/v1/memories/{policy}/versions").json()["versions"][-1]["memory"]["status"] == "active"

        # Add new dependency touching Server P4 -> invalidates prev_stale (HTTP 409)
        extra_dep = _establish_active_memory(
            client,
            source_id=rb["id"],
            entity_name="Extra Dep",
            predicate="status",
            value="ready",
            statement="Extra Dep ready.",
        )
        client.post(
            "/api/v1/dependencies",
            json={"dependent_memory_id": extra_dep, "prerequisite_memory_id": py310},
        )
        stale_res = client.post(f"/api/v1/decisions/{prev_stale['id']}/apply")
        assert stale_res.status_code == 409
        assert stale_res.json()["error"]["code"] == "stale_reconciliation_preview"

        # 3. Fresh preview + Atomic rollback test on simulated impact failure
        prev_fresh = client.post(
            f"/api/v1/memories/{ing_312['id']}/reconcile/preview",
            json={"analysis_id": an_312["id"]},
        ).json()
        assert prev_fresh["proposed_changes"]["impact_preview"]["total_affected_count"] == 2

        from app.services.reconciliation import service as rec_svc

        orig_exec = rec_svc.execute_reconciliation_impact_propagation

        def _boom_impact(*_a, **_kw):
            raise RuntimeError("Simulated impact persistence crash")

        monkeypatch.setattr(rec_svc, "execute_reconciliation_impact_propagation", _boom_impact)
        with session_factory() as db:
            with pytest.raises(RuntimeError, match="Simulated impact persistence crash"):
                apply_reconciliation_decision(db, decision_id=prev_fresh["id"], settings=settings)
        monkeypatch.setattr(rec_svc, "execute_reconciliation_impact_propagation", orig_exec)
        # Everything rolled back cleanly: ing_312 still pending, policy still active, 0 impact reports
        assert client.get(f"/api/v1/memories/{ing_312['id']}/versions").json()["versions"][-1]["memory"]["status"] == "pending"
        assert client.get(f"/api/v1/impact/reports").json()["total"] == 0

        # 4. Real Apply + Idempotent Replay
        app_res = client.post(f"/api/v1/decisions/{prev_fresh['id']}/apply")
        assert app_res.status_code == 200, app_res.text
        report_id = app_res.json()["decision"]["applied_result"]["impact_report_id"]
        assert app_res.json()["decision"]["applied_result"]["directly_affected_count"] == 2

        replay = client.post(f"/api/v1/decisions/{prev_fresh['id']}/apply")
        assert replay.status_code == 200 and replay.json()["idempotent_replay"] is True
        assert client.get("/api/v1/impact/reports").json()["total"] == 1

        # Affected policies are needs_review; unrelated Server Unrelated stays active
        assert client.get(f"/api/v1/memories/{policy}/versions").json()["versions"][-1]["memory"]["status"] == "needs_review"
        assert client.get(f"/api/v1/memories/{unrelated}/versions").json()["versions"][-1]["memory"]["status"] == "active"

        # Version-aware traversal: subsequent upgrade 3.12 -> 3.13 still sees logical dependency from 3.12
        py312_active_id = app_res.json()["decision"]["applied_result"]["incoming_new_version_id"]
        deps_after = client.get(f"/api/v1/memories/{py312_active_id}/dependencies").json()
        assert deps_after["total_dependents"] == 2
        assert all(d["resolved_via"] == "supersedes_successor" for d in deps_after["dependents"])

        # Retrieval excludes needs_review; historical known_at preserves prior ACTIVE Policy P4
        ret_cur = client.post(
            "/api/v1/memories/retrieve",
            json={"query_text": "Policy P4 status", "entity_name": "Policy P4", "context": {"environment": "production"}},
        ).json()
        assert len(ret_cur["items"]) == 0
        assert ret_cur["excluded_counts"]["needs_review"] >= 1

        tm_before = client.post(
            "/api/v1/memories/temporal",
            json={
                "entity_name": "Policy P4",
                "predicate": "status",
                "context": {"environment": "production"},
                "valid_at": "2026-11-25T00:00:00Z",
                "known_at": t_before_replace,
            },
        ).json()
        assert len(tm_before["items"]) == 1
        assert tm_before["items"][0]["memory"]["status"] == "active"

        # 5. Revalidation workflow: requires human confirmation or reconciled memory; resolves cleanly
        reviews = client.get("/api/v1/impact/reviews").json()["items"]
        assert len(reviews) == 2
        policy_item_id = next(
            r["item"]["id"] for r in reviews if r["current_memory"]["entity"]["canonical_name"] == "Policy P4"
        )
        # Blind confirmation without human_review_confirmed=True is rejected
        bad_res = client.post(
            f"/api/v1/impact/reviews/{policy_item_id}/resolve",
            json={
                "review_outcome": "confirmed_still_valid",
                "resolution_rationale": "Checked runbook manually against Python 3.12 upgrade.",
                "human_review_confirmed": False,
            },
        )
        assert bad_res.status_code == 400

        # Valid audited human review confirmation restores active with human_review_confirmation method
        ok_res = client.post(
            f"/api/v1/impact/reviews/{policy_item_id}/resolve",
            json={
                "review_outcome": "confirmed_still_valid",
                "resolution_rationale": "Verified Policy P4 rules remain valid under Python 3.12 release.",
                "human_review_confirmed": True,
            },
        )
        assert ok_res.status_code == 200
        assert ok_res.json()["resulting_memory"]["status"] == "active"
        assert ok_res.json()["resulting_memory"]["confidence_method"] == "human_review_confirmation"
        assert ok_res.json()["report_review_status"] == "partially_resolved"
        assert client.get(f"/api/v1/impact/reports/{report_id}").json()["review_status"] == "partially_resolved"
