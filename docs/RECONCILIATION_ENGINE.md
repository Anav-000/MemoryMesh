# MemoryMesh Evidence-Aware Reconciliation Engine (Phase 3)

**Problem ID:** `SNH-AI-03` — Conflict-Aware Long-Term AI Memory  
**Policy Version:** `reconciliation-v1.0.0`

> **Epistemic Disclaimer:** `evidence_score` (`weighted_evidence_heuristic_v1`) and NLI scores are **auditable policy heuristics and linguistic inference signals — NOT calibrated probabilities of real-world factual truth**. When provenance, context, or model agreement is insufficient, MemoryMesh abstains (`needs_review`) or surfaces an explicit `dispute` instead of inventing certainty.

---

## 1. Decision Outcomes

| Decision | Incoming Status | Effect on Existing Memory | Relationships |
| :--- | :--- | :--- | :--- |
| **`admit`** | `active` (or `historical` if prior bounded) | None | None |
| **`replace`** | `active` | Prior `active` closed in transaction time (`recorded_to = now`), preserved untouched; new `historical` version created with `valid_to = incoming.valid_from` | `incoming` `supersedes` new historical candidate |
| **`modify`** | `historical` (provenance archived) | Prior structured JSON object closed in transaction time and replaced by a new `active` merged object preserving existing keys + adding non-conflicting incoming keys | `incoming` `supports` merged version; merged version `supersedes` prior version |
| **`coexist`** | `active` (or `historical` if prior bounded) | None (distinct entity, different context, disjoint interval, or `multi_valued` predicate) | Optional `related_to` |
| **`reject`** | `quarantined` | Existing authoritative claim untouched; incoming evidence preserved untouched | `incoming` `contradicts` authoritative candidate |
| **`merge`** | `historical` | Authoritative candidate keeps single authoritative row; incoming evidence cloned onto candidate with non-inflating source counting | `incoming` `duplicates` candidate |
| **`dispute`** | `disputed` | Credible conflicting candidate closed in transaction time and reopened as `disputed` (visible in Time Machine / retrieval conflict channels, excluded from default authoritative hits) | `incoming` `contradicts` candidate |
| **`needs_review`** | `needs_review` | None (`evidence_score = NULL`; no fabricated confidence) | None |

---

## 2. Deterministic 7-Tier Precedence Hierarchy

Evaluated strictly by `app/services/reconciliation/policy.py` (`evaluate_reconciliation_policy`):

1. **Entity Identity & Predicate Eligibility:** Never conflates distinct entities (`Server A` vs `Server B`) or predicates.
2. **Context Compatibility:** Conflicting context values (e.g., `production` vs `testing`) route to `coexist`; missing/empty context (`{}`) against an existing claim routes conservatively to `needs_review`.
3. **Temporal Compatibility:** Half-open `[valid_from, valid_to)` non-overlapping intervals route to `coexist`; strictly bounded past intervals enter as `historical` without superseding current state.
4. **Structured Value Semantics:** Checks documented predicate cardinality (`SINGLE_VALUED_PREDICATES`, `MULTI_VALUED_PREDICATES`, or `unknown` -> `needs_review`). Supports safe JSON object attribute enrichment (`modify`) only when shared subfields have no conflicts.
5. **NLI & Semantic Guardrails:** Guards against NLI false positives — if structured comparison reports `exact_equal` while NLI predicts `contradiction`, abstains to `needs_review` (`MODEL_DISAGREEMENT_ON_EQUAL_VALUE`).
6. **Source Reliability & Independent Evidence Strength (`scoring.py`):**
   - Weighted heuristic breakdown (`source_trust` 0.35, `independent_support` 0.15, `evidence_completeness` 0.15, `context_compatibility` 0.15, `temporal_specificity` 0.10, `ai_structured_agreement` 0.10, minus `contradiction_penalty`).
   - Multiple submissions from the **same `source_id`** never inflate `distinct_supporting_sources`.
   - Lexical claims like `"verified"` inside source names confer zero automatic boost.
   - Open-ended temporal transitions (`valid_from` strictly after an unclosed prior claim) apply partial conflict pressure (`0.45x` candidate trust) unless a higher-trusted source contradicts simultaneously; low-trust claims (`trust <= 0.45` or trailing by `>= 0.30`) are quarantined (`reject`).
7. **Reconciliation Decision or Conservative Abstention:** Emits `replace`, `dispute`, or conservative `needs_review`.

---

## 3. Preview, Atomic Apply & Staleness Protection

- **Non-Mutating Preview (`POST /api/v1/memories/{id}/reconcile/preview`):** Persists a `ReconciliationDecision` (`decision_status = "preview"`) containing `proposed_changes`, `evidence_breakdown`, and a SHA-256 `state_fingerprint`.
- **What `state_fingerprint` Captures (`fingerprint.py`):**
  - Policy version (`reconciliation_policy_version`) & impact policy version (`impact_policy_version`)
  - Incoming memory hash, status, version, valid window, `recorded_to`, and primary source `trust_weight`
  - Analysis `id`, `analysis_config_version`, and all analyzed candidate hashes/statuses/versions/trusts
  - Active/disputed/historical peer roster inside the `(entity_id, normalized_predicate, canonical_context_key)` scope
  - Registered `depends_on` relationships touching the incoming or tracked candidate groups (invalidating stale previews when dependency topology changes)
- **Atomic Apply (`POST /api/v1/decisions/{id}/apply`):**
  - Recomputes `state_fingerprint`; any mismatch or `policy_version` change transitions the preview to `stale` and returns **HTTP `409 Conflict`** (`stale_reconciliation_preview`).
  - Re-executing an already `applied` decision replays safely (**HTTP `200 OK`**, `idempotent_replay: true`) without duplicating versions, evidence, relationships, impact reports, or audit logs.
  - For material authoritative changes (`replace`, `modify`, `dispute`), atomically triggers Phase 4 dependency impact traversal, persists `ImpactReport` + `ImpactReportItem` snapshots, and flags eligible `active` dependents as `needs_review` without altering `reject`/`merge` stability.
  - Enforces `_assert_no_incompatible_active_overlap` inside one atomic SQLite transaction (`all-or-nothing`).
