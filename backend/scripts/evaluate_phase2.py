"""Reproducible Phase 2 evaluation script for pure NLI and MemoryMesh claim analysis.

Separates pure NLI sentence-pair classification evaluation from context-aware,
bitemporal, structured MemoryMesh analysis evaluation. Uses independently written
synthetic cases (never tuned against during implementation) and reports actual
accuracy, per-class precision/recall/F1, confusion matrix, latency, and failures.

Usage:
    cd d:\\MemoryMesh\\backend
    .\\.venv\\Scripts\\python.exe -m scripts.evaluate_phase2
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import sys
from time import perf_counter
from typing import Any

from sklearn.metrics import accuracy_score, classification_report, confusion_matrix

from app.core.config import get_settings
from app.models.entity import Entity
from app.models.enums import AnalysisClassification, MemoryStatus, NLILabel
from app.models.memory import MemoryFact
from app.services.ai.analysis_service import classify_candidate_pair
from app.services.ai.context_service import compare_contexts
from app.services.ai.embedding_service import cosine_similarity
from app.services.ai.model_registry import ModelRegistry
from app.services.ai.nli_service import evaluate_directional_nli
from app.services.ai.structured_service import compare_structured_claims
from app.services.ai.temporal_service import compare_temporal_intervals

LABELS = [
    NLILabel.ENTAILMENT.value,
    NLILabel.CONTRADICTION.value,
    NLILabel.NEUTRAL.value,
]


@dataclass(frozen=True)
class NLIEvalCase:
    case_id: str
    category: str
    premise: str
    hypothesis: str
    expected_label: str


@dataclass(frozen=True)
class MemoryMeshEvalCase:
    case_id: str
    category: str
    cand_entity: str
    cand_predicate: str
    cand_value: Any
    cand_statement: str
    cand_context: dict[str, Any]
    cand_valid_from: datetime
    cand_valid_to: datetime | None
    inc_entity: str
    inc_predicate: str
    inc_value: Any
    inc_statement: str
    inc_context: dict[str, Any]
    inc_valid_from: datetime
    inc_valid_to: datetime | None
    expected_classification: str


# 36 independently labeled synthetic sentence pairs across all required categories.
NLI_EVAL_CASES: list[NLIEvalCase] = [
    # 1. Semantic paraphrases (entailment)
    NLIEvalCase("NLI-01", "paraphrase", "Server A runs Python 3.10 in production.", "In production, Server A executes on Python 3.10.", "entailment"),
    NLIEvalCase("NLI-02", "paraphrase", "The authentication service uses PostgreSQL 16.", "PostgreSQL 16 is the database used by the authentication service.", "entailment"),
    NLIEvalCase("NLI-03", "paraphrase", "Daily database backups are encrypted with AES-256.", "AES-256 encryption protects the daily database backups.", "entailment"),
    NLIEvalCase("NLI-04", "paraphrase", "Worker node 4 is located in the Frankfurt datacenter.", "The Frankfurt datacenter hosts worker node 4.", "entailment"),
    NLIEvalCase("NLI-05", "paraphrase", "Billing webhooks retry up to five times on failure.", "When a billing webhook fails, it makes up to five retry attempts.", "entailment"),
    NLIEvalCase("NLI-06", "paraphrase", "TLS 1.3 is mandatory for all external ingress endpoints.", "All external ingress endpoints require TLS 1.3.", "entailment"),

    # 2. Direct contradictions
    NLIEvalCase("NLI-07", "direct_contradiction", "Server A runs Python 3.10 in production.", "Server A runs Python 3.12 in production.", "contradiction"),
    NLIEvalCase("NLI-08", "direct_contradiction", "The cache cluster is deployed in us-east-1.", "The cache cluster is deployed in eu-central-1.", "contradiction"),
    NLIEvalCase("NLI-09", "direct_contradiction", "API gateway TLS certificates are renewed automatically.", "API gateway TLS certificates must be renewed manually.", "contradiction"),
    NLIEvalCase("NLI-10", "direct_contradiction", "Primary storage uses solid-state NVMe drives.", "Primary storage uses spinning magnetic hard disks.", "contradiction"),

    # 3. Negation
    NLIEvalCase("NLI-11", "negation", "Telemetry agent v2 is enabled on staging hosts.", "Telemetry agent v2 is disabled on staging hosts.", "contradiction"),
    NLIEvalCase("NLI-12", "negation", "The public API requires an OAuth2 bearer token.", "The public API does not require any authentication token.", "contradiction"),
    NLIEvalCase("NLI-13", "negation", "Nightly compaction runs on every SQLite shard.", "Nightly compaction never runs on SQLite shards.", "contradiction"),
    NLIEvalCase("NLI-14", "negation", "Feature flag dark_mode is turned on for beta users.", "Beta users do not have feature flag dark_mode enabled.", "contradiction"),

    # 4. Different software versions
    NLIEvalCase("NLI-15", "software_version", "Gateway service depends on FastAPI 0.116.", "Gateway service depends on FastAPI 0.95.", "contradiction"),
    NLIEvalCase("NLI-16", "software_version", "Container base image uses Ubuntu 24.04 LTS.", "Container base image uses Ubuntu 20.04 LTS.", "contradiction"),
    NLIEvalCase("NLI-17", "software_version", "Frontend bundle targets Node.js 22.", "Frontend bundle targets Node.js 16.", "contradiction"),
    NLIEvalCase("NLI-18", "software_version", "Kubernetes control plane is running version 1.31.", "Kubernetes control plane is running version 1.26.", "contradiction"),

    # 5. Numerical changes
    NLIEvalCase("NLI-19", "numerical_change", "Rate limiter allows 100 requests per minute per client.", "Rate limiter allows 500 requests per minute per client.", "contradiction"),
    NLIEvalCase("NLI-20", "numerical_change", "Worker pool memory ceiling is 4 GB.", "Worker pool memory ceiling is 16 GB.", "contradiction"),
    NLIEvalCase("NLI-21", "numerical_change", "Session tokens expire after 15 minutes.", "Session tokens expire after 24 hours.", "contradiction"),
    NLIEvalCase("NLI-22", "numerical_change", "Database connection pool size is 20.", "Database connection pool size is 200.", "contradiction"),

    # 6. Neutral statements
    NLIEvalCase("NLI-23", "neutral", "Server A runs Python 3.10 in production.", "Server A has 32 GB of ECC RAM installed.", "neutral"),
    NLIEvalCase("NLI-24", "neutral", "Payment service emits structured JSON logs.", "On-call rotation starts on Monday mornings.", "neutral"),
    NLIEvalCase("NLI-25", "neutral", "Search index rebuilds at 02:00 UTC.", "Customer support uses a separate ticketing portal.", "neutral"),
    NLIEvalCase("NLI-26", "neutral", "Container registry stores signed images.", "The mobile client supports offline caching.", "neutral"),

    # 7. Different entities (should be neutral, not contradiction!)
    NLIEvalCase("NLI-27", "different_entity", "Server A runs Python 3.10.", "Server B runs Python 3.12.", "neutral"),
    NLIEvalCase("NLI-28", "different_entity", "Service Alpha uses Redis for session state.", "Service Beta uses PostgreSQL for billing records.", "neutral"),
    NLIEvalCase("NLI-29", "different_entity", "Database primary is hosted in Virginia.", "Analytics warehouse is hosted in Ireland.", "neutral"),

    # 8. Different contexts (nuanced linguistic scope)
    NLIEvalCase("NLI-30", "different_context", "In production, Server A runs Python 3.10.", "In testing, Server A runs Python 3.11.", "neutral"),
    NLIEvalCase("NLI-31", "different_context", "For EU customers, telemetry retention is 30 days.", "For US customers, telemetry retention is 90 days.", "neutral"),

    # 9. Historical updates with explicit dates
    NLIEvalCase("NLI-32", "historical_update", "During January 2026, Server A used Python 3.10.", "Starting November 2026, Server A uses Python 3.12.", "neutral"),
    NLIEvalCase("NLI-33", "historical_update", "In 2024, the team deployed on Heroku.", "In 2026, the team deploys on bare-metal Kubernetes.", "neutral"),

    # 10. Ambiguous / partial information
    NLIEvalCase("NLI-34", "ambiguous", "Server A runs Python 3.10.", "Someone mentioned Server A might need an upgrade soon.", "neutral"),
    NLIEvalCase("NLI-35", "ambiguous", "The backup job completed.", "The backup job finished without errors in under ten minutes.", "neutral"),
    NLIEvalCase("NLI-36", "ambiguous", "Gateway latency increased last week.", "Network congestion or GC pauses may affect gateway latency.", "neutral"),
]


# Context-aware MemoryMesh end-to-end analysis cases (purely synthetic).
MEMORYMESH_EVAL_CASES: list[MemoryMeshEvalCase] = [
    MemoryMeshEvalCase(
        "MM-01", "duplicate_paraphrase",
        "Server A", "python_version", "3.10", "Server A runs Python 3.10 in production.", {"environment": "production"},
        datetime(2026, 1, 1, tzinfo=UTC), None,
        "Server A", "python_version", "3.10", "In production, Server A executes on Python 3.10.", {"environment": "production"},
        datetime(2026, 1, 1, tzinfo=UTC), None,
        AnalysisClassification.POTENTIAL_DUPLICATE.value,
    ),
    MemoryMeshEvalCase(
        "MM-02", "overlapping_conflict",
        "Server A", "python_version", "3.10", "Server A runs Python 3.10 in production.", {"environment": "production"},
        datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 12, 31, tzinfo=UTC),
        "Server A", "python_version", "3.9", "Server A runs Python 3.9 in production.", {"environment": "production"},
        datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 12, 31, tzinfo=UTC),
        AnalysisClassification.POTENTIAL_CONFLICT.value,
    ),
    MemoryMeshEvalCase(
        "MM-03", "different_context",
        "Server A", "python_version", "3.10", "Server A runs Python 3.10 in production.", {"environment": "production"},
        datetime(2026, 1, 1, tzinfo=UTC), None,
        "Server A", "python_version", "3.11", "Server A runs Python 3.11 in testing.", {"environment": "testing"},
        datetime(2026, 2, 1, tzinfo=UTC), None,
        AnalysisClassification.DIFFERENT_CONTEXT.value,
    ),
    MemoryMeshEvalCase(
        "MM-04", "temporal_transition",
        "Server A", "python_version", "3.10", "Server A runs Python 3.10 in production.", {"environment": "production"},
        datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 6, 1, tzinfo=UTC),
        "Server A", "python_version", "3.12", "Server A runs Python 3.12 in production.", {"environment": "production"},
        datetime(2026, 6, 1, tzinfo=UTC), None,
        AnalysisClassification.POTENTIAL_TEMPORAL_UPDATE.value,
    ),
    MemoryMeshEvalCase(
        "MM-05", "different_entity",
        "Server A", "python_version", "3.10", "Server A runs Python 3.10 in production.", {"environment": "production"},
        datetime(2026, 1, 1, tzinfo=UTC), None,
        "Server B", "python_version", "3.11", "Server B runs Python 3.11 in production.", {"environment": "production"},
        datetime(2026, 3, 1, tzinfo=UTC), None,
        AnalysisClassification.UNRELATED.value,
    ),
    MemoryMeshEvalCase(
        "MM-06", "missing_context_unknown",
        "Server A", "python_version", "3.10", "Server A runs Python 3.10 in production.", {"environment": "production"},
        datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 12, 31, tzinfo=UTC),
        "Server A", "python_version", "3.9", "Server A runs Python 3.9.", {},
        datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 12, 31, tzinfo=UTC),
        AnalysisClassification.INSUFFICIENT_INFORMATION.value,
    ),
]


def _make_memory(
    *,
    mem_id: str,
    entity_id: str,
    entity_name: str,
    predicate: str,
    value: Any,
    statement: str,
    context: dict[str, Any],
    valid_from: datetime,
    valid_to: datetime | None,
) -> MemoryFact:
    ent = Entity(
        id=entity_id,
        canonical_name=entity_name,
        normalized_name=entity_name.lower(),
        entity_type="server",
        created_at=datetime.now(UTC),
    )
    return MemoryFact(
        id=mem_id,
        entity_id=entity_id,
        entity=ent,
        normalized_predicate=predicate,
        value_json=value,
        statement=statement,
        context_json=context,
        canonical_context_key=json.dumps(context, sort_keys=True, separators=(",", ":")),
        status=MemoryStatus.PENDING.value,
        valid_from=valid_from,
        valid_to=valid_to,
        recorded_from=datetime.now(UTC),
        recorded_to=None,
        version_number=1,
        version_group_id=mem_id,
        created_at=datetime.now(UTC),
    )


def run_evaluation() -> dict[str, Any]:
    settings = get_settings()
    registry = ModelRegistry(settings)
    emb_backend, nli_backend = registry.ensure_models_ready(allow_download=False)

    # 1. Pure NLI evaluation
    y_true: list[str] = []
    y_pred: list[str] = []
    latencies: list[float] = []
    failures: list[dict[str, Any]] = []

    for case in NLI_EVAL_CASES:
        out = nli_backend.predict(
            case.premise,
            case.hypothesis,
            max_input_chars=settings.ai_max_input_chars,
        )
        pred_label = out.predicted_label.value
        y_true.append(case.expected_label)
        y_pred.append(pred_label)
        latencies.append(out.latency_ms)

        if pred_label != case.expected_label:
            failures.append(
                {
                    "case_id": case.case_id,
                    "category": case.category,
                    "premise": case.premise,
                    "hypothesis": case.hypothesis,
                    "expected": case.expected_label,
                    "predicted": pred_label,
                    "scores": out.scores,
                }
            )

    acc = round(float(accuracy_score(y_true, y_pred)), 4)
    cm = confusion_matrix(y_true, y_pred, labels=LABELS).tolist()
    report = classification_report(
        y_true, y_pred, labels=LABELS, output_dict=True, zero_division=0
    )
    avg_nli_latency = round(sum(latencies) / len(latencies), 2)

    # 2. Context-aware MemoryMesh analysis evaluation
    mm_results: list[dict[str, Any]] = []
    mm_correct = 0
    emb_latencies: list[float] = []
    entity_ids = {"Server A": "ent-a", "Server B": "ent-b"}

    for idx, mcase in enumerate(MEMORYMESH_EVAL_CASES):
        cand_mem = _make_memory(
            mem_id=f"cand-{idx}",
            entity_id=entity_ids[mcase.cand_entity],
            entity_name=mcase.cand_entity,
            predicate=mcase.cand_predicate,
            value=mcase.cand_value,
            statement=mcase.cand_statement,
            context=mcase.cand_context,
            valid_from=mcase.cand_valid_from,
            valid_to=mcase.cand_valid_to,
        )
        inc_mem = _make_memory(
            mem_id=f"inc-{idx}",
            entity_id=entity_ids[mcase.inc_entity],
            entity_name=mcase.inc_entity,
            predicate=mcase.inc_predicate,
            value=mcase.inc_value,
            statement=mcase.inc_statement,
            context=mcase.inc_context,
            valid_from=mcase.inc_valid_from,
            valid_to=mcase.inc_valid_to,
        )

        e1 = emb_backend.encode(cand_mem.statement, max_input_chars=settings.ai_max_input_chars)
        e2 = emb_backend.encode(inc_mem.statement, max_input_chars=settings.ai_max_input_chars)
        emb_latencies.extend([e1.latency_ms, e2.latency_ms])
        sim = cosine_similarity(e1.vector, e2.vector)

        nli_res = evaluate_directional_nli(
            existing_statement=cand_mem.statement,
            incoming_statement=inc_mem.statement,
            backend=nli_backend,
            settings=settings,
        )
        ctx_res = compare_contexts(inc_mem.context_json, cand_mem.context_json)
        temp_res = compare_temporal_intervals(
            incoming_valid_from=inc_mem.valid_from,
            incoming_valid_to=inc_mem.valid_to,
            candidate_valid_from=cand_mem.valid_from,
            candidate_valid_to=cand_mem.valid_to,
        )
        struct_res = compare_structured_claims(inc_mem, cand_mem)
        cls, explanation = classify_candidate_pair(
            same_entity=(inc_mem.entity_id == cand_mem.entity_id),
            semantic_similarity=sim,
            nli=nli_res,
            context=ctx_res,
            temporal=temp_res,
            structured=struct_res,
        )
        passed = cls.value == mcase.expected_classification
        if passed:
            mm_correct += 1

        mm_results.append(
            {
                "case_id": mcase.case_id,
                "category": mcase.category,
                "expected": mcase.expected_classification,
                "predicted": cls.value,
                "passed": passed,
                "semantic_similarity": sim,
                "nli_forward": nli_res.forward.predicted_label.value,
                "nli_reverse": nli_res.reverse.predicted_label.value,
                "context_rel": ctx_res.relationship.value,
                "temporal_rel": temp_res.relationship.value,
                "structured_outcome": struct_res.outcome.value,
                "explanation": explanation,
            }
        )

    return {
        "models": {
            "embedding_model_id": emb_backend.model_id,
            "embedding_model_revision": emb_backend.model_revision,
            "nli_model_id": nli_backend.model_id,
            "nli_model_revision": nli_backend.model_revision,
            "nli_id2label": {str(k): v for k, v in nli_backend.label_mapping.items()},
        },
        "pure_nli_evaluation": {
            "total_cases": len(NLI_EVAL_CASES),
            "correct": len(NLI_EVAL_CASES) - len(failures),
            "accuracy": acc,
            "labels": LABELS,
            "confusion_matrix": cm,
            "classification_report": report,
            "avg_inference_latency_ms": avg_nli_latency,
            "failures": failures,
        },
        "memorymesh_analysis_evaluation": {
            "total_cases": len(MEMORYMESH_EVAL_CASES),
            "correct": mm_correct,
            "accuracy": round(mm_correct / len(MEMORYMESH_EVAL_CASES), 4),
            "avg_embedding_latency_ms": round(sum(emb_latencies) / len(emb_latencies), 2),
            "cases": mm_results,
        },
    }


def main() -> int:
    start = perf_counter()
    result = run_evaluation()
    total_ms = round((perf_counter() - start) * 1000, 2)
    result["total_evaluation_ms"] = total_ms

    out_path = Path(__file__).resolve().parents[1] / "data" / "phase2_eval_results.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    nli_eval = result["pure_nli_evaluation"]
    mm_eval = result["memorymesh_analysis_evaluation"]
    print(f"=== Pure NLI Evaluation ({nli_eval['total_cases']} cases) ===")
    print(f"Accuracy: {nli_eval['accuracy']} ({nli_eval['correct']}/{nli_eval['total_cases']})")
    print(f"Avg NLI Latency: {nli_eval['avg_inference_latency_ms']} ms")
    print(f"Labels: {nli_eval['labels']}")
    print(f"Confusion Matrix: {nli_eval['confusion_matrix']}")
    for lbl in LABELS:
        m = nli_eval["classification_report"][lbl]
        print(
            f"  {lbl:13s}: P={m['precision']:.3f} R={m['recall']:.3f} F1={m['f1-score']:.3f} (n={int(m['support'])})"
        )
    print(f"Misclassified NLI cases ({len(nli_eval['failures'])}):")
    for fail in nli_eval["failures"]:
        print(
            f"  - {fail['case_id']} [{fail['category']}]: expected={fail['expected']} "
            f"pred={fail['predicted']} scores={fail['scores']}"
        )

    print(f"\n=== MemoryMesh Context-Aware Analysis ({mm_eval['total_cases']} cases) ===")
    print(f"Accuracy: {mm_eval['accuracy']} ({mm_eval['correct']}/{mm_eval['total_cases']})")
    print(f"Avg Embedding Latency: {mm_eval['avg_embedding_latency_ms']} ms")
    print(f"Saved machine-readable output: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
