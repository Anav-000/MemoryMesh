# MemoryMesh Dynamic Knowledge Graph & Dependency Impact Engine (Phase 4)

**Problem ID:** `SNH-AI-03` — Conflict-Aware Long-Term AI Memory  
**Policy Version:** `impact-v1.0.0`

> **Important Distinction:** Dependency impact analysis detects structural downstream exposure along explicitly registered `depends_on` relationships and logical `version_group_id` / `supersedes` chains. **It is not causal inference and does not automatically prove a dependent claim is false.** Affected `active` dependents are flagged as `needs_review` for justified revalidation while preserving prior versions and original evidence.

---

## 1. Knowledge Graph Representation (`graph_builder.py`)

Built dynamically in memory using `networkx.MultiDiGraph` over persisted SQLite records (zero fabricated nodes/edges, zero external graph DB):

- **Node Types & Stable IDs:**
  - Logical memories (default): `memory:{version_group_id}`
  - Versioned memories (`include_historical=true`): `version:{memory_id}`
  - Entities: `entity:{entity_id}`
  - Provenance sources (`include_sources=true`): `source:{source_id}`
- **Persisted vs. Derived Edges:**
  - **Persisted (`edge_origin="persisted"`):** Stored `MemoryRelationship` rows (`depends_on`, `supersedes`, `contradicts`, `supports`, `duplicates`, `related_to`).
  - **Derived (`edge_origin="derived"`):** `belongs_to` (`MemoryFact.entity_id -> Entity`) and `sourced_from` (`Evidence.source_id -> Source`).
- **Dangling-Edge Invariant:** Edges are emitted strictly when both source and target nodes exist in the filtered result set.

---

## 2. Version-Aware Dependency Semantics (`dependency_service.py`)

- **Direction Convention:** `A depends_on B` (`from_memory_id = A`, `to_memory_id = B`) means **memory A may require review when prerequisite B changes**.
- **Logical vs. Version Identity:** `MemoryRelationship` keeps original `from_memory_id` and `to_memory_id` immutable so historical provenance is never rewritten, while recording `from_version_group_id`, `to_version_group_id`, `version_pinned`, and `rationale`.
- **Resolving Superseded Endpoints:**
  - When prerequisite `B` undergoes `modify` or `dispute`, its successor shares `version_group_id` -> non-pinned dependencies resolve via `version_group`.
  - When prerequisite `B` undergoes `replace`, successor `C` links `C supersedes B` -> non-pinned dependencies targeting `B`'s group continue resolving across `supersedes` successors (`resolved_via = "supersedes_successor"`).
  - Dependencies created with `version_pinned = true` remain bound strictly to the referenced version ID (`resolved_via = "pinned_version"`).
- **Registration Validation (`POST /api/v1/dependencies`):** Rejects missing memories (`404`), same-memory or same-group self-dependencies (`400`), duplicates (`409`), and cycle-creating registrations (`409 dependency_cycle_rejected`).

---

## 3. Cycle-Safe Traversal & Impact Classification (`impact_service.py`)

- **Algorithm:** Deterministic breadth-first search (`_run_cycle_safe_bfs`) over an impact propagation `MultiDiGraph` (`prerequisite -> dependent`), tracking `visited` group IDs and active ancestor sets.
- **Safety & Determinism:**
  - Deduplicates converging paths (recording shortest dependency depth and representative ordered hop chain).
  - Safely detects and records pre-existing cycles (`cycle_detected`, `cycle_paths`) without infinite loops.
  - Enforces configurable bounds (`IMPACT_MAX_DEPTH=8`, `IMPACT_MAX_NODES=200`) and reports `truncated=true` whenever limits stop expansion.
- **Classifications:** `direct_impact` (depth `1`), `transitive_impact` (depth `>= 2`), `requires_review`, `unresolved_or_truncated`, and `no_impact`. Priority labels (`high_direct`, `medium_transitive`, `informational`) are explicit structural heuristics — never failure probabilities.

---

## 4. Impact Trigger Policy & Atomic Reconciliation Integration

| Reconciliation Outcome | Triggers Impact? | Behavior |
| :--- | :--- | :--- |
| `replace`, `modify`, `dispute` | **Yes** | Material change to authoritative state; persists immutable `ImpactReport`, transitions eligible `active` dependents to `needs_review` via transaction-time versioning, and appends audit events in one atomic commit. |
| `reject`, `merge`, `coexist`, `admit`, `needs_review` | **No** | Rejected low-trust rumors and duplicate evidence merges must not invalidate healthy downstream dependencies (`impact_triggered: false`). |

- Repeated decision application returns `idempotent_replay: true` cleanly with zero duplicate `ImpactReport` rows or review audit events.
- Any failure during impact persistence rolls back both reconciliation and impact writes atomically.
- Previewing generates a non-mutating `impact_preview`, and `compute_reconciliation_fingerprint` watches `depends_on` edges touching the candidate/incoming groups so mid-flight dependency changes invalidate stale previews (`HTTP 409`).

---

## 5. Review States, Temporal Integrity & Revalidation

- **Non-Destructive Flagging:** Transitioning an `active` dependent closes its current row (`recorded_to = now`), creates an incremented `version_number` with `status = "needs_review"` (`recorded_from = now`), preserves original `valid_from`/`valid_to` and `evidences`, and never resurrects `quarantined` or `disputed` claims.
- **Retrieval Protection:** `retrieve_context_aware_memories` excludes `needs_review` claims from authoritative hits (`excluded_counts["needs_review"]`), while historical Time Machine queries at `known_at < T_impact` reconstruct prior active knowledge accurately.
- **Revalidation (`POST /api/v1/impact/reviews/{item_id}/resolve`):** Rejects blind toggles without justification. Requires either a reconciled `active` claim reference (`resolved_by_reconciliation`) or explicit `human_review_confirmed = true` + substantive rationale (`confirmed_still_valid` / `retracted_historical`, tagged `confidence_method = "human_review_confirmation"` or `"human_review_retraction"`).

---

## 6. Phase 4 API Endpoints (`/api/v1`) & Demo Command

| Method & Path | Purpose |
| :--- | :--- |
| `GET /api/v1/graph` | Bounded NetworkX graph (`entity_id`, `status`, `relationship_type`, `include_historical`, `include_sources`, `limit`) |
| `GET /api/v1/graph/memories/{memory_id}` | Bounded k-hop neighborhood around a memory (`depth`, `include_historical`, `include_sources`) |
| `POST /api/v1/dependencies` | Register validated version-aware `A depends_on B` edge |
| `GET /api/v1/memories/{memory_id}/dependencies` | List resolved prerequisites & dependents across version lineage |
| `POST /api/v1/impact/preview` | Non-mutating impact traversal from `decision_id` or `memory_id` |
| `GET /api/v1/impact/reports` / `GET /api/v1/impact/reports/{id}` | List & inspect immutable reconciliation-triggered impact reports |
| `GET /api/v1/impact/reviews` | List outstanding `needs_review` / `disputed` dependent items |
| `POST /api/v1/impact/reviews/{item_id}/resolve` | Audited revalidation resolution |

Run the reproducible Phase 4 scenario from `backend/`:
```powershell
.\.venv\Scripts\python.exe -m scripts.demo_phase4
```

**Known Limitations:** No interactive what-if bulk simulation across multiple simultaneous hypothetical edits; UI layout uses deterministic lane positioning rather than a force-physics engine; Phase 5 Conflict Arena and Phase 6 Benchmarks remain unimplemented.
