"""Guided synthetic scenario catalog and isolated initialization via real services."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.models.enums import SourceType
from app.models.memory import MemoryFact
from app.models.source import Source
from app.schemas.memory import MemoryIngestRequest
from app.schemas.scenarios import (
    ChallengerClaimDraftResponse,
    ScenarioCatalogItemResponse,
    ScenarioInitializeResponse,
)
from app.schemas.source import SourceCreateRequest
from app.services.ai.analysis_service import analyze_memory_claim_sync
from app.services.ai.model_registry import ModelRegistry
from app.services.graph.dependency_service import register_dependency
from app.services.ingestion_service import ingest_memory_claim
from app.services.mappers import to_memory_response, to_source_response
from app.services.reconciliation.service import (
    apply_reconciliation_decision,
    preview_reconciliation_decision,
)
from app.services.source_service import create_source
from app.services.version_helpers import load_memory_full


@dataclass(frozen=True, slots=True)
class ScenarioSpec:
    scenario_id: str
    code: str
    title: str
    category: str
    expected_decision: str
    summary: str
    what_to_watch: str


SCENARIO_SPECS: dict[str, ScenarioSpec] = {
    "A_replace": ScenarioSpec(
        scenario_id="A_replace",
        code="A",
        title="Legitimate Version Upgrade",
        category="Temporal Replacement",
        expected_decision="replace",
        summary="Production inventory confirms Python 3.10 from Jan 2026; a credible deployment runbook reports Python 3.12 starting Nov 2026.",
        what_to_watch="Prior 3.10 representation is preserved in historical valid/recorded windows while 3.12 becomes active.",
    ),
    "B_reject": ScenarioSpec(
        scenario_id="B_reject",
        code="B",
        title="Unreliable Contradictory Claim",
        category="Provenance Protection",
        expected_decision="reject",
        summary="Authoritative inventory confirms Python 3.10; a low-trust chat rumor (w=0.35, missing event metadata) claims Python 3.9.",
        what_to_watch="Low-trust claim is quarantined (status=quarantined) with original evidence preserved and active 3.10 untouched.",
    ),
    "C_coexist": ScenarioSpec(
        scenario_id="C_coexist",
        code="C",
        title="Different Environmental Context",
        category="Context Isolation",
        expected_decision="coexist",
        summary="Production runs Python 3.10; QA CI telemetry reports Python 3.11 in environment='testing'.",
        what_to_watch="Context comparator classifies different_context so both production and testing claims stay active simultaneously.",
    ),
    "D_merge": ScenarioSpec(
        scenario_id="D_merge",
        code="D",
        title="Semantic Duplicate & Corroboration",
        category="Duplicate Merging",
        expected_decision="merge",
        summary="Runbook states Python 3.10; independent inventory collector reports an equivalent paraphrase confirming Python 3.10.",
        what_to_watch="Duplicate evidence attaches onto the authoritative claim, increasing independent supporting sources without duplicate active facts.",
    ),
    "E_modify": ScenarioSpec(
        scenario_id="E_modify",
        code="E",
        title="Compatible Structured Enrichment",
        category="Non-Conflicting Merge",
        expected_decision="modify",
        summary="Existing runtime_profile holds {'python': '3.12'}; incoming enrichment contributes {'ssl': 'openssl3'}.",
        what_to_watch="Merged active object preserves {'python': '3.12', 'ssl': 'openssl3'} without treating omitted keys as deletions.",
    ),
    "F_dispute": ScenarioSpec(
        scenario_id="F_dispute",
        code="F",
        title="Equally Credible Conflicting Evidence",
        category="Dispute Escalation",
        expected_decision="dispute",
        summary="Monitor A (w=0.84) reports primary_region='us-east' and Monitor B (w=0.83) reports 'eu-west' on the same effective timestamp.",
        what_to_watch="Neither claim blindly wins recency; both become disputed and excluded from default authoritative hits.",
    ),
    "G_needs_review": ScenarioSpec(
        scenario_id="G_needs_review",
        code="G",
        title="Ambiguous Missing Context",
        category="Conservative Abstention",
        expected_decision="needs_review",
        summary="Production host runs Python 3.10; incoming report claims Python 3.8 while omitting environment context ({}).",
        what_to_watch="MemoryMesh abstains conservatively (needs_review, null heuristic confidence) instead of guessing context scope.",
    ),
    "H_historical": ScenarioSpec(
        scenario_id="H_historical",
        code="H",
        title="Delayed Historical Information",
        category="Bitemporal Integrity",
        expected_decision="coexist",
        summary="Host already runs Python 3.12 since June 2026; late-arriving 2025 audit record arrives documenting bounded 2025 Python 3.8.",
        what_to_watch="Late 2025 fact enters as historical [2025-06, 2025-12) without overwriting current 2026 active Python 3.12.",
    ),
    "I_dependency_cascade": ScenarioSpec(
        scenario_id="I_dependency_cascade",
        code="I",
        title="Dependency Impact Cascade",
        category="Graph Propagation",
        expected_decision="replace",
        summary="Host runs Python 3.10 with two direct dependents (Deployment Policy, Compatibility Assessment) and one transitive dependent (Release Readiness).",
        what_to_watch="Upgrading to Python 3.12 propagates direct (2) + transitive (1) review flags across the NetworkX dependency graph.",
    ),
}


def list_scenario_catalog() -> list[ScenarioCatalogItemResponse]:
    return [
        ScenarioCatalogItemResponse(
            scenario_id=spec.scenario_id,
            code=spec.code,
            title=spec.title,
            category=spec.category,
            expected_decision=spec.expected_decision,
            summary=spec.summary,
            what_to_watch=spec.what_to_watch,
        )
        for spec in SCENARIO_SPECS.values()
    ]


def _get_or_create_arena_source(
    db: Session,
    *,
    name: str,
    source_type: SourceType,
    description: str,
    trust_weight: float,
    request_id: str | None,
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
        request_id=request_id,
    )


def _establish_baseline_claim(
    db: Session,
    *,
    req: MemoryIngestRequest,
    ikey: str,
    registry: ModelRegistry,
    settings: Settings,
    request_id: str | None,
) -> MemoryFact:
    ing = ingest_memory_claim(db, req, idempotency_key=ikey, request_id=request_id)
    an = analyze_memory_claim_sync(
        db,
        memory_id=ing.memory.id,
        registry=registry,
        settings=settings,
        request_id=request_id,
    )
    prev = preview_reconciliation_decision(
        db,
        memory_id=ing.memory.id,
        analysis_id=an.id,
        settings=settings,
        request_id=request_id,
    )
    applied_dec, _ = apply_reconciliation_decision(
        db,
        decision_id=prev.id,
        settings=settings,
        request_id=request_id,
    )
    new_ver_id = str(applied_dec.applied_result_json["incoming_new_version_id"])
    loaded = load_memory_full(db, new_ver_id)
    assert loaded is not None
    return loaded


def initialize_scenario_sync(
    db: Session,
    *,
    scenario_id: str,
    registry: ModelRegistry,
    settings: Settings,
    request_id: str | None = None,
) -> ScenarioInitializeResponse:
    """Create isolated [SYNTHETIC ARENA] sources/baselines using real Phase 1-4 services."""
    spec = SCENARIO_SPECS.get(scenario_id)
    if spec is None:
        raise NotFoundError(
            f"Scenario '{scenario_id}' was not found.",
            code="scenario_not_found",
        )

    run_tag = uuid4().hex[:8]
    host_entity = f"ArenaHost-{run_tag}"
    ctx_prod: dict[str, Any] = {"environment": "production", "arena_run": run_tag}

    # Ensure standard synthetic arena sources exist
    prod_inv = _get_or_create_arena_source(
        db,
        name="synthetic-arena-inventory",
        source_type=SourceType.SYSTEM,
        description="[SYNTHETIC ARENA] Automated production inventory collector.",
        trust_weight=0.92,
        request_id=request_id,
    )
    deploy_rb = _get_or_create_arena_source(
        db,
        name="synthetic-arena-runbook",
        source_type=SourceType.DOCUMENT,
        description="[SYNTHETIC ARENA] Signed release deployment runbook.",
        trust_weight=0.85,
        request_id=request_id,
    )
    chat_rumor = _get_or_create_arena_source(
        db,
        name="synthetic-arena-rumor",
        source_type=SourceType.HUMAN,
        description="[SYNTHETIC ARENA] Unverified chat report.",
        trust_weight=0.35,
        request_id=request_id,
    )
    qa_ci = _get_or_create_arena_source(
        db,
        name="synthetic-arena-qa-ci",
        source_type=SourceType.TELEMETRY,
        description="[SYNTHETIC ARENA] QA CI telemetry probe.",
        trust_weight=0.88,
        request_id=request_id,
    )
    mon_a = _get_or_create_arena_source(
        db,
        name="synthetic-arena-monitor-a",
        source_type=SourceType.TELEMETRY,
        description="[SYNTHETIC ARENA] Regional monitor A.",
        trust_weight=0.84,
        request_id=request_id,
    )
    mon_b = _get_or_create_arena_source(
        db,
        name="synthetic-arena-monitor-b",
        source_type=SourceType.TELEMETRY,
        description="[SYNTHETIC ARENA] Regional monitor B.",
        trust_weight=0.83,
        request_id=request_id,
    )
    all_sources = [prod_inv, deploy_rb, chat_rumor, qa_ci, mon_a, mon_b]

    baselines: list[MemoryFact] = []
    dependents: list[MemoryFact] = []

    if scenario_id in ("A_replace", "B_reject", "C_coexist", "G_needs_review", "I_dependency_cascade"):
        base_py = _establish_baseline_claim(
            db,
            req=MemoryIngestRequest(
                entity_name=host_entity,
                entity_type="server",
                predicate="python_version",
                value="3.10",
                statement=f"[SYNTHETIC ARENA] {host_entity} runs Python 3.10 in production.",
                context=ctx_prod,
                valid_from=datetime(2026, 1, 1, tzinfo=UTC),
                source_id=prod_inv.id,
                original_text=f"[SYNTHETIC ARENA] Inventory confirms {host_entity} runs Python 3.10.",
                source_ref=f"arena-{run_tag}-py310",
                source_event_at=datetime(2026, 1, 1, 1, 0, tzinfo=UTC),
            ),
            ikey=f"arena-{run_tag}-py310",
            registry=registry,
            settings=settings,
            request_id=request_id,
        )
        baselines.append(base_py)

        if scenario_id == "I_dependency_cascade":
            dep_policy = _establish_baseline_claim(
                db,
                req=MemoryIngestRequest(
                    entity_name=f"ArenaPolicy-{run_tag}",
                    entity_type="policy",
                    predicate="status",
                    value="approved_py310",
                    statement=f"[SYNTHETIC ARENA] ArenaPolicy-{run_tag} approved for {host_entity} Python 3.10.",
                    context=ctx_prod,
                    valid_from=datetime(2026, 1, 5, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text=f"[SYNTHETIC ARENA] Deployment policy validated for Python 3.10.",
                    source_ref=f"arena-{run_tag}-pol",
                    source_event_at=datetime(2026, 1, 5, 8, 0, tzinfo=UTC),
                ),
                ikey=f"arena-{run_tag}-pol",
                registry=registry,
                settings=settings,
                request_id=request_id,
            )
            register_dependency(
                db,
                dependent_memory_id=UUID(dep_policy.id),
                prerequisite_memory_id=UUID(base_py.id),
                rationale="[SYNTHETIC ARENA] Deployment policy depends on production Python version.",
                request_id=request_id,
            )
            dep_compat = _establish_baseline_claim(
                db,
                req=MemoryIngestRequest(
                    entity_name=f"ArenaCompat-{run_tag}",
                    entity_type="assessment",
                    predicate="runtime_compatibility",
                    value="compatible_310",
                    statement=f"[SYNTHETIC ARENA] ArenaCompat-{run_tag} verified library compatibility on Python 3.10.",
                    context=ctx_prod,
                    valid_from=datetime(2026, 1, 6, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text=f"[SYNTHETIC ARENA] Core compatibility suite passed on Python 3.10.",
                    source_ref=f"arena-{run_tag}-compat",
                    source_event_at=datetime(2026, 1, 6, 9, 0, tzinfo=UTC),
                ),
                ikey=f"arena-{run_tag}-compat",
                registry=registry,
                settings=settings,
                request_id=request_id,
            )
            register_dependency(
                db,
                dependent_memory_id=UUID(dep_compat.id),
                prerequisite_memory_id=UUID(base_py.id),
                rationale="[SYNTHETIC ARENA] Compatibility assessment depends on production Python version.",
                request_id=request_id,
            )
            dep_release = _establish_baseline_claim(
                db,
                req=MemoryIngestRequest(
                    entity_name=f"ArenaRelease-{run_tag}",
                    entity_type="assessment",
                    predicate="status",
                    value="ready_for_release",
                    statement=f"[SYNTHETIC ARENA] ArenaRelease-{run_tag} cleared release via ArenaCompat-{run_tag}.",
                    context=ctx_prod,
                    valid_from=datetime(2026, 1, 7, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text=f"[SYNTHETIC ARENA] Release readiness confirmed via library compatibility.",
                    source_ref=f"arena-{run_tag}-rel",
                    source_event_at=datetime(2026, 1, 7, 10, 0, tzinfo=UTC),
                ),
                ikey=f"arena-{run_tag}-rel",
                registry=registry,
                settings=settings,
                request_id=request_id,
            )
            register_dependency(
                db,
                dependent_memory_id=UUID(dep_release.id),
                prerequisite_memory_id=UUID(dep_compat.id),
                rationale="[SYNTHETIC ARENA] Application readiness depends on library compatibility.",
                request_id=request_id,
            )
            dependents.extend([dep_policy, dep_compat, dep_release])

    elif scenario_id == "D_merge":
        baselines.append(
            _establish_baseline_claim(
                db,
                req=MemoryIngestRequest(
                    entity_name=host_entity,
                    entity_type="server",
                    predicate="python_version",
                    value="3.10",
                    statement=f"[SYNTHETIC ARENA] {host_entity} runs Python 3.10 in production.",
                    context=ctx_prod,
                    valid_from=datetime(2026, 1, 1, tzinfo=UTC),
                    source_id=deploy_rb.id,
                    original_text=f"[SYNTHETIC ARENA] Runbook notes {host_entity} runs Python 3.10.",
                    source_ref=f"arena-{run_tag}-dup0",
                    source_event_at=datetime(2026, 1, 1, 2, 0, tzinfo=UTC),
                ),
                ikey=f"arena-{run_tag}-dup0",
                registry=registry,
                settings=settings,
                request_id=request_id,
            )
        )
    elif scenario_id == "E_modify":
        baselines.append(
            _establish_baseline_claim(
                db,
                req=MemoryIngestRequest(
                    entity_name=host_entity,
                    entity_type="server",
                    predicate="runtime_profile",
                    value={"python": "3.12"},
                    statement=f"[SYNTHETIC ARENA] {host_entity} runtime profile specifies Python 3.12.",
                    context=ctx_prod,
                    valid_from=datetime(2026, 11, 20, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text=f"[SYNTHETIC ARENA] Inventory records python=3.12 on {host_entity}.",
                    source_ref=f"arena-{run_tag}-prof0",
                    source_event_at=datetime(2026, 11, 20, 8, 0, tzinfo=UTC),
                ),
                ikey=f"arena-{run_tag}-prof0",
                registry=registry,
                settings=settings,
                request_id=request_id,
            )
        )
    elif scenario_id == "F_dispute":
        baselines.append(
            _establish_baseline_claim(
                db,
                req=MemoryIngestRequest(
                    entity_name=host_entity,
                    entity_type="server",
                    predicate="primary_region",
                    value="us-east",
                    statement=f"[SYNTHETIC ARENA] {host_entity} primary region is us-east.",
                    context=ctx_prod,
                    valid_from=datetime(2026, 11, 1, tzinfo=UTC),
                    source_id=mon_a.id,
                    original_text=f"[SYNTHETIC ARENA] Monitor A observes us-east on {host_entity}.",
                    source_ref=f"arena-{run_tag}-mona",
                    source_event_at=datetime(2026, 11, 1, 12, 0, tzinfo=UTC),
                ),
                ikey=f"arena-{run_tag}-mona",
                registry=registry,
                settings=settings,
                request_id=request_id,
            )
        )
    elif scenario_id == "H_historical":
        baselines.append(
            _establish_baseline_claim(
                db,
                req=MemoryIngestRequest(
                    entity_name=host_entity,
                    entity_type="server",
                    predicate="python_version",
                    value="3.12",
                    statement=f"[SYNTHETIC ARENA] {host_entity} runs Python 3.12 in production.",
                    context=ctx_prod,
                    valid_from=datetime(2026, 6, 1, tzinfo=UTC),
                    source_id=prod_inv.id,
                    original_text=f"[SYNTHETIC ARENA] Current production inventory records Python 3.12.",
                    source_ref=f"arena-{run_tag}-hist0",
                    source_event_at=datetime(2026, 6, 1, 1, 0, tzinfo=UTC),
                ),
                ikey=f"arena-{run_tag}-hist0",
                registry=registry,
                settings=settings,
                request_id=request_id,
            )
        )

    pre_ts = datetime.now(UTC)

    # Construct matching challenger draft (not yet ingested)
    if scenario_id in ("A_replace", "I_dependency_cascade"):
        draft = ChallengerClaimDraftResponse(
            entity_name=host_entity,
            entity_type="server",
            predicate="python_version",
            value="3.12",
            statement=f"[SYNTHETIC ARENA] {host_entity} upgraded to Python 3.12 in production.",
            context=ctx_prod,
            valid_from=datetime(2026, 11, 20, tzinfo=UTC),
            source_id=deploy_rb.id,
            original_text=f"[SYNTHETIC ARENA] Release runbook records {host_entity} upgrade to Python 3.12.",
            source_ref=f"arena-{run_tag}-py312",
            source_event_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
            natural_language_example=f"{host_entity} upgraded to Python 3.12 on 2026-11-20 in production.",
        )
    elif scenario_id == "B_reject":
        draft = ChallengerClaimDraftResponse(
            entity_name=host_entity,
            entity_type="server",
            predicate="python_version",
            value="3.9",
            statement=f"[SYNTHETIC ARENA] {host_entity} runs Python 3.9 in production.",
            context=ctx_prod,
            valid_from=datetime(2026, 11, 25, tzinfo=UTC),
            source_id=chat_rumor.id,
            original_text=f"[SYNTHETIC ARENA] Chat message rumor said {host_entity} is on Python 3.9.",
            source_ref=None,
            source_event_at=None,
            natural_language_example=f"Unverified chat claims {host_entity} runs Python 3.9 in production.",
        )
    elif scenario_id == "C_coexist":
        draft = ChallengerClaimDraftResponse(
            entity_name=host_entity,
            entity_type="server",
            predicate="python_version",
            value="3.11",
            statement=f"[SYNTHETIC ARENA] {host_entity} runs Python 3.11 in testing.",
            context={"environment": "testing", "arena_run": run_tag},
            valid_from=datetime(2026, 2, 1, tzinfo=UTC),
            source_id=qa_ci.id,
            original_text=f"[SYNTHETIC ARENA] QA CI confirms Python 3.11 in testing on {host_entity}.",
            source_ref=f"arena-{run_tag}-qa311",
            source_event_at=datetime(2026, 2, 1, 10, 0, tzinfo=UTC),
            natural_language_example=f"{host_entity} runs Python 3.11 in testing since 2026-02-01.",
        )
    elif scenario_id == "D_merge":
        draft = ChallengerClaimDraftResponse(
            entity_name=host_entity,
            entity_type="server",
            predicate="python_version",
            value="3.10",
            statement=f"[SYNTHETIC ARENA] In production, {host_entity} executes on Python 3.10.",
            context=ctx_prod,
            valid_from=datetime(2026, 11, 22, tzinfo=UTC),
            source_id=prod_inv.id,
            original_text=f"[SYNTHETIC ARENA] Production inventory re-confirms Python 3.10 on {host_entity}.",
            source_ref=f"arena-{run_tag}-dup1",
            source_event_at=datetime(2026, 11, 22, 8, 0, tzinfo=UTC),
            natural_language_example=f"{host_entity} executes on Python 3.10 in production.",
        )
    elif scenario_id == "E_modify":
        draft = ChallengerClaimDraftResponse(
            entity_name=host_entity,
            entity_type="server",
            predicate="runtime_profile",
            value={"ssl": "openssl3"},
            statement=f"[SYNTHETIC ARENA] {host_entity} runtime profile uses openssl3.",
            context=ctx_prod,
            valid_from=datetime(2026, 11, 20, tzinfo=UTC),
            source_id=deploy_rb.id,
            original_text=f"[SYNTHETIC ARENA] Runbook enriches {host_entity} runtime profile with ssl=openssl3.",
            source_ref=f"arena-{run_tag}-prof1",
            source_event_at=datetime(2026, 11, 20, 9, 0, tzinfo=UTC),
            natural_language_example=f"{host_entity} runtime profile adds openssl3 in production.",
        )
    elif scenario_id == "F_dispute":
        draft = ChallengerClaimDraftResponse(
            entity_name=host_entity,
            entity_type="server",
            predicate="primary_region",
            value="eu-west",
            statement=f"[SYNTHETIC ARENA] {host_entity} primary region is eu-west.",
            context=ctx_prod,
            valid_from=datetime(2026, 11, 1, tzinfo=UTC),
            source_id=mon_b.id,
            original_text=f"[SYNTHETIC ARENA] Monitor B observes eu-west on {host_entity}.",
            source_ref=f"arena-{run_tag}-monb",
            source_event_at=datetime(2026, 11, 1, 12, 5, tzinfo=UTC),
            natural_language_example=f"{host_entity} primary region is eu-west in production.",
        )
    elif scenario_id == "G_needs_review":
        draft = ChallengerClaimDraftResponse(
            entity_name=host_entity,
            entity_type="server",
            predicate="python_version",
            value="3.8",
            statement=f"[SYNTHETIC ARENA] {host_entity} runs Python 3.8.",
            context={},
            valid_from=datetime(2026, 11, 25, tzinfo=UTC),
            source_id=deploy_rb.id,
            original_text=f"[SYNTHETIC ARENA] Ambiguous report for {host_entity} omitting environment context.",
            source_ref=None,
            source_event_at=None,
            natural_language_example=f"{host_entity} runs Python 3.8.",
        )
    else:  # H_historical
        draft = ChallengerClaimDraftResponse(
            entity_name=host_entity,
            entity_type="server",
            predicate="python_version",
            value="3.8",
            statement=f"[SYNTHETIC ARENA] During late 2025, {host_entity} ran Python 3.8 in production.",
            context=ctx_prod,
            valid_from=datetime(2025, 6, 1, tzinfo=UTC),
            valid_to=datetime(2025, 12, 31, tzinfo=UTC),
            source_id=deploy_rb.id,
            original_text=f"[SYNTHETIC ARENA] Archived 2025 audit shows {host_entity} on Python 3.8.",
            source_ref=f"arena-{run_tag}-hist2025",
            source_event_at=datetime(2025, 10, 1, 0, 0, tzinfo=UTC),
            natural_language_example=f"{host_entity} ran Python 3.8 from 2025-06-01 to 2025-12-31 in production.",
        )

    return ScenarioInitializeResponse(
        scenario_id=spec.scenario_id,
        code=spec.code,
        title=spec.title,
        expected_decision=spec.expected_decision,
        run_tag=run_tag,
        synthetic_disclaimer=(
            f"[SYNTHETIC ARENA RUN {run_tag}] Isolated entities ({host_entity}) created via real ingestion, analysis, reconciliation, and dependency services."
        ),
        pre_upgrade_timestamp=pre_ts,
        sources=[to_source_response(s) for s in all_sources],
        baseline_memories=[to_memory_response(m) for m in baselines],
        dependent_memories=[to_memory_response(m) for m in dependents],
        challenger_claim=draft,
    )
