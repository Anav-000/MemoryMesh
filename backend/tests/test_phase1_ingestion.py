"""Comprehensive Phase 1 tests for persistence, ingestion, provenance, and migrations."""

from __future__ import annotations

from datetime import UTC, datetime
import os
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
import pytest
from sqlalchemy import inspect, select
from sqlalchemy.exc import IntegrityError

from app.core.canonical import compute_text_sha256
from app.db.session import create_db_engine
from app.models.audit_event import AuditEvent
from app.models.entity import Entity
from app.models.enums import RelationshipType
from app.models.evidence import Evidence
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.schemas.memory import MemoryIngestRequest
from app.services.ingestion_service import ingest_memory_claim
from scripts.seed_demo import seed_demo_data


def _create_source(
    client: TestClient,
    *,
    name: str = "prod-inventory",
    source_type: str = "system",
    trust_weight: float = 0.9,
) -> dict:
    resp = client.post(
        "/api/v1/sources",
        json={
            "name": name,
            "source_type": source_type,
            "description": "Test provenance source",
            "trust_weight": trust_weight,
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_source_creation_and_duplicate_conflict(test_client: TestClient) -> None:
    created = _create_source(test_client, name="ci-telemetry", trust_weight=0.85)
    assert created["name"] == "ci-telemetry"
    assert created["trust_weight"] == 0.85

    fetched = test_client.get(f"/api/v1/sources/{created['id']}")
    assert fetched.status_code == 200
    assert fetched.json()["id"] == created["id"]

    duplicate = test_client.post(
        "/api/v1/sources",
        json={
            "name": "ci-telemetry",
            "source_type": "system",
            "trust_weight": 0.5,
        },
    )
    assert duplicate.status_code == 409
    assert duplicate.json()["error"]["code"] == "source_already_exists"


@pytest.mark.parametrize("bad_weight", [-0.01, 1.01, 2.5])
def test_source_trust_weight_range_validation(
    test_client: TestClient, bad_weight: float
) -> None:
    resp = test_client.post(
        "/api/v1/sources",
        json={
            "name": f"bad-source-{bad_weight}",
            "source_type": "human",
            "trust_weight": bad_weight,
        },
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


def test_successful_structured_ingestion_pending_and_unknown_confidence(
    test_client: TestClient,
) -> None:
    source = _create_source(test_client, name="prod-inv", trust_weight=0.92)
    payload = {
        "entity_name": "Server A",
        "entity_type": "server",
        "predicate": "python_version",
        "value": "3.10",
        "statement": "Server A uses Python 3.10.",
        "context": {"environment": "production"},
        "valid_from": "2026-01-01T00:00:00Z",
        "source_id": source["id"],
        "original_text": "Production inventory confirms Server A runs Python 3.10.",
        "source_ref": "inv-2026-01",
        "source_event_at": "2026-01-01T00:05:00Z",
    }

    resp = test_client.post(
        "/api/v1/memories/ingest",
        json=payload,
        headers={"X-Request-ID": "req-ingest-001"},
    )
    assert resp.status_code == 201, resp.text
    body = resp.json()
    memory = body["memory"]
    evidence = body["evidence"]

    assert body["idempotent_replay"] is False
    assert memory["status"] == "pending"
    assert memory["confidence_score"] is None
    assert memory["confidence_method"] is None
    assert memory["version_number"] == 1
    assert memory["entity"]["normalized_name"] == "server a"
    assert memory["normalized_predicate"] == "python_version"
    assert memory["canonical_context_key"] == '{"environment":"production"}'

    # Valid time vs recorded time vs source event time distinction
    assert memory["valid_from"].startswith("2026-01-01T00:00:00")
    assert not memory["recorded_from"].startswith("2026-01-01")
    assert evidence["source_event_at"].startswith("2026-01-01T00:05:00")

    # Original evidence preservation
    assert evidence["original_text"] == payload["original_text"]
    assert evidence["content_hash"] == compute_text_sha256(payload["original_text"])
    assert evidence["source"]["id"] == source["id"]


def test_rejects_client_supplied_internal_lifecycle_fields(
    test_client: TestClient,
) -> None:
    source = _create_source(test_client)
    resp = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Server A",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.10",
            "statement": "Server A uses Python 3.10.",
            "context": {"environment": "production"},
            "source_id": source["id"],
            "original_text": "Attempt to spoof internal status.",
            "status": "active",
            "confidence_score": 0.99,
        },
    )
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == "validation_error"


def test_entity_normalization_and_distinct_entity_isolation(
    test_client: TestClient,
) -> None:
    source = _create_source(test_client)

    r1 = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "  Server   A ",
            "entity_type": "server",
            "predicate": "Python Version",
            "value": "3.10",
            "statement": "Server A runs Python 3.10.",
            "context": {},
            "source_id": source["id"],
            "original_text": "Fact 1",
        },
    )
    r2 = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "server a",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.12",
            "statement": "Server A runs Python 3.12.",
            "context": {},
            "source_id": source["id"],
            "original_text": "Fact 2",
        },
    )
    r3 = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Server B",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.11",
            "statement": "Server B runs Python 3.11.",
            "context": {},
            "source_id": source["id"],
            "original_text": "Fact 3",
        },
    )

    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 201

    assert r1.json()["memory"]["entity"]["id"] == r2.json()["memory"]["entity"]["id"]
    assert r1.json()["memory"]["entity"]["id"] != r3.json()["memory"]["entity"]["id"]
    assert r1.json()["memory"]["normalized_predicate"] == "python_version"

    entities = test_client.get("/api/v1/entities").json()
    assert entities["total"] == 2


def test_distinct_context_preservation_and_canonicalization(
    test_client: TestClient,
) -> None:
    source = _create_source(test_client)

    prod = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Server A",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.10",
            "statement": "Server A production uses 3.10.",
            "context": {"region": "us-east", "environment": "production"},
            "source_id": source["id"],
            "original_text": "Prod telemetry",
        },
    )
    testing = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Server A",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.11",
            "statement": "Server A testing uses 3.11.",
            "context": {"environment": "testing", "region": "us-east"},
            "source_id": source["id"],
            "original_text": "Testing telemetry",
        },
    )

    assert prod.status_code == 201
    assert testing.status_code == 201
    assert (
        prod.json()["memory"]["canonical_context_key"]
        == '{"environment":"production","region":"us-east"}'
    )
    assert (
        testing.json()["memory"]["canonical_context_key"]
        == '{"environment":"testing","region":"us-east"}'
    )

    filtered = test_client.get(
        "/api/v1/memories",
        params={"context": '{"region":"us-east","environment":"testing"}'},
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    assert filtered.json()["items"][0]["value"] == "3.11"


def test_invalid_temporal_boundary_and_naive_datetime_rejected(
    test_client: TestClient,
) -> None:
    source = _create_source(test_client)

    inverted = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Server A",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.10",
            "statement": "Invalid interval.",
            "context": {},
            "valid_from": "2026-05-01T00:00:00Z",
            "valid_to": "2026-05-01T00:00:00Z",
            "source_id": source["id"],
            "original_text": "Empty half-open interval.",
        },
    )
    assert inverted.status_code == 422

    naive = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Server A",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.10",
            "statement": "Naive timestamp.",
            "context": {},
            "valid_from": "2026-05-01T00:00:00",
            "source_id": source["id"],
            "original_text": "Missing tzinfo.",
        },
    )
    assert naive.status_code == 422


def test_unknown_source_rejection(test_client: TestClient) -> None:
    resp = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Server A",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.10",
            "statement": "Server A runs 3.10.",
            "context": {},
            "source_id": str(uuid4()),
            "original_text": "Unknown source.",
        },
    )
    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "source_not_found"


def test_idempotent_retry_and_conflict_on_payload_change(
    test_client: TestClient,
) -> None:
    source = _create_source(test_client)
    payload = {
        "entity_name": "Server A",
        "entity_type": "server",
        "predicate": "python_version",
        "value": "3.10",
        "statement": "Server A runs Python 3.10.",
        "context": {"environment": "production"},
        "valid_from": "2026-01-01T00:00:00Z",
        "source_id": source["id"],
        "original_text": "Inventory confirmed 3.10.",
    }
    headers = {"Idempotency-Key": "idem-key-123"}

    first = test_client.post("/api/v1/memories/ingest", json=payload, headers=headers)
    assert first.status_code == 201
    assert first.json()["idempotent_replay"] is False

    retry = test_client.post("/api/v1/memories/ingest", json=payload, headers=headers)
    assert retry.status_code == 200
    assert retry.json()["idempotent_replay"] is True
    assert retry.json()["memory"]["id"] == first.json()["memory"]["id"]
    assert retry.json()["evidence"]["id"] == first.json()["evidence"]["id"]

    # Mutate payload with same key -> HTTP 409 Conflict
    mutated = {**payload, "value": "3.12", "statement": "Server A runs Python 3.12."}
    conflict = test_client.post(
        "/api/v1/memories/ingest", json=mutated, headers=headers
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "idempotency_conflict"

    assert test_client.get("/api/v1/memories").json()["total"] == 1


def test_transaction_rollback_on_ingestion_failure(
    test_client: TestClient, db_session_factory
) -> None:
    source = _create_source(test_client)
    _, _, session_factory = db_session_factory

    with session_factory() as db:
        req = MemoryIngestRequest(
            entity_name="Rollback Server",
            entity_type="server",
            predicate="python_version",
            value="3.10",
            statement="Should roll back completely.",
            context={"environment": "production"},
            source_id=source["id"],
            original_text="Simulated failure after flush.",
        )

        with patch.object(
            db, "commit", side_effect=RuntimeError("simulated commit failure")
        ):
            with pytest.raises(RuntimeError, match="simulated commit failure"):
                ingest_memory_claim(db, req, idempotency_key="rollback-key-1")

    # Verify zero partial rows persisted
    with session_factory() as check_db:
        assert check_db.scalars(select(MemoryFact)).all() == []
        assert check_db.scalars(select(Evidence)).all() == []
        assert check_db.scalars(select(Entity)).all() == []


def test_listing_pagination_filtering_evidence_and_audit(
    test_client: TestClient,
) -> None:
    src1 = _create_source(test_client, name="src-one", trust_weight=0.9)
    src2 = _create_source(test_client, name="src-two", trust_weight=0.4)

    for idx, (ent, pred, val, src) in enumerate(
        [
            ("Server A", "python_version", "3.10", src1),
            ("Server A", "os_release", "24.04", src1),
            ("Server B", "python_version", "3.11", src2),
        ]
    ):
        res = test_client.post(
            "/api/v1/memories/ingest",
            json={
                "entity_name": ent,
                "entity_type": "server",
                "predicate": pred,
                "value": val,
                "statement": f"{ent} {pred} is {val}",
                "context": {"idx": idx},
                "source_id": src["id"],
                "original_text": f"Evidence {idx}",
            },
        )
        assert res.status_code == 201

    page1 = test_client.get("/api/v1/memories", params={"limit": 2, "offset": 0})
    assert page1.status_code == 200
    assert page1.json()["total"] == 3
    assert len(page1.json()["items"]) == 2
    assert page1.json()["summary"]["total_memories"] == 3
    assert page1.json()["summary"]["pending_memories"] == 3
    assert page1.json()["summary"]["total_sources"] == 2
    assert page1.json()["summary"]["total_entities"] == 2

    page2 = test_client.get("/api/v1/memories", params={"limit": 2, "offset": 2})
    assert len(page2.json()["items"]) == 1
    assert page2.json()["items"][0]["id"] not in {
        item["id"] for item in page1.json()["items"]
    }

    filtered = test_client.get(
        "/api/v1/memories",
        params={
            "entity_name": "server a",
            "predicate": "python_version",
            "status": "pending",
        },
    )
    assert filtered.status_code == 200
    assert filtered.json()["total"] == 1
    mem_id = filtered.json()["items"][0]["id"]

    ev_resp = test_client.get(f"/api/v1/memories/{mem_id}/evidence")
    assert ev_resp.status_code == 200
    assert ev_resp.json()["total"] == 1
    assert ev_resp.json()["items"][0]["original_text"] == "Evidence 0"

    audit_resp = test_client.get("/api/v1/audit/events", params={"limit": 10})
    assert audit_resp.status_code == 200
    # 2 source_registered + 3 memory_ingested
    assert audit_resp.json()["total"] == 5
    event_types = {e["event_type"] for e in audit_resp.json()["items"]}
    assert event_types == {"source_registered", "memory_ingested"}


def test_relationship_constraints_fk_self_ref_and_duplicates(
    test_client: TestClient, db_session_factory
) -> None:
    source = _create_source(test_client)
    m1 = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Server A",
            "entity_type": "server",
            "predicate": "python_version",
            "value": "3.10",
            "statement": "Server A runs 3.10.",
            "context": {},
            "source_id": source["id"],
            "original_text": "Base memory",
        },
    ).json()["memory"]["id"]
    m2 = test_client.post(
        "/api/v1/memories/ingest",
        json={
            "entity_name": "Gateway",
            "entity_type": "service",
            "predicate": "compat",
            "value": True,
            "statement": "Gateway depends on Server A Python 3.10.",
            "context": {},
            "source_id": source["id"],
            "original_text": "Dependent memory",
        },
    ).json()["memory"]["id"]

    _, _, session_factory = db_session_factory

    # 1. Invalid foreign key rejected
    with session_factory() as db:
        db.add(
            MemoryRelationship(
                from_memory_id=m2,
                to_memory_id=str(uuid4()),
                relationship_type=RelationshipType.DEPENDS_ON.value,
                created_at=datetime.now(UTC),
                metadata_json={},
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    # 2. Self-referencing edge rejected
    with session_factory() as db:
        db.add(
            MemoryRelationship(
                from_memory_id=m1,
                to_memory_id=m1,
                relationship_type=RelationshipType.DEPENDS_ON.value,
                created_at=datetime.now(UTC),
                metadata_json={},
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    # 3. Valid edge succeeds; duplicate identical edge rejected
    with session_factory() as db:
        db.add(
            MemoryRelationship(
                from_memory_id=m2,
                to_memory_id=m1,
                relationship_type=RelationshipType.DEPENDS_ON.value,
                created_at=datetime.now(UTC),
                metadata_json={"note": "m2 depends_on m1"},
            )
        )
        db.commit()

    with session_factory() as db:
        db.add(
            MemoryRelationship(
                from_memory_id=m2,
                to_memory_id=m1,
                relationship_type=RelationshipType.DEPENDS_ON.value,
                created_at=datetime.now(UTC),
                metadata_json={},
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

    rel_resp = test_client.get(f"/api/v1/memories/{m2}/relationships")
    assert rel_resp.status_code == 200
    assert len(rel_resp.json()["outgoing"]) == 1
    assert rel_resp.json()["outgoing"][0]["to_memory_id"] == m1


def test_demo_seed_script_is_idempotent(db_session_factory) -> None:
    _, _, session_factory = db_session_factory

    with session_factory() as db:
        first = seed_demo_data(db)
        assert first["memories_seeded"] == 6
        assert first["memories_replayed"] == 0

    with session_factory() as db:
        second = seed_demo_data(db)
        assert second["memories_seeded"] == 0
        assert second["memories_replayed"] == 6
        assert len(db.scalars(select(MemoryFact)).all()) == 6
        assert len(db.scalars(select(MemoryRelationship)).all()) == 1


def test_alembic_upgrade_downgrade_reupgrade(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "alembic_verify.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    previous_db_url = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = db_url
    try:
        from app.core.config import get_settings

        get_settings.cache_clear()
        command.upgrade(alembic_cfg, "head")

        engine = create_db_engine(db_url)
        tables = set(inspect(engine).get_table_names())
        engine.dispose()
        assert {
            "entities",
            "sources",
            "memory_facts",
            "evidences",
            "memory_relationships",
            "audit_events",
            "ingestion_records",
        }.issubset(tables)

        command.downgrade(alembic_cfg, "0001_phase_0_baseline")
        engine = create_db_engine(db_url)
        tables_after_downgrade = set(inspect(engine).get_table_names())
        engine.dispose()
        assert "memory_facts" not in tables_after_downgrade

        command.upgrade(alembic_cfg, "head")
        engine = create_db_engine(db_url)
        tables_after_reupgrade = set(inspect(engine).get_table_names())
        engine.dispose()
        assert "memory_facts" in tables_after_reupgrade
    finally:
        if previous_db_url is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous_db_url
        from app.core.config import get_settings

        get_settings.cache_clear()
