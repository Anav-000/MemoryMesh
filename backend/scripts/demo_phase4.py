"""Reproducible Phase 4 demonstration script exercising dynamic graph & dependency impact.

Uses an isolated synthetic SQLite database and real ingestion, Phase 2 ML analysis,
Phase 3 reconciliation, and Phase 4 NetworkX dependency/impact services.

Usage:
    cd d:\\MemoryMesh\\backend
    .\\.venv\\Scripts\\python.exe -m scripts.demo_phase4
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
import tempfile
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.db.base import Base
from app.db.session import create_db_engine, create_session_factory
from app.models.audit_event import AuditEvent
from app.models.enums import MemoryStatus, SourceType
from app.models.impact import ImpactReport
from app.schemas.memory import MemoryIngestRequest
from app.schemas.source import SourceCreateRequest
from app.services.ai.analysis_service import analyze_memory_claim_sync
from app.services.ai.model_registry import ModelRegistry
from app.services.graph.dependency_service import (
    get_memory_dependencies,
    register_dependency,
)
from app.services.graph.graph_builder import build_knowledge_graph
from app.services.graph.impact_service import preview_dependency_impact
from app.services.ingestion_service import ingest_memory_claim
from app.services.reconciliation.service import (
    apply_reconciliation_decision,
    preview_reconciliation_decision,
)
from app.services.retrieval.context_retrieval import retrieve_context_aware_memories
from app.services.retrieval.temporal_query import (
    get_memory_version_lineage,
    query_temporal_memories,
)
from app.services.source_service import create_source


def run_phase4_demo() -> dict[str, object]:
    base_settings = get_settings()
    with tempfile.TemporaryDirectory(prefix="memorymesh_p4_demo_") as tmp_dir:
        db_path = Path(tmp_dir) / "demo_phase4.db"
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
                    trust_weight=0.85,
                ),
            )

            def _establish_active(req: MemoryIngestRequest, ikey: str):
                ing = ingest_memory_claim(db, req, idempotency_key=ikey)
                an = analyze_memory_claim_sync(
                    db, memory_id=ing.memory.id, registry=registry, settings=settings
                )
                prev = preview_reconciliation_decision(
                    db, memory_id=ing.memory.id, analysis_id=an.id, settings=settings
                )
                app_dec, _ = apply_reconciliation_decision(
                    db, decision_id=prev.id, settings=settings
                )
                active_id = str(app_dec.applied_result_json["incoming_new_version_id"])
                return ing, app_dec, active_id

            # 1. Server A Python 3.10 authoritative baseline
            _, _, py310_id = _establish_active(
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
                    source_ref="p4-demo-py310",
                    source_event_at=datetime(2026, 1, 1, 1, 0, tzinfo=UTC),
                ),
                "demo-p4-py310",
            )

            # 2. Deployment Policy depends_on Python 3.10
            _, _, deploy_policy_id = _establish_active(
                MemoryIngestRequest(
                    entity_name="Deployment Policy Alpha",
                    entity_type="policy",
                    predicate="status",
                    value="approved_for_py310",
                    statement="[SYNTHETIC DEMO] Deployment Policy Alpha requires Server A Python 3.10 verification.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 1, 5, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text="[SYNTHETIC DEMO] Runbook policy verified for Python 3.10.",
                    source_ref="p4-demo-pol",
                    source_event_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
                ),
                "demo-p4-policy",
            )
            register_dependency(
                db,
                dependent_memory_id=UUID(deploy_policy_id),
                prerequisite_memory_id=UUID(py310_id),
                rationale="[SYNTHETIC DEMO] Deployment policy depends on production Python version.",
            )

            # 3. Library Compatibility Assessment depends_on Python 3.10
            _, _, lib_compat_id = _establish_active(
                MemoryIngestRequest(
                    entity_name="Pydantic Core Assessment",
                    entity_type="assessment",
                    predicate="runtime_compatibility",
                    value="compatible_with_310",
                    statement="[SYNTHETIC DEMO] Core library bundle compatibility verified on Python 3.10.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 1, 6, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text="[SYNTHETIC DEMO] Compatibility suite passed on Python 3.10.",
                    source_ref="p4-demo-lib",
                    source_event_at=datetime(2026, 1, 6, 9, 0, tzinfo=UTC),
                ),
                "demo-p4-lib",
            )
            register_dependency(
                db,
                dependent_memory_id=UUID(lib_compat_id),
                prerequisite_memory_id=UUID(py310_id),
                rationale="[SYNTHETIC DEMO] Compatibility assessment depends on production Python runtime.",
            )

            # 4. Application Readiness Assessment depends_on Library Compatibility (depth 2 transitive)
            _, _, app_ready_id = _establish_active(
                MemoryIngestRequest(
                    entity_name="Checkout Service Readiness",
                    entity_type="assessment",
                    predicate="status",
                    value="ready_for_release",
                    statement="[SYNTHETIC DEMO] Checkout service release readiness confirmed via library compatibility.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 1, 7, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text="[SYNTHETIC DEMO] Readiness gate cleared following library compatibility.",
                    source_ref="p4-demo-app",
                    source_event_at=datetime(2026, 1, 7, 10, 0, tzinfo=UTC),
                ),
                "demo-p4-app",
            )
            register_dependency(
                db,
                dependent_memory_id=UUID(app_ready_id),
                prerequisite_memory_id=UUID(lib_compat_id),
                rationale="[SYNTHETIC DEMO] Application readiness depends on library compatibility assessment.",
            )

            # 5. Independent unrelated memory (Server Z)
            _, _, server_z_id = _establish_active(
                MemoryIngestRequest(
                    entity_name="Server Z",
                    entity_type="server",
                    predicate="os_release",
                    value="Ubuntu 24.04",
                    statement="[SYNTHETIC DEMO] Server Z runs Ubuntu 24.04 LTS in production.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 1, 1, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text="[SYNTHETIC DEMO] Unrelated host Server Z OS baseline.",
                    source_ref="p4-demo-sz",
                    source_event_at=datetime(2026, 1, 1, 2, 0, tzinfo=UTC),
                ),
                "demo-p4-sz",
            )

            t_before_upgrade = datetime.now(UTC)

            # 6-9. Ingest supported upgrade to Python 3.12, run Phase 2 analysis, preview decision + impact
            ing_312 = ingest_memory_claim(
                db,
                MemoryIngestRequest(
                    entity_name="Server A",
                    entity_type="server",
                    predicate="python_version",
                    value="3.12",
                    statement="[SYNTHETIC DEMO] Server A upgraded to Python 3.12 in production.",
                    context={"environment": "production"},
                    valid_from=datetime(2026, 11, 20, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text="[SYNTHETIC DEMO] Runbook confirms Server A upgrade to Python 3.12.",
                    source_ref="p4-demo-py312",
                    source_event_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
                ),
                idempotency_key="demo-p4-py312",
            )
            an_312 = analyze_memory_claim_sync(
                db, memory_id=ing_312.memory.id, registry=registry, settings=settings
            )
            prev_312 = preview_reconciliation_decision(
                db, memory_id=ing_312.memory.id, analysis_id=an_312.id, settings=settings
            )
            impact_preview = prev_312.proposed_changes_json["impact_preview"]
            # Confirm non-mutating preview left dependent memories ACTIVE
            _, pol_v_before, _ = get_memory_version_lineage(db, UUID(deploy_policy_id))
            assert pol_v_before[-1].status == MemoryStatus.ACTIVE.value

            # 10-11. Apply replacement & verify impact propagation + retrieval isolation
            applied_dec, first_replay = apply_reconciliation_decision(
                db, decision_id=UUID(prev_312.id), settings=settings
            )
            assert first_replay is False
            report_id = str(applied_dec.applied_result_json["impact_report_id"])
            report = db.get(ImpactReport, report_id)
            assert report is not None

            _, pol_v_after, _ = get_memory_version_lineage(db, UUID(deploy_policy_id))
            _, lib_v_after, _ = get_memory_version_lineage(db, UUID(lib_compat_id))
            _, app_v_after, _ = get_memory_version_lineage(db, UUID(app_ready_id))
            _, sz_v_after, _ = get_memory_version_lineage(db, UUID(server_z_id))

            # Retrieval checks (current vs historical known_at)
            current_ret = asyncio.run(
                retrieve_context_aware_memories(
                    db,
                    query_text="Checkout service readiness and deployment policy compatibility",
                    context={"environment": "production"},
                    registry=registry,
                    settings=settings,
                )
            )
            hist_policy = query_temporal_memories(
                db,
                entity_name="Deployment Policy Alpha",
                predicate="status",
                context={"environment": "production"},
                valid_at=datetime(2026, 11, 25, tzinfo=UTC),
                known_at=t_before_upgrade,
            )

            # 12. Reapply decision -> idempotent replay, zero duplicate reports or review events
            _, second_replay = apply_reconciliation_decision(
                db, decision_id=UUID(prev_312.id), settings=settings
            )
            total_reports = db.scalar(select(func.count()).select_from(ImpactReport))
            review_events = db.scalar(
                select(func.count())
                .select_from(AuditEvent)
                .where(AuditEvent.event_type == "memory_flagged_for_review")
            )

            # 13. Logical dependencies remain traversable from new active Python 3.12 version
            py312_active_id = str(applied_dec.applied_result_json["incoming_new_version_id"])
            _, _, deps_from_new_ver = get_memory_dependencies(db, UUID(py312_active_id))
            hyp_from_new = preview_dependency_impact(
                db, settings=settings, memory_id=UUID(py312_active_id)
            )
            graph_snap = build_knowledge_graph(db, include_historical=False, include_sources=True)

            return {
                "preview_decision_type": prev_312.decision_type,
                "preview_impact_counts": {
                    "direct": impact_preview["directly_affected_count"],
                    "transitive": impact_preview["transitively_affected_count"],
                    "total": impact_preview["total_affected_count"],
                    "policy_status_before_apply": pol_v_before[-1].status,
                },
                "persisted_report": {
                    "id": report.id,
                    "directly_affected_count": report.directly_affected_count,
                    "transitively_affected_count": report.transitively_affected_count,
                    "total_affected_count": report.total_affected_count,
                    "review_status": report.review_status,
                },
                "resulting_statuses": {
                    "deployment_policy": pol_v_after[-1].status,
                    "library_compatibility": lib_v_after[-1].status,
                    "checkout_readiness": app_v_after[-1].status,
                    "unrelated_server_z": sz_v_after[-1].status,
                },
                "evidence_preserved": {
                    "policy_evidence_count": len(pol_v_after[-1].evidences),
                    "readiness_evidence_count": len(app_v_after[-1].evidences),
                },
                "retrieval_checks": {
                    "current_excluded_needs_review": current_ret.excluded_counts.get("needs_review", 0),
                    "current_active_entities": [h.memory.entity.canonical_name for h in current_ret.items],
                    "historical_policy_known_before_change": [
                        (i.value_json, i.status) for i in hist_policy.authoritative_items
                    ],
                },
                "idempotency": {
                    "second_apply_replayed": second_replay,
                    "total_impact_reports": int(total_reports or 0),
                    "flagged_review_audit_events": int(review_events or 0),
                },
                "version_aware_traversal_after_replace": {
                    "dependents_resolved_from_py312": [
                        (d.related_memory.entity.canonical_name, d.resolved_via)
                        for d in deps_from_new_ver
                    ],
                    "subsequent_impact_total_from_py312": len(hyp_from_new.affected_items),
                },
                "graph_snapshot": {
                    "node_count": len(graph_snap.nodes),
                    "edge_count": len(graph_snap.edges),
                    "persisted_edges": graph_snap.persisted_edge_count,
                    "derived_edges": graph_snap.derived_edge_count,
                },
            }

        try:
            with session_factory() as db:
                return _execute_demo(db)
        finally:
            engine.dispose()


def main() -> int:
    result = run_phase4_demo()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
