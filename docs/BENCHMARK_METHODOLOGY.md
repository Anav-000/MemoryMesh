# MemoryMesh Benchmark Methodology

**Dataset Version:** `1.0.0` (`backend/benchmarks/dataset_v1.json`) · **Phase:** 6 (`v0.6.0`)

---

## 1. Synthetic Evaluation Dataset & Ground-Truth Discipline

- **Total Cases:** **76 synthetic cases** partitioned cleanly before evaluation into:
  - **Development / Calibration Split (`split="dev"`):** **18 cases** used solely for calibrating Baseline B's recency-weighting hyperparameter `alpha` and verifying pipeline mechanics.
  - **Held-Out Evaluation Split (`split="held_out"`):** **58 cases** whose ground-truth labels were frozen inside `dataset_v1.json` prior to benchmark execution.
- **Four Synthetic Domains:** Software infrastructure, enterprise project policies, product documentation, and operational knowledge (explicitly avoiding reuse of the `Server A` Python-version walkthrough example).
- **Fourteen Categories:**
  1. `semantic_duplicate_paraphrase`
  2. `direct_contradiction`
  3. `temporal_replacement`
  4. `delayed_historical`
  5. `different_entities`
  6. `different_contexts`
  7. `low_trust_contradiction`
  8. `equally_credible_conflict`
  9. `structured_object_enrichment`
  10. `multi_valued_coexistence`
  11. `ambiguous_missing_context`
  12. `dependency_impact_chain`
  13. `unrelated_dependency_isolation`
  14. `memory_poisoning_attempt`
- **Ground-Truth Authorship:** Every expected outcome (`expected_decision`, `expected_authoritative_values`, `expected_stale_values`, `expected_disputed_count`, `expected_temporal_values`, `expected_impact_entities`, `expected_direct_impact_entities`, `expected_transitive_impact_entities`, `expected_conflict_detected`, `expected_abstain`) was authored directly from specifications independently of MemoryMesh execution outputs.
- **Synthetic Limitation:** All 76 cases are synthetic, benchmark-authored structured claims with canonical entity/predicate metadata; generalization to unconstrained natural-language agent dialogues is not claimed.

---

## 2. Fair Baseline Definitions

All baselines reuse MemoryMesh's exact local `sentence-transformers/all-MiniLM-L6-v2` embeddings and (for Baseline C) `cross-encoder/nli-deberta-v3-small` NLI model inside isolated state with identical inputs:

1. **Baseline A — Conventional Semantic Vector Retrieval (`semantic_only`)**:
   - Append-only store admitting every claim unconditionally.
   - Retrieval applies entity metadata scoping when supplied, ranks deterministically by cosine similarity with tie-breaking `(-cos_sim, -seq_idx, entry_id)`, and returns top-`k` matches.
   - Unsupported metrics (`reconciliation_decision`, `conflict_detection`, `bitemporal_known_at`, `dependency_impact`) are reported honestly as `N/A` rather than penalized as zero.
2. **Baseline B — Recency-Weighted Semantic Retrieval (`recency_weighted`)**:
   - Append-only store using `score = alpha * norm_cos_sim + (1 - alpha) * norm_recency`, where `norm_recency` min-max normalizes `valid_from` over the case pool and `norm_cos_sim = (cos + 1) / 2`.
   - `alpha` is calibrated strictly on the **18-case `dev` split** (`{0.30, 0.50, 0.65, 0.80}`) and never tuned against `held_out`.
3. **Baseline C — Entity-Scoped NLI Conflict Handler (`nli_conflict`)**:
   - Uses MiniLM retrieval + bidirectional DeBERTa NLI scoped by normalized entity name.
   - Resolves NLI contradictions via recency replacement (`valid_from > cand.valid_from -> replace`) or simultaneous `dispute`, merges mutual entailment (`merge`), and admits neutral pairs (`coexist` / `admit`), without context compatibility, source trust ceilings, unknown-cardinality abstention, `known_at` versioning, or dependency graph propagation.
4. **MemoryMesh (Full Phase 1–6 Pipeline)**:
   - Runs real production `ingest_memory_claim`, `analyze_memory_claim_sync`, `preview_reconciliation_decision`, `apply_reconciliation_decision`, `register_dependency`, `retrieve_context_aware_memories`, and `query_temporal_memories` inside fresh isolated temporary SQLite databases.

---

## 3. Metric Definitions & Denominators

Every reported number records `{ numerator, denominator, sample_count, scope, applicable, higher_is_better }`:

- **Authoritative Retrieval Accuracy** (`Higher is better`): `correct_authoritative_retrievals / eligible_retrieval_queries`.
- **Stale Memory Retrieval Rate** (`Lower is better`): `queries_returning_stale_values / eligible_stale_risk_queries`.
- **Conflict Detection Precision / Recall / F1** (`Higher is better`): binary confusion matrix (`TP, FP, FN, TN`) over cases with binary conflict labels (`expected_conflict_detected in {True, False}`).
- **Reconciliation Decision Accuracy** (`Higher is better`): `exact_decision_matches / cases_with_expected_decision`.
- **Temporal Retrieval Accuracy** (`Higher is better`): `correct_historical_valid_at_queries / eligible_temporal_queries`.
- **Context Isolation Accuracy** (`Higher is better`): `isolated_context_queries / context_partitioned_queries`.
- **Dependency Impact Precision / Recall / F1** (`Higher is better`): entity-set overlap (`TP, FP, FN`) plus exact direct and transitive impact set match rates.
- **False Acceptance Rate** (`Lower is better`): `unsupported_or_poisoned_claims_admitted / total_unsupported_or_poisoned_cases`.
- **Abstention Quality**: reports `abstention_rate`, `coverage`, `accuracy_on_answered`, and `appropriate_abstention_accuracy` without omitting abstained cases.
- **Latency (`ms`, Lower is better)**: cold-start model loading timed separately from warm per-case `mean`, `median`, and `p95`.

---

## 4. Reproducibility Command

```powershell
cd d:\MemoryMesh\backend
.\.venv\Scripts\python.exe -m scripts.run_benchmarks --split held_out
```

Completed run artifacts are saved to `backend/benchmarks/results/latest.json` and `backend/benchmarks/results/<run_id>.json`.
