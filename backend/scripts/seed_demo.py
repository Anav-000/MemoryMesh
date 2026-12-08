"""Reproducible, idempotent Phase 1 demonstration seed script.

Uses real database/service operations (`create_source` and `ingest_memory_claim`).
All seeded entries are clearly marked as `[SYNTHETIC DEMO]` data. Does NOT run
automatically during application startup and does NOT fabricate AI decisions.
"""

from __future__ import annotations

from datetime import UTC, datetime
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import ensure_sqlite_directory, get_settings
from app.db.session import SessionLocal
from app.models.audit_event import AuditEvent
from app.models.enums import MemoryStatus, RelationshipType, SourceType
from app.models.memory import MemoryFact
from app.models.relationship import MemoryRelationship
from app.models.source import Source
from app.schemas.memory import MemoryIngestRequest
from app.schemas.source import SourceCreateRequest
from app.services.ingestion_service import ingest_memory_claim
from app.services.source_service import create_source


def _get_or_create_demo_source(
    db: Session,
    *,
    name: str,
    source_type: SourceType,
    description: str,
    trust_weight: float,
) -> Source:
    existing = db.scalar(select(Source).where(Source.name == name))
    if existing is not None:
        return existing
    return create_source(
        db,
        SourceCreateRequest(
            name=name,
            source_type=source_type,
            description=description,
            trust_weight=trust_weight,
        ),
        request_id="demo-seed-v1",
    )


def _establish_explicit_fixture_baseline(
    db: Session,
    *,
    memory_id: str,
) -> None:
    """Explicitly mark a single fixture baseline as active via a documented fixture event.

    This is strictly a seed fixture mechanism for demonstrating mixed statuses and
    dependency linkage; it does NOT simulate or substitute for AI reconciliation.
    """
    memory = db.scalar(select(MemoryFact).where(MemoryFact.id == memory_id))
    if memory is None or memory.status == MemoryStatus.ACTIVE.value:
        return

    memory.status = MemoryStatus.ACTIVE.value
    db.add(
        AuditEvent(
            event_type="fixture_baseline_marked",
            memory_id=memory.id,
            request_id="demo-seed-v1",
            created_at=datetime.now(UTC),
            event_data={
                "fixture_mechanism": "explicit_demo_seed_fixture",
                "synthetic_demo": True,
                "previous_status": MemoryStatus.PENDING.value,
                "new_status": MemoryStatus.ACTIVE.value,
                "note": "Established by seed fixture only; NOT produced by AI reconciliation.",
            },
        )
    )
    db.commit()


def _ensure_demo_relationship(
    db: Session,
    *,
    from_memory_id: str,
    to_memory_id: str,
    relationship_type: RelationshipType,
    metadata: dict[str, object],
) -> None:
    existing = db.scalar(
        select(MemoryRelationship).where(
            MemoryRelationship.from_memory_id == from_memory_id,
            MemoryRelationship.to_memory_id == to_memory_id,
            MemoryRelationship.relationship_type == relationship_type.value,
        )
    )
    if existing is not None:
        return

    now = datetime.now(UTC)
    rel = MemoryRelationship(
        from_memory_id=from_memory_id,
        to_memory_id=to_memory_id,
        relationship_type=relationship_type.value,
        created_at=now,
        metadata_json=metadata,
    )
    db.add(rel)
    db.add(
        AuditEvent(
            event_type="relationship_recorded",
            memory_id=from_memory_id,
            request_id="demo-seed-v1",
            created_at=now,
            event_data={
                "synthetic_demo": True,
                "from_memory_id": from_memory_id,
                "to_memory_id": to_memory_id,
                "relationship_type": relationship_type.value,
            },
        )
    )
    db.commit()


def seed_demo_data(db: Session) -> dict[str, object]:
    """Idempotently seed synthetic Phase 1 demonstration sources, memories, and dependency edge."""
    prod_inventory = _get_or_create_demo_source(
        db,
        name="synthetic-prod-inventory",
        source_type=SourceType.SYSTEM,
        description="[SYNTHETIC DEMO] Automated production host inventory collector.",
        trust_weight=0.92,
    )
    deploy_runbook = _get_or_create_demo_source(
        db,
        name="synthetic-deploy-runbook",
        source_type=SourceType.DOCUMENT,
        description="[SYNTHETIC DEMO] Release engineering deployment specification.",
        trust_weight=0.80,
    )
    chat_rumor = _get_or_create_demo_source(
        db,
        name="synthetic-chat-report",
        source_type=SourceType.HUMAN,
        description="[SYNTHETIC DEMO] Unverified ad-hoc chat message (low heuristic weight).",
        trust_weight=0.35,
    )
    qa_ci = _get_or_create_demo_source(
        db,
        name="synthetic-qa-ci",
        source_type=SourceType.TELEMETRY,
        description="[SYNTHETIC DEMO] Testing environment CI runtime probe.",
        trust_weight=0.88,
    )

    claims = [
        (
            "demo-seed-v1-server-a-py310",
            MemoryIngestRequest(
                entity_name="Server A",
                entity_type="server",
                predicate="python_version",
                value="3.10",
                statement="[SYNTHETIC DEMO] Server A runs Python 3.10 in production.",
                context={"environment": "production", "synthetic_demo": True},
                valid_from=datetime(2026, 1, 1, 0, 0, tzinfo=UTC),
                source_id=prod_inventory.id,
                original_text="[SYNTHETIC DEMO] Production inventory snapshot confirms Server A runs Python 3.10.",
                source_ref="demo-inv-2026-01",
                source_event_at=datetime(2026, 1, 1, 0, 5, tzinfo=UTC),
                metadata={"synthetic_demo": True, "scenario": "baseline_fact"},
            ),
        ),
        (
            "demo-seed-v1-server-a-py312",
            MemoryIngestRequest(
                entity_name="Server A",
                entity_type="server",
                predicate="python_version",
                value="3.12",
                statement="[SYNTHETIC DEMO] Server A upgraded to Python 3.12 in production.",
                context={"environment": "production", "synthetic_demo": True},
                valid_from=datetime(2026, 6, 1, 0, 0, tzinfo=UTC),
                source_id=deploy_runbook.id,
                original_text="[SYNTHETIC DEMO] Release runbook v2.4 records Server A runtime upgrade to Python 3.12.",
                source_ref="demo-runbook-2026-06",
                source_event_at=datetime(2026, 6, 1, 9, 30, tzinfo=UTC),
                metadata={"synthetic_demo": True, "scenario": "later_update_pending"},
            ),
        ),
        (
            "demo-seed-v1-server-a-py39-unverified",
            MemoryIngestRequest(
                entity_name="Server A",
                entity_type="server",
                predicate="python_version",
                value="3.9",
                statement="[SYNTHETIC DEMO] Unverified claim that Server A runs Python 3.9 in production.",
                context={"environment": "production", "synthetic_demo": True},
                valid_from=datetime(2026, 6, 15, 0, 0, tzinfo=UTC),
                source_id=chat_rumor.id,
                original_text="[SYNTHETIC DEMO] Someone in chat thought Server A might still be on Python 3.9.",
                source_ref="demo-chat-msg-418",
                source_event_at=datetime(2026, 6, 15, 14, 20, tzinfo=UTC),
                metadata={"synthetic_demo": True, "scenario": "low_trust_contradiction"},
            ),
        ),
        (
            "demo-seed-v1-server-a-testing-py311",
            MemoryIngestRequest(
                entity_name="Server A",
                entity_type="server",
                predicate="python_version",
                value="3.11",
                statement="[SYNTHETIC DEMO] Server A runs Python 3.11 in the testing environment.",
                context={"environment": "testing", "synthetic_demo": True},
                valid_from=datetime(2026, 2, 1, 0, 0, tzinfo=UTC),
                source_id=qa_ci.id,
                original_text="[SYNTHETIC DEMO] Testing CI probe observed Python 3.11.9 on Server A staging runner.",
                source_ref="demo-ci-build-884",
                source_event_at=datetime(2026, 2, 1, 10, 0, tzinfo=UTC),
                metadata={"synthetic_demo": True, "scenario": "distinct_context"},
            ),
        ),
        (
            "demo-seed-v1-server-b-py311",
            MemoryIngestRequest(
                entity_name="Server B",
                entity_type="server",
                predicate="python_version",
                value="3.11",
                statement="[SYNTHETIC DEMO] Server B runs Python 3.11 in production.",
                context={"environment": "production", "synthetic_demo": True},
                valid_from=datetime(2026, 3, 1, 0, 0, tzinfo=UTC),
                source_id=prod_inventory.id,
                original_text="[SYNTHETIC DEMO] Production inventory reports Server B operates on Python 3.11.",
                source_ref="demo-inv-2026-03",
                source_event_at=datetime(2026, 3, 1, 8, 0, tzinfo=UTC),
                metadata={"synthetic_demo": True, "scenario": "distinct_entity"},
            ),
        ),
        (
            "demo-seed-v1-gateway-compat",
            MemoryIngestRequest(
                entity_name="Gateway Compatibility Assessment",
                entity_type="assessment",
                predicate="runtime_compatibility",
                value={"compatible": True, "assumed_server": "Server A", "assumed_python": "3.10"},
                statement="[SYNTHETIC DEMO] Gateway SDK compatibility verified assuming Server A runs Python 3.10.",
                context={"environment": "production", "synthetic_demo": True},
                valid_from=datetime(2026, 1, 10, 0, 0, tzinfo=UTC),
                source_id=deploy_runbook.id,
                original_text="[SYNTHETIC DEMO] Compatibility sign-off for Gateway SDK relies on Server A running Python 3.10.",
                source_ref="demo-compat-2026-01",
                source_event_at=datetime(2026, 1, 10, 11, 0, tzinfo=UTC),
                metadata={"synthetic_demo": True, "scenario": "dependent_claim"},
            ),
        ),
    ]

    results = {}
    new_count = 0
    replay_count = 0
    for key, req in claims:
        res = ingest_memory_claim(
            db,
            req,
            idempotency_key=key,
            request_id="demo-seed-v1",
        )
        results[key] = res
        if res.idempotent_replay:
            replay_count += 1
        else:
            new_count += 1

    baseline_id = str(results["demo-seed-v1-server-a-py310"].memory.id)
    compat_id = str(results["demo-seed-v1-gateway-compat"].memory.id)

    _establish_explicit_fixture_baseline(db, memory_id=baseline_id)
    _ensure_demo_relationship(
        db,
        from_memory_id=compat_id,
        to_memory_id=baseline_id,
        relationship_type=RelationshipType.DEPENDS_ON,
        metadata={
            "synthetic_demo": True,
            "convention": "A depends_on B means A may require review when B changes.",
        },
    )

    return {
        "sources_ready": 4,
        "memories_seeded": new_count,
        "memories_replayed": replay_count,
        "baseline_memory_id": baseline_id,
        "dependent_memory_id": compat_id,
    }


def main() -> int:
    settings = get_settings()
    ensure_sqlite_directory(settings.database_url)
    db = SessionLocal()
    try:
        summary = seed_demo_data(db)
        print(f"MemoryMesh demo seed complete: {summary}")
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
