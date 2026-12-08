"""Reproducible Phase 3 demonstration script exercising all 10 scenarios (A-J).

Runs against an isolated temporary SQLite database using real local ML models,
real ingestion, real Phase 2 analysis, and real Phase 3 preview/apply/temporal
services. Never bypasses the reconciliation engine or fabricates AI results.

Usage:
    cd d:\\MemoryMesh\\backend
    .\\.venv\\Scripts\\python.exe -m scripts.demo_phase3
"""

from __future__ import annotations

from datetime import UTC, datetime
import json
from pathlib import Path
import sys
import tempfile

from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.exceptions import ConflictError
from app.db.base import Base
from app.db.session import create_db_engine, create_session_factory
from app.models.enums import SourceType
from app.schemas.memory import MemoryIngestRequest
from app.schemas.source import SourceCreateRequest
from app.services.ai.analysis_service import analyze_memory_claim_sync
from app.services.ai.model_registry import ModelRegistry
from app.services.ingestion_service import ingest_memory_claim
from app.services.reconciliation.service import (
    apply_reconciliation_decision,
    preview_reconciliation_decision,
)
from app.services.retrieval.temporal_query import query_temporal_memories
from app.services.source_service import create_source


def run_phase3_demo() -> dict[str, object]:
    base_settings = get_settings()
    with tempfile.TemporaryDirectory(prefix="memorymesh_p3_demo_") as tmp_dir:
        db_path = Path(tmp_dir) / "demo_phase3.db"
        db_url = f"sqlite:///{db_path.as_posix()}"
        settings = Settings(
            environment="test",
            database_url=db_url,
            model_cache_dir=base_settings.model_cache_dir,
            ai_offline_only=True,
        )
        engine = create_db_engine(db_url)
        Base.metadata.create_all(bind=engine)
        session_factory = create_session_factory(engine)
        registry = ModelRegistry(settings)
        registry.ensure_models_ready(allow_download=False)

        def _execute_demo(db: Session) -> dict[str, object]:
            # Register synthetic sources
            prod_inv = create_source(
                db,
                SourceCreateRequest(
                    name="synthetic-prod-inventory",
                    source_type=SourceType.SYSTEM,
                    description="[SYNTHETIC DEMO] Production inventory collector.",
                    trust_weight=0.92,
                ),
            )
            deploy_rb = create_source(
                db,
                SourceCreateRequest(
                    name="synthetic-deploy-runbook",
                    source_type=SourceType.DOCUMENT,
                    description="[SYNTHETIC DEMO] Deployment runbook.",
                    trust_weight=0.80,
                ),
            )
            chat_src = create_source(
                db,
                SourceCreateRequest(
                    name="synthetic-chat-rumor",
                    source_type=SourceType.HUMAN,
                    description="[SYNTHETIC DEMO] Unverified chat report.",
                    trust_weight=0.35,
                ),
            )
            qa_ci = create_source(
                db,
                SourceCreateRequest(
                    name="synthetic-qa-ci",
                    source_type=SourceType.TELEMETRY,
                    description="[SYNTHETIC DEMO] Testing CI probe.",
                    trust_weight=0.88,
                ),
            )
            peer_mon = create_source(
                db,
                SourceCreateRequest(
                    name="synthetic-region-monitor-a",
                    source_type=SourceType.TELEMETRY,
                    description="[SYNTHETIC DEMO] Regional monitor A.",
                    trust_weight=0.84,
                ),
            )
            peer_mon_b = create_source(
                db,
                SourceCreateRequest(
                    name="synthetic-region-monitor-b",
                    source_type=SourceType.TELEMETRY,
                    description="[SYNTHETIC DEMO] Regional monitor B.",
                    trust_weight=0.83,
                ),
            )

            def _ingest_analyze_preview_apply(req: MemoryIngestRequest, ikey: str):
                ing = ingest_memory_claim(db, req, idempotency_key=ikey)
                an = analyze_memory_claim_sync(
                    db,
                    memory_id=ing.memory.id,
                    registry=registry,
                    settings=settings,
                )
                prev = preview_reconciliation_decision(
                    db,
                    memory_id=ing.memory.id,
                    analysis_id=an.id,
                    settings=settings,
                )
                app_dec, _ = apply_reconciliation_decision(
                    db, decision_id=prev.id, settings=settings
                )
                return ing, an, prev, app_dec

            # Baseline Server A Python 3.10 (valid Jan 1)
            ing_310, _, _, dec_310 = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.10",
                    statement="[SYNTHETIC DEMO] Server A runs Python 3.10 in production.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 1, 1, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text="[SYNTHETIC DEMO] Production inventory confirms Server A runs Python 3.10.",
                    source_ref="demo-jan-310",
                    source_event_at=datetime(2026, 1, 1, 1, 0, tzinfo=UTC),
                ),
                "demo-p3-a-310",
            )
            t_before_replace = datetime.now(UTC)

            # A. REPLACE: Python 3.12 (valid Nov 20)
            ing_312, _, _, dec_312 = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.12",
                    statement="[SYNTHETIC DEMO] Server A upgraded to Python 3.12 in production.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 11, 20, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text="[SYNTHETIC DEMO] Release runbook records Server A upgrade to Python 3.12.",
                    source_ref="demo-nov-312",
                    source_event_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
                ),
                "demo-p3-a-312",
            )
            t_after_replace = datetime.now(UTC)

            # B. REJECT: low-trust Python 3.9
            _, _, _, dec_39 = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.9",
                    statement="[SYNTHETIC DEMO] Server A runs Python 3.9 in production.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 11, 25, tzinfo=UTC),
                    source_id=chat_src.id,
                    original_text="[SYNTHETIC DEMO] Chat rumor said Server A is on Python 3.9.",
                ),
                "demo-p3-b-39",
            )

            # C. COEXIST: Server A testing Python 3.11
            _, _, _, dec_coexist = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.11",
                    statement="[SYNTHETIC DEMO] Server A runs Python 3.11 in testing.",
                    context={"environment": "testing"},
                    valid_from=datetime(2026, 2, 1, tzinfo=UTC),
                    source_id=qa_ci.id,
                    original_text="[SYNTHETIC DEMO] QA CI reports Python 3.11 on Server A testing.",
                    source_ref="demo-ci-311",
                    source_event_at=datetime(2026, 2, 1, 10, 0, tzinfo=UTC),
                ),
                "demo-p3-c-testing",
            )

            # D. MERGE: Equivalent production Python 3.12 from second source
            _, _, _, dec_merge = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.12",
                    statement="[SYNTHETIC DEMO] In production, Server A executes on Python 3.12.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 11, 22, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text="[SYNTHETIC DEMO] Inventory re-confirmed Python 3.12 on Server A.",
                    source_ref="demo-inv-312",
                    source_event_at=datetime(2026, 11, 22, 8, 0, tzinfo=UTC),
                ),
                "demo-p3-d-merge",
            )

            # E. MODIFY: Structured object attribute enrichment
            _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="runtime_profile",
                    value={"python": "3.12"},
                    statement="[SYNTHETIC DEMO] Server A runtime profile specifies Python 3.12.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 11, 20, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text="[SYNTHETIC DEMO] Profile part 1.",
                    source_ref="demo-prof-1",
                ),
                "demo-p3-e-base",
            )
            _, _, _, dec_modify = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="runtime_profile",
                    value={"ssl": "openssl3"},
                    statement="[SYNTHETIC DEMO] Server A runtime profile uses openssl3.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 11, 20, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text="[SYNTHETIC DEMO] Profile part 2 adds ssl=openssl3.",
                    source_ref="demo-prof-2",
                ),
                "demo-p3-e-modify",
            )

            # F. DISPUTE: Two equally credible conflicting claims
            _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server B",
                    entity_type="server",
                    predicate="primary_region",
                    value="us-east",
                    statement="[SYNTHETIC DEMO] Server B primary region is us-east.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 11, 1, tzinfo=UTC),
                    source_id=peer_mon.id,
                    original_text="[SYNTHETIC DEMO] Monitor A sees us-east.",
                    source_ref="mon-a-1",
                    source_event_at=datetime(2026, 11, 1, 12, 0, tzinfo=UTC),
                ),
                "demo-p3-f-1",
            )
            _, _, _, dec_dispute = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server B",
                    entity_type="server",
                    predicate="primary_region",
                    value="eu-west",
                    statement="[SYNTHETIC DEMO] Server B primary region is eu-west.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 11, 1, tzinfo=UTC),
                    source_id=peer_mon_b.id,
                    original_text="[SYNTHETIC DEMO] Monitor B sees eu-west.",
                    source_ref="mon-b-1",
                    source_event_at=datetime(2026, 11, 1, 12, 5, tzinfo=UTC),
                ),
                "demo-p3-f-2",
            )

            # G. NEEDS_REVIEW: Missing context on conflicting claim
            _, _, _, dec_review = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.8",
                    statement="[SYNTHETIC DEMO] Server A runs Python 3.8.",
                    context={},
                    valid_from=datetime(2026, 11, 25, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text="[SYNTHETIC DEMO] Ambiguous report omitting environment.",
                ),
                "demo-p3-g-review",
            )

            # H. HISTORICAL INSERTION: Delayed bounded 2025 fact
            _, _, _, dec_hist = _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.8",
                    statement="[SYNTHETIC DEMO] During late 2025 Server A ran Python 3.8 in production.",
                    context={"environment": "production"},
                    valid_from=datetime(2025, 6, 1, tzinfo=UTC),
                    valid_to=datetime(2025, 12, 31, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text="[SYNTHETIC DEMO] Archived 2025 audit shows Python 3.8.",
                    source_ref="demo-2025-arch",
                    source_event_at=datetime(2025, 10, 1, 0, 0, tzinfo=UTC),
                ),
                "demo-p3-h-historical",
            )

            # I. TIME MACHINE QUERIES
            tm_nov25_before = query_temporal_memories(
                db,
                entity_name="Server A",
                predicate="python_version",
                context={"environment": "production"},
                valid_at=datetime(2026, 11, 25, tzinfo=UTC),
                known_at=t_before_replace,
            )
            tm_nov25_after = query_temporal_memories(
                db,
                entity_name="Server A",
                predicate="python_version",
                context={"environment": "production"},
                valid_at=datetime(2026, 11, 25, tzinfo=UTC),
                known_at=t_after_replace,
            )
            tm_nov10_after = query_temporal_memories(
                db,
                entity_name="Server A",
                predicate="python_version",
                context={"environment": "production"},
                valid_at=datetime(2026, 11, 10, tzinfo=UTC),
                known_at=t_after_replace,
            )

            # J. STALE PREVIEW: preview A then mutate state via B then apply A -> 409
            ing_stale = ingest_memory_claim(
                db,
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.13",
                    statement="[SYNTHETIC DEMO] Server A runs Python 3.13 in production.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 12, 1, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text="[SYNTHETIC DEMO] Candidate 3.13 preview.",
                ),
                idempotency_key="demo-p3-j-stale",
            )
            an_stale = analyze_memory_claim_sync(
                db, memory_id=ing_stale.memory.id, registry=registry, settings=settings
            )
            prev_stale = preview_reconciliation_decision(
                db, memory_id=ing_stale.memory.id, analysis_id=an_stale.id, settings=settings
            )
            # Apply another update first to invalidate prev_stale
            _ingest_analyze_preview_apply(
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.14",
                    statement="[SYNTHETIC DEMO] Server A upgraded to Python 3.14 in production.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 12, 2, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text="[SYNTHETIC DEMO] Intervening upgrade to 3.14.",
                ),
                "demo-p3-j-intervening",
            )
            stale_error_code = None
            try:
                apply_reconciliation_decision(
                    db, decision_id=prev_stale.id, settings=settings
                )
            except ConflictError as exc:
                stale_error_code = exc.code

            summary = {
                "A_replace": dec_312.decision_type,
                "B_reject": dec_39.decision_type,
                "C_coexist": dec_coexist.decision_type,
                "D_merge": dec_merge.decision_type,
                "E_modify": dec_modify.decision_type,
                "F_dispute": dec_dispute.decision_type,
                "G_needs_review": dec_review.decision_type,
                "H_historical_insertion": {
                    "decision_type": dec_hist.decision_type,
                    "to_status": dec_hist.proposed_changes_json["incoming"]["to_status"],
                },
                "I_time_machine": {
                    "valid_nov25_known_before_replace": [
                        m.value_json for m in tm_nov25_before.authoritative_items
                    ],
                    "valid_nov25_known_after_replace": [
                        m.value_json for m in tm_nov25_after.authoritative_items
                    ],
                    "valid_nov10_known_after_replace": [
                        (m.value_json, m.status) for m in tm_nov10_after.authoritative_items
                    ],
                },
                "J_stale_preview_error_code": stale_error_code,
            }
            return summary

        try:
            with session_factory() as db:
                return _execute_demo(db)
        finally:
            engine.dispose()


def main() -> int:
    result = run_phase3_demo()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
