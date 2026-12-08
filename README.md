# MemoryMesh — Conflict-Aware Long-Term AI Memory

> **MemoryMesh — Memory that evolves.** *"Intelligence that knows what is still true."*

![Version](https://img.shields.io/badge/Version-v1.0.0-0ea5e9?style=flat-square)
![Hackathon](https://img.shields.io/badge/SpectoV_National_Hackathon_2026-SNH--AI--03-10b981?style=flat-square)
![Python](https://img.shields.io/badge/Python-3.12+-3776ab?style=flat-square)
![Frontend](https://img.shields.io/badge/React_18-TypeScript-61dafb?style=flat-square)
![AI](https://img.shields.io/badge/AI_Inference-Local_CPU_HF-6366f1?style=flat-square)

**MemoryMesh** is a local-first, conflict-aware long-term AI memory infrastructure platform built for **SpectoV National Hackathon 2026 (`SNH-AI-03`)** by **Arnav Kumar**. Instead of appending vector chunks indiscriminately or letting newer claims overwrite established facts without verification, MemoryMesh analyzes every incoming claim across semantic similarity, bidirectional Natural Language Inference (NLI), context scoping, bitemporal valid-time intervals, structured predicate cardinality, and source provenance before committing deterministic versioned updates and downstream dependency reviews.

---

## Problem Statement

Conventional AI agent memory layers and RAG vector stores treat long-term memory as a flat append-only pool ranked by cosine similarity or recency:

- **Stale Leakage:** Superseded operational states (such as `Python 3.10` after an upgrade to `3.12`) remain active and pollute retrieval alongside current facts.
- **Blind Recency & Poisoning Exposure:** Low-trust chat rumors or prompt-injection payloads with newer timestamps silently overwrite authoritative telemetry or runbooks.
- **Context Bleed:** Distinct environments or scopes (such as `testing` vs. `production`) collide or leak across queries when claims are compared without structured context awareness.
- **Erased History:** Destructive in-place updates collapse *when a fact was valid in the real world* with *when the system learned it*, breaking auditability.
- **Silent Downstream Breakage:** Updating a foundational assumption (runtime version, primary cloud region, TLS standard) leaves dependent deployment policies, compatibility assessments, and runbooks silently stale.

---

## Proposed Solution

MemoryMesh inserts an explainable, evidence-aware analysis and reconciliation control plane between claim ingestion and authoritative memory retrieval:

1. Claims always ingest safely as `pending` (`confidence = None`), leaving existing knowledge untouched.
2. Local Hugging Face models and deterministic comparators evaluate semantic similarity, bidirectional entailment/contradiction, structured equality/merge compatibility, temporal relationships, and context isolation.
3. A state-fingerprinted `preview -> apply` transaction engine applies deterministic reconciliation decisions, maintains bitemporal `[valid_from, valid_to)` and `[recorded_from, recorded_to)` intervals, propagates review flags across `DEPENDS_ON` chains, and appends structured application audit events.

---

## Key Features

- **Seven-Module Interactive Console:** `Overview`, `Memory Graph`, `Conflict Arena`, `Time Machine`, `Impact Analysis`, `Benchmarks`, and `Audit Logs`.
- **Conflict Arena Workbench:** Side-by-side semantic + bidirectional NLI inspection, structured reason codes, policy reconciliation preview/apply, Custom Claim entry, and **9 isolated guided scenarios**.
- **Interactive Knowledge Graph:** React Flow + NetworkX visualization of entities, memory versions, source provenance nodes, `DEPENDS_ON` edges, `SUPERSEDES` / `CONTRADICTS` / `DUPLICATES` links, independent historical/source toggles, and synced complete-JSON inspection.
- **Memory Time Machine:** Bitemporal SQLite versioning separating world validity (`valid_at`) from database knowledge (`known_at`), plus side-by-side dual-snapshot comparison.
- **Dependency Impact Propagation:** Cycle-safe BFS across dependent memories creating persisted `ImpactReport` snapshots while tracking live `current_memory_status` until every open report is resolved.
- **Empirical Benchmark Laboratory:** Automated evaluation over a frozen multi-domain benchmark comparing MemoryMesh against three baselines and four isolated policy ablations.

![MemoryMesh Overview Console](docs/screenshots/01_overview.png)

---

## System Architecture

```mermaid
flowchart LR
    UI["React 18 + TypeScript Console (Vite)"] -->|HTTP JSON 127.0.0.1| API["FastAPI REST API (/api/v1)"]
    API --> ING["Ingestion Service (Pydantic + Idempotency)"]
    API --> AI["Local AI Engine (MiniLM + DeBERTa NLI CPU)"]
    API --> REC["Reconciliation Engine (Policy + State Fingerprint)"]
    API --> RET["Context & Bitemporal Retrieval (Time Machine)"]
    API --> GRP["NetworkX Graph & BFS Impact Engine"]
    ING --> DB["SQLite (WAL + Foreign Keys) / Alembic"]
    AI --> DB
    REC --> DB
    RET --> DB
    GRP --> DB
```

---

## Memory Reconciliation Workflow

```mermaid
flowchart LR
    P["1. Ingest (status=pending, conf=None)"] --> A["2. Analyze (MiniLM + Bidirectional DeBERTa + Context + Time)"]
    A --> V["3. Reconcile Preview (Policy + State Fingerprint + Impact Preview)"]
    V -->|Explicit Apply + Fresh State| X["4. Atomic Commit (Bitemporal Version + Edges + ImpactReport + Audit)"]
    V -->|State Modified Since Preview| S["HTTP 409 stale_reconciliation_preview"]
```

1. **Ingest:** Validates strict Pydantic v2 payloads (`extra="forbid"`), registers idempotency hashes, preserves original evidence, and creates a `pending` `MemoryFact`.
2. **Analyze:** Retrieves open candidate memories (`recorded_to IS NULL`), computes `all-MiniLM-L6-v2` cosine similarity, runs bidirectional `(existing -> incoming)` and `(incoming -> existing)` `nli-deberta-v3-small` checks, and runs deterministic structured, temporal, and context comparators.
3. **Preview:** Evaluates precedence-ordered reconciliation rules, detects upstream state via SHA-256 fingerprint, and previews affected downstream dependency chains without mutating state.
4. **Atomic Apply:** Verifies state freshness (`HTTP 409` if stale), commits bitemporal transitions (`valid_to`, `recorded_to`), propagates `needs_review` to direct/transitive dependents, persists an `ImpactReport`, and records append-only application `AuditEvent` entries.

![Conflict Arena Live Analysis](docs/screenshots/02_conflict_arena_analysis.png)

---

## Six Reconciliation Decision Types

MemoryMesh uses **six core conflict reconciliation decision types** in [enums.py](backend/app/models/enums.py) when reconciling against existing candidate memories:

| Decision | When Applied | Resulting Memory State |
| :--- | :--- | :--- |
| `replace` | High-trust, credible evidence supersedes an incompatible single-valued claim across valid time. | Prior version closes `valid_to` / moves to `historical`; incoming claim becomes `active`. |
| `modify` | Incoming structured JSON enriches or non-destructively extends an existing structured object without contradictory keys. | Enriched version becomes `active`; prior structured snapshot retained in `historical`. |
| `coexist` | Claims have distinct contexts (`production` vs `testing`), disjoint temporal intervals, or a multi-valued predicate. | Both claims remain `active` (or delayed `historical` if bounded in the past) within their scopes. |
| `merge` | Semantic duplicate/paraphrase corroborates an equivalent active claim. | Evidence attaches to the authoritative claim without inflating duplicate active facts. |
| `dispute` | Equally credible claims conflict within trust margin (`reconciliation_dispute_margin=0.15`), or insufficient signal prevents safe auto-resolution. | Both claims become `disputed` and are withheld from default authoritative answers until reviewed. |
| `reject` | Contradictory claim originates from an untrusted or poisoning source (`trust_weight <= 0.45` / insufficient evidence). | Incoming claim enters `quarantined`; existing active fact stays untouched and evidence is kept. |

*Additional Policy Outcomes:* `admit` is emitted when no prior candidate exists for an incoming claim with admissible provenance; `needs_review` is emitted when conservative abstention triggers on ambiguous or missing context scopes.

---

## Bitemporal Memory and Time Machine

Every stored `MemoryFact` maintains two independent time axes:

- **Valid Time (`[valid_from, valid_to)`):** When the claim was true in the real world. Replacing a fact closes `valid_to` on the superseded fact rather than deleting it, while late-arriving historical facts (`[2025-06, 2025-12)`) coexist cleanly without displacing current active knowledge.
- **Transaction Time (`[recorded_from, recorded_to)`):** When a version row was recorded in SQLite (`recorded_to IS NULL` marks open recorded versions; closing `recorded_to` preserves prior recorded snapshots forever).

The **Time Machine** supports point-in-time queries (`valid_at` + `known_at`), explicit `include_disputed` toggling, and dual-`known_at` snapshot diffs categorized as `currently_authoritative_fact`, `historically_valid_fact`, `unresolved_conflict`, `unknown_fact`, or `no_matching_memory`.

---

## Source Provenance and Evidence Handling

- Each `Source` carries a bounded `trust_weight` in `[0.0, 1.0]` (`HUMAN`, `DOCUMENT`, `TELEMETRY`, `AGENT`, `API`, `MANUAL`, `SYSTEM`, `SYNTHETIC_DEMO`).
- Provenance policies enforce admission (`min_admit_trust = 0.50`) and replacement (`min_replace_trust = 0.65`) floors, reject contradictions below `reject_trust_ceiling = 0.45`, and factor provenance completeness (`source_ref`, `source_event_at`) plus trust weighting into reconciliation evidence scoring.
- Rejected, quarantined, disputed, and superseded claims retain their `Evidence` links and metadata for inspection and auditing.

---

## Dependency Impact Propagation

- Version-aware directed `DEPENDS_ON` edges link downstream policies, compatibility checks, and runbooks to prerequisite memories (enforcing self-reference, duplicate, and cycle validation).
- When an upstream fact transitions via `replace`, `modify`, `dispute`, or review actions, cycle-safe BFS (`impact_max_depth = 8`, `impact_max_nodes = 200`) marks reachable direct (`DIRECT_IMPACT`) and transitive (`TRANSITIVE_IMPACT`) dependents as `needs_review` and excludes them from default authoritative retrieval.
- Persisted `ImpactReport` items preserve their historical snapshot (`previous_status -> resulting_status`) separately from live `current_memory_status` (`recorded_to IS NULL`). Restoration to `active` is blocked until **every** unresolved `ImpactReport` referencing that dependent is reconciled or human-confirmed.

![Impact Analysis Propagation Graph](docs/screenshots/05_impact_analysis.png)

---

## Technology Stack

- **Backend:** Python `3.12+` (verified on `3.12.6`), FastAPI, Pydantic v2 (`extra="forbid"`), SQLAlchemy 2.0, SQLite (`WAL` mode + `PRAGMA foreign_keys=ON`), Alembic (head `58b796a327f9`), PyTorch CPU (`+cpu`), `sentence-transformers` (`all-MiniLM-L6-v2` rev `1110a243fdf4706b3f48f1d95db1a4f5529b4d41`), `transformers` (`cross-encoder/nli-deberta-v3-small` rev `fa2804872c3b4bd748f38c0185cc85775361e735`), NumPy, scikit-learn, NetworkX, pytest, httpx.
- **Frontend:** React 18, TypeScript, Vite, Tailwind CSS, `@xyflow/react`, Lucide React, ESLint, Vitest.

---

## Repository Structure

```text
MemoryMesh/
├── .gitignore
├── README.md
├── backend/
│   ├── .env.example              # Backend environment template
│   ├── alembic/versions/         # Schema migrations (head: 58b796a327f9)
│   ├── alembic.ini
│   ├── app/
│   │   ├── api/v1/               # FastAPI routers (/health, /memories, /impact, /benchmarks, etc.)
│   │   ├── core/                 # Settings, canonicalization, exceptions, logging
│   │   ├── db/                   # SQLAlchemy session & custom column types
│   │   ├── models/               # ORM tables & StrEnum definitions
│   │   ├── schemas/              # Strict Pydantic v2 contracts
│   │   └── services/             # AI, reconciliation, retrieval, graph/impact, benchmark runner
│   ├── benchmarks/
│   │   ├── dataset_v1.json       # Frozen 76-case dataset (18 dev / 58 held_out)
│   │   └── results/              # Preserved initial artifact + latest verified run
│   ├── requirements.txt
│   ├── scripts/                  # prepare_models, seed_demo, demos, run_benchmarks
│   └── tests/                    # 61 unit, security, real-model & scenario pytest tests
├── frontend/
│   ├── .env.example              # Optional VITE_API_BASE_URL override template
│   ├── src/
│   │   ├── components/           # KnowledgeGraphCanvas, StructuredValueBlock, Inspector, Ledger
│   │   ├── hooks/                # Inventory and system polling hooks
│   │   ├── pages/                # 7 console modules
│   │   ├── services/             # API client, value formatter, deterministic parsers
│   │   └── types/                # Strict TypeScript response & state contracts
│   ├── package.json
│   └── package-lock.json
├── scripts/
│   ├── setup.ps1                 # Non-destructive PowerShell setup helper
│   └── start.ps1                 # Single-worker 127.0.0.1 two-process launcher
└── docs/                         # Architecture, benchmark methodology, user/demo guides, screenshots
```

---

## Installation Prerequisites

- **Python:** `3.12+` on `PATH`
- **Node.js & npm:** Node `18+` and `npm`
- **Disk Space:** `~1.5 GB` for CPU PyTorch/Python packages and local Hugging Face offline cache (`~639 MB`)
- **Initial Model Download:** Internet access once when running `scripts.prepare_models` (or pass `-ModelCacheDir <path>` to reuse a pre-populated cache); runtime execution operates with `AI_OFFLINE_ONLY=true`.

---

## Installation and Startup Commands (Windows PowerShell)

### Option A — Automated Setup & Launch

```powershell
cd d:\MemoryMesh
.\scripts\setup.ps1                  # Optional: -ModelCacheDir <path> -SeedDemo
.\scripts\start.ps1                  # Starts backend (127.0.0.1:8000) & frontend (127.0.0.1:5173)
```

### Option B — Step-by-Step Manual Setup

```powershell
# 1. Environment config templates (optional local overrides)
Copy-Item backend\.env.example backend\.env -ErrorAction Ignore
Copy-Item frontend\.env.example frontend\.env.local -ErrorAction Ignore

# 2. Backend virtual environment + CPU PyTorch FIRST (+cpu wheel)
cd d:\MemoryMesh
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install --upgrade pip
backend\.venv\Scripts\python.exe -m pip install torch --index-url https://download.pytorch.org/whl/cpu
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
backend\.venv\Scripts\python.exe -m pip check

# 3. Database migrations & offline model cache (non-destructive)
cd d:\MemoryMesh\backend
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m scripts.prepare_models
# Optional demo seed:
.\.venv\Scripts\python.exe -m scripts.seed_demo
.\.venv\Scripts\python.exe -m scripts.backfill_embeddings

# 4. Frontend dependencies (deterministic lockfile install)
cd d:\MemoryMesh\frontend
npm ci
```

### Start Services (Two-Terminal Local Launch)

```powershell
# Terminal 1 — FastAPI single-worker backend (127.0.0.1 only)
cd d:\MemoryMesh\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Vite console (127.0.0.1 only)
cd d:\MemoryMesh\frontend
.\node_modules\.bin\vite.cmd --host 127.0.0.1 --port 5173
```

Console UI: `http://127.0.0.1:5173` · OpenAPI docs: `http://127.0.0.1:8000/docs`

---

## All Nine Guided Demonstration Scenarios

The Conflict Arena provides nine isolated scenarios (`SCENARIO_SPECS` in [scenario_service.py](backend/app/services/scenario_service.py)):

| Code | Scenario ID | Title | Category | Expected Decision |
| :---: | :--- | :--- | :--- | :--- |
| **A** | `A_replace` | Legitimate Version Upgrade | Temporal Replacement | `replace` |
| **B** | `B_reject` | Unreliable Contradictory Claim | Provenance Protection | `reject` |
| **C** | `C_coexist` | Different Environmental Context | Context Isolation | `coexist` |
| **D** | `D_merge` | Semantic Duplicate & Corroboration | Duplicate Merging | `merge` |
| **E** | `E_modify` | Compatible Structured Enrichment | Non-Conflicting Merge | `modify` |
| **F** | `F_dispute` | Equally Credible Conflicting Evidence | Dispute Escalation | `dispute` |
| **G** | `G_needs_review` | Ambiguous Missing Context | Conservative Abstention | `needs_review` |
| **H** | `H_historical` | Delayed Historical Information | Bitemporal Integrity | `coexist` |
| **I** | `I_dependency_cascade` | Dependency Impact Cascade | Graph Propagation | `replace` |

---

## Empirical Benchmark Methodology and Baselines

Evaluated in isolated temporary SQLite databases using actual local CPU models against frozen [dataset_v1.json](backend/benchmarks/dataset_v1.json) (`v1.0.0`, canonical SHA-256 `c98fea1a66457e8a6b3dfa1273e011e6ac2b723162abf80cb7f1a44d7c22219f`, seed `20261206`, **`76` total cases = `18` dev + `58` held-out cases** across `14` categories and `4` domains):

- **Baseline A (`semantic_only`):** Append-only vector store ranked deterministically by `all-MiniLM-L6-v2` cosine similarity (no NLI, temporal, context, provenance, or impact handling).
- **Baseline B (`recency_weighted`):** Append-only store scoring `0.65 * norm_cos_sim + 0.35 * norm_recency`, with `alpha = 0.65` calibrated strictly on the 18-case `dev` split.
- **Baseline C (`nli_conflict`):** Semantic retrieval plus NLI contradiction/entailment classification without bitemporal windows, structured context guards, provenance ceilings, or graph impact tracking.

```powershell
cd d:\MemoryMesh\backend
.\.venv\Scripts\python.exe -m scripts.run_benchmarks --split held_out
```

![MemoryMesh Empirical Benchmark Laboratory](docs/screenshots/07_benchmark_laboratory.png)

---

## Latest Measured Benchmark Results

Persisted latest artifact: [`bench-20261208T142709Z-3e33b7`](backend/benchmarks/results/latest.json) (`bench-20261208T142709Z-3e33b7.json`), alongside preserved initial artifact [`bench-20261205T091737Z-d3629e.json`](backend/benchmarks/results/bench-20261205T091737Z-d3629e.json).

| Method (`held_out`, `n = 58`) | Auth. Retrieval | Stale Retrieval | Conflict Detection F1 | Decision Acc. | Temporal Acc. | Context Isolation | Dependency Impact F1 | False Acceptance | Warm Mean Latency |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`semantic_only`** | 53.45% (`31/58`) | 39.39% (`13/33`) | N/A | N/A | N/A | 75.00% (`3/4`) | N/A | 100.00% (`15/15`) | 56.71 ms |
| **`recency_weighted` (`alpha=0.65`)** | 43.10% (`25/58`) | 57.58% (`19/33`) | N/A | N/A | N/A | 0.00% (`0/4`) | N/A | 100.00% (`15/15`) | 54.36 ms |
| **`nli_conflict`** | 39.66% (`23/58`) | 60.61% (`20/33`) | 0.7671 (`n=53`) | 44.83% (`26/58`) | N/A | 0.00% (`0/4`) | N/A | 100.00% (`15/15`) | 324.67 ms |
| **`memorymesh` (Full Stack)** | **98.28% (`57/58`)** | **0.00% (`0/33`)** | **1.00 (`n=53`)** | **96.55% (`56/58`)** | **87.50% (`7/8`)** | **100.00% (`4/4`)** | **1.00 (`n=9`)** | **0.00% (`0/15`)** | **881.34 ms** |

- **Additional Verified Metrics (`bench-20261208T142709Z-3e33b7`):**
  - **Conflict Detection Confusion Matrix (`n = 53` non-abstention cases):** `TP=31, FP=0, FN=0, TN=22` (`precision=1.0, recall=1.0, f1=1.0`).
  - **Dependency Propagation (`n = 9`):** `TP=15, FP=0, FN=0` (`precision=1.0, recall=1.0, f1=1.0`, direct & transitive `1.00`).
  - **Abstention (`eligible = 58`):** `5/58` abstained (`8.62%`), `coverage = 91.38%`, `accuracy_on_answered = 96.23%`, `appropriate_abstention_accuracy = 100.00%` (`5/5`).
  - **Latency Summary:** Cold-start CPU model init `119,850.46 ms`; warm reconciliation median `671.32 ms`, mean `881.34 ms`, p95 `2809.11 ms` (total CLI run `249,355.56 ms`).
  - **Remaining Conservative Failures (`2 / 58`):** `HELD-TEMP-04` and `HELD-DEP-03` conservatively return `dispute` instead of `replace` when `nli-deberta-v3-small` scores both directions `neutral` and benchmark JSON omits `source_ref`/`source_event_at` (`completeness=0.60`); `HELD-DEP-03` still identifies all expected direct and transitive dependency impacts (`1.00` F1).

---

## Component Ablation Study

Isolated policy ablations executed on the `held_out` split (`n = 58`) in `bench-20261208T142709Z-3e33b7`:

| Ablation Variant | Auth. Retrieval | Decision Acc. | Temporal Acc. | Context Isolation | False Acceptance | Stale Retrieval |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`memorymesh` (Full Stack)** | `0.9828` (`57/58`) | `0.9655` (`56/58`) | `0.8750` (`7/8`) | `1.0000` (`4/4`) | `0.0000` (`0/15`) | `0.0000` (`0/33`) |
| **`without_temporal`** | `0.8621` (`50/58`) | `0.7069` (`41/58`) | `0.0000` (`0/8`) | `1.0000` (`4/4`) | `0.0000` (`0/15`) | `0.0000` (`0/33`) |
| **`without_context`** | `0.8793` (`51/58`) | `0.8621` (`50/58`) | `0.8750` (`7/8`) | `0.0000` (`0/4`) | `0.1333` (`2/15`) | `0.0000` (`0/33`) |
| **`without_provenance`** | `0.8276` (`48/58`) | `0.8276` (`48/58`) | `1.0000` (`8/8`) | `1.0000` (`4/4`) | `0.6667` (`10/15`) | `0.3030` (`10/33`) |
| **`without_structured`** | `0.8276` (`48/58`) | `0.7414` (`43/58`) | `0.8750` (`7/8`) | `1.0000` (`4/4`) | `0.2000` (`3/15`) | `0.0909` (`3/33`) |

---

## Automated Testing Results

All post-stabilization verification checks passed without skipped assertions:

- **Backend (`pytest -v`):** **`61 passed` (`0` failed)** in `158.20s`, including unit tests, security/poisoning tests, Alembic upgrade/downgrade checks, real-model integration tests, regression tests, and all 9 end-to-end Conflict Arena scenarios.
- **Frontend (`npm test`):** **`28 passed` (`0` failed)** across `2` test suites ([App.test.tsx](frontend/src/App.test.tsx) `24`, [claimValueParser.test.ts](frontend/src/services/claimValueParser.test.ts) `4`) in `27.93s`.
- **Static & Production Checks:** `npm run typecheck`, `npm run lint` (`0` errors, `0` warnings), and `npm run build` all exited `0`.
- **Live Probes:** Verified HTTP `200` on `/api/v1/health` (`v1.0.0`) and `/api/v1/ready` (SQLite `connected`), plus non-destructive live browser verification across all seven console routes with `0` console/page errors.

---

## Known Limitations

- **Synthetic Evaluation Scope:** All `76` cases in `dataset_v1.json` (`3–5` cases per category) are synthetic scenarios and do not establish universal real-world accuracy across unseen domains.
- **Held-Out-Informed Stabilization Disclosure:** Investigating the original 5 held-out failures uncovered an asymmetric directional NLI bug in [policy.py](backend/app/services/reconciliation/policy.py) where reverse-only NLI contradictions were omitted from `compute_evidence_strength`. Because this generalizable fix was informed by held-out error inspection, `held_out` (`bench-20261208T142709Z-3e33b7`) is no longer an untouched zero-feedback split (the original pre-fix run remains preserved in `bench-20261205T091737Z-d3629e.json`).
- **Local CPU Inference Cost:** Model warm-up (`MiniLM` + `DeBERTa`) takes `~25–120s` depending on host load (`119.85s` in the latest full CLI benchmark run), and warm reconciliation averages `881.34 ms` per case on CPU vs `56.71 ms` for vector-only search.
- **Uncalibrated Confidence Scores:** Neither raw NLI logits nor MemoryMesh's heuristic `evidence_score` are calibrated probabilities of factual truth.
- **Application-Level Audit Guarantees:** Audit events use append-only application semantics in SQLite; MemoryMesh does **not** implement cryptographic hash-chaining, digital signatures, or WORM tamper-proof storage.
- **Local Single-User Scope:** Bound to `127.0.0.1` without authentication, RBAC, or TLS; see [docs/SECURITY_AND_LIMITATIONS.md](docs/SECURITY_AND_LIMITATIONS.md).

---

## Future Scope

- Multi-tenant authentication, RBAC, TLS termination, and scoped API keys for networked deployment.
- Optional PostgreSQL / pgvector storage backend while preserving deterministic SQL candidate filtering and bitemporal lineage.
- Quantized ONNX or GPU inference workers for lower cold-start and per-claim latency under concurrent workloads.
- Optional cryptographic audit hash-chaining or external WORM log shipping for regulated compliance environments.
- Freshly authored, uncontaminated domain evaluation benchmarks beyond `dataset_v1.json`.
