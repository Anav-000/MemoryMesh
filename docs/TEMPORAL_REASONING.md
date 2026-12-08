# MemoryMesh Bitemporal Reasoning & Time Machine (Phase 3)

**Problem ID:** `SNH-AI-03` — Conflict-Aware Long-Term AI Memory

---

## 1. Two Orthogonal Timelines

MemoryMesh models three distinct timestamps across `memory_facts` and `evidences`:

1. **Valid Time (`valid_from`, `valid_to`):** Real-world interval `[valid_from, valid_to)` during which the claim holds true.
2. **Transaction / Recorded Time (`recorded_from`, `recorded_to`):** System-knowledge interval `[recorded_from, recorded_to)` during which MemoryMesh held that exact database representation (`recorded_to IS NULL` means current representation).
3. **Source Event Time (`source_event_at`):** Optional external observation timestamp on `evidences`.

All intervals are strictly **half-open** (`[start, end)`):
- `start <= T`
- `end IS NULL OR end > T`

If `v2` replaces `v1` effective `2026-11-20T00:00:00Z`:
- `v1` (`version_number=1`, `valid_to=NULL`) gets `recorded_to = T_apply` — it is **never overwritten or deleted**.
- A new representation of the superseded claim (`version_number=2`, `status="historical"`, `valid_from=2026-01-01`, `valid_to=2026-11-20`, `recorded_from=T_apply`, `recorded_to=NULL`) is created in the same `version_group_id`.
- A new version of the incoming claim (`status="active"`, `valid_from=2026-11-20`, `recorded_from=T_apply`) links back via `supersedes`.

---

## 2. Memory Time Machine (`POST/GET /api/v1/memories/temporal`)

Given `(valid_at, known_at)` and optional `(entity_id | entity_name, predicate, context)`:

| Outcome State | Meaning |
| :--- | :--- |
| **`currently_authoritative_fact`** | One or more non-conflicting facts match `(valid_at, known_at)` and remain `active` at current representation. |
| **`historically_valid_fact`** | Non-conflicting facts match `(valid_at, known_at)` whose status is `historical` (superseded or bounded past fact). |
| **`unresolved_conflict`** | Disputed facts exist at this coordinate, or multiple incompatible single-valued authoritative facts overlap at `(valid_at, known_at)`. |
| **`unknown_fact`** | Facts exist in scope (`known_at`), e.g. `pending` or outside `[valid_from, valid_to)`, so the claim cannot be asserted authoritatively at `valid_at`. |
| **`no_matching_memory`** | Zero recorded facts exist in scope as of `known_at`. |

**Delayed Historical Backfill:** Inserting a historical 2025 claim during 2026 preserves `valid_from/valid_to` in 2025 while setting `recorded_from = T_2026`, so querying `(valid_at=2025-10, known_at=before_insertion)` honestly reports `unknown_fact` while querying `(valid_at=2025-10, known_at=after_insertion)` returns `historically_valid_fact`.

---

## 3. Context-Aware Semantic Retrieval (`POST /api/v1/memories/retrieve`)

- Evaluates semantic similarity (`all-MiniLM-L6-v2` embeddings when models are ready) alongside exact entity, predicate, context compatibility, and `(valid_at, known_at)` filtering.
- Strictly excludes `pending`, `quarantined`, and `needs_review` memories (including dependency-impacted stale dependents) from authoritative hits and exposes exact `excluded_counts`.
- Separates `disputed` memories into `disputed_items` so silent conflict poisoning never enters primary results.
- Gracefully degrades to `retrieval_mode = "structured_fallback"` (filtering by entity/predicate/context/temporal window without semantic scoring) if local ML models are unavailable.
- Historical queries with `known_at` prior to an impact-review flagging timestamp cleanly preserve the dependent memory's earlier `active` representation.
