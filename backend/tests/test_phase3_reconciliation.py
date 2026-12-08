"""Phase 3 tests for evidence-aware reconciliation, bitemporal lineage, and retrieval."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
import numpy as np
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.session import get_db
from app.main import create_app
from app.models.audit_event import AuditEvent
from app.models.decision import ReconciliationDecision
from app.models.enums import (
    DecisionStatus,
    MemoryStatus,
    NLILabel,
    ReconciliationDecisionType,
    TemporalOutcomeState,
)
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.models.source import Source
from app.services.ai.model_registry import (
    EmbeddingInferenceOutput,
    ModelRegistry,
    NLIInferenceOutput,
)
from app.services.reconciliation.scoring import compute_evidence_strength
from app.services.reconciliation.service import apply_reconciliation_decision


class Phase3FakeEmbeddingBackend:
    """Deterministic embedding backend encoding predicate/topic dimensions."""

    def __init__(self, *, dim: int = 8) -> None:
        self.model_id = "test-double/minilm-p3"
        self.model_revision = "rev-test-emb-p3"
        self.dimension = dim

    def encode(self, text: str, *, max_input_chars: int) -> EmbeddingInferenceOutput:
        truncated = len(text) > max_input_chars
        lower = text[:max_input_chars].lower()
        vec = np.zeros(self.dimension, dtype=np.float32)

        if "python" in lower or "server" in lower or "3." in lower:
            vec[0] = 1.0
        if "runtime" in lower or "openssl" in lower or "ssl" in lower:
            vec[1] = 1.0
        if "region" in lower or "us-east" in lower or "eu-west" in lower:
            vec[2] = 1.0
        if "port" in lower or "22" in lower or "443" in lower:
            vec[3] = 1.0
        if "mystery" in lower or "custom" in lower:
            vec[4] = 1.0
        if float(np.linalg.norm(vec)) == 0.0:
            vec[5] = 1.0

        vec = (vec / np.linalg.norm(vec)).astype(np.float32)
        return EmbeddingInferenceOutput(
            vector=vec,
            model_id=self.model_id,
            model_revision=self.model_revision,
            dimension=self.dimension,
            latency_ms=1.0,
            truncated=truncated,
            truncation_detail="truncated" if truncated else None,
        )


class Phase3FakeNLIBackend:
    """Configurable directional NLI backend supporting false-positive simulation."""

    def __init__(self, *, mode: str = "auto") -> None:
        self.model_id = "test-double/nli-p3"
        self.model_revision = "rev-test-nli-p3"
        self.label_mapping = {0: "contradiction", 1: "entailment", 2: "neutral"}
        self.mode = mode

    def predict(
        self, premise: str, hypothesis: str, *, max_input_chars: int
    ) -> NLIInferenceOutput:
        truncated = len(premise) > max_input_chars or len(hypothesis) > max_input_chars
        p = premise[:max_input_chars].lower()
        h = hypothesis[:max_input_chars].lower()

        if self.mode == "false_contradiction":
            label = NLILabel.CONTRADICTION
        elif (
            ("3.10" in p and "3.12" in h)
            or ("3.12" in p and "3.10" in h)
            or ("3.10" in p and "3.9" in h)
            or ("3.9" in p and "3.10" in h)
            or ("3.12" in p and "3.9" in h)
            or ("3.9" in p and "3.12" in h)
            or ("us-east" in p and "eu-west" in h)
            or ("eu-west" in p and "us-east" in h)
            or ("openssl1.1" in p and "openssl3" in h)
            or ("openssl3" in p and "openssl1.1" in h)
        ):
            label = NLILabel.CONTRADICTION
        elif (
            ("3.10" in p and "3.10" in h)
            or ("3.12" in p and "3.12" in h)
        ):
            label = NLILabel.ENTAILMENT
        else:
            label = NLILabel.NEUTRAL

        scores = {
            "entailment": 0.91 if label == NLILabel.ENTAILMENT else 0.04,
            "contradiction": 0.91 if label == NLILabel.CONTRADICTION else 0.04,
            "neutral": 0.91 if label == NLILabel.NEUTRAL else 0.05,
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
            latency_ms=1.5,
            truncated=truncated,
            truncation_detail="truncated" if truncated else None,
        )


def _build_client(
    db_session_factory,
    tmp_path: Path,
    *,
    embedding_backend=None,
    nli_backend=None,
    policy_version: str = "reconciliation-v1.0.0",
) -> tuple[TestClient, object, Settings]:
    database_url, _engine, session_factory = db_session_factory
    settings = Settings(
        environment="test",
        database_url=database_url,
        model_cache_dir=str(tmp_path / "empty_cache"),
        ai_offline_only=True,
        reconciliation_policy_version=policy_version,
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
        embedding_backend=embedding_backend,
        nli_backend=nli_backend,
    )
    return TestClient(app), session_factory, settings


def _create_source(
    client: TestClient,
    *,
    name: str,
    source_type: str = "system",
    trust_weight: float = 0.85,
) -> dict:
    res = client.post(
        "/api/v1/sources",
        json={
            "name": name,
            "source_type": source_type,
            "description": f"[TEST] {name}",
            "trust_weight": trust_weight,
        },
    )
    assert res.status_code in (200, 201), res.text
    return res.json()


def _ingest_analyze_preview_apply(
    client: TestClient,
    *,
    source_id: str,
    entity_name: str = "Server A",
    entity_type: str = "server",
    predicate: str = "python_version",
    value: object = "3.10",
    statement: str = "Server A runs Python 3.10.",
    context: dict | None = None,
    valid_from: str = "2026-01-01T00:00:00Z",
    valid_to: str | None = None,
    source_ref: str | None = "test-ref",
    source_event_at: str | None = "2026-01-01T00:30:00Z",
    original_text: str | None = None,
    apply_now: bool = True,
) -> tuple[dict, dict, dict, dict | None]:
    ing_res = client.post(
        "/api/v1/memories/ingest",
        headers={"Idempotency-Key": f"test-p3-{uuid4()}"},
        json={
            "entity_name": entity_name,
            "entity_type": entity_type,
            "predicate": predicate,
            "value": value,
            "statement": statement,
            "context": {"environment": "production"} if context is None else context,
            "valid_from": valid_from,
            "valid_to": valid_to,
            "source_id": source_id,
            "original_text": original_text or statement,
            "source_ref": source_ref,
            "source_event_at": source_event_at,
        },
    )
    assert ing_res.status_code == 201, ing_res.text
    memory = ing_res.json()["memory"]

    an_res = client.post(f"/api/v1/memories/{memory['id']}/analyze")
    assert an_res.status_code == 201, an_res.text
    analysis = an_res.json()

    prev_res = client.post(
        f"/api/v1/memories/{memory['id']}/reconcile/preview",
        json={"analysis_id": analysis["id"]},
    )
    assert prev_res.status_code == 201, prev_res.text
    preview = prev_res.json()

    applied = None
    if apply_now:
        app_res = client.post(f"/api/v1/decisions/{preview['id']}/apply")
        assert app_res.status_code == 200, app_res.text
        applied = app_res.json()

    return memory, analysis, preview, applied


def _latest_version(client: TestClient, memory_id: str) -> dict:
    res = client.get(f"/api/v1/memories/{memory_id}/versions")
    assert res.status_code == 200, res.text
    return res.json()["versions"][-1]["memory"]


def test_replace_bitemporal_versioning_idempotency_and_lineage(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        prod_src = _create_source(client, name="prod-inv", trust_weight=0.92)
        rb_src = _create_source(client, name="deploy-rb", source_type="document", trust_weight=0.80)

        m_310, _, prev_310, app_310 = _ingest_analyze_preview_apply(
            client,
            source_id=prod_src["id"],
            value="3.10",
            statement="Server A runs Python 3.10 in production.",
            valid_from="2026-01-01T00:00:00Z",
        )
        assert prev_310["decision_type"] == "admit"
        assert app_310 is not None
        assert app_310["idempotent_replay"] is False
        assert app_310["decision"]["decision_status"] == "applied"

        # Non-mutating preview check for incoming 3.12
        m_312, _, prev_312, _ = _ingest_analyze_preview_apply(
            client,
            source_id=rb_src["id"],
            value="3.12",
            statement="Server A upgraded to Python 3.12 in production.",
            valid_from="2026-11-20T00:00:00Z",
            apply_now=False,
        )
        assert prev_312["decision_type"] == "replace"
        assert prev_312["decision_status"] == "preview"
        assert prev_312["evidence_score"] is not None

        # Preview must NOT have mutated either record yet
        assert client.get(f"/api/v1/memories/{m_312['id']}").json()["status"] == "pending"
        assert _latest_version(client, m_310["id"])["status"] == "active"

        # Atomic apply
        app_312 = client.post(f"/api/v1/decisions/{prev_312['id']}/apply")
        assert app_312.status_code == 200
        assert app_312.json()["idempotent_replay"] is False
        assert app_312.json()["decision"]["decision_status"] == "applied"
        m_312_active_id = app_312.json()["decision"]["applied_result"]["created_version_ids"][0]

        # Repeated apply must replay idempotently without duplicate mutations
        replay = client.post(f"/api/v1/decisions/{prev_312['id']}/apply")
        assert replay.status_code == 200
        assert replay.json()["idempotent_replay"] is True

        # Check lineage on prior version group (v1 pending -> v2 active -> v3 historical)
        lineage_res = client.get(f"/api/v1/memories/{m_310['id']}/versions")
        assert lineage_res.status_code == 200
        versions = lineage_res.json()["versions"]
        assert len(versions) == 3
        v1, v2, v3 = (
            versions[0]["memory"],
            versions[1]["memory"],
            versions[2]["memory"],
        )
        assert v1["version_number"] == 1
        assert v1["status"] == "pending"
        assert v1["recorded_to"] is not None

        assert v2["version_number"] == 2
        assert v2["status"] == "active"
        assert v2["recorded_to"] is not None
        assert v2["valid_to"] is None  # Original active representation preserved untouched!

        assert v3["version_number"] == 3
        assert v3["status"] == "historical"
        assert v3["recorded_to"] is None
        assert v3["valid_to"].startswith("2026-11-20")

        # Relationships on new active 3.12 must show single supersedes link
        rels = client.get(f"/api/v1/memories/{m_312_active_id}/relationships").json()
        sup_rels = [r for r in rels["outgoing"] if r["relationship_type"] == "supersedes"]
        assert len(sup_rels) == 1
        assert sup_rels[0]["to_memory_id"] == v3["id"]


def test_modify_structured_object_enrichment_vs_conflicting_subfield(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        src1 = _create_source(client, name="inv-profile", trust_weight=0.90)
        src2 = _create_source(client, name="rb-profile", trust_weight=0.85)

        m_base, _, _, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src1["id"],
            predicate="runtime_profile",
            value={"python": "3.12"},
            statement="Server A runtime profile includes python 3.12.",
            valid_from="2026-11-01T00:00:00Z",
        )
        m_enrich, _, prev_mod, app_mod = _ingest_analyze_preview_apply(
            client,
            source_id=src2["id"],
            predicate="runtime_profile",
            value={"ssl": "openssl3"},
            statement="Server A runtime profile uses openssl3.",
            valid_from="2026-11-01T00:00:00Z",
        )
        assert prev_mod["decision_type"] == "modify"
        assert app_mod is not None

        # Modified version preserves BOTH keys (does not treat missing 'python' as deletion)
        lineage = client.get(f"/api/v1/memories/{m_base['id']}/versions").json()["versions"]
        assert len(lineage) == 3
        latest = lineage[-1]["memory"]
        assert latest["status"] == "active"
        assert latest["value"] == {"python": "3.12", "ssl": "openssl3"}
        # Incoming enrichment claim archived as historical to avoid duplicate active rows
        assert _latest_version(client, m_enrich["id"])["status"] == "historical"

        # Conflicting shared key 'ssl' must NOT trigger MODIFY
        _, _, prev_conflict, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src2["id"],
            predicate="runtime_profile",
            value={"ssl": "openssl1.1"},
            statement="Server A runtime profile uses openssl1.1.",
            valid_from="2026-11-01T00:00:00Z",
        )
        assert prev_conflict["decision_type"] != "modify"


def test_coexist_diff_context_disjoint_interval_and_multi_valued(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        src = _create_source(client, name="ci-prod", trust_weight=0.90)

        # 1. Production 3.10 (valid Jan..Dec 2025, closed bounded history)
        _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.8",
            statement="Server A ran Python 3.8 in production during 2025.",
            context={"environment": "production"},
            valid_from="2025-01-01T00:00:00Z",
            valid_to="2025-12-31T00:00:00Z",
        )
        # 2. Disjoint bounded/active 2026 interval in SAME context -> COEXIST
        m_2026, _, prev_disjoint, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.12",
            statement="Server A runs Python 3.12 in production from 2026.",
            context={"environment": "production"},
            valid_from="2026-01-01T00:00:00Z",
        )
        assert prev_disjoint["decision_type"] == "coexist"

        # 3. Different context -> COEXIST independently
        m_test, _, prev_ctx, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.11",
            statement="Server A runs Python 3.11 in testing.",
            context={"environment": "testing"},
            valid_from="2026-02-01T00:00:00Z",
        )
        assert prev_ctx["decision_type"] == "coexist"
        assert _latest_version(client, m_test["id"])["status"] == "active"
        assert _latest_version(client, m_2026["id"])["status"] == "active"

        # 4. Multi-valued predicate (allowed_region) -> COEXIST
        _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            predicate="allowed_region",
            value="us-east-1",
            statement="Server A allowed region includes us-east-1.",
        )
        m_region2, _, prev_mv, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            predicate="allowed_region",
            value="eu-west-1",
            statement="Server A allowed region includes eu-west-1.",
        )
        assert prev_mv["decision_type"] == "coexist"
        assert _latest_version(client, m_region2["id"])["status"] == "active"


def test_reject_quarantine_preserves_evidence_and_excludes_from_retrieval(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        prod_src = _create_source(client, name="prod-auth", trust_weight=0.92)
        untrusted = _create_source(
            client, name="verified-untrusted", source_type="human", trust_weight=0.30
        )

        m_auth, _, _, _ = _ingest_analyze_preview_apply(
            client,
            source_id=prod_src["id"],
            value="3.10",
            statement="Server A runs Python 3.10 in production.",
        )
        m_rumor, _, prev_rej, _ = _ingest_analyze_preview_apply(
            client,
            source_id=untrusted["id"],
            value="3.9",
            statement="Server A runs Python 3.9 in production.",
            valid_from="2026-11-25T00:00:00Z",
        )
        assert prev_rej["decision_type"] == "reject"
        rumor_latest = _latest_version(client, m_rumor["id"])
        auth_latest = _latest_version(client, m_auth["id"])
        assert rumor_latest["status"] == "quarantined"
        assert auth_latest["status"] == "active"
        # Evidence preserved
        ev = client.get(f"/api/v1/memories/{rumor_latest['id']}/evidence").json()
        assert ev["total"] == 1
        # Quarantined record NEVER retrieved as authoritative
        ret = client.post(
            "/api/v1/memories/retrieve",
            json={
                "query_text": "Which Python version does Server A run?",
                "entity_name": "Server A",
                "predicate": "python_version",
                "context": {"environment": "production"},
            },
        ).json()
        ids = [hit["memory"]["id"] for hit in ret["items"]]
        assert auth_latest["id"] in ids
        assert rumor_latest["id"] not in ids
        assert m_rumor["id"] not in ids
        assert ret["excluded_counts"].get("quarantined", 0) >= 1


def test_duplicate_merge_same_source_non_inflation_and_distinct_entity_isolation(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        src1 = _create_source(client, name="src-one", trust_weight=0.80)
        src2 = _create_source(client, name="src-two", trust_weight=0.82)

        m_a1, _, _, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src1["id"],
            entity_name="Server A",
            value="3.10",
            statement="Server A runs Python 3.10.",
        )
        # Repeated identical claim from SAME source must NOT inflate distinct_supporting_sources
        _, _, prev_same, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src1["id"],
            entity_name="Server A",
            value="3.10",
            statement="Server A is running Python 3.10.",
        )
        assert prev_same["decision_type"] == "merge"
        assert prev_same["evidence_breakdown"]["distinct_supporting_sources"] == 1

        # Independent SECOND source confirming same claim increases distinct_supporting_sources to 2
        _, _, prev_second, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src2["id"],
            entity_name="Server A",
            value="3.10",
            statement="Server A executes Python 3.10.",
        )
        assert prev_second["decision_type"] == "merge"
        assert prev_second["evidence_breakdown"]["distinct_supporting_sources"] == 2
        assert prev_second["evidence_score"] > prev_same["evidence_score"]

        # Distinct entity Server B with different value must activate independently
        m_b, _, prev_b, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src2["id"],
            entity_name="Server B",
            value="3.12",
            statement="Server B runs Python 3.12.",
        )
        assert prev_b["decision_type"] in ("admit", "coexist")
        assert _latest_version(client, m_a1["id"])["status"] == "active"
        assert _latest_version(client, m_b["id"])["status"] == "active"


def test_dispute_and_abstention_guards(db_session_factory, tmp_path: Path) -> None:
    # 1. Standard credible conflict -> DISPUTE + unknown context + unknown cardinality -> NEEDS_REVIEW
    client, _sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        mon_a = _create_source(client, name="mon-a", trust_weight=0.84)
        mon_b = _create_source(client, name="mon-b", trust_weight=0.83)

        m1, _, _, _ = _ingest_analyze_preview_apply(
            client,
            source_id=mon_a["id"],
            entity_name="Server B",
            predicate="primary_region",
            value="us-east",
            statement="Server B region is us-east.",
            valid_from="2026-11-01T00:00:00Z",
        )
        m2, _, prev_disp, _ = _ingest_analyze_preview_apply(
            client,
            source_id=mon_b["id"],
            entity_name="Server B",
            predicate="primary_region",
            value="eu-west",
            statement="Server B region is eu-west.",
            valid_from="2026-11-01T00:00:00Z",
        )
        assert prev_disp["decision_type"] == "dispute"
        assert _latest_version(client, m1["id"])["status"] == "disputed"
        assert _latest_version(client, m2["id"])["status"] == "disputed"

        # Disputed items separated from authoritative items
        ret = client.post(
            "/api/v1/memories/retrieve",
            json={
                "query_text": "Server B primary region",
                "entity_name": "Server B",
                "predicate": "primary_region",
                "context": {"environment": "production"},
                "include_disputed": True,
            },
        ).json()
        assert len(ret["items"]) == 0
        assert len(ret["disputed_items"]) == 2

        # Unknown context against existing claim -> NEEDS_REVIEW (no fabricated confidence)
        _, _, prev_ctx, _ = _ingest_analyze_preview_apply(
            client,
            source_id=mon_a["id"],
            entity_name="Server C",
            predicate="python_version",
            value="3.10",
            statement="Server C runs Python 3.10.",
            context={"environment": "production"},
        )
        assert prev_ctx["decision_type"] in ("admit", "coexist")
        _, _, prev_unknown_ctx, _ = _ingest_analyze_preview_apply(
            client,
            source_id=mon_b["id"],
            entity_name="Server C",
            predicate="python_version",
            value="3.12",
            statement="Server C runs Python 3.12.",
            context={},
        )
        assert prev_unknown_ctx["decision_type"] == "needs_review"
        assert prev_unknown_ctx["evidence_score"] is None

        # Unknown predicate cardinality -> NEEDS_REVIEW
        _ingest_analyze_preview_apply(
            client,
            source_id=mon_a["id"],
            entity_name="Server D",
            predicate="custom_mystery_flag",
            value="alpha",
            statement="Server D mystery alpha.",
        )
        _, _, prev_unk_card, _ = _ingest_analyze_preview_apply(
            client,
            source_id=mon_b["id"],
            entity_name="Server D",
            predicate="custom_mystery_flag",
            value="beta",
            statement="Server D mystery beta.",
        )
        assert prev_unk_card["decision_type"] == "needs_review"
        assert prev_unk_card["evidence_score"] is None


def test_nli_false_positive_guard_abstains_on_exact_equal_value(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(mode="false_contradiction"),
    )
    with client:
        src = _create_source(client, name="strict-src", trust_weight=0.88)
        _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.10",
            statement="Server A runs Python 3.10.",
        )
        _, _, prev_guard, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.10",
            statement="Server A runs Python 3.10 (confirmed).",
        )
        assert prev_guard["decision_type"] == "needs_review"
        assert "MODEL_DISAGREEMENT_ON_EQUAL_VALUE" in prev_guard["reason_codes"]


def test_stale_preview_triggers_and_atomic_rollback(
    db_session_factory, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, session_factory, settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        src = _create_source(client, name="staleness-src", trust_weight=0.90)
        _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.10",
            statement="Server A runs Python 3.10.",
            valid_from="2026-01-01T00:00:00Z",
        )

        # Create two competing previews A & B while DB state is identical
        _m_a, _, prev_a, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.12",
            statement="Server A runs Python 3.12.",
            valid_from="2026-11-10T00:00:00Z",
            apply_now=False,
        )
        m_b, _, prev_b, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.13",
            statement="Server A runs Python 3.13.",
            valid_from="2026-11-15T00:00:00Z",
            apply_now=False,
        )

        # Applying B succeeds; applying A afterwards MUST fail with 409
        assert client.post(f"/api/v1/decisions/{prev_b['id']}/apply").status_code == 200
        stale_res = client.post(f"/api/v1/decisions/{prev_a['id']}/apply")
        assert stale_res.status_code == 409
        assert stale_res.json()["error"]["code"] == "stale_reconciliation_preview"

        # Source trust change invalidates fresh preview C -> 409
        m_c, _, prev_c, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.14",
            statement="Server A runs Python 3.14.",
            valid_from="2026-12-01T00:00:00Z",
            apply_now=False,
        )
        with session_factory() as db:
            db_src = db.get(Source, src["id"])
            assert db_src is not None
            db_src.trust_weight = 0.25
            db.commit()
        assert client.post(f"/api/v1/decisions/{prev_c['id']}/apply").status_code == 409

        # Policy version mismatch invalidates preview D -> 409
        with session_factory() as db:
            db_src = db.get(Source, src["id"])
            assert db_src is not None
            db_src.trust_weight = 0.90
            db.commit()
        m_d, _, prev_d, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.15",
            statement="Server A runs Python 3.15.",
            valid_from="2026-12-05T00:00:00Z",
            apply_now=False,
        )
        with session_factory() as db:
            dec_obj = db.get(ReconciliationDecision, prev_d["id"])
            assert dec_obj is not None
            dec_obj.policy_version = "reconciliation-v0.0.1-old"
            db.commit()
        assert client.post(f"/api/v1/decisions/{prev_d['id']}/apply").status_code == 409

        # Atomic rollback check: inject failure mid-apply and confirm no partial mutations remain
        m_e, _, prev_e, _ = _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.16",
            statement="Server A runs Python 3.16.",
            valid_from="2026-12-10T00:00:00Z",
            apply_now=False,
        )
        from app.services.reconciliation import service as rec_svc

        def _boom(*_args, **_kwargs):
            raise RuntimeError("Simulated mid-transaction failure")

        monkeypatch.setattr(rec_svc, "_assert_no_incompatible_active_overlap", _boom)
        with session_factory() as db:
            with pytest.raises(RuntimeError, match="Simulated mid-transaction"):
                apply_reconciliation_decision(db, decision_id=prev_e["id"], settings=settings)
        # m_e must still be pending and m_b latest must still be active!
        assert _latest_version(client, m_e["id"])["status"] == "pending"
        assert _latest_version(client, m_b["id"])["status"] == "active"


def test_bitemporal_time_machine_and_retrieval_fallback(
    db_session_factory, tmp_path: Path
) -> None:
    client, _sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        src = _create_source(client, name="tm-source", trust_weight=0.90)

        # 1. Python 3.10 valid from Jan 1, 2026
        _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.10",
            statement="Server A runs Python 3.10 in production.",
            valid_from="2026-01-01T00:00:00Z",
        )
        t_before_replace = datetime.now(UTC).isoformat()

        # 2. Replace with 3.12 valid from Nov 20, 2026
        _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.12",
            statement="Server A upgraded to Python 3.12 in production.",
            valid_from="2026-11-20T00:00:00Z",
        )
        t_after_replace = datetime.now(UTC).isoformat()

        # Delayed historical fact inserted AFTER t_after_replace for 2025
        _ingest_analyze_preview_apply(
            client,
            source_id=src["id"],
            value="3.8",
            statement="Server A ran Python 3.8 in late 2025.",
            valid_from="2025-06-01T00:00:00Z",
            valid_to="2025-12-31T00:00:00Z",
        )
        t_after_historical = datetime.now(UTC).isoformat()

        # Bitemporal assertions
        q1 = client.post(
            "/api/v1/memories/temporal",
            json={
                "entity_name": "Server A",
                "predicate": "python_version",
                "context": {"environment": "production"},
                "valid_at": "2026-11-25T00:00:00Z",
                "known_at": t_before_replace,
            },
        ).json()
        assert q1["items"][0]["memory"]["value"] == "3.10"

        q2 = client.post(
            "/api/v1/memories/temporal",
            json={
                "entity_name": "Server A",
                "predicate": "python_version",
                "context": {"environment": "production"},
                "valid_at": "2026-11-25T00:00:00Z",
                "known_at": t_after_replace,
            },
        ).json()
        assert q2["outcome_state"] == TemporalOutcomeState.CURRENTLY_AUTHORITATIVE_FACT.value
        assert q2["items"][0]["memory"]["value"] == "3.12"

        # Half-open boundary test: valid_at == valid_to of 3.10 (2026-11-20T00:00:00Z) returns 3.12, NOT 3.10
        q_boundary = client.post(
            "/api/v1/memories/temporal",
            json={
                "entity_name": "Server A",
                "predicate": "python_version",
                "context": {"environment": "production"},
                "valid_at": "2026-11-20T00:00:00Z",
                "known_at": t_after_replace,
            },
        ).json()
        assert [i["memory"]["value"] for i in q_boundary["items"]] == ["3.12"]

        # Delayed 2025 historical fact: NOT known before insertion, known AFTER insertion
        q_hist_before = client.post(
            "/api/v1/memories/temporal",
            json={
                "entity_name": "Server A",
                "predicate": "python_version",
                "context": {"environment": "production"},
                "valid_at": "2025-10-01T00:00:00Z",
                "known_at": t_after_replace,
            },
        ).json()
        assert q_hist_before["outcome_state"] == TemporalOutcomeState.UNKNOWN_FACT.value

        q_hist_after = client.post(
            "/api/v1/memories/temporal",
            json={
                "entity_name": "Server A",
                "predicate": "python_version",
                "context": {"environment": "production"},
                "valid_at": "2025-10-01T00:00:00Z",
                "known_at": t_after_historical,
            },
        ).json()
        assert q_hist_after["outcome_state"] == TemporalOutcomeState.HISTORICALLY_VALID_FACT.value
        assert q_hist_after["items"][0]["memory"]["value"] == "3.8"

        # Unknown entity -> NO_MATCHING_MEMORY
        q_none = client.post(
            "/api/v1/memories/temporal",
            json={
                "entity_name": "Unknown Ghost Host",
                "predicate": "python_version",
                "valid_at": "2026-11-25T00:00:00Z",
            },
        ).json()
        assert q_none["outcome_state"] == TemporalOutcomeState.NO_MATCHING_MEMORY.value

    # Retrieval fallback when ML models are unavailable (no backends injected, empty cache)
    fallback_client, _sf2, _settings2 = _build_client(db_session_factory, tmp_path)
    with fallback_client:
        ret_fb = fallback_client.post(
            "/api/v1/memories/retrieve",
            json={
                "query_text": "Python version on Server A",
                "entity_name": "Server A",
                "predicate": "python_version",
                "context": {"environment": "production"},
            },
        )
        assert ret_fb.status_code == 200
        assert ret_fb.json()["retrieval_mode"] == "structured_fallback"
        assert ret_fb.json()["items"][0]["memory"]["value"] == "3.12"


def test_version_string_preservation_distinct_3_10_vs_3_1_and_numeric_predicates(
    db_session_factory, tmp_path: Path
) -> None:
    """Regression test for Scenario D version preservation, merge, upgrades, and numeric predicates."""
    client, sf, _settings = _build_client(
        db_session_factory,
        tmp_path,
        embedding_backend=Phase3FakeEmbeddingBackend(),
        nli_backend=Phase3FakeNLIBackend(),
    )
    with client:
        rb_src = _create_source(
            client, name="reg-runbook", source_type="document", trust_weight=0.85
        )
        inv_src = _create_source(
            client, name="reg-inventory", source_type="system", trust_weight=0.92
        )

        # 1. Establish Python "3.10" baseline
        m_base, _, prev_base, _ = _ingest_analyze_preview_apply(
            client,
            source_id=rb_src["id"],
            entity_name="RegressionHost",
            predicate="python_version",
            value="3.10",
            statement="RegressionHost runs Python 3.10 in production.",
            valid_from="2026-01-01T00:00:00Z",
        )
        assert prev_base["decision_type"] == "admit"

        # 2. Equivalent paraphrase confirming "3.10" across independent source -> MERGE
        m_dup, an_dup, prev_dup, app_dup = _ingest_analyze_preview_apply(
            client,
            source_id=inv_src["id"],
            entity_name="RegressionHost",
            predicate="python_version",
            value="3.10",
            statement="In production, RegressionHost executes on Python 3.10.",
            valid_from="2026-11-22T00:00:00Z",
        )
        assert m_dup["value"] == "3.10"
        assert isinstance(m_dup["value"], str)
        assert an_dup["overall_classification"] == "potential_duplicate"
        assert an_dup["candidates"][0]["structured_comparison"]["outcome"] == "exact_equal"
        assert prev_dup["decision_type"] == "merge"
        assert prev_dup["evidence_breakdown"]["distinct_supporting_sources"] == 2
        assert app_dup is not None

        # Active baseline retains "3.10" with both independent evidences & audit trail
        active_base = _latest_version(client, m_base["id"])
        assert active_base["status"] == "active"
        assert active_base["value"] == "3.10"
        ev_list = client.get(f"/api/v1/memories/{active_base['id']}/evidence").json()
        assert ev_list["total"] == 2
        assert {item["source"]["id"] for item in ev_list["items"]} == {
            rb_src["id"],
            inv_src["id"],
        }
        assert _latest_version(client, m_dup["id"])["status"] == "historical"

        audits = client.get(
            f"/api/v1/audit/events?memory_id={_latest_version(client, m_dup['id'])['id']}"
        ).json()
        assert any(e["event_type"] == "reconciliation_applied" for e in audits["items"])

        # 3. Python "3.1" MUST remain distinct from "3.10" (not equal, not merged)
        m_31, an_31, prev_31, _ = _ingest_analyze_preview_apply(
            client,
            source_id=inv_src["id"],
            entity_name="RegressionHost",
            predicate="python_version",
            value="3.1",
            statement="RegressionHost runs Python 3.1 in production.",
            valid_from="2026-11-25T00:00:00Z",
            apply_now=False,
        )
        assert m_31["value"] == "3.1"
        assert an_31["candidates"][0]["structured_comparison"]["outcome"] == "unequal_single_valued"
        assert prev_31["decision_type"] != "merge"

        # 4. Legitimate upgrade "3.10" -> "3.12" -> REPLACE preserving "3.10" history
        m_312, _, prev_312, _ = _ingest_analyze_preview_apply(
            client,
            source_id=inv_src["id"],
            entity_name="RegressionHost",
            predicate="python_version",
            value="3.12",
            statement="RegressionHost upgraded to Python 3.12 in production.",
            valid_from="2026-12-01T00:00:00Z",
        )
        assert prev_312["decision_type"] == "replace"
        assert _latest_version(client, m_base["id"])["status"] == "historical"
        assert _latest_version(client, m_base["id"])["value"] == "3.10"
        assert _latest_version(client, m_312["id"])["status"] == "active"
        assert _latest_version(client, m_312["id"])["value"] == "3.12"

        # 5. Numeric predicates preserve numeric comparison, MERGE, and REPLACE
        _, _, prev_port1, _ = _ingest_analyze_preview_apply(
            client,
            source_id=rb_src["id"],
            entity_name="NumericHost",
            predicate="port",
            value=8080,
            statement="NumericHost listens on port 8080.",
            valid_from="2026-01-01T00:00:00Z",
        )
        assert prev_port1["decision_type"] in ("admit", "coexist")

        m_port_dup, _, prev_port_dup, _ = _ingest_analyze_preview_apply(
            client,
            source_id=inv_src["id"],
            entity_name="NumericHost",
            predicate="port",
            value=8080,
            statement="NumericHost service port is 8080.",
            valid_from="2026-02-01T00:00:00Z",
        )
        assert m_port_dup["value"] == 8080
        assert prev_port_dup["decision_type"] == "merge"

        _, _, prev_mem1, _ = _ingest_analyze_preview_apply(
            client,
            source_id=rb_src["id"],
            entity_name="NumericHost",
            predicate="memory_limit_gb",
            value=16.5,
            statement="NumericHost memory limit is 16.5 GB.",
            valid_from="2026-01-01T00:00:00Z",
        )
        assert prev_mem1["decision_type"] in ("admit", "coexist")

        m_mem2, _, prev_mem2, _ = _ingest_analyze_preview_apply(
            client,
            source_id=inv_src["id"],
            entity_name="NumericHost",
            predicate="memory_limit_gb",
            value=32.5,
            statement="NumericHost memory limit upgraded to 32.5 GB.",
            valid_from="2026-03-01T00:00:00Z",
        )
        assert prev_mem2["decision_type"] == "replace"
        assert _latest_version(client, m_mem2["id"])["value"] == 32.5
