# MemoryMesh Data Model (Phases 1–4)

**Problem ID:** `SNH-AI-03` — Conflict-Aware Long-Term AI Memory

## 1. Overview & Entity-Relationship Structure

All Phase 1–4 tables are persisted in SQLite (`PRAGMA foreign_keys=ON`) and managed via Alembic revisions `0001_phase_0_baseline` → `4c2a4e496ff9` → `411dbea88ccb` → `6fd6eb02c84c` → `58b796a327f9`.

```text
sources (1) ────────────────────< evidences (N) >──────────────────── (1) memory_facts
                                                                              ▲  ▲  ▲
entities (1) ───────────────────────────────────────────────────────< memory_facts  │
                                                                              │     │
                                        memory_relationships (from/to) ───────┘     │
                                        memory_embeddings (memory_id) ──────────────┤
                                        claim_analyses (incoming_memory_id) ────────┘
                                           └── analysis_candidate_comparisons (candidate_memory_id)
                                        audit_events (memory_id nullable)
                                        ingestion_records (memory_id, evidence_id)
```

---

## 2. Database Tables

### 2.1 `entities`
Represents distinct real-world subjects.
- `id` (`String(36)`, PK): UUIDv4 string.
- `canonical_name` (`String(255)`): Preserved display name (trimmed).
- `normalized_name` (`String(255)`): Trimmed, whitespace-collapsed, lowercased name.
- `entity_type` (`String(64)`): Lowercased entity category (e.g., `server`, `assessment`).
- `created_at` (`UTCDateTime`): Creation timestamp.
- **Uniqueness:** `UNIQUE(normalized_name, entity_type)`. MemoryMesh never automatically merges lexically similar entities (e.g., `"Server A"` and `"Server B"` stay separate).

### 2.2 `sources`
Captures provenance providers and administrative trust heuristics.
- `id` (`String(36)`, PK): UUIDv4 string.
- `name` (`String(150)`, UNIQUE): Registered source name.
- `source_type` (`String(50)`): `human`, `document`, `telemetry`, `agent`, `api`, `manual`, `system`, `synthetic_demo`.
- `description` (`Text`, nullable): Optional context on source origin.
- `trust_weight` (`Float`, `CHECK(trust_weight >= 0.0 AND trust_weight <= 1.0)`): **Configured administrative heuristic**, NOT a verified probability of factual truth. Ordinary ingestion requests cannot modify existing `trust_weight` values.
- `created_at` (`UTCDateTime`).

### 2.3 `memory_facts`
Bitemporal, context-scoped claim versions.
- `id` (`String(36)`, PK)
- `entity_id` (`String(36)`, FK -> `entities.id`, `ON DELETE RESTRICT`)
- `normalized_predicate` (`String(128)`): Snake-case lowercased predicate.
- `value_json` (`JSON`): Structured JSON-compatible claim value.
- `statement` (`Text`): Human-readable assertion.
- `context_json` (`JSON`): Canonically key-sorted context object.
- `canonical_context_key` (`String(1024)`): Deterministic compact JSON string for exact indexed filtering.
- `status` (`String(32)`): `pending`, `active`, `historical`, `disputed`, `quarantined`, `needs_review`. Newly ingested claims always enter as `pending`.
- `valid_from` (`UTCDateTime`), `valid_to` (`UTCDateTime`, nullable): Half-open `[valid_from, valid_to)` assertion validity window (`valid_to > valid_from`).
- `recorded_from` (`UTCDateTime`), `recorded_to` (`UTCDateTime`, nullable): Half-open `[recorded_from, recorded_to)` transaction-time representation window (`recorded_to > recorded_from`).
- `confidence_score` (`Float`, nullable, `[0.0, 1.0]`): Remains `NULL` (unknown) on Phase 1 ingestion; never fabricated.
- `confidence_method` (`String(64)`, nullable): Remains `NULL` until Phase 2–3 scoring.
- `version_number` (`Integer`, `>= 1`), `version_group_id` (`String(36)`): Supports future Phase 3 non-destructive transaction-time revisions while preserving prior versions.
- `created_at` (`UTCDateTime`).

### 2.4 `evidences`
Immutable original submitted evidence attached to a memory fact.
- `id` (`String(36)`, PK)
- `memory_id` (`String(36)`, FK -> `memory_facts.id`, `ON DELETE RESTRICT`)
- `source_id` (`String(36)`, FK -> `sources.id`, `ON DELETE RESTRICT`)
- `original_text` (`Text`): Preserved verbatim submitted evidence text.
- `source_ref` (`String(255)`, nullable): Optional document/ticket/URI identifier.
- `source_event_at` (`UTCDateTime`, nullable): When the source observed/emitted the event (distinct from `ingested_at` and `recorded_from`).
- `ingested_at` (`UTCDateTime`): When MemoryMesh ingested the evidence.
- `content_hash` (`String(64)`): SHA-256 hex digest of UTF-8 `original_text` for integrity and deduplication checks (does not prove source truthfulness).
- `metadata_json` (`JSON`).

### 2.5 `memory_relationships`
Directed edges between stored memory facts.
- `id` (`String(36)`, PK)
- `from_memory_id` (`String(36)`, FK -> `memory_facts.id`, `ON DELETE RESTRICT`)
- `to_memory_id` (`String(36)`, FK -> `memory_facts.id`, `ON DELETE RESTRICT`)
- `relationship_type`: `supports`, `contradicts`, `supersedes`, `depends_on`, `duplicates`, `related_to`.
- **Constraints:** `from_memory_id != to_memory_id` (no self-references) and `UNIQUE(from_memory_id, to_memory_id, relationship_type)`.
- **`depends_on` Direction Convention:** `from_memory_id = A`, `to_memory_id = B`, `relationship_type = "depends_on"` means **A `depends_on` B** — memory A may require review when memory B changes. Dependency propagation is deferred to Phase 4.

### 2.6 `audit_events`
Append-only operational ledger exposed read-only via API (`GET /api/v1/audit/events`).
- `id` (`String(36)`, PK)
- `event_type` (`String(64)`)
- `memory_id` (`String(36)`, FK -> `memory_facts.id`, nullable)
- `request_id` (`String(64)`, nullable): Correlates with `X-Request-ID`.
- `created_at` (`UTCDateTime`)
- `event_data` (`JSON`)
- *Honesty Note:* Append-only semantics are enforced at the application API/service layer; SQLite files do not provide cryptographic tamper-proofing.

### 2.7 `ingestion_records`
Idempotency ledger guaranteeing safe retries.
- `id` (`String(36)`, PK)
- `idempotency_key` (`String(128)`, UNIQUE)
- `request_hash` (`String(64)`): SHA-256 over canonicalized normalized request fields.
- `ingestion_status` (`String(32)`): `completed`.
- `memory_id` (`String(36)`, FK -> `memory_facts.id`)
- `evidence_id` (`String(36)`, FK -> `evidences.id`)
- `created_at` (`UTCDateTime`).

### 2.8 `memory_embeddings` (Phase 2)
Persistent normalized float32 semantic vectors for canonical claim text.
- `id` (`String(36)`, PK)
- `memory_id` (`String(36)`, FK -> `memory_facts.id`, `ON DELETE RESTRICT`)
- `model_id` (`String(200)`), `model_revision` (`String(64)`)
- `vector_dim` (`Integer`, `CHECK(vector_dim > 0)`)
- `vector_blob` (`LargeBinary`): `float32` NumPy byte array (`len == vector_dim * 4`).
- `input_text` (`Text`): Canonical claim text embedded (excludes arbitrary source instructions).
- `input_content_hash` (`String(64)`): SHA-256 of `input_text` for staleness detection.
- **Uniqueness:** `UNIQUE(memory_id, model_id, model_revision)` prevents mixing incompatible vectors across model upgrades.

### 2.9 `claim_analyses` & `analysis_candidate_comparisons` (Phase 2)
Historical non-mutating Phase 2 analysis records.
- `claim_analyses`: `id`, `incoming_memory_id`, `incoming_version_number`, `incoming_content_hash`, `embedding_model_id`, `embedding_model_revision`, `nli_model_id`, `nli_model_revision`, `analysis_config_version`, `overall_classification`, `explanations_json`, `candidate_count`, `duration_ms`, `status` (`completed`/`failed`/`model_unavailable`), `error_detail`, `created_at`.
- `analysis_candidate_comparisons`: `id`, `analysis_id` (FK `ON DELETE CASCADE`), `candidate_memory_id`, `candidate_version_number`, `candidate_content_hash`, `rank_order`, `selection_reasons_json`, `semantic_similarity`, `nli_result_json`, `context_comparison_json`, `temporal_comparison_json`, `structured_comparison_json`, `classification`, `explanation`.
- *Stale Detection for Phase 3:* Phase 3 compares stored `incoming_content_hash`, `incoming_version_number`, `candidate_content_hash`, `candidate_version_number`, and `analysis_config_version` against live rows before trusting cached analysis.

### 2.10 `reconciliation_decisions` (Phase 3)
Versioned previews and applied reconciliation outcomes with staleness fingerprints.
- `id`, `incoming_memory_id`, `analysis_id`, `policy_version`, `decision_type` (`replace`, `modify`, `coexist`, `reject`, `merge`, `dispute`, `needs_review`, `admit`), `decision_status` (`preview`, `applied`, `stale`).
- `candidate_memory_ids_json`, `evidence_score` (nullable heuristic), `evidence_method`, `evidence_breakdown_json`, `explanation`, `reason_codes_json`, `proposed_changes_json`, `state_fingerprint`, `created_at`, `applied_at`, `applied_result_json`.

### 2.11 `impact_reports` & `impact_report_items` (Phase 4)
Immutable execution-time snapshots of reconciliation-triggered downstream dependency impact and review resolution state.
- `impact_reports`: `id`, `reconciliation_decision_id` (unique FK preventing duplicate reports on replay), `trigger_memory_group_id`, `old_version_id`, `new_version_id`, `trigger_decision_type`, `trigger_reason`, `old_value_json`, `new_value_json`, `directly_affected_count`, `transitively_affected_count`, `total_affected_count`, `traversal_max_depth`, `traversal_max_nodes`, `truncated`, `cycle_detected`, `cycle_paths_json`, `review_status` (`no_impact`, `open`, `partially_resolved`, `resolved`), `created_at`.
- `impact_report_items`: `id`, `report_id` (FK `ON DELETE CASCADE`), `affected_memory_id`, `affected_version_group_id`, `revalidated_memory_id`, `impact_classification`, `impact_depth`, `entity_name`, `normalized_predicate`, `current_value_json`, `previous_status`, `resulting_status`, `dependency_path_json`, `impact_reason`, `review_recommendation`, `heuristic_priority_label`, `review_status`, `resolution_note`, `resolved_at`.
- **`memory_relationships` Phase 4 columns:** `from_version_group_id`, `to_version_group_id`, `version_pinned`, `rationale` (preserving original `from_memory_id` / `to_memory_id` provenance untouched).

---

## 3. Temporal Semantics & Timezone Consistency

- All API inputs require timezone-aware timestamps (normalized to UTC); naive timestamps are rejected with HTTP `422`.
- `UTCDateTime` SQLAlchemy `TypeDecorator` stores normalized UTC values cleanly in SQLite and restores `timezone.utc` on read.
- All intervals use half-open `[start, end)` bounds (`end IS NULL OR end > start`).
- **Valid Time** (`valid_from`, `valid_to`): when a claim is asserted true in the real world.
- **Recorded Time** (`recorded_from`, `recorded_to`): when MemoryMesh recorded/maintained that claim version.
- **Source Event Time** (`source_event_at`): when the external source reported observing the event.

---

## 4. Transaction & Idempotency Guarantees

1. Ingestion runs inside one atomic SQLAlchemy transaction (`Entity` resolution + `MemoryFact` + `Evidence` + `AuditEvent` + `IngestionRecord`). Any error rolls back all writes.
2. **Idempotent Retry:** Same `Idempotency-Key` + matching `request_hash` returns the existing memory and evidence (`HTTP 200`, `idempotent_replay: true`) with zero duplicate rows.
3. **Idempotency Conflict:** Same `Idempotency-Key` + different `request_hash` returns `HTTP 409` (`idempotency_conflict`).
4. **Concurrent Race Safety:** Unique constraint `uq_ingestion_records_idempotency_key` catches concurrent identical-key races; the losing transaction rolls back and resolves replay vs. `409` cleanly.

---

## 5. Phase 2 Integration Boundaries

Phase 2 will read `pending` `MemoryFact` records and their `Evidence` / `Source` provenance to compute local Sentence Transformer embeddings and NLI contradiction/entailment scores without altering Phase 1 ingestion atomicity or overwriting original `Evidence`.
