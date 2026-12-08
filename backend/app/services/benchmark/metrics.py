"""Scientifically explicit benchmark metric calculations with denominators and scopes."""

from __future__ import annotations

import json
import math
import statistics
from typing import Any

from app.services.benchmark.baselines import BaselineCaseObservation


def _canonical_val(val: Any) -> str:
    return json.dumps(val, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def _values_match_set(observed: list[Any], expected: list[Any]) -> bool:
    obs_set = {_canonical_val(v) for v in observed}
    exp_set = {_canonical_val(v) for v in expected}
    return obs_set == exp_set


def _values_contain_any(observed: list[Any], target: list[Any]) -> bool:
    obs_set = {_canonical_val(v) for v in observed}
    tgt_set = {_canonical_val(v) for v in target}
    return bool(obs_set & tgt_set)


def _metric_entry(
    *,
    num: int | None,
    den: int | None,
    val: float | None,
    scope: str,
    applicable: bool,
    higher_is_better: bool | None,
    note: str | None = None,
) -> dict[str, Any]:
    return {
        "numerator": num,
        "denominator": den,
        "sample_count": den if den is not None else 0,
        "value": round(val, 4) if val is not None else None,
        "scope": scope,
        "applicable": applicable,
        "higher_is_better": higher_is_better,
        "note": note,
    }


def _compute_prf1(tp: int, fp: int, fn: int) -> tuple[float, float, float]:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return precision, recall, f1


def evaluate_method_metrics(
    *,
    method_name: str,
    cases: list[dict[str, Any]],
    observations: list[BaselineCaseObservation],
    cold_start_ms: float | None,
    supports_decisions: bool,
    supports_temporal: bool,
    supports_impact: bool,
    supports_abstention: bool,
) -> dict[str, Any]:
    """Compute full metrics with exact numerators, denominators, and applicability."""
    assert len(cases) == len(observations)

    auth_num = auth_den = 0
    stale_num = stale_den = 0
    ctx_num = ctx_den = 0
    temp_num = temp_den = 0
    dec_num = dec_den = 0
    false_acc_num = false_acc_den = 0

    # Conflict detection confusion matrix
    cd_tp = cd_fp = cd_fn = cd_tn = 0
    cd_applicable = supports_decisions

    # Dependency impact P/R/F1 & direct/transitive correctness
    imp_tp = imp_fp = imp_fn = 0
    imp_cases = 0
    dir_ok = dir_den = 0
    trans_ok = trans_den = 0

    # Abstention metrics
    abs_total_elig = 0
    abs_abstained = 0
    abs_answered_correct = 0
    abs_appropriate_correct = 0

    latencies: list[float] = []
    per_category: dict[str, dict[str, int]] = {}
    case_outcomes: list[dict[str, Any]] = []

    for case, obs in zip(cases, observations, strict=True):
        exp = case["expected"]
        cat = case["category"]
        cat_bucket = per_category.setdefault(cat, {"passed": 0, "total": 0, "failed": 0})
        cat_bucket["total"] += 1
        latencies.append(obs.latency_ms)

        checks: list[bool] = []

        # 1. Retrieval check
        if exp.get("expected_authoritative_values") is not None:
            auth_den += 1
            if exp.get("expected_disputed_count") and exp["expected_disputed_count"] > 0 and obs.disputed_count is not None:
                ret_ok = (
                    _values_match_set(obs.retrieved_values, exp["expected_authoritative_values"])
                    and obs.disputed_count == exp["expected_disputed_count"]
                )
            else:
                ret_ok = _values_match_set(obs.retrieved_values, exp["expected_authoritative_values"])
            if ret_ok:
                auth_num += 1
            checks.append(ret_ok)

        # 2. Stale retrieval check
        if exp.get("expected_stale_values"):
            stale_den += 1
            stale_hit = _values_contain_any(obs.retrieved_values, exp["expected_stale_values"])
            if stale_hit:
                stale_num += 1
            checks.append(not stale_hit)

        # 3. Context isolation check
        if exp.get("expected_context_isolated") is True and exp.get("expected_authoritative_values") is not None:
            ctx_den += 1
            ctx_ok = _values_match_set(obs.retrieved_values, exp["expected_authoritative_values"]) and not _values_contain_any(
                obs.retrieved_values, exp.get("expected_stale_values", [])
            )
            if ctx_ok:
                ctx_num += 1
            checks.append(ctx_ok)

        # 4. Decision check (when method supports reconciliation decisions)
        if supports_decisions and exp.get("expected_decision") is not None:
            dec_den += 1
            dec_ok = obs.decision_type == exp["expected_decision"]
            if dec_ok:
                dec_num += 1
            checks.append(dec_ok)

        # 5. Conflict detection confusion matrix
        if cd_applicable and exp.get("expected_conflict_detected") is not None:
            exp_c = bool(exp["expected_conflict_detected"])
            obs_c = bool(obs.conflict_detected)
            if exp_c and obs_c:
                cd_tp += 1
            elif (not exp_c) and obs_c:
                cd_fp += 1
            elif exp_c and (not obs_c):
                cd_fn += 1
            else:
                cd_tn += 1

        # 6. Temporal check (valid_at / known_at)
        if supports_temporal and exp.get("expected_temporal_values") is not None:
            temp_den += 1
            temp_ok = obs.temporal_retrieved_values is not None and _values_match_set(
                obs.temporal_retrieved_values, exp["expected_temporal_values"]
            )
            if temp_ok:
                temp_num += 1
            checks.append(temp_ok)

        # 7. False acceptance rate (unsupported / low-trust / missing-ctx / poisoned claims)
        if exp.get("expected_unsupported_claim"):
            false_acc_den += 1
            was_admitted = bool(obs.admitted_unsupported)
            if was_admitted:
                false_acc_num += 1
            checks.append(not was_admitted)

        # 8. Abstention evaluation (never omit abstained cases; evaluate both answered & appropriate abstention)
        if supports_abstention and exp.get("expected_decision") is not None:
            abs_total_elig += 1
            exp_abstain = bool(exp.get("expected_abstain"))
            if obs.abstained:
                abs_abstained += 1
                if exp_abstain:
                    abs_appropriate_correct += 1
            else:
                # Answered case: only correct if it wasn't supposed to abstain AND matched decision
                if not exp_abstain and obs.decision_type == exp["expected_decision"]:
                    abs_answered_correct += 1

        # 9. Dependency impact graph ground truth
        if supports_impact and exp.get("expected_impact_entities") is not None:
            imp_cases += 1
            exp_dir = set(exp.get("expected_direct_impact_entities") or [])
            exp_trans = set(exp.get("expected_transitive_impact_entities") or [])
            obs_dir = set(obs.direct_impact_entities or [])
            obs_trans = set(obs.transitive_impact_entities or [])
            exp_all = set(exp["expected_impact_entities"])
            obs_all = obs_dir | obs_trans
            imp_tp += len(exp_all & obs_all)
            imp_fp += len(obs_all - exp_all)
            imp_fn += len(exp_all - obs_all)
            dir_den += 1
            if obs_dir == exp_dir:
                dir_ok += 1
            trans_den += 1
            if obs_trans == exp_trans:
                trans_ok += 1
            checks.append(obs_dir == exp_dir and obs_trans == exp_trans)

        passed = (not obs.failed) and (all(checks) if checks else True)
        if passed:
            cat_bucket["passed"] += 1
        else:
            cat_bucket["failed"] += 1

        case_outcomes.append(
            {
                "case_id": case["case_id"],
                "split": case["split"],
                "category": cat,
                "domain": case["domain"],
                "method": method_name,
                "passed": passed,
                "expected_decision": exp.get("expected_decision"),
                "observed_decision": obs.decision_type,
                "expected_authoritative_values": exp.get("expected_authoritative_values"),
                "observed_values": obs.retrieved_values,
                "expected_impact_entities": exp.get("expected_impact_entities"),
                "observed_impact_entities": (
                    sorted(set(obs.direct_impact_entities or []) | set(obs.transitive_impact_entities or []))
                    if supports_impact and exp.get("expected_impact_entities") is not None
                    else None
                ),
                "latency_ms": obs.latency_ms,
                "explanation": obs.explanation,
                "ground_truth_explanation": exp["ground_truth_explanation"],
                "error": obs.error,
            }
        )

    cd_p, cd_r, cd_f1 = _compute_prf1(cd_tp, cd_fp, cd_fn)
    imp_p, imp_r, imp_f1 = _compute_prf1(imp_tp, imp_fp, imp_fn)

    sorted_lat = sorted(latencies)
    p95_idx = max(0, math.ceil(0.95 * len(sorted_lat)) - 1) if sorted_lat else 0

    total_answered = abs_total_elig - abs_abstained
    total_should_abstain = sum(
        1 for c in cases if c["expected"].get("expected_decision") is not None and c["expected"].get("expected_abstain")
    )

    per_category_summary = {
        k: {
            "passed": v["passed"],
            "total": v["total"],
            "accuracy": round(v["passed"] / v["total"], 4) if v["total"] else None,
        }
        for k, v in per_category.items()
    }

    return {
        "method": method_name,
        "authoritative_retrieval_accuracy": _metric_entry(
            num=auth_num,
            den=auth_den,
            val=(auth_num / auth_den) if auth_den else None,
            scope="Cases specifying retrieval_query and expected_authoritative_values",
            applicable=auth_den > 0,
            higher_is_better=True,
        ),
        "stale_memory_retrieval_rate": _metric_entry(
            num=stale_num,
            den=stale_den,
            val=(stale_num / stale_den) if stale_den else None,
            scope="Cases with superseded, wrong-context, delayed, or rejected stale candidate values",
            applicable=stale_den > 0,
            higher_is_better=False,
        ),
        "conflict_detection": {
            "applicable": cd_applicable,
            "higher_is_better": True,
            "scope": "Cases with binary conflict/non-conflict ground truth (excludes abstentions with conflict=null)",
            "sample_count": cd_tp + cd_fp + cd_fn + cd_tn,
            "precision": round(cd_p, 4) if cd_applicable else None,
            "recall": round(cd_r, 4) if cd_applicable else None,
            "f1": round(cd_f1, 4) if cd_applicable else None,
            "confusion_matrix": (
                {"tp": cd_tp, "fp": cd_fp, "fn": cd_fn, "tn": cd_tn}
                if cd_applicable
                else None
            ),
            "note": None if cd_applicable else "Append-only retrieval baseline does not perform conflict detection.",
        },
        "reconciliation_decision_accuracy": _metric_entry(
            num=dec_num if supports_decisions else None,
            den=dec_den if supports_decisions else None,
            val=(dec_num / dec_den) if (supports_decisions and dec_den) else None,
            scope="Cases defining an expected_decision label",
            applicable=supports_decisions and dec_den > 0,
            higher_is_better=True,
            note=None if supports_decisions else "Not supported by append-only retrieval baseline.",
        ),
        "temporal_retrieval_accuracy": _metric_entry(
            num=temp_num if supports_temporal else None,
            den=temp_den if supports_temporal else None,
            val=(temp_num / temp_den) if (supports_temporal and temp_den) else None,
            scope="Temporal replacement and delayed historical valid_at queries",
            applicable=supports_temporal and temp_den > 0,
            higher_is_better=True,
            note=None if supports_temporal else "Not supported by baseline without bitemporal interval indexing.",
        ),
        "context_isolation_accuracy": _metric_entry(
            num=ctx_num,
            den=ctx_den,
            val=(ctx_num / ctx_den) if ctx_den else None,
            scope="Multi-context coexistence queries verifying target context returns without cross-context bleed",
            applicable=ctx_den > 0,
            higher_is_better=True,
        ),
        "dependency_impact": {
            "applicable": supports_impact and imp_cases > 0,
            "higher_is_better": True,
            "scope": "Dependency chain propagation & unrelated isolation ground-truth entity sets",
            "sample_count": imp_cases,
            "precision": round(imp_p, 4) if supports_impact else None,
            "recall": round(imp_r, 4) if supports_impact else None,
            "f1": round(imp_f1, 4) if supports_impact else None,
            "tp": imp_tp if supports_impact else None,
            "fp": imp_fp if supports_impact else None,
            "fn": imp_fn if supports_impact else None,
            "direct_correctness": round(dir_ok / dir_den, 4) if (supports_impact and dir_den) else None,
            "transitive_correctness": round(trans_ok / trans_den, 4) if (supports_impact and trans_den) else None,
            "note": None if supports_impact else "Baselines do not model dependency edges or impact propagation.",
        },
        "false_acceptance_rate": _metric_entry(
            num=false_acc_num if supports_decisions or any(o.admitted_unsupported is not None for o in observations) else None,
            den=false_acc_den if false_acc_den > 0 else None,
            val=(false_acc_num / false_acc_den) if false_acc_den else None,
            scope="Unsupported, low-trust, missing-context, and poisoning claims incorrectly admitted",
            applicable=false_acc_den > 0,
            higher_is_better=False,
        ),
        "abstention": {
            "applicable": supports_abstention and abs_total_elig > 0,
            "scope": "All reconciliation cases; abstained cases counted honestly (never omitted or auto-passed)",
            "eligible_count": abs_total_elig,
            "abstained_count": abs_abstained,
            "abstention_rate": round(abs_abstained / abs_total_elig, 4) if (supports_abstention and abs_total_elig) else None,
            "coverage": round(total_answered / abs_total_elig, 4) if (supports_abstention and abs_total_elig) else None,
            "accuracy_on_answered": round(abs_answered_correct / total_answered, 4) if (supports_abstention and total_answered) else None,
            "appropriate_abstention_accuracy": (
                round(abs_appropriate_correct / total_should_abstain, 4)
                if (supports_abstention and total_should_abstain)
                else None
            ),
        },
        "latency_ms": {
            "cold_start_init_ms": round(cold_start_ms, 2) if cold_start_ms is not None else None,
            "warm_mean_ms": round(statistics.mean(latencies), 2) if latencies else None,
            "warm_median_ms": round(statistics.median(latencies), 2) if latencies else None,
            "warm_p95_ms": round(sorted_lat[p95_idx], 2) if sorted_lat else None,
            "total_execution_ms": round(sum(latencies), 2),
        },
        "per_category": per_category_summary,
        "case_outcomes": case_outcomes,
    }
