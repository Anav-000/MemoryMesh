"""Reproducible Phase 6 comparative benchmark & ablation execution harness.

Executes real production MemoryMesh ingestion, AI analysis, reconciliation,
bitemporal retrieval, and dependency impact services inside isolated temporary
SQLite databases alongside Baselines A, B, and C using the exact same local
MiniLM embedding and DeBERTa NLI models.
"""

from __future__ import annotations

from datetime import UTC, datetime
import os
from pathlib import Path
import platform
import random
import shutil
import tempfile
from time import perf_counter
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.db.base import Base
from app.db.session import create_db_engine, create_session_factory
from app.models.enums import MemoryStatus, ReconciliationDecisionType, SourceType
from app.schemas.memory import MemoryIngestRequest
from app.schemas.source import SourceCreateRequest
from app.services.ai.analysis_service import analyze_memory_claim_sync
from app.services.ai.model_registry import ModelRegistry
from app.services.benchmark.baselines import (
    BaselineCaseObservation,
    run_nli_conflict_baseline,
    run_vector_or_recency_baseline,
)
from app.services.benchmark.dataset import DatasetBundle, load_dataset
from app.services.benchmark.metrics import evaluate_method_metrics
from app.services.benchmark.store import save_benchmark_artifact
from app.services.graph.dependency_service import register_dependency
from app.services.ingestion_service import ingest_memory_claim
from app.services.reconciliation.policy import ReconciliationPolicyOptions
from app.services.reconciliation.service import (
    apply_reconciliation_decision,
    preview_reconciliation_decision,
)
from app.services.retrieval.context_retrieval import retrieve_context_aware_memories_sync
from app.services.retrieval.temporal_query import query_temporal_memories
from app.services.source_service import create_source


def _parse_iso(raw: str | None) -> datetime | None:
    if not raw:
        return None
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    return dt.astimezone(UTC) if dt.tzinfo else dt.replace(tzinfo=UTC)


def _ingest_analyze_apply(
    db: Session,
    *,
    item: dict[str, Any],
    source_id: str,
    ikey: str,
    registry: ModelRegistry,
    settings: Settings,
    policy_options: ReconciliationPolicyOptions | None = None,
) -> tuple[str, str, list[str], list[str]]:
    """Run real ingestion -> AI analysis -> preview -> apply inside isolated DB."""
    req = MemoryIngestRequest(
        entity_name=item["entity_name"],
        entity_type=item["entity_type"],
        predicate=item["predicate"],
        value=item["value"],
        statement=item["statement"],
        context=item.get("context", {}),
        valid_from=_parse_iso(item.get("valid_from")),
        valid_to=_parse_iso(item.get("valid_to")),
        source_id=UUID(source_id),
        original_text=item.get("original_text", item["statement"]),
    )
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
        policy_options=policy_options,
    )
    applied_dec, _ = apply_reconciliation_decision(
        db,
        decision_id=prev.id,
        settings=settings,
    )
    resulting_id = str(applied_dec.applied_result_json["incoming_new_version_id"])

    direct_entities: list[str] = []
    transitive_entities: list[str] = []
    impact_preview = (applied_dec.proposed_changes_json or {}).get("impact_preview") or {}
    for dep in impact_preview.get("affected_summary", []):
        cls = dep.get("impact_classification")
        ent_name = str(dep.get("entity_name", ""))
        if cls == "direct_impact":
            direct_entities.append(ent_name)
        elif cls == "transitive_impact":
            transitive_entities.append(ent_name)

    return applied_dec.decision_type, resulting_id, direct_entities, transitive_entities


def _execute_decision_and_queries(
    db: Session,
    *,
    case: dict[str, Any],
    inc_id: str | None,
    an_id: str | None,
    registry: ModelRegistry,
    settings: Settings,
    policy_options: ReconciliationPolicyOptions | None,
) -> tuple[
    str | None,
    bool | None,
    bool | None,
    list[Any],
    int | None,
    list[Any] | None,
    list[str],
    list[str],
]:
    """Run decision preview/apply, authoritative retrieval, and historical query."""
    decision_type: str | None = None
    conflict_detected: bool | None = None
    admitted_unsupported: bool | None = None
    direct_impact: list[str] = []
    transitive_impact: list[str] = []

    if inc_id is not None and an_id is not None:
        prev = preview_reconciliation_decision(
            db,
            memory_id=UUID(inc_id),
            analysis_id=UUID(an_id),
            settings=settings,
            policy_options=policy_options,
        )
        applied_dec, _ = apply_reconciliation_decision(
            db,
            decision_id=prev.id,
            settings=settings,
        )
        impact_preview = (applied_dec.proposed_changes_json or {}).get("impact_preview") or {}
        for dep in impact_preview.get("affected_summary", []):
            cls = dep.get("impact_classification")
            ent_name = str(dep.get("entity_name", ""))
            if cls == "direct_impact":
                direct_impact.append(ent_name)
            elif cls == "transitive_impact":
                transitive_impact.append(ent_name)

        decision_type = applied_dec.decision_type
        conflict_detected = decision_type in (
            ReconciliationDecisionType.REPLACE.value,
            ReconciliationDecisionType.REJECT.value,
            ReconciliationDecisionType.DISPUTE.value,
        )
        if case["expected"].get("expected_unsupported_claim"):
            admitted_unsupported = decision_type not in (
                ReconciliationDecisionType.REJECT.value,
                ReconciliationDecisionType.NEEDS_REVIEW.value,
            )

    rq = case.get("retrieval_query")
    retrieved_vals: list[Any] = []
    disputed_cnt: int | None = None
    if rq is not None:
        ret_res = retrieve_context_aware_memories_sync(
            db,
            query_text=rq["query_text"],
            entity_name=rq.get("entity_name"),
            predicate=rq.get("predicate"),
            context=rq.get("context"),
            valid_at=_parse_iso(rq.get("valid_at")),
            known_at=_parse_iso(rq.get("known_at")),
            include_disputed=bool(rq.get("include_disputed", False)),
            limit=10,
            registry=registry,
            settings=settings,
        )
        retrieved_vals = [hit.memory.value_json for hit in ret_res.items]
        disputed_cnt = len(ret_res.disputed_items)

    hq = case.get("historical_query")
    temporal_vals: list[Any] | None = None
    if hq is not None:
        t_res = query_temporal_memories(
            db,
            entity_name=hq.get("entity_name"),
            predicate=hq.get("predicate"),
            context=hq.get("context"),
            valid_at=_parse_iso(hq.get("valid_at")),
            known_at=_parse_iso(hq.get("known_at")),
            include_disputed=False,
            limit=10,
        )
        temporal_vals = [m.value_json for m in t_res.authoritative_items]

    return (
        decision_type,
        conflict_detected,
        admitted_unsupported,
        retrieved_vals,
        disputed_cnt,
        temporal_vals,
        direct_impact,
        transitive_impact,
    )


def run_memorymesh_on_case(
    case: dict[str, Any],
    *,
    method_name: str,
    registry: ModelRegistry,
    settings: Settings,
    temp_dir: Path,
    policy_options: ReconciliationPolicyOptions | None = None,
    save_snapshot_to: dict[str, Any] | None = None,
) -> BaselineCaseObservation:
    """Execute full production MemoryMesh stack on one case in a fresh isolated SQLite DB."""
    t0 = perf_counter()
    db_file = temp_dir / f"{method_name}_{case['case_id']}_{uuid4().hex[:6]}.db"
    db_url = f"sqlite:///{db_file.as_posix()}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    SessionFactory = create_session_factory(engine)

    try:
        inc_id: str | None = None
        an_id: str | None = None
        with SessionFactory() as db:
            # 1. Sources
            source_id_by_key: dict[str, str] = {}
            for idx, s in enumerate(case["sources"]):
                created = create_source(
                    db,
                    SourceCreateRequest(
                        name=f"{s['name']}-{case['case_id']}-{idx}",
                        source_type=SourceType(s["source_type"]),
                        description=f"[SYNTHETIC BENCHMARK] {s['name']}",
                        trust_weight=float(s["trust_weight"]),
                    ),
                )
                source_id_by_key[s["key"]] = created.id

            # 2. Initial baseline memories
            mem_id_by_key: dict[str, str] = {}
            for idx, init_item in enumerate(case["initial_memories"]):
                _dec, created_id, _d, _t = _ingest_analyze_apply(
                    db,
                    item=init_item,
                    source_id=source_id_by_key[init_item["source_key"]],
                    ikey=f"bench-{case['case_id']}-init-{idx}",
                    registry=registry,
                    settings=settings,
                    policy_options=None,
                )
                mem_id_by_key[init_item["key"]] = created_id

            # 3. Dependencies
            for dep in case.get("dependencies", []):
                register_dependency(
                    db,
                    dependent_memory_id=UUID(mem_id_by_key[dep["dependent_key"]]),
                    prerequisite_memory_id=UUID(mem_id_by_key[dep["prerequisite_key"]]),
                    version_pinned=bool(dep.get("version_pinned", False)),
                    rationale=dep.get("rationale"),
                )

            # 4. Ingest + analyze incoming challenger claim cleanly before decision preview
            inc = case.get("incoming_claim")
            if inc is not None:
                req = MemoryIngestRequest(
                    entity_name=inc["entity_name"],
                    entity_type=inc["entity_type"],
                    predicate=inc["predicate"],
                    value=inc["value"],
                    statement=inc["statement"],
                    context=inc.get("context", {}),
                    valid_from=_parse_iso(inc.get("valid_from")),
                    valid_to=_parse_iso(inc.get("valid_to")),
                    source_id=UUID(source_id_by_key[inc["source_key"]]),
                    original_text=inc.get("original_text", inc["statement"]),
                )
                ing = ingest_memory_claim(db, req, idempotency_key=f"bench-{case['case_id']}-inc")
                an = analyze_memory_claim_sync(
                    db,
                    memory_id=ing.memory.id,
                    registry=registry,
                    settings=settings,
                )
                inc_id = str(ing.memory.id)
                an_id = str(an.id)

        if save_snapshot_to is not None:
            engine.dispose()
            snap_file = temp_dir / f"snap_{case['case_id']}.db"
            shutil.copy2(db_file, snap_file)
            save_snapshot_to["snap_file"] = snap_file
            save_snapshot_to["inc_id"] = inc_id
            save_snapshot_to["an_id"] = an_id
            engine = create_db_engine(db_url)
            SessionFactory = create_session_factory(engine)

        with SessionFactory() as db:
            (
                decision_type,
                conflict_detected,
                admitted_unsupported,
                retrieved_vals,
                disputed_cnt,
                temporal_vals,
                direct_impact,
                transitive_impact,
            ) = _execute_decision_and_queries(
                db,
                case=case,
                inc_id=inc_id,
                an_id=an_id,
                registry=registry,
                settings=settings,
                policy_options=policy_options,
            )

        elapsed_ms = round((perf_counter() - t0) * 1000.0, 2)
        return BaselineCaseObservation(
            method=method_name,
            decision_type=decision_type,
            conflict_detected=conflict_detected,
            abstained=decision_type == ReconciliationDecisionType.NEEDS_REVIEW.value,
            admitted_unsupported=admitted_unsupported,
            retrieved_values=retrieved_vals,
            disputed_count=disputed_cnt,
            temporal_retrieved_values=temporal_vals,
            direct_impact_entities=sorted(direct_impact),
            transitive_impact_entities=sorted(transitive_impact),
            latency_ms=elapsed_ms,
            explanation=(
                f"Decision={decision_type}; direct_impact={direct_impact}; "
                f"transitive_impact={transitive_impact}"
            ),
        )
    except Exception as exc:
        elapsed_ms = round((perf_counter() - t0) * 1000.0, 2)
        return BaselineCaseObservation(
            method=method_name,
            decision_type=None,
            conflict_detected=None,
            abstained=False,
            admitted_unsupported=None,
            retrieved_values=[],
            disputed_count=None,
            temporal_retrieved_values=None,
            direct_impact_entities=None,
            transitive_impact_entities=None,
            latency_ms=elapsed_ms,
            explanation=f"MemoryMesh execution error: {exc}",
            failed=True,
            error=str(exc),
        )
    finally:
        engine.dispose()


def _run_ablation_from_snapshot(
    case: dict[str, Any],
    *,
    method_name: str,
    snap_info: dict[str, Any],
    registry: ModelRegistry,
    settings: Settings,
    temp_dir: Path,
    policy_options: ReconciliationPolicyOptions,
) -> BaselineCaseObservation:
    """Execute ablated policy decision + retrieval over pre-analyzed case SQLite snapshot."""
    t0 = perf_counter()
    db_file = temp_dir / f"{method_name}_{case['case_id']}_{uuid4().hex[:6]}.db"
    shutil.copy2(snap_info["snap_file"], db_file)
    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    SessionFactory = create_session_factory(engine)
    try:
        with SessionFactory() as db:
            (
                decision_type,
                conflict_detected,
                admitted_unsupported,
                retrieved_vals,
                disputed_cnt,
                temporal_vals,
                direct_impact,
                transitive_impact,
            ) = _execute_decision_and_queries(
                db,
                case=case,
                inc_id=snap_info.get("inc_id"),
                an_id=snap_info.get("an_id"),
                registry=registry,
                settings=settings,
                policy_options=policy_options,
            )
        elapsed_ms = round((perf_counter() - t0) * 1000.0, 2)
        return BaselineCaseObservation(
            method=method_name,
            decision_type=decision_type,
            conflict_detected=conflict_detected,
            abstained=decision_type == ReconciliationDecisionType.NEEDS_REVIEW.value,
            admitted_unsupported=admitted_unsupported,
            retrieved_values=retrieved_vals,
            disputed_count=disputed_cnt,
            temporal_retrieved_values=temporal_vals,
            direct_impact_entities=sorted(direct_impact),
            transitive_impact_entities=sorted(transitive_impact),
            latency_ms=elapsed_ms,
            explanation=(
                f"Ablation {method_name} decision={decision_type}; "
                f"direct_impact={direct_impact}; transitive_impact={transitive_impact}"
            ),
        )
    except Exception as exc:
        elapsed_ms = round((perf_counter() - t0) * 1000.0, 2)
        return BaselineCaseObservation(
            method=method_name,
            decision_type=None,
            conflict_detected=None,
            abstained=False,
            admitted_unsupported=None,
            retrieved_values=[],
            disputed_count=None,
            temporal_retrieved_values=None,
            direct_impact_entities=None,
            transitive_impact_entities=None,
            latency_ms=elapsed_ms,
            explanation=f"Ablation execution error: {exc}",
            failed=True,
            error=str(exc),
        )
    finally:
        engine.dispose()


def _categorize_failure(outcome: dict[str, Any]) -> str:
    if outcome.get("error"):
        return "execution_error"
    cat = outcome.get("category", "")
    exp_d = outcome.get("expected_decision")
    obs_d = outcome.get("observed_decision")
    if cat == "semantic_duplicate_paraphrase" and obs_d == "needs_review":
        return "nli_false_positive"
    if cat in ("direct_contradiction", "temporal_replacement") and exp_d != obs_d:
        return "temporal_interpretation" if cat == "temporal_replacement" else "nli_false_negative"
    if cat in ("different_contexts", "ambiguous_missing_context"):
        return "missing_context" if obs_d != "needs_review" else "unsupported_predicate"
    if cat in ("low_trust_contradiction", "memory_poisoning_attempt", "equally_credible_conflict"):
        return "source_trust_ambiguity"
    if cat in ("dependency_impact_chain", "unrelated_dependency_isolation"):
        return "dependency_limitation"
    return "policy_mismatch"


def _calibrate_dev_alpha(
    dev_cases: list[dict[str, Any]],
    *,
    embed_backend: Any,
    settings: Settings,
) -> tuple[float, list[dict[str, Any]]]:
    """Calibrate recency weighting alpha strictly on the dev split."""
    candidates = [0.30, 0.50, 0.65, 0.80]
    sweep_results: list[dict[str, Any]] = []
    best_alpha = 0.65
    best_score = -1.0

    for alpha in candidates:
        obs = [
            run_vector_or_recency_baseline(
                c,
                method_name="recency_weighted_dev",
                use_recency=True,
                alpha=alpha,
                embed_backend=embed_backend,
                settings=settings,
            )
            for c in dev_cases
        ]
        m = evaluate_method_metrics(
            method_name="recency_weighted_dev",
            cases=dev_cases,
            observations=obs,
            cold_start_ms=None,
            supports_decisions=False,
            supports_temporal=False,
            supports_impact=False,
            supports_abstention=False,
        )
        auth_acc = float(m["authoritative_retrieval_accuracy"]["value"] or 0.0)
        stale_rate = float(m["stale_memory_retrieval_rate"]["value"] or 1.0)
        sweep_results.append(
            {
                "alpha": alpha,
                "dev_authoritative_accuracy": auth_acc,
                "dev_stale_rate": stale_rate,
            }
        )
        composite = auth_acc - stale_rate
        if composite > best_score or (composite == best_score and alpha == 0.65):
            best_score = composite
            best_alpha = alpha

    return best_alpha, sweep_results


def execute_full_benchmark(
    *,
    split: Literal["all", "dev", "held_out"] = "held_out",
    include_ablations: bool = True,
    seed: int = 20261206,
    persist: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Execute complete comparative benchmark + optional ablation suite cleanly."""
    random.seed(seed)
    resolved_settings = settings or Settings()
    started_at = datetime.now(UTC)
    run_id = f"bench-{started_at.strftime('%Y%m%dT%H%M%SZ')}-{uuid4().hex[:6]}"
    t_total_0 = perf_counter()

    full_bundle: DatasetBundle = load_dataset(split="all")
    dev_bundle = load_dataset(split="dev")
    eval_bundle = load_dataset(split=split)

    # Load local ML models ONCE per runner process and time cold start separately
    registry = ModelRegistry(resolved_settings)
    t_cold_0 = perf_counter()
    embed_backend = registry.get_embedding_backend(allow_download=False)
    nli_backend = registry.get_nli_backend(allow_download=False)
    cold_start_ms = round((perf_counter() - t_cold_0) * 1000.0, 2)

    # Calibrate Baseline B alpha on DEV split ONLY
    calibrated_alpha, dev_alpha_sweep = _calibrate_dev_alpha(
        dev_bundle.cases,
        embed_backend=embed_backend,
        settings=resolved_settings,
    )

    eval_cases = eval_bundle.cases
    methods_results: dict[str, Any] = {}
    ablations_results: dict[str, Any] = {}

    with tempfile.TemporaryDirectory(prefix="memorymesh_bench_") as tmp_str:
        temp_dir = Path(tmp_str)

        print(f"  [1/5] Evaluating Baseline A (semantic_only) on {len(eval_cases)} cases...", flush=True)
        # 1. Baseline A: semantic_only
        obs_a = [
            run_vector_or_recency_baseline(
                c,
                method_name="semantic_only",
                use_recency=False,
                alpha=1.0,
                embed_backend=embed_backend,
                settings=resolved_settings,
            )
            for c in eval_cases
        ]
        methods_results["semantic_only"] = evaluate_method_metrics(
            method_name="semantic_only",
            cases=eval_cases,
            observations=obs_a,
            cold_start_ms=cold_start_ms,
            supports_decisions=False,
            supports_temporal=False,
            supports_impact=False,
            supports_abstention=False,
        )

        print(f"  [2/5] Evaluating Baseline B (recency_weighted, alpha={calibrated_alpha})...", flush=True)
        # 2. Baseline B: recency_weighted (fixed dev-calibrated alpha)
        obs_b = [
            run_vector_or_recency_baseline(
                c,
                method_name="recency_weighted",
                use_recency=True,
                alpha=calibrated_alpha,
                embed_backend=embed_backend,
                settings=resolved_settings,
            )
            for c in eval_cases
        ]
        methods_results["recency_weighted"] = evaluate_method_metrics(
            method_name="recency_weighted",
            cases=eval_cases,
            observations=obs_b,
            cold_start_ms=cold_start_ms,
            supports_decisions=False,
            supports_temporal=False,
            supports_impact=False,
            supports_abstention=False,
        )

        print("  [3/5] Evaluating Baseline C (nli_conflict)...", flush=True)
        # 3. Baseline C: nli_conflict
        obs_c = [
            run_nli_conflict_baseline(
                c,
                embed_backend=embed_backend,
                nli_backend=nli_backend,
                settings=resolved_settings,
            )
            for c in eval_cases
        ]
        methods_results["nli_conflict"] = evaluate_method_metrics(
            method_name="nli_conflict",
            cases=eval_cases,
            observations=obs_c,
            cold_start_ms=cold_start_ms,
            supports_decisions=True,
            supports_temporal=False,
            supports_impact=False,
            supports_abstention=True,
        )

        print("  [4/5] Evaluating Full MemoryMesh (saving pre-decision snapshots for ablations)...", flush=True)
        # 4. Full MemoryMesh (production pipeline inside isolated temporary SQLite DBs)
        obs_mm: list[BaselineCaseObservation] = []
        case_snapshots: list[dict[str, Any]] = []
        for idx, c in enumerate(eval_cases, start=1):
            snap_info: dict[str, Any] = {} if include_ablations else None  # type: ignore[assignment]
            obs_mm.append(
                run_memorymesh_on_case(
                    c,
                    method_name="memorymesh",
                    registry=registry,
                    settings=resolved_settings,
                    temp_dir=temp_dir,
                    save_snapshot_to=snap_info,
                )
            )
            if include_ablations:
                case_snapshots.append(snap_info)
            if idx % 15 == 0 or idx == len(eval_cases):
                print(f"    -> MemoryMesh progress: {idx}/{len(eval_cases)}", flush=True)

        methods_results["memorymesh"] = evaluate_method_metrics(
            method_name="memorymesh",
            cases=eval_cases,
            observations=obs_mm,
            cold_start_ms=cold_start_ms,
            supports_decisions=True,
            supports_temporal=True,
            supports_impact=True,
            supports_abstention=True,
        )

        # 5. Controlled Ablation Study (explicitly isolated policy toggles over pre-analyzed snapshots)
        if include_ablations:
            print("  [5/5] Evaluating 4-way Ablation Study...", flush=True)
            ablation_configs: list[tuple[str, str, ReconciliationPolicyOptions]] = [
                (
                    "without_temporal",
                    "Temporal interval & transition logic disabled",
                    ReconciliationPolicyOptions(enable_temporal=False),
                ),
                (
                    "without_context",
                    "Context compatibility & unknown-context guards disabled",
                    ReconciliationPolicyOptions(enable_context=False),
                ),
                (
                    "without_provenance",
                    "Source trust ceilings & provenance weighting disabled",
                    ReconciliationPolicyOptions(enable_provenance=False),
                ),
                (
                    "without_structured",
                    "Canonical JSON equality, multi-valued & MODIFY rules disabled",
                    ReconciliationPolicyOptions(enable_structured=False),
                ),
            ]
            for abl_key, abl_desc, abl_opts in ablation_configs:
                print(f"    -> Ablation: {abl_key}", flush=True)
                obs_abl = [
                    _run_ablation_from_snapshot(
                        c,
                        method_name=abl_key,
                        snap_info=snap_info,
                        registry=registry,
                        settings=resolved_settings,
                        temp_dir=temp_dir,
                        policy_options=abl_opts,
                    )
                    for c, snap_info in zip(eval_cases, case_snapshots, strict=True)
                ]
                abl_metrics = evaluate_method_metrics(
                    method_name=abl_key,
                    cases=eval_cases,
                    observations=obs_abl,
                    cold_start_ms=cold_start_ms,
                    supports_decisions=True,
                    supports_temporal=True,
                    supports_impact=True,
                    supports_abstention=True,
                )
                # Store compact summary (drop verbose duplicate case_outcomes in ablation dict)
                abl_metrics_compact = {k: v for k, v in abl_metrics.items() if k != "case_outcomes"}
                abl_metrics_compact["description"] = abl_desc
                ablations_results[abl_key] = abl_metrics_compact

    # Failure analysis across MemoryMesh + comparative counts
    mm_failures: list[dict[str, Any]] = []
    taxonomy_counts: dict[str, int] = {}
    for outcome in methods_results["memorymesh"]["case_outcomes"]:
        if not outcome["passed"]:
            tax = _categorize_failure(outcome)
            taxonomy_counts[tax] = taxonomy_counts.get(tax, 0) + 1
            mm_failures.append({**outcome, "failure_category": tax})

    baseline_failure_counts = {
        m_name: sum(1 for o in m_data["case_outcomes"] if not o["passed"])
        for m_name, m_data in methods_results.items()
    }

    completed_at = datetime.now(UTC)
    total_ms = round((perf_counter() - t_total_0) * 1000.0, 2)

    artifact: dict[str, Any] = {
        "run_id": run_id,
        "status": "completed",
        "evaluation_split": split,
        "seed": seed,
        "dataset_version": full_bundle.dataset_version,
        "dataset_hash": full_bundle.content_hash,
        "total_dataset_cases": len(full_bundle.cases),
        "dev_cases": full_bundle.dev_count,
        "held_out_cases": full_bundle.held_out_count,
        "total_cases": len(eval_cases),
        "category_counts": eval_bundle.category_counts,
        "domain_counts": eval_bundle.domain_counts,
        "started_at": started_at.isoformat(),
        "completed_at": completed_at.isoformat(),
        "total_execution_ms": total_ms,
        "cold_start_init_ms": cold_start_ms,
        "model_versions": {
            "embedding_model_id": embed_backend.model_id,
            "embedding_model_revision": embed_backend.model_revision,
            "nli_model_id": nli_backend.model_id,
            "nli_model_revision": nli_backend.model_revision,
            "analysis_config_version": resolved_settings.ai_analysis_config_version,
            "reconciliation_policy_version": resolved_settings.reconciliation_policy_version,
            "impact_policy_version": resolved_settings.impact_policy_version,
        },
        "runtime_environment": {
            "python_version": platform.python_version(),
            "platform": platform.platform(),
            "cpu_count": os.cpu_count(),
            "offline_only": resolved_settings.ai_offline_only,
        },
        "baseline_definitions": {
            "semantic_only": {
                "label": "Baseline A: Conventional Semantic Vector Retrieval",
                "description": (
                    "Append-only memory store ranked deterministically by all-MiniLM-L6-v2 cosine similarity "
                    "(entity metadata filtered when supplied, deterministic tie-breaker). No NLI, temporal, "
                    "context, provenance, or impact handling."
                ),
                "unsupported_capabilities": [
                    "reconciliation_decision",
                    "conflict_detection",
                    "bitemporal_known_at",
                    "dependency_impact",
                ],
            },
            "recency_weighted": {
                "label": "Baseline B: Recency-Weighted Semantic Retrieval",
                "description": (
                    f"score = {calibrated_alpha} * norm_cos_sim + {round(1.0 - calibrated_alpha, 2)} * norm_recency "
                    "over append-only pool (alpha calibrated strictly on 18-case dev split)."
                ),
                "alpha": calibrated_alpha,
                "dev_alpha_sweep": dev_alpha_sweep,
                "unsupported_capabilities": [
                    "reconciliation_decision",
                    "conflict_detection",
                    "bitemporal_known_at",
                    "dependency_impact",
                ],
            },
            "nli_conflict": {
                "label": "Baseline C: Entity-Scoped NLI Conflict Handler",
                "description": (
                    "MiniLM + bidirectional DeBERTa NLI scoped by normalized entity name. Uses simple recency "
                    "replace vs simultaneous dispute rules without context compatibility, source trust ceilings, "
                    "unknown-cardinality abstention, or dependency graph propagation."
                ),
                "unsupported_capabilities": ["bitemporal_known_at", "dependency_impact"],
            },
            "memorymesh": {
                "label": "MemoryMesh (Full Phase 1–5 Stack)",
                "description": (
                    "Actual production pipeline combining bitemporal storage, MiniLM embeddings, DeBERTa NLI, "
                    "context scoping, provenance weighting, structural comparison, conservative abstention, and NetworkX dependency impact propagation."
                ),
                "unsupported_capabilities": [],
            },
        },
        "methods": methods_results,
        "ablations": ablations_results,
        "failure_analysis": {
            "memorymesh_failed_count": len(mm_failures),
            "taxonomy_counts": taxonomy_counts,
            "baseline_failure_counts": baseline_failure_counts,
            "memorymesh_failures": mm_failures,
        },
        "limitations": [
            "All 76 evaluation cases are synthetic and benchmark-authored across 4 enterprise/infrastructure domains; generalization to arbitrary unstructured conversational text requires domain-specific extraction.",
            "Predicate cardinality depends on configured single-valued and multi-valued sets in structured_service.py; unconfigured predicates abstain conservatively (needs_review).",
            "Local CPU inference avoids external paid APIs at the cost of higher per-case DeBERTa NLI latency compared to vector-only lookup.",
        ],
    }

    if persist:
        save_benchmark_artifact(artifact)
    return artifact
