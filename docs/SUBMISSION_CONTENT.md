# MemoryMesh — Hackathon Submission Content

**Notice:** Replace `<USER_GITHUB_REPO_URL>` and `<USER_DEMO_VIDEO_URL>` with actual published links after repository upload and demo recording. Do not claim any live hosted public deployment exists; MemoryMesh is demonstrated locally (`127.0.0.1`).

---

## A. Project Title
MemoryMesh — Conflict-Aware Long-Term AI Memory

## B. One-Line Description
Memory that evolves. Intelligence that knows what is still true.

## C. Short Project Description (~100 Words)
Conventional AI memory stores append embeddings indiscriminately and rank answers by semantic similarity or recency, leaving agents vulnerable to contradictory updates, stale policies, context bleed, and unverified prompt-poisoning claims. **MemoryMesh** is a local-first, conflict-aware long-term AI memory infrastructure built with FastAPI, SQLite, local MiniLM embeddings, DeBERTa NLI, and NetworkX. Before mutating memory state, MemoryMesh evaluates directional NLI entailment/contradiction, structured predicate cardinality, context compatibility, bitemporal valid-time intervals, and source trust weights to classify claims into `admit`, `replace`, `modify`, `coexist`, `merge`, `dispute`, `reject`, or `needs_review`, while propagating dependency impact to downstream memories.

## D. Detailed Project Description (~250 Words)
Long-term AI memory systems typically treat knowledge as static text chunks inside a vector database. When facts change over time—such as runtime upgrades, policy revisions, or conflicting reports from uneven sources—semantic search retrieves superseded chunks alongside current truth, while naive recency rules let low-trust claims overwrite authoritative records and corrupt cross-environment facts.

**MemoryMesh** replaces append-only vector storage with an auditable reconciliation, bitemporal lineage, and dependency-graph engine designed for **`SNH-AI-03`**. Every claim ingests into SQLite as `pending` with SHA-256-hashed verbatim `Evidence` and immutable `Source` provenance. A non-mutating analysis stage combines local `sentence-transformers/all-MiniLM-L6-v2` embeddings, bidirectional `cross-encoder/nli-deberta-v3-small` classification, key-sorted context comparison, half-open `[valid_from, valid_to)` interval checks, and predicate cardinality inspection.

Using transparent policy precedence and state-fingerprinted preview/apply transactions (`HTTP 409` protection against stale previews), MemoryMesh selects among eight reconciliation outcomes: `admit`, `replace`, `modify`, `coexist`, `merge`, `dispute`, `reject`, or conservative abstention (`needs_review`). Its **Bitemporal Time Machine** separates real-world `valid_at` from transaction-time `known_at`, while a NetworkX dependency engine flags direct and transitive downstream memories (`ImpactReport`) for audited human revalidation.

Evaluated across `58` held-out synthetic multi-domain cases (`76` total dataset cases), MemoryMesh achieved **`98.28%` (`57/58`) authoritative retrieval accuracy** and **`0.00%` stale retrieval**, outperforming semantic-only retrieval (`53.45%`, `31/58`) and entity-scoped NLI (`39.66%`, `23/58`).

## E. Problem Being Solved
AI agents and knowledge assistants rely on long-term memory across sessions, yet generic RAG/vector stores fail at five foundational memory operations:
1. Distinguishing evolving updates from persistent contradictions.
2. Preserving context boundaries (e.g., `staging` vs. `production`).
3. Preventing untrusted rumors or poisoning text from overwriting verified telemetry simply because they arrive later.
4. Answering point-in-time historical audits ("what was true on date T vs. what did the system know before audit time K?").
5. Detecting when an upstream change invalidates downstream dependent runbooks or policies.

## F. Proposed Solution
MemoryMesh introduces a **predictable, inspectable reconciliation lifecycle** backed by local transformer inference (`MiniLM` + `DeBERTa NLI`), bitemporal SQLite versioning (`recorded_from`/`recorded_to` + `valid_from`/`valid_to`), source-trust gating, and NetworkX dependency impact propagation—all surfaced through a React interactive console (**Overview**, **Conflict Arena**, **Memory Graph**, **Time Machine**, **Impact Analysis**, **Benchmark Laboratory**, and **Audit Logs**).

## G. Innovation and Differentiation
- **8-Way Evidence-Aware Reconciliation (No Blind Recency):** Weighs source trust ceilings, distinct supporting sources, directional NLI, structured rules, and context boundaries; abstains (`needs_review`) on ambiguous missing context (`100%` appropriate abstention on `5/5` held-out missing-context cases).
- **Non-Destructive Bitemporal Time Machine:** Side-by-side comparison of two `known_at` system knowledge snapshots at a chosen `valid_at` date.
- **Direct & Transitive Impact Propagation:** Automatically flags downstream dependent facts (`needs_review`) via `ImpactReport` while preserving historical reads until revalidated across all open reports.
- **Honest Local Benchmarking & Ablations:** Built-in Benchmark Laboratory showing baselines, confusion matrices, 4-way component ablations, and transparent failure cases.

## H. Technical Architecture
- **API & Ingestion (`FastAPI`, `Pydantic v2`, `Idempotency-Key`):** Validates payload bounds (`extra="forbid"`), writes immutable `Evidence`, `MemoryFact` (`pending`), `AuditEvent`, and `IngestionRecord`.
- **Local AI Inference (`all-MiniLM-L6-v2`, `nli-deberta-v3-small`, CPU PyTorch):** Thread-locked model loading with `anyio.CapacityLimiter`, offline local cache mode (`AI_OFFLINE_ONLY=true`), and `float32` SQLite embedding storage.
- **Reconciliation & Graph (`SQLAlchemy 2.0`, `SQLite WAL`, `NetworkX`):** State-fingerprinted preview/apply, cycle-safe BFS impact propagation, and audited revalidation.
- **Interactive Console (`React 18`, `TypeScript`, `Vite`, `Tailwind CSS`, `@xyflow/react`):** Route-split frontend console bound locally to `127.0.0.1`.

## I. Technology Stack
Python `3.12`, FastAPI, Pydantic v2, SQLAlchemy `2.0`, SQLite, Alembic, PyTorch CPU, Sentence Transformers (`all-MiniLM-L6-v2`), Hugging Face Transformers (`cross-encoder/nli-deberta-v3-small`), NumPy, scikit-learn, NetworkX, pytest, React `18`, TypeScript, Vite, Tailwind CSS, `@xyflow/react`, Lucide React, ESLint, Vitest.

## J. Actual Benchmark Findings (`held_out`, n = 58 / 76 total cases)
- **MemoryMesh:** `98.28%` (`57/58`) authoritative retrieval accuracy, `0.00%` (`0/33`) stale retrieval, `91.38%` (`53/58`) reconciliation decision accuracy, `1.000` conflict detection F1 (`TP=31, FP=0, FN=0, TN=22` across `53` non-abstention cases), `87.50%` (`7/8`) temporal accuracy, `100.00%` (`4/4`) context isolation, `1.000` dependency impact F1 (`9` dependency/isolation cases), `0.00%` (`0/15`) false acceptance rate, `1411.95 ms` warm mean latency (`24.67 s` cold start).
- **Strongest Retrieval Baseline (`semantic_only`):** `53.45%` (`31/58`) authoritative accuracy (`27` errors vs. MemoryMesh's `1` error = `+44.83` percentage points / `96.30%` relative retrieval error reduction), `39.39%` stale rate.
- **Recency-Weighted (`alpha=0.65`) & Entity-NLI Baselines:** `43.10%` (`25/58`) and `39.66%` (`23/58`) retrieval accuracy respectively (`100%` false acceptance on unsupported/low-trust/poisoning claims).
- **4-Way Ablations:** Disabling temporal logic cuts temporal accuracy to `0%`; disabling context drops context isolation to `0%`; disabling provenance spikes false acceptance to `66.67%`; disabling structured comparison drops decision accuracy to `68.97%`.

## K. Real-World Use Cases
1. **Enterprise Agent & Runbook Memory:** Ensuring deployment bots, runbooks, and compliance sign-offs update cleanly across environments (`staging` vs. `production`) while flagging dependent documentation on upstream upgrades.
2. **Policy & Security Auditability:** Reconstructing exact historical beliefs (`valid_at` vs. `known_at`) for post-incident reviews and compliance audits.
3. **Untrusted Input Defense for Long-Term Assistants:** Quarantining low-trust or prompt-injection contradictions instead of polluting persistent memory.

## L. Future Improvements
- Calibration of NLI confidence and numeric/version-string normalizers to reduce conservative `dispute` classifications observed on `5/58` held-out cases (`HELD-TEMP-04`, `HELD-DEP-01..03`, `HELD-ISO-02`).
- LLM-backed structured claim extraction behind explicit human confirmation.
- Optional PostgreSQL storage backend, multi-user authentication/RBAC, and cryptographic audit log signing for multi-tenant deployments.

## M. Honest Current Limitations
- Local-first unauthenticated prototype (`127.0.0.1` only; unsuitable for open public exposure without auth/TLS).
- Evaluated on `76` synthetic benchmark-authored cases (`18 dev`, `58 held_out`) rather than live multi-thousand-turn user corpora.
- Heuristic `evidence_score` and NLI scores are policy/linguistic signals, not calibrated factual probabilities.
- Predicate cardinality rules depend on configured sets in `structured_service.py` (unconfigured predicates abstain conservatively via `needs_review`).
- Higher end-to-end warm latency (`1411.95 ms`) compared to simple vector similarity (`56.77 ms`) due to CPU DeBERTa NLI inference and transactional graph/DB checks.

## N. Author & Submission Links
- **Author:** Arnav Kumar
- **Problem Statement:** `SNH-AI-03` (SpectoV National Hackathon 2026)
- **GitHub Repository URL:** `<USER_GITHUB_REPO_URL>`
- **Demonstration Video URL:** `<USER_DEMO_VIDEO_URL>`
