"""Focused regression tests for stabilization fixes across Tasks 1, 3, 4, and 6."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.models.enums import NLILabel
from app.services.ai.model_registry import ModelRegistry, NLIInferenceOutput
from tests.test_phase3_reconciliation import (
    Phase3FakeEmbeddingBackend,
    Phase3FakeNLIBackend,
)


class _AsymmetricDirectionalNLIBackend:
    """Fake NLI backend returning forward=neutral, reverse=contradiction or neutral/neutral."""

    def __init__(self, *, reverse_label: NLILabel) -> None:
        self.model_id = "test-double/nli-asym"
        self.model_revision = "rev-asym"
        self.label_mapping = {0: "contradiction", 1: "entailment", 2: "neutral"}
        self.reverse_label = reverse_label

    def predict(
        self, premise: str, hypothesis: str, *, max_input_chars: int
    ) -> NLIInferenceOutput:
        # Incoming "upgraded" as premise -> existing as hypothesis is reverse direction
        is_reverse = "upgraded" in premise.lower() or "transitioned" in premise.lower()
        label = self.reverse_label if is_reverse else NLILabel.NEUTRAL
        scores = {
            "entailment": 0.90 if label == NLILabel.ENTAILMENT else 0.03,
            "contradiction": 0.90 if label == NLILabel.CONTRADICTION else 0.05,
            "neutral": 0.90 if label == NLILabel.NEUTRAL else 0.05,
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
            latency_ms=1.0,
            truncated=False,
            truncation_detail=None,
        )


def _build_client(
    db_session_factory,
    tmp_path: Path,
    *,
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
    app.state.settings = settings
    app.state.model_registry = ModelRegistry(
        settings,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=nli_backend or Phase3FakeNLIBackend(),
    )
    return TestClient(app)


def _create_source(
    client: TestClient, *, name: str, trust_weight: float
) -> dict:
    res = client.post(
        "/api/v1/sources",
        json={"name": name, "source_type": "system", "trust_weight": trust_weight},
    )
    assert res.status_code in (200, 201), res.text
    return res.json()


def _ingest_analyze_apply(
    client: TestClient,
    *,
    source_id: str,
    entity_name: str,
    predicate: str,
    value: object,
    statement: str,
    valid_from: str = "2026-01-01T00:00:00Z",
    source_ref: str | None = None,
    source_event_at: str | None = None,
) -> tuple[dict, dict, dict]:
    ing = client.post(
        "/api/v1/memories/ingest",
        headers={"Idempotency-Key": f"reg-{uuid4()}"},
        json={
            "entity_name": entity_name,
            "entity_type": "service",
            "predicate": predicate,
            "value": value,
            "statement": statement,
            "context": {"environment": "production"},
            "valid_from": valid_from,
            "source_id": source_id,
            "original_text": statement,
            "source_ref": source_ref,
            "source_event_at": source_event_at,
        },
    )
    assert ing.status_code == 201, ing.text
    mem = ing.json()["memory"]
    an = client.post(f"/api/v1/memories/{mem['id']}/analyze").json()
    prev = client.post(
        f"/api/v1/memories/{mem['id']}/reconcile/preview",
        json={"analysis_id": an["id"]},
    ).json()
    app = client.post(f"/api/v1/decisions/{prev['id']}/apply")
    assert app.status_code == 200, app.text
    return mem, an, app.json()["decision"]


def test_bidirectional_nli_contradiction_symmetry_and_conservative_neutral_dispute(
    db_session_factory, tmp_path: Path
) -> None:
    """Task 6: Reverse-direction NLI contradiction must count symmetrically; neutral/neutral stays conservative."""
    # 1. Forward=neutral, Reverse=contradiction -> has_contradiction=True -> REPLACE
    with _build_client(
        db_session_factory,
        tmp_path,
        nli_backend=_AsymmetricDirectionalNLIBackend(reverse_label=NLILabel.CONTRADICTION),
    ) as client:
        s_ops = _create_source(client, name="sym-ops", trust_weight=0.92)
        s_ci = _create_source(client, name="sym-ci", trust_weight=0.86)
        _ingest_analyze_apply(
            client,
            source_id=s_ops["id"],
            entity_name="GatewaySvc",
            predicate="version",
            value="1.0",
            statement="GatewaySvc version is 1.0.",
            valid_from="2026-01-01T00:00:00Z",
        )
        _m, _an, dec = _ingest_analyze_apply(
            client,
            source_id=s_ci["id"],
            entity_name="GatewaySvc",
            predicate="version",
            value="2.0",
            statement="GatewaySvc upgraded version to 2.0.",
            valid_from="2026-08-01T00:00:00Z",
        )
        assert dec["decision_type"] == "replace"

    # 2. Both forward=neutral AND reverse=neutral without ref/event_at -> stays conservative DISPUTE
    with _build_client(
        db_session_factory,
        tmp_path,
        nli_backend=_AsymmetricDirectionalNLIBackend(reverse_label=NLILabel.NEUTRAL),
    ) as client:
        s_ops = _create_source(client, name="neu-ops", trust_weight=0.92)
        s_ci = _create_source(client, name="neu-ci", trust_weight=0.86)
        _ingest_analyze_apply(
            client,
            source_id=s_ops["id"],
            entity_name="EdgeRouter",
            predicate="version",
            value="1.0",
            statement="EdgeRouter version is 1.0.",
            valid_from="2026-01-01T00:00:00Z",
        )
        _m, _an, dec = _ingest_analyze_apply(
            client,
            source_id=s_ci["id"],
            entity_name="EdgeRouter",
            predicate="version",
            value="2.0",
            statement="EdgeRouter upgraded version to 2.0.",
            valid_from="2026-08-01T00:00:00Z",
        )
        assert dec["decision_type"] == "dispute"


def test_inventory_summary_and_candidate_retrieval_exclude_closed_tx_rows(
    db_session_factory, tmp_path: Path
) -> None:
    """Task 4: Closed recorded_to rows must not inflate pending/active counts or NLI candidate slots."""
    with _build_client(db_session_factory, tmp_path) as client:
        src = _create_source(client, name="inv-src", trust_weight=0.92)
        _m1, _an1, _d1 = _ingest_analyze_apply(
            client,
            source_id=src["id"],
            entity_name="Server X",
            predicate="python_version",
            value="3.10",
            statement="Server X runs Python 3.10.",
            valid_from="2026-01-01T00:00:00Z",
            source_ref="r1",
            source_event_at="2026-01-01T00:00:00Z",
        )
        _m2, an2, d2 = _ingest_analyze_apply(
            client,
            source_id=src["id"],
            entity_name="Server X",
            predicate="python_version",
            value="3.12",
            statement="Server X runs Python 3.12.",
            valid_from="2026-06-01T00:00:00Z",
            source_ref="r2",
            source_event_at="2026-06-01T00:00:00Z",
        )
        assert d2["decision_type"] == "replace"
        # Analysis for m2 must have seen ONLY the single open active v2 (not closed pending v1!)
        assert an2["candidate_count"] == 1

        # Ingest a 3rd claim and analyze -> sees ONLY open recorded_to IS NULL versions (1 active + 1 historical)
        ing3 = client.post(
            "/api/v1/memories/ingest",
            headers={"Idempotency-Key": f"reg3-{uuid4()}"},
            json={
                "entity_name": "Server X",
                "entity_type": "service",
                "predicate": "python_version",
                "value": "3.13",
                "statement": "Server X runs Python 3.13.",
                "context": {"environment": "production"},
                "valid_from": "2026-09-01T00:00:00Z",
                "source_id": src["id"],
                "original_text": "Server X runs Python 3.13.",
                "source_ref": "r3",
                "source_event_at": "2026-09-01T00:00:00Z",
            },
        ).json()["memory"]
        an3 = client.post(f"/api/v1/memories/{ing3['id']}/analyze").json()
        assert an3["candidate_count"] == 2
        assert {c["candidate"]["status"] for c in an3["candidates"]} == {
            "active",
            "historical",
        }

        mem_list = client.get("/api/v1/memories").json()
        ov = client.get("/api/v1/overview").json()
        summary = mem_list["summary"]
        assert summary["pending_memories"] == ov["lifecycle_distribution"]["pending"] == 1
        assert summary["active_memories"] == ov["lifecycle_distribution"]["active"] == 1
        assert summary["historical_memories"] == ov["lifecycle_distribution"]["historical"] == 1
        assert summary["logical_facts"] == ov["logical_memory_groups"] == 3
        assert summary["current_recorded_versions"] == ov["current_open_records"] == 3
        assert summary["total_memories"] == ov["stored_version_records"] == 6


def test_impact_report_distinguishes_snapshot_from_current_status_and_graph_toggles(
    db_session_factory, tmp_path: Path
) -> None:
    """Tasks 1 & 3: Impact reports expose current_memory_status after resolution; graph toggles act independently."""
    with _build_client(db_session_factory, tmp_path) as client:
        src = _create_source(client, name="imp-src", trust_weight=0.92)
        _m1, _an1, d_base = _ingest_analyze_apply(
            client,
            source_id=src["id"],
            entity_name="CoreAPI",
            predicate="python_version",
            value="3.10",
            statement="CoreAPI runs Python 3.10.",
            valid_from="2026-01-01T00:00:00Z",
            source_ref="c1",
            source_event_at="2026-01-01T00:00:00Z",
        )
        base_id = d_base["applied_result"]["incoming_new_version_id"]
        _m2, _an2, d_dep = _ingest_analyze_apply(
            client,
            source_id=src["id"],
            entity_name="ComplianceRule",
            predicate="status",
            value="approved",
            statement="ComplianceRule approved for CoreAPI.",
            valid_from="2026-01-02T00:00:00Z",
            source_ref="c2",
            source_event_at="2026-01-02T00:00:00Z",
        )
        dep_id = d_dep["applied_result"]["incoming_new_version_id"]
        assert (
            client.post(
                "/api/v1/dependencies",
                json={"dependent_memory_id": dep_id, "prerequisite_memory_id": base_id},
            ).status_code
            == 201
        )

        # Trigger upgrade -> creates impact report
        _m3, _an3, d_upg = _ingest_analyze_apply(
            client,
            source_id=src["id"],
            entity_name="CoreAPI",
            predicate="python_version",
            value="3.12",
            statement="CoreAPI runs Python 3.12.",
            valid_from="2026-06-01T00:00:00Z",
            source_ref="c3",
            source_event_at="2026-06-01T00:00:00Z",
        )
        report_id = d_upg["applied_result"]["impact_report_id"]
        rep_before = client.get(f"/api/v1/impact/reports/{report_id}").json()
        assert rep_before["review_status"] == "open"
        assert rep_before["items"][0]["resulting_status"] == "needs_review"
        assert rep_before["items"][0]["current_memory_status"] == "needs_review"

        # Resolve review -> snapshot stays needs_review, current_memory_status becomes active
        item_id = rep_before["items"][0]["id"]
        res = client.post(
            f"/api/v1/impact/reviews/{item_id}/resolve",
            json={
                "review_outcome": "confirmed_still_valid",
                "resolution_rationale": "Confirmed ComplianceRule remains valid on Python 3.12.",
                "human_review_confirmed": True,
            },
        )
        assert res.status_code == 200
        rep_after = client.get(f"/api/v1/impact/reports/{report_id}").json()
        assert rep_after["review_status"] == "resolved"
        assert rep_after["items"][0]["resulting_status"] == "needs_review"
        assert rep_after["items"][0]["review_status"] == "confirmed_by_human_review"
        assert rep_after["items"][0]["current_memory_status"] == "active"
        assert client.get("/api/v1/impact/reviews").json()["total"] == 0

        # Independent graph toggles (include_historical x include_sources)
        g_cur_src = client.get("/api/v1/graph?include_historical=false&include_sources=true").json()
        g_cur_nosrc = client.get("/api/v1/graph?include_historical=false&include_sources=false").json()
        g_hist_src = client.get("/api/v1/graph?include_historical=true&include_sources=true").json()
        g_hist_nosrc = client.get("/api/v1/graph?include_historical=true&include_sources=false").json()

        assert any(n["node_type"] == "source" for n in g_cur_src["nodes"])
        assert not any(n["node_type"] == "source" for n in g_cur_nosrc["nodes"])
        assert not any(n["node_type"] == "memory_version" for n in g_cur_src["nodes"])
        assert any(n["node_type"] == "memory_version" for n in g_hist_src["nodes"])
        assert any(n["node_type"] == "source" for n in g_hist_src["nodes"])
        assert any(n["node_type"] == "memory_version" for n in g_hist_nosrc["nodes"])
        assert not any(n["node_type"] == "source" for n in g_hist_nosrc["nodes"])
        for g in (g_cur_src, g_cur_nosrc, g_hist_src, g_hist_nosrc):
            ids = {n["id"] for n in g["nodes"]}
            assert all(e["source"] in ids and e["target"] in ids for e in g["edges"])


def test_concurrent_analysis_and_write_no_sqlite_locked_and_no_tx_during_nli(
    db_session_factory, tmp_path: Path
) -> None:
    """Concurrent writes during NLI must not open a stale SQLite snapshot or raise database is locked."""
    import threading

    database_url, _engine, session_factory = db_session_factory
    settings = Settings(
        environment="test",
        database_url=database_url,
        model_cache_dir=str(tmp_path / "empty_cache"),
        ai_offline_only=True,
    )

    nli_entered = threading.Event()
    proceed_nli = threading.Event()
    observed_in_tx_during_nli: list[bool] = []

    class _SyncSignalingNLIBackend(Phase3FakeNLIBackend):
        def __init__(self, check_db) -> None:
            super().__init__()
            self._check_db = check_db

        def predict(self, premise: str, hypothesis: str, *, max_input_chars: int):
            observed_in_tx_during_nli.append(self._check_db.in_transaction())
            nli_entered.set()
            assert proceed_nli.wait(timeout=5.0)
            return super().predict(premise, hypothesis, max_input_chars=max_input_chars)

    from app.schemas.memory import MemoryIngestRequest
    from app.schemas.source import SourceCreateRequest
    from app.services.ai.analysis_service import analyze_memory_claim_sync
    from app.services.ingestion_service import ingest_memory_claim
    from app.services.source_service import create_source

    with session_factory() as setup_db:
        src = create_source(
            setup_db,
            SourceCreateRequest(name="conc-src", source_type="system", trust_weight=0.9),
        )
        base = ingest_memory_claim(
            setup_db,
            MemoryIngestRequest(
                entity_name="ConcHost",
                entity_type="server",
                predicate="python_version",
                value="3.10",
                statement="ConcHost runs Python 3.10.",
                context={"environment": "production"},
                source_id=src.id,
                original_text="ConcHost runs Python 3.10.",
            ),
            idempotency_key="conc-base",
        )
        challenger = ingest_memory_claim(
            setup_db,
            MemoryIngestRequest(
                entity_name="ConcHost",
                entity_type="server",
                predicate="python_version",
                value="3.12",
                statement="ConcHost runs Python 3.12.",
                context={"environment": "production"},
                source_id=src.id,
                original_text="ConcHost runs Python 3.12.",
            ),
            idempotency_key="conc-challenger",
        )
        src_id = src.id
        challenger_id = challenger.memory.id
        assert base.memory.id != challenger_id

    errors: list[BaseException] = []
    analysis_ids: list[str] = []

    def _run_analysis() -> None:
        with session_factory() as db_a:
            registry = ModelRegistry(
                settings,
                embedding_backend=Phase3FakeEmbeddingBackend(),
                nli_backend=_SyncSignalingNLIBackend(db_a),
            )
            try:
                an = analyze_memory_claim_sync(
                    db_a,
                    memory_id=challenger_id,
                    registry=registry,
                    settings=settings,
                )
                analysis_ids.append(an.id)
            except BaseException as exc:  # pragma: no cover - surfaced in assertion
                errors.append(exc)

    t = threading.Thread(target=_run_analysis)
    t.start()
    assert nli_entered.wait(timeout=5.0)

    # While NLI is running on Thread A, commit a concurrent write on Thread B
    with session_factory() as db_b:
        ingest_memory_claim(
            db_b,
            MemoryIngestRequest(
                entity_name="OtherHost",
                entity_type="server",
                predicate="python_version",
                value="3.11",
                statement="OtherHost runs Python 3.11.",
                context={"environment": "production"},
                source_id=src_id,
                original_text="OtherHost runs Python 3.11.",
            ),
            idempotency_key="conc-other",
        )

    proceed_nli.set()
    t.join(timeout=10.0)
    assert not t.is_alive()
    assert errors == []
    assert len(analysis_ids) == 1
    assert observed_in_tx_during_nli and all(flag is False for flag in observed_in_tx_during_nli)
