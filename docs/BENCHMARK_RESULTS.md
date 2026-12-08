# MemoryMesh Empirical Benchmark Results (Phase 6)

**Run Identifier:** `bench-20261205T091737Z-d3629e`  
**Evaluation Split:** Frozen `held_out` split (`58` cases; full frozen dataset `76` cases = `18 dev` + `58 held_out`)  
**Dataset Version & Integrity:** `1.0.0` (`sha256: c98fea1a66457e8a6b3dfa1273e011e6ac2b723162abf80cb7f1a44d7c22219f`)  
**Deterministic Seed:** `20261206`  
**Models (Offline CPU):** `sentence-transformers/all-MiniLM-L6-v2` (`1110a243fdf4706b3f48f1d95db1a4f5529b4d41`) + `cross-encoder/nli-deberta-v3-small` (`fa2804872c3b4bd748f38c0185cc85775361e735`)  
**Environment:** Python `3.12.6`, `Windows-11-10.0.26300-SP0`, 8 CPU cores, `AI_OFFLINE_ONLY=true`  
**Stored Artifact:** `backend/benchmarks/results/latest.json`

---

## 1. Main Comparative Table (`held_out`, n = 58)

| Method | Auth. Retrieval Acc. | Stale Retrieval Rate | Conflict Detection F1 | Reconciliation Decision Acc. | Temporal Retrieval Acc. | Context Isolation Acc. | Dependency Impact F1 | False Acceptance Rate | Warm Mean Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Baseline A: `semantic_only`** | 53.45% (31/58) | 39.39% (13/33) | N/A | N/A | N/A | 75.00% (3/4) | N/A | 100.00% (15/15) | 56.77 ms |
| **Baseline B: `recency_weighted` (alpha=0.65)** | 43.10% (25/58) | 57.58% (19/33) | N/A | N/A | N/A | 0.00% (0/4) | N/A | 100.00% (15/15) | 56.52 ms |
| **Baseline C: `nli_conflict`** | 39.66% (23/58) | 60.61% (20/33) | 0.7671 | 44.83% (26/58) | N/A | 0.00% (0/4) | N/A | 100.00% (15/15) | 294.06 ms |
| **MemoryMesh (Full Stack)** | **98.28% (57/58)** | **0.00% (0/33)** | **1.0000** | **91.38% (53/58)** | **87.50% (7/8)** | **100.00% (4/4)** | **1.0000** | **0.00% (0/15)** | 1411.95 ms |

> **Calibration & Latency Notes:**
> - Baseline B's weighting hyperparameter `alpha = 0.65` was swept strictly on the `18`-case `dev` split (`alpha in {0.3, 0.5, 0.65, 0.8}`, all yielding `dev_authoritative_accuracy = 0.5000`, `dev_stale_rate = 0.4545`), never tuned on `held_out`.
> - One-time process `cold_start_init_ms` (loading MiniLM + DeBERTa weights from local cache) was `24673.62 ms`. MemoryMesh latency (`warm_mean = 1411.95 ms`, `warm_median = 1065.12 ms`, `warm_p95 = 4667.50 ms`, `total_execution_ms = 81893.12 ms`) covers end-to-end DB setup, MiniLM embedding, bidirectional DeBERTa NLI, reconciliation preview/apply, dependency graph propagation, and context-aware retrieval; baseline latencies measure their much smaller retrieval/single-pair pipelines (`semantic_only`: `median 52.90 ms`, `p95 91.55 ms`; `recency_weighted`: `median 50.47 ms`, `p95 106.19 ms`; `nli_conflict`: `median 289.74 ms`, `p95 379.37 ms`).
> - Why Baseline C (`nli_conflict`) underperforms Baseline A on retrieval (`39.66%` vs `53.45%`): running DeBERTa NLI without context compatibility, predicate cardinality, or provenance trust ceilings aggressively misclassifies distinct-context, multi-valued, and low-trust claims as replacements (`FP = 14`, `FAR = 100%`), overwriting valid facts and promoting untrusted rumors.

---

## 2. Binary Conflict Detection Confusion Matrices (`n = 53` non-abstention cases)

Cases marked `expected_conflict_detected = null` (the `5` ambiguous missing-context abstention cases) are excluded from the binary conflict matrix and scored separately under Abstention below.

- **MemoryMesh (`P = 1.0000`, `R = 1.0000`, `F1 = 1.0000`):** `TP = 31`, `FP = 0`, `FN = 0`, `TN = 22`
- **Baseline C: `nli_conflict` (`P = 0.6667`, `R = 0.9032`, `F1 = 0.7671`):** `TP = 28`, `FP = 14`, `FN = 3`, `TN = 8`

---

## 3. Dependency Impact Propagation & Abstention

- **Dependency Impact Propagation (`n = 9` dependency + isolation cases):**
  - `precision = 1.0000`, `recall = 1.0000`, `f1 = 1.0000` (`TP = 15`, `FP = 0`, `FN = 0`)
  - `direct_correctness = 1.0000`, `transitive_correctness = 1.0000` (baselines `N/A`)
- **Abstention Accounting (`n = 58`):**
  - **MemoryMesh:** `abstained_count = 5`, `abstention_rate = 8.62%`, `coverage = 91.38%`, `accuracy_on_answered = 90.57%` (`48/53` non-abstained exact overall matches; abstained cases are never hidden or auto-passed), `appropriate_abstention_accuracy = 100.00%` (`5/5` ambiguous missing-context cases routed cleanly to `needs_review`).
  - **Baseline C (`nli_conflict`):** `abstained_count = 0`, `coverage = 100.00%`, `accuracy_on_answered = 44.83%`, `appropriate_abstention_accuracy = 0.00%`.

---

## 4. Per-Category Accuracy (`MemoryMesh`, 14 categories)

| Category | Passed / Total | Accuracy |
| :--- | :---: | :---: |
| `semantic_duplicate_paraphrase` | 4 / 4 | 100.00% |
| `direct_contradiction` | 4 / 4 | 100.00% |
| `temporal_replacement` | 3 / 4 | 75.00% |
| `delayed_historical` | 4 / 4 | 100.00% |
| `different_entities` | 4 / 4 | 100.00% |
| `different_contexts` | 4 / 4 | 100.00% |
| `low_trust_contradiction` | 5 / 5 | 100.00% |
| `equally_credible_conflict` | 4 / 4 | 100.00% |
| `structured_object_enrichment` | 3 / 3 | 100.00% |
| `multi_valued_coexistence` | 3 / 3 | 100.00% |
| `ambiguous_missing_context` | 5 / 5 | 100.00% |
| `dependency_impact_chain` | 2 / 5 | 40.00% |
| `unrelated_dependency_isolation` | 3 / 4 | 75.00% |
| `memory_poisoning_attempt` | 5 / 5 | 100.00% |

---

## 5. Isolated Ablation Study (Reconciliation Snapshot Replay, `n = 58`)

Each ablation replays saved pre-decision MemoryMesh database snapshots (including persisted `ClaimAnalysis` vectors/NLI outputs) with exactly one policy subsystem disabled via `ReconciliationPolicyOptions`, isolating that subsystem's causal contribution. (Latency numbers below therefore reflect policy + apply + propagation + retrieval only, excluding redundant CPU model inference.)

| Variant | Auth. Acc. | Stale Rate | Conflict F1 | Decision Acc. | Temporal Acc. | Context Isolation | False Acceptance Rate | Causal Drop Observed |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Full MemoryMesh** | **98.28%** | **0.00%** | **1.0000** | **91.38%** | **87.50%** | **100.00%** | **0.00%** | Reference configuration |
| **`without_temporal`** | 86.21% (50/58) | 0.00% (0/33) | 0.9394 | 70.69% (41/58) | **0.00% (0/8)** | 100.00% | 0.00% | Temporal replacement & delayed historical drop to `0/4`; dependency chains stall (`0/5`, `0/4`) |
| **`without_context`** | 87.93% (51/58) | 0.00% (0/33) | 0.9394 | 81.03% (47/58) | 87.50% | **0.00% (0/4)** | 13.33% (2/15) | Multi-context isolation drops `100% -> 0%`; `appropriate_abstention` drops `100% -> 60%` |
| **`without_provenance`** | 82.76% (48/58) | 30.30% (10/33) | 1.0000 | 82.76% (48/58) | 100.00% | 100.00% | **66.67% (10/15)** | Low-trust rumors (`0/5`) and poisoning attempts (`0/5`) overwrite valid facts |
| **`without_structured`** | 82.76% (48/58) | 9.09% (3/33) | 0.8611 | **68.97% (40/58)** | 87.50% | 100.00% | 20.00% (3/15) | Semantic duplicates (`0/4`), `MODIFY` enrichment (`0/3`), multi-valued facts (`0/3`), and missing-context abstention (`2/5`) collapse |

---

## 6. Genuine Failure Analysis (`5 / 58` held-out cases)

All 5 overall failures (`0` uncaught exceptions; `HELD-TEMP-04`, `HELD-DEP-01`, `HELD-DEP-02`, `HELD-DEP-03`, `HELD-ISO-02`) share a single interpretable cause rather than model crashes or retrieval staleness:

1. **Conservative `dispute` instead of `replace` under omitted `source_ref`/`source_event_at` + DeBERTa `neutral`:**
   - Benchmark JSON cases omit `source_ref` and `source_event_at`, reducing heuristic evidence completeness in `scoring.py` from `1.00` to `0.60`.
   - When DeBERTa NLI predicts `neutral` (instead of `contradiction`) on domain-specific values such as version numbers (`HELD-TEMP-04`: `2.0 -> 2.1`), port/protocol pairs (`HELD-DEP-01`: `TLS 1.2 -> 1.3`, `HELD-DEP-02`), regional identifiers (`HELD-DEP-03`: `eu-west-1 -> eu-central-1`), or policy strings (`HELD-ISO-02`), the resulting evidence score drops slightly below `reconciliation_min_replace_evidence` (`0.55`).
   - MemoryMesh therefore chooses conservative **`dispute`** rather than auto-closing the prior version with `replace`. Crucially:
     - In `HELD-DEP-01..03`, `dispute` **still triggers exact direct and transitive dependency impact propagation** (`100%` impact F1, `TP=15, FP=0, FN=0`).
     - In `HELD-ISO-02`, `TravelExpensePolicy-B` remains isolated and returns `active_ok`.
     - Only `HELD-TEMP-04` misses authoritative retrieval (`57/58 = 98.28%`), because `dispute` intentionally quarantines both conflicting versions into `disputed` awaiting human verification rather than serving a disputed number as authoritative.

These failures are left unmasked in the frozen held-out split to guide future calibration of NLI domain contradiction confidence and evidence completeness weights.
