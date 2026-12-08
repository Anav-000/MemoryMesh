# MemoryMesh User Guide

**Version:** `v1.0.0` · **Tagline:** *Memory that evolves. Intelligence that knows what is still true.*

---

## 1. Console Modules Overview

1. **Overview (`overview`)**: Live system liveness & SQLite readiness, local AI model readiness (`all-MiniLM-L6-v2` + `nli-deberta-v3-small`), persisted metrics clearly distinguishing **Logical Memory Facts** (unique `version_group_id`) from **Stored Version Records**, open lifecycle distribution, recent reconciliation decisions, latest impact reports, recent audit activity, and detailed **Memory Inventory & Provenance** inspector.
2. **Conflict Arena (`conflict-arena`)**: Interactive workbench for evaluating incoming claims against existing memories. Supports **Guided Scenario Mode** (9 isolated synthetic scenarios `A_replace` through `I_dependency_cascade`), **Custom Claim Mode**, an optional bounded **Assisted Domain Sentence Parser**, and an integrated **9-Step Judging Walkthrough**.
3. **Memory Graph (`memory-graph`)**: Interactive React Flow topology showing `memory`, `source`, `entity`, `depends_on`, `supersedes`, `contradicts`, `supports`, and derived provenance edges.
4. **Time Machine (`time-machine`)**: Bi-temporal query console separating **`valid_at`** (when a fact held in the real world) from **`known_at`** (when MemoryMesh recorded it), with chronological **Version Lineage** timelines and **Compare two `known_at` snapshots** side-by-side mode.
5. **Impact Analysis (`impact-analysis`)**: Direct and transitive dependency propagation inspection, highlighted dependency subgraphs, dependency registration (`A depends_on B`), and audited `needs_review` resolution (`confirmed_still_valid`, `resolved_by_reconciliation`, `retracted_historical`).
6. **Audit Logs (`audit-logs`)**: Paginated application-level append-only audit trail filterable by `event_type`, `memory_id`, and `request_id`.
7. **Benchmarks (`benchmarks`)**: Empirical **Benchmark Laboratory** visualizing persisted reproducible runs comparing `semantic_only`, `recency_weighted`, and `nli_conflict` baselines against MemoryMesh, confusion matrices, isolated 4-way policy ablations, failure taxonomy, and filterable per-case results.

---

## 2. Understanding Confidence, Evidence & Assisted Parsing

- **Heuristic Evidence Score vs. Factual Truth:** The `evidence_score` displayed during reconciliation combines source trust weight, distinct supporting sources, evidence completeness, context compatibility, temporal specificity, AI-structured agreement, and contradiction penalties. It is a transparent policy heuristic ranking score — **never** a calibrated probability of factual truth.
- **NLI & Cosine Similarity:** Semantic cosine similarity (`all-MiniLM-L6-v2`) measures topic closeness, whereas bidirectional DeBERTa NLI (`nli-deberta-v3-small`) classifies textual contradiction, entailment, or neutrality. Both are surfaced separately alongside structured predicate and context checks.
- **Assisted Domain Sentence Parser Limits:** The optional sentence extractor in Conflict Arena is a bounded regex/pattern helper (`structuredParser.ts`), **not an LLM**. It never invents missing contexts, sources, or timestamps; always inspect and verify extracted fields before ingesting.
- **Audit Log Semantics:** Audit records are application-level append-only SQLite rows intended for traceability and debugging, rather than cryptographically signed WORM storage.

---

## 3. Common Troubleshooting & Safeguards

- **HTTP 409 Stale Preview (`stale_reconciliation_preview`):** If underlying memories change between preview and application, MemoryMesh rejects applying the stale preview and offers a one-click **Re-analyze & Refresh Preview** action.
- **Local AI Models Unavailable (`ai_model_unavailable`):** Ingested claims remain safely saved as `pending` with zero fabricated scores until local cached models are available.
