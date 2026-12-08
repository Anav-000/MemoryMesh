# MemoryMesh Demonstration Video Script (3–4.5 Minutes)

**Target Runtime:** ~4:20  
**Preparation Before Recording:** Start backend (`127.0.0.1:8000`) and frontend (`127.0.0.1:5173`), open **Overview** cleanly, and run one warmup preview so MiniLM + DeBERTa models are loaded in RAM.

---

### `0:00–0:25` — Problem Introduction *(Show Overview)*
> "AI assistants today store long-term memories in vector databases that mostly append text and retrieve by similarity or recency. That creates serious failures: outdated policies stay mixed with active rules, a testing configuration leaks into production, and a low-trust rumor arriving later can overwrite verified engineering telemetry. I built **MemoryMesh** for SpectoV National Hackathon 2026 — problem SNH-AI-03 — so AI memory can evolve safely and know what is still true."

---

### `0:25–0:45` — MemoryMesh Solution & Architecture *(Show Overview Status & Model Readiness)*
> "MemoryMesh runs 100% locally on CPU using FastAPI, SQLite, local MiniLM embeddings, DeBERTa Natural Language Inference, and NetworkX. As you see on Overview, the backend is connected, local models are ready, and the database separates unique logical facts from their immutable bitemporal version records. Every incoming claim starts `pending` and is analyzed across semantic, linguistic, temporal, context, and provenance channels before anything changes."

---

### `0:45–2:00` — Live Conflict Arena: Dependency Impact Cascade *(Click Overview → Conflict Arena, Scenario I)*
> "Let's open Conflict Arena and initialize **Scenario I: Dependency Impact Cascade**. This creates an isolated baseline fact — `Service runtime runs Python 3.10` — along with three downstream dependent memories: two direct policies and one transitive release gate.
> Next, we submit a credible telemetry update stating `Python 3.12` is now active in production. Click **Ingest, Analyze & Preview**.
> Behind the scenes, MiniLM retrieves candidates and bidirectional DeBERTa classifies the contradiction alongside valid-time transition rules and source trust scores. The preview recommends **`replace`** — not a blind overwrite — and explicitly warns that **three downstream dependents** will be flagged for review.
> Notice this transparent disclaimer: the evidence score is a policy heuristic, not a probability of truth. Let's click **Apply Reconciliation Decision**. Python 3.10 closes cleanly as historical, Python 3.12 becomes active, and an immutable Impact Report is created."

---

### `2:00–2:40` — Memory Graph & Impact Analysis *(Open Memory Graph → Impact Analysis)*
> "Opening **Memory Graph**, we can inspect the real NetworkX topology: the `supersedes` edge between Python 3.12 and Python 3.10, plus the `depends_on` paths highlighting the amber `needs_review` downstream dependents. Those flagged memories are immediately excluded from live authoritative retrieval until a reviewer validates them in **Impact Analysis** — without erasing their historical audit trail."

---

### `2:40–3:15` — Memory Time Machine *(Open Time Machine)*
> "Now let's open **Memory Time Machine**, which separates real-world `valid_at` from transaction-time `known_at`. Using side-by-side comparison at the same past `valid_at` coordinate, Snapshot A shows what MemoryMesh knew before the upgrade, while Snapshot B shows what became known afterward, complete with chronological version lineage `[v1 → v2]`."

---

### `3:15–3:40` — Low-Trust Contradiction & Rejection *(Return to Conflict Arena → Scenario B)*
> "What if a newer claim comes from an unreliable source? In **Scenario B**, an unverified human claim (`trust 0.25`) contradicts high-trust system telemetry (`0.95`). Even though it is newer, MemoryMesh refuses blind recency, classifies **`reject`**, and moves the rumor to **`quarantined`** with its evidence preserved cleanly for audit."

---

### `3:40–4:15` — Benchmark Comparison & Honest Limitations *(Open Benchmarks → Audit Logs)*
> "Finally, in **Benchmarks**, we evaluate against `58` held-out multi-domain test cases from our `76`-case synthetic dataset. Full MemoryMesh achieves **`98.28%` authoritative retrieval accuracy (`57/58`)** and **`0%` stale retrieval**, compared to **`53.45%` (`31/58`)** for semantic-only search and **`39.66%` (`23/58`)** for naive entity-NLI.
> We also disclose limitations honestly: the dataset is synthetic, CPU DeBERTa adds ~1.4 seconds warm mean latency per full reconciliation, and `5` held-out cases triggered conservative `dispute` rather than auto-`replace` when metadata was sparse. Every action we ran is persisted in **Audit Logs**."

---

### `4:15–4:30` — Conclusion *(Show Benchmarks / Overview)*
> "MemoryMesh turns AI memory from an unverified vector append log into an accountable, bitemporal, dependency-aware system — running locally with zero paid APIs. Thank you."
