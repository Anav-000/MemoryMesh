# MemoryMesh Implementation Roadmap

**Problem ID:** `SNH-AI-03` — SpectoV National Hackathon 2026

| Phase | Title | Status |
| :--- | :--- | :--- |
| **Phase 0** | Foundation & Connectivity Shell | **Completed** |
| **Phase 1** | Database Schema, Provenance & Ingestion | **Completed** |
| **Phase 2** | Semantic Candidate Retrieval & Local NLI Engine | **Completed** |
| **Phase 3** | Evidence-Aware Reconciliation & Temporal Reasoning | **Completed** |
| **Phase 4** | Memory Graph & Dependency Impact Analysis | **Completed** |
| **Phase 5** | Interactive Frontend Modules & Conflict Arena | **Completed** |
| **Phase 6** | Empirical Benchmark Laboratory & Verification | **Completed** |
| **Phase 7** | Final Release Verification & Submission | **Completed (v1.0.0)** |

---

## Phase 0 — Foundation & Connectivity Shell (Completed)

- **Scope:** Repository scaffold, Python 3.12 virtualenv, compatible Phase 0 backend dependencies, typed settings, SQLite + Alembic baseline migration, restricted CORS, structured error envelopes, `/api/v1/health` and `/api/v1/ready`, React/TypeScript/Tailwind/Vitest console shell, documentation.
- **Acceptance Criteria:** Verified via pytest (6/6), Alembic baseline, HTTP 200 health/readiness, frontend lint/typecheck/tests/build, and browser verification.

## Phase 1 — Database Schema, Provenance & Ingestion (Completed)

- **Scope:** SQLAlchemy 2.0 ORM models (`Entity`, `Source`, `MemoryFact`, `Evidence`, `MemoryRelationship`, `AuditEvent`, `IngestionRecord`), Alembic migration `4c2a4e496ff9`, strict Pydantic schemas, atomic idempotent ingestion service, REST endpoints for sources/memories/entities/evidence/relationships/audit, idempotent demo seed script, and minimal Memory Inventory & Provenance UI in `OverviewPage`.
- **Acceptance Criteria:**
  - Alembic upgrade from Phase 0, fresh upgrade, downgrade, and re-upgrade verified.
  - All Phase 0 and Phase 1 pytest suites pass against isolated temporary SQLite databases.
  - Idempotent retries return existing records without duplicates; payload mismatches return HTTP 409.
  - Frontend lint, typecheck, Vitest suite, and production build pass; browser renders real persisted records and provenance.

## Phase 2 — Semantic Candidate Retrieval & Local NLI Engine

- **Scope:** Local Sentence Transformers embedding service, vector similarity candidate lookup, local NLI cross-encoder/sequence classifier for entailment/contradiction/neutral scoring.
- **Acceptance Criteria:** Deterministic/reproducible local inference on CPU without paid APIs; unit and integration tests verify contradiction vs. entailment detection on realistic pairs.

## Phase 3 — Evidence-Aware Reconciliation & Temporal Reasoning (Completed)

- **Scope:** `ReconciliationDecision` persistence (`6fd6eb02c84c`), 7-tier evidence-aware policy (`admit`, `replace`, `modify`, `coexist`, `reject`, `merge`, `dispute`, `needs_review`), non-inflating heuristic evidence scoring, state-fingerprinted preview/apply (`HTTP 409` on staleness, idempotent replay), non-destructive bitemporal version lineage, Memory Time Machine (`/memories/temporal`), context-aware retrieval (`/memories/retrieve`), interactive Analysis Inspector preview/apply UI, and Time Machine frontend page.
- **Acceptance Criteria:** Verified across 10-scenario real-model `demo_phase3`, full backend unit + real-model pytest suite, Vitest suite, live API smoke tests, restart persistence, and browser checks.

## Phase 4 — Memory Graph & Dependency Impact Analysis (Completed)

- **Scope:** Extended `MemoryRelationship` (`from_version_group_id`, `to_version_group_id`, `version_pinned`, `rationale`) and persisted `ImpactReport` / `ImpactReportItem` tables (`58b796a327f9`), NetworkX graph builder (`graph_builder.py`), cycle-safe BFS impact propagation integrated atomically into reconciliation (`impact_service.py`), audited revalidation workflow (`/impact/reviews/{id}/resolve`), `@xyflow/react` interactive **Memory Graph** view, **Impact Analysis** page, and `scripts.demo_phase4`.
- **Acceptance Criteria:** Direct and transitive impact traversal with cycle & truncation guards, non-destructive `needs_review` flagging preserving historical retrieval, retrieval exclusion of flagged claims, atomic rollback, idempotent replay, and full backend/frontend/browser verification.

## Phase 5 — Interactive Frontend Modules & Conflict Arena (Completed)

- **Scope:** Aggregated `/api/v1/overview` distinguishing `logical_memory_groups` from `stored_version_records`, isolated `/api/v1/scenarios` seeding (`A_replace`–`I_dependency_cascade`), **Conflict Arena** 3-panel workbench with 9-step **Judging Walkthrough**, bounded deterministic sentence parser (`structuredParser.ts`), reason-code translator (`decisionTranslator.ts`), `AuditLogsPage` filterable explorer (`request_id` + `event_type` + `memory_id`), `React.lazy` bundle splitting, graph impact-path highlighting, and `TimeMachinePage` lineage + dual `known_at` snapshot comparison.
- **Acceptance Criteria:** Verified via full backend pytest suite, frontend Vitest/ESLint/TypeScript/build, and end-to-end desktop & mobile browser checks.

## Phase 6 — Empirical Benchmark Laboratory & Verification (Completed)

- **Scope:** Frozen 76-case multi-domain benchmark dataset (`18 dev`, `58 held_out`, 14 categories), deterministic Baselines A (`semantic_only`), B (`recency_weighted` dev-calibrated `alpha=0.65`), and C (`nli_conflict` with DeBERTa NLI), isolated 4-way policy ablations (`without_temporal`, `without_context`, `without_provenance`, `without_structured`), read-only `/api/v1/benchmarks` endpoints, lazy-loaded `BenchmarksPage` UI, security/poisoning/bounds verification, and multi-report impact review + absorbed `MERGE`/`MODIFY` retrieval reliability fixes.
- **Acceptance Criteria:** Verified via `scripts.run_benchmarks --split held_out` (`98.28%` authoritative accuracy, `0.00%` stale rate, `1.000` conflict & impact F1), transparent failure analysis (`5/58` held-out decisions), `pytest`, `pip check`, `npm audit --omit=dev` (`0` prod vulns), ESLint/TypeScript/Vitest/Vite build, and browser verification.

## Phase 7 — Final Release Verification & Submission (Completed — v1.0.0)

- **Scope:** Feature freeze verification, official SNH-AI-03 requirement traceability (`docs/HACKATHON_REQUIREMENTS.md`), release version alignment (`v1.0.0`, `phase-7-release-v1`), clean-copy isolated installation verification, PowerShell setup/startup helpers (`scripts/setup.ps1`, `scripts/start.ps1`), live application screenshots (`docs/screenshots/`), professional `README.md`, submission materials (`docs/SUBMISSION_CONTENT.md`, `docs/VIDEO_SCRIPT.md`, `docs/SUBMISSION_CHECKLIST.md`), and full automated + live demonstration audit.
- **Acceptance Criteria:** Clean git hygiene, passing backend (`57/57`) and frontend (`21/21`) CI suites, clean-copy install/build verification, zero console/network errors in browser demo, and transparent disclosure of prototype/local-only limits.
