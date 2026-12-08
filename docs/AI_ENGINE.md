# MemoryMesh AI Engine (Phase 2)

**Problem ID:** `SNH-AI-03` — Conflict-Aware Long-Term AI Memory

> **Important Epistemic Boundary:** NLI classification scores and embedding cosine similarity measure linguistic inference and semantic proximity, **not calibrated probabilities of factual truth**. Phase 2 identifies potential relationships (`potential_conflict`, `potential_duplicate`, `potential_temporal_update`, etc.) without mutating memory lifecycle state or executing reconciliation.

---

## 1. Local AI Models, Revisions & Licenses

| Role | Model Identifier | Pinned Revision | License | Dimension / Labels |
| :--- | :--- | :--- | :--- | :--- |
| **Semantic Embeddings** | `sentence-transformers/all-MiniLM-L6-v2` | `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` | Apache-2.0 | 384-dim float32 (`normalize_embeddings=True`) |
| **Natural Language Inference** | `cross-encoder/nli-deberta-v3-small` | `fa2804872c3b4bd748f38c0185cc85775361e735` | MIT | `id2label`: `{0: contradiction, 1: entailment, 2: neutral}` |

- **Cache Location:** `backend/.model_cache` (~639.26 MB on disk; excluded via `.gitignore`).
- **Offline Runtime Safety:** `AI_OFFLINE_ONLY=true` by default; API requests load models with `local_files_only=True`, `trust_remote_code=False`, `use_safetensors=True`, `model.eval()`, and `torch.inference_mode()`. Models are never downloaded during ordinary API requests.
- **Process Concurrency & Async Safety:** Models load once per process under `threading.Lock` and execute inside an `anyio.CapacityLimiter` threadpool (`AI_INFERENCE_CONCURRENCY=2`) so the FastAPI event loop remains responsive.

---

## 2. Preparation & Backfill Commands

```powershell
cd d:\MemoryMesh\backend

# 1. Download, cache, and verify both models + offline reload
.\.venv\Scripts\python.exe -m scripts.prepare_models

# 2. Apply Phase 2 migration (memory_embeddings, claim_analyses, analysis_candidate_comparisons)
.\.venv\Scripts\python.exe -m alembic upgrade head

# 3. Idempotently backfill embeddings for existing stored claims
.\.venv\Scripts\python.exe -m scripts.backfill_embeddings

# 4. Run reproducible 36-pair NLI + MemoryMesh evaluation
.\.venv\Scripts\python.exe -m scripts.evaluate_phase2
```

---

## 3. Embedding Representation & Candidate Retrieval

- **Canonical Input:** Embeddings encode `"{entity_name} ({entity_type}) | {normalized_predicate}: {statement} | value={canonical_json_value}"` rather than arbitrary source instructions or environmental context, keeping cross-context claims discoverable.
- **Storage & Staleness:** Stored in `memory_embeddings` as raw `float32` bytes (`vector_dim * 4` bytes) keyed by `(memory_id, model_id, model_revision)` alongside `input_content_hash` (SHA-256). Stale or mismatched-revision vectors are regenerated automatically.
- **Cosine Similarity:** `similarity(A, B) = dot(A, B) / (norm(A) * norm(B))`.
- **Hybrid Candidate Retrieval:**
  - Always includes exact `(entity_id, normalized_predicate)` matches even when embedding similarity falls below `AI_SEMANTIC_THRESHOLD` (`0.45`).
  - Also includes candidates with cosine similarity `>= 0.45` (bounded to `AI_MAX_CANDIDATES=10`).
  - Never merges distinct entities automatically.
  - Emits selection reasons (`exact_entity_predicate_match`, `semantic_similarity`, `historical_related_claim`, `different_context`, `potential_duplicate`) and ranks deterministically.

---

## 4. Multi-Channel Analysis Signals

1. **Bidirectional NLI (`nli_service.py`):** Evaluates both `existing -> incoming` (forward) and `incoming -> existing` (reverse). `mutual_entailment` requires **both** directions to predict `entailment`. Oversized inputs exceeding `AI_MAX_INPUT_CHARS` (`2000`) or tokenizer `model_max_length` are explicitly flagged (`truncated=true`, `truncation_detail`).
2. **Context Comparison (`context_service.py`):** Distinguishes `same_context`, `different_context` (conflicting values on shared keys like `production` vs `testing`), `partially_overlapping`, and `unknown_context` (missing context is never treated as proof of conflict).
3. **Temporal Comparison (`temporal_service.py`):** Compares half-open `[valid_from, valid_to)` intervals as `overlapping`, `non_overlapping`, `adjacent`, `open_ended_proposed_transition` (candidate `valid_to=None` and incoming starts strictly later), or `ambiguous`. Does **not** mutate `valid_to` or `recorded_to`.
4. **Structured Comparison (`structured_service.py`):** Compares canonical JSON values under a documented predicate cardinality policy (`SINGLE_VALUED_PREDICATES`, `MULTI_VALUED_PREDICATES`, or `unknown` -> `ambiguous`). Preserves both NLI and structured outputs independently, surfacing `model_disagreement` if they diverge.

---

## 5. Evaluation Methodology & Observed Results

Evaluated on 36 independently authored synthetic sentence pairs (`NLI-01`..`NLI-36`) plus 6 MemoryMesh multi-channel scenarios (`MM-01`..`MM-06`), written to git-ignored `backend/data/phase2_eval_results.json` when running `python -m scripts.evaluate_phase2`:

- **Pure NLI Accuracy (`nli-deberta-v3-small`, CPU):** `88.89%` (`32/36`), average latency `135.51 ms/pair`
  - `entailment`: `P=1.000`, `R=1.000`, `F1=1.000` (`n=6`)
  - `contradiction`: `P=0.800`, `R=1.000`, `F1=0.889` (`n=16`)
  - `neutral`: `P=1.000`, `R=0.714`, `F1=0.833` (`n=14`)
  - Confusion Matrix (`[entailment, contradiction, neutral]`): `[[6, 0, 0], [0, 16, 0], [0, 4, 10]]`
  - **Observed NLI Failure Cases (4):**
    - `NLI-26` (unrelated neutral): predicted `contradiction` (`0.9834`)
    - `NLI-29` (distinct entities: Virginia primary vs Ireland analytics): predicted `contradiction` (`0.9991`)
    - `NLI-32` & `NLI-33` (historical updates with explicit dates): predicted `contradiction` (`0.9992`, `0.9913`)
- **MemoryMesh Context-Aware Analysis:** `100%` (`6/6`), average embedding latency `32.26 ms` — entity isolation, context comparison, and temporal interval analysis resolved the distinct-entity, distinct-environment, and historical-transition cases that pure NLI misclassified.
- **Phase 6 Held-Out System Benchmarks (`n = 58`):** Full MemoryMesh achieved `98.28%` authoritative retrieval accuracy (`57/58`), `0.00%` stale retrieval rate (`0/33`), and `1.000` conflict detection F1 — outperforming `semantic_only` (`53.45%`), `recency_weighted` (`43.10%`), and naive `nli_conflict` (`39.66%`). See [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md) for ablations and honest failure analysis.

---

## 6. Phase 3 Reconciliation Consumer

Phase 3 reads `ClaimAnalysis` and `AnalysisCandidateComparison` records, verifies freshness via `state_fingerprint` and `analysis_config_version`, combines Phase 2 signals with `Source.trust_weight` provenance and predicate cardinality (`reconciliation/policy.py`), and executes bitemporal transitions (`supersedes`, `contradicts`, `duplicates`, `supports`). See [RECONCILIATION_ENGINE.md](RECONCILIATION_ENGINE.md).
