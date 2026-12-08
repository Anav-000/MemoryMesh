# MemoryMesh Judging & Live Demo Guide

**Hackathon:** SpectoV National Hackathon 2026 (`SNH-AI-03`)  
**Estimated Walkthrough Time:** ~3–4 minutes against the live backend (`http://127.0.0.1:8000`) and console (`http://127.0.0.1:5173`).

---

## Pre-Flight Check

1. Ensure the database is migrated and seeded (`.\.venv\Scripts\python.exe -m alembic upgrade head`, `.\.venv\Scripts\python.exe -m scripts.prepare_models`).
2. Start backend (`uvicorn app.main:app --host 127.0.0.1 --port 8000`) and frontend (`npm run dev`).
3. Verify the sidebar shows the live backend version (`v1.0.0`) and **Overview** reports **Connected** and **Local AI Models: READY**.
4. **Live-Demo Warm-Up:** First-time CPU initialization of `all-MiniLM-L6-v2` + `nli-deberta-v3-small` takes ~25s (`24.67s` observed cold start). Before presenting, run one `Initialize Isolated Scenario` + `Ingest, Analyze & Preview` (or hit `GET /api/v1/ai/status` and `POST /api/v1/ai/compare`) so subsequent inferences run warm.

---

## 9-Step Judging Walkthrough

You can launch this directly from **Overview → Start Judging Walkthrough**:

1. **Initialize Scenario I (Dependency Impact Cascade):** Click **Step 1: Initialize Scenario I** (or **Initialize Isolated Scenario** with Scenario I selected). Observe `[SYNTHETIC ARENA]` creates isolated baseline (`Python 3.10`) plus **2 direct** and **1 transitive** dependent claims.
2. **Execute Real AI Pipeline:** Click **Ingest, Analyze & Preview** on the staged `Python 3.12` upgrade claim. Observe real CPU latency (`duration_ms`).
3. **Inspect Evidence & Impact Preview:** Examine MiniLM cosine similarity, bidirectional DeBERTa NLI contradiction scores, translated reason codes (*Valid-Time Upgrade Transition*, *Sufficient Provenance for Replacement*), heuristic score disclaimer, and the **3 flagged downstream dependents** preview.
4. **Apply Replacement Transactionally:** Click **Apply Reconciliation Decision**. Confirm `Python 3.10` closes cleanly (`historical`) and `Python 3.12` becomes `active`, generating an immutable `ImpactReport`.
5. **Inspect Knowledge Graph Propagation:** Click **Memory Graph** (or **Step 5**) to view the `supersedes` edge and amber `needs_review` dependent nodes.
6. **Verify Bitemporal Time Machine:** Click **Time Machine** (or **Step 6**) with `valid_at` set to `pre_upgrade_timestamp` to prove `Python 3.10` was valid then while `Python 3.12` is active now; click **Version Lineage** to inspect `[v1 -> v2]`.
7. **Prove Provenance Beats Blind Recency (Scenario B — Reject):** Load Scenario B (`B_reject`) -> Initialize -> **Ingest, Analyze & Preview**. Observe that despite being newer, the low-trust rumor (`0.25`) receives **`reject`** rather than overwriting high-trust authoritative telemetry.
8. **Apply Conservative Quarantine:** Click **Apply Reconciliation Decision** on Scenario B. The weak claim becomes `quarantined` with a `contradicts` edge, keeping authoritative answers clean.
9. **Audit Trail & Raw Trace:** Open **Audit Logs** to inspect persisted `memory_ingested`, `claim_analyzed`, `reconciliation_applied`, and `impact_report_created` records, or expand **Technical Trace & Raw JSON** inside Conflict Arena.

---

## Honest Scope Statement for Judges

- All embeddings (`all-MiniLM-L6-v2`) and NLI (`nli-deberta-v3-small`) run 100% locally on CPU with zero paid APIs.
- Repeated scenario runs create fresh `run_tag`-isolated `[SYNTHETIC ARENA]` entities so judging demonstrations never pollute each other.
- **Benchmarks (`benchmarks`):** Displays real empirical metrics persisted from `scripts.run_benchmarks --split held_out` (`backend/benchmarks/results/latest.json`) comparing Baselines A/B/C against MemoryMesh, confusion matrices, 4-way policy ablations, and transparent failure cases (see [BENCHMARK_RESULTS.md](BENCHMARK_RESULTS.md)).
