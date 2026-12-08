# MemoryMesh Architecture

**Problem ID:** `SNH-AI-03` — Conflict-Aware Long-Term AI Memory

## 1. Architectural Principles

1. **Local-First & Zero Paid APIs:** Storage uses SQLite (`PRAGMA foreign_keys=ON`). Future semantic/NLI inference (Phase 2) and graph analysis (Phase 4) run locally without external LLM APIs.
2. **Untrusted Input Boundary:** All incoming memory text, context objects, and parameters are validated through strict Pydantic v2 (`extra="forbid"`) schemas and parameterized SQLAlchemy queries. Content is treated purely as untrusted data and never executed.
3. **Server-Controlled Lifecycle:** Clients cannot set `status`, `recorded_from`, `recorded_to`, `confidence_score`, `confidence_method`, or audit records. All newly ingested claims enter as `pending` with `confidence_score=None`.
4. **Bi-Temporal Fidelity:** Valid time (`valid_from`, `valid_to`), recorded time (`recorded_from`, `recorded_to`), and source event time (`source_event_at`) are modeled and stored separately using half-open `[start, end)` UTC intervals.
5. **Honest Observability:** No fabricated confidence scores, no heuristic substitutes for AI contradiction detection, and no mock telemetry.

---

## 2. Module Boundaries

### Backend (`backend/app/`)

| Layer | Directory | Responsibility |
| :--- | :--- | :--- |
| **API** | `app/api/v1/` | Thin FastAPI routers (`health`, `sources`, `entities`, `memories`, `ai`, `analyses`, `decisions`, `graph`, `dependencies`, `impact`, `overview`, `scenarios`, `audit`, `benchmarks`), HTTP status mapping, `Idempotency-Key` header check. |
| **Schemas** | `app/schemas/` | Strict Pydantic v2 contracts (`extra="forbid"`), bounded string/JSON/context validation, UTC enforcement. |
| **Services** | `app/services/` | Transactional ingestion (`ingestion_service`), AI intelligence (`services/ai/`), evidence-aware reconciliation (`services/reconciliation/`), bitemporal & context-aware retrieval (`services/retrieval/`), NetworkX graph & impact engine (`services/graph/`), empirical benchmark runner/store (`services/benchmark/`), source/entity services, ORM-to-schema mappers. |
| **Models** | `app/models/` | SQLAlchemy 2.0 ORM definitions (`Entity`, `Source`, `MemoryFact`, `Evidence`, `MemoryRelationship`, `MemoryEmbedding`, `ClaimAnalysis`, `AnalysisCandidateComparison`, `ReconciliationDecision`, `ImpactReport`, `ImpactReportItem`, `AuditEvent`, `IngestionRecord`). |
| **Database** | `app/db/` | Engine factory, SQLite foreign-key pragma, `UTCDateTime` type decorator, scoped session dependency (`get_db`), connectivity probe. |
| **Core** | `app/core/` | Typed settings, logging, canonicalization & SHA-256 hashing (`canonical.py`), `RequestIDMiddleware`, structured error handlers. |

### Frontend (`frontend/src/`)

| Layer | Directory | Responsibility |
| :--- | :--- | :--- |
| **Types** | `src/types/` | TypeScript contracts (`system.ts`, `memory.ts`). |
| **Services** | `src/services/` | Typed `fetch` client (`apiClient.ts`), deterministic domain sentence parser (`structuredParser.ts`), reason-code translator (`decisionTranslator.ts`), and navigation config. |
| **Hooks** | `src/hooks/` | `useSystemStatus` (health/ready polling) and `useMemoryInventory` (paginated memories, sources, evidence, audit events). |
| **Components** | `src/components/` | `Sidebar`, `TopBar`, `StatusBadge`, `MemoryInventorySection`, `AnalysisInspectorPanel`, `KnowledgeGraphCanvas`. |
| **Pages** | `src/pages/` | `OverviewPage`, `ConflictArenaPage`, `MemoryGraphPage` (`@xyflow/react`), `TimeMachinePage`, `ImpactAnalysisPage`, `AuditLogsPage`, and `BenchmarksPage` (Phase 6 Empirical Benchmark Laboratory). |

---

## 3. Phase 1 Ingestion Data Flow

```text
POST /api/v1/memories/ingest (+ optional Idempotency-Key)
   │
   ▼
[1. Pydantic Validation]     ──► Reject extra internal fields, naive timestamps, bad intervals
   │
   ▼
[2. Source Verification]     ──► Confirm Source exists (404 if missing); trust_weight immutable here
   │
   ▼
[3. Normalize & Canonicalize]──► Entity & predicate normalization; key-sorted context + SHA-256 hash
   │
   ▼
[4. Idempotency Check]       ──► Match: return existing (HTTP 200) | Mismatch: HTTP 409 Conflict
   │
   ▼
[5. Atomic SQLite Txn]       ──► Resolve/create Entity → MemoryFact (pending, conf=None)
   │                             → Evidence (verbatim + SHA-256) → AuditEvent → IngestionRecord
   ▼
[6. Commit / Rollback]       ──► All-or-nothing commit; race-safe via uq_ingestion_records_idempotency_key
```

---

## 4. Phase 2 Analysis Data Flow (Non-Mutating)

```text
POST /api/v1/memories/{memory_id}/analyze
   │
   ▼
[1. Short DB Read]          ──► Load incoming MemoryFact + Entity + eligible candidates + stored embeddings
   │                            (Rollback/close read txn BEFORE CPU inference — no long SQLite lock)
   ▼
[2. Local Model Pool]       ──► Bounded anyio threadpool (`CapacityLimiter`), `local_files_only=True`
   │                            1) Generate/validate float32 embeddings (`all-MiniLM-L6-v2`)
   │                            2) Cosine similarity + exact (entity, predicate) candidate inclusion
   │                            3) Bidirectional NLI (`nli-deberta-v3-small`) with verified `id2label`
   │                            4) Context, half-open valid-time, and structured predicate comparison
   ▼
[3. Short DB Write Txn]     ──► Persist new `MemoryEmbedding` rows, `ClaimAnalysis`, candidate results,
                                and `claim_analyzed` `AuditEvent`. `MemoryFact.status` remains `pending`.
```

## 5. Phase 3 Reconciliation & Bitemporal Execution Flow

```text
POST /api/v1/memories/{id}/reconcile/preview (non-mutating)
   │  Verify candidate & analysis hashes; evaluate 7-tier policy; compute state_fingerprint
   ▼
POST /api/v1/decisions/{id}/apply (atomic transaction)
   │  1) Recompute state_fingerprint + policy_version -> 409 Conflict if stale
   │  2) Close incoming recorded_to; insert new version_number row in same version_group_id
   │  3) Execute server plan (replace historical valid_to, modify JSON merge, dispute, or merge)
   │  4) Run NetworkX dependency traversal (`impact_service`) & flag eligible `active` dependents (`needs_review`)
   │  5) Assert _assert_no_incompatible_active_overlap + record MemoryRelationship, ImpactReport & AuditEvents
```

See [USER_GUIDE.md](USER_GUIDE.md), [DEMO_GUIDE.md](DEMO_GUIDE.md), and [GRAPH_AND_IMPACT_ENGINE.md](GRAPH_AND_IMPACT_ENGINE.md). Phase 6 will add empirical benchmark comparisons against semantic-only and recency-weighted baselines.
