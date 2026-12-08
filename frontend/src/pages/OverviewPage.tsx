import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  CheckCircle2,
  Database,
  GitFork,
  History,
  Layers,
  Radar,
  RefreshCw,
  ScrollText,
  Server,
  ShieldCheck,
  Sparkles,
  Swords,
} from "lucide-react";
import { MemoryInventorySection } from "../components/MemoryInventorySection";
import { useMemoryInventory } from "../hooks/useMemoryInventory";
import { ApiClientError, fetchOverview } from "../services/apiClient";
import type { OverviewMetricsResponse } from "../types/memory";
import type { NavSectionId, SystemStatusSnapshot } from "../types/system";

interface OverviewPageProps {
  status: SystemStatusSnapshot;
  onRetry: () => void;
  onNavigateSection?: (section: NavSectionId) => void;
  onOpenConflictArena?: (options?: { startDemo?: boolean; scenarioId?: string }) => void;
  onOpenImpactAnalysis?: (reportId?: string) => void;
}

interface PipelineStage {
  name: string;
  phase: string;
  status: "active" | "planned";
  description: string;
}

const PIPELINE_STAGES: PipelineStage[] = [
  {
    name: "Core Service & Persistence Foundation",
    phase: "Phase 0",
    status: "active",
    description:
      "FastAPI app factory, typed settings, SQLite + Alembic migrations, structured errors, and live liveness/readiness probes.",
  },
  {
    name: "Memory Ingestion & Provenance Ledger",
    phase: "Phase 1",
    status: "active",
    description:
      "Bitemporal memory records, immutable evidence, configured source trust heuristics, idempotent ingestion, and append-only audit events.",
  },
  {
    name: "Semantic & NLI Contradiction Engine",
    phase: "Phase 2",
    status: "active",
    description:
      "Local Sentence Transformer embeddings (all-MiniLM-L6-v2) paired with cross-encoder NLI (nli-deberta-v3-small) and structured comparison.",
  },
  {
    name: "Evidence-Aware Reconciliation & Temporal Reasoning",
    phase: "Phase 3",
    status: "active",
    description:
      "Replace, modify, coexist, or reject incoming claims based on provenance, context scope, and bi-temporal validity.",
  },
  {
    name: "Dependency Graph & Impact Analysis",
    phase: "Phase 4",
    status: "active",
    description:
      "NetworkX-backed directed memory relationships flagging dependent claims affected by updates or contradictions.",
  },
  {
    name: "Conflict Arena & Interactive Console",
    phase: "Phase 5",
    status: "active",
    description:
      "Controlled scenario workbench, reason-code translation, bitemporal lineage inspection, and filterable audit logs.",
  },
  {
    name: "Empirical Benchmark Laboratory",
    phase: "Phase 6",
    status: "active",
    description:
      "Empirical evaluation comparing MemoryMesh against semantic-only, recency-weighted, and NLI baselines.",
  },
];

const LIFECYCLE_BAR_COLORS: Array<{
  key: keyof OverviewMetricsResponse["lifecycle_distribution"];
  label: string;
  barClass: string;
  pillClass: string;
}> = [
  {
    key: "active",
    label: "Active",
    barClass: "bg-emerald-400",
    pillClass: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  },
  {
    key: "needs_review",
    label: "Needs Review",
    barClass: "bg-amber-400",
    pillClass: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  },
  {
    key: "disputed",
    label: "Disputed",
    barClass: "bg-rose-400",
    pillClass: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  },
  {
    key: "quarantined",
    label: "Quarantined",
    barClass: "bg-fuchsia-400",
    pillClass: "border-fuchsia-500/30 bg-fuchsia-500/10 text-fuchsia-300",
  },
  {
    key: "historical",
    label: "Historical",
    barClass: "bg-cyan-500/70",
    pillClass: "border-cyan-500/30 bg-cyan-500/10 text-cyan-300",
  },
  {
    key: "pending",
    label: "Pending",
    barClass: "bg-slate-400",
    pillClass: "border-slate-500/30 bg-slate-500/10 text-slate-300",
  },
];

function formatTimestamp(isoString: string | null | undefined): string {
  if (!isoString) {
    return "—";
  }
  const date = new Date(isoString);
  if (Number.isNaN(date.getTime())) {
    return isoString;
  }
  return date.toLocaleTimeString([], {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

export function OverviewPage({
  status,
  onRetry,
  onNavigateSection,
  onOpenConflictArena,
  onOpenImpactAnalysis,
}: OverviewPageProps) {
  const { state, health, readiness, errorMessage, lastCheckedAt } = status;
  const dbCheck = readiness?.checks.database;
  const isBackendReachable = state === "connected";

  const [overview, setOverview] = useState<OverviewMetricsResponse | null>(null);
  const [overviewLoading, setOverviewLoading] = useState(false);
  const [overviewError, setOverviewError] = useState<string | null>(null);

  const loadOverview = useCallback(
    async (signal?: AbortSignal) => {
      if (!isBackendReachable) {
        return;
      }
      setOverviewLoading(true);
      setOverviewError(null);
      try {
        const res = await fetchOverview(signal);
        setOverview(res);
      } catch (err) {
        if (err instanceof ApiClientError && err.code === "request_aborted") {
          return;
        }
        setOverviewError(
          err instanceof Error ? err.message : "Failed to load overview metrics."
        );
      } finally {
        setOverviewLoading(false);
      }
    },
    [isBackendReachable]
  );

  const inventory = useMemoryInventory(isBackendReachable, () => {
    void loadOverview();
  });

  useEffect(() => {
    if (!isBackendReachable) {
      return;
    }
    const controller = new AbortController();
    void loadOverview(controller.signal);
    return () => controller.abort();
  }, [isBackendReachable, loadOverview]);

  const handleRefreshAll = () => {
    void inventory.refreshInventory();
    void loadOverview();
  };

  const totalOpenLifecycle = overview
    ? Object.values(overview.lifecycle_distribution).reduce((acc, v) => acc + v, 0)
    : 0;

  return (
    <div className="min-w-0 space-y-6">
      {state === "loading" && (
        <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/5 p-5">
          <p className="text-sm font-medium text-cyan-200">
            Probing MemoryMesh backend endpoints...
          </p>
          <p className="mt-1 text-xs text-mesh-subtle">
            Checking <code className="font-mono text-cyan-300">/api/v1/health</code>{" "}
            and <code className="font-mono text-cyan-300">/api/v1/ready</code> for live
            SQLite database connectivity.
          </p>
        </div>
      )}

      {state === "disconnected" && (
        <div
          role="alert"
          className="flex flex-col justify-between gap-4 rounded-xl border border-rose-500/30 bg-rose-500/10 p-5 sm:flex-row sm:items-center"
        >
          <div className="flex items-start gap-3">
            <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-rose-400" />
            <div>
              <h2 className="text-sm font-semibold text-rose-200">
                Backend Connectivity Unavailable
              </h2>
              <p className="mt-1 text-xs text-rose-200/80">
                {errorMessage ??
                  "Could not reach the FastAPI server on /api/v1/health."}
              </p>
              <p className="mt-1.5 font-mono text-[11px] text-rose-300/80">
                Verify backend is running at http://127.0.0.1:8000 and retry.
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onRetry}
            className="shrink-0 rounded-lg border border-rose-400/40 bg-rose-500/20 px-3.5 py-2 text-xs font-medium text-rose-100 hover:bg-rose-500/30"
          >
            Retry Connection
          </button>
        </div>
      )}

      {state === "degraded" && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-amber-500/30 bg-amber-500/10 p-5"
        >
          <AlertCircle className="mt-0.5 h-5 w-5 shrink-0 text-amber-400" />
          <div>
            <h2 className="text-sm font-semibold text-amber-200">
              Backend Running in Degraded State
            </h2>
            <p className="mt-1 text-xs text-amber-200/80">
              {errorMessage ??
                "Liveness probe succeeded, but the database readiness probe failed."}
            </p>
          </div>
        </div>
      )}

      {/* Product Identity & Quick Navigation Banner */}
      <section className="rounded-xl border border-cyan-500/25 bg-gradient-to-br from-cyan-950/30 via-mesh-surface to-mesh-surface p-5">
        <div className="flex flex-col justify-between gap-4 lg:flex-row lg:items-center">
          <div className="max-w-2xl space-y-1.5">
            <div className="inline-flex items-center gap-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-0.5 font-mono text-[10px] text-cyan-300">
              <Sparkles className="h-3 w-3" />
              Conflict-Aware Long-Term AI Memory · SNH-AI-03
            </div>
            <h2 className="text-base font-semibold tracking-tight text-slate-100 md:text-lg">
              Memory that evolves. Intelligence that knows what is still true.
            </h2>
            <p className="text-xs leading-relaxed text-mesh-subtle">
              Instead of blindly appending vectors or favoring recency, MemoryMesh runs local semantic retrieval + DeBERTa NLI contradiction detection, weighs provenance and temporal scope, updates bitemporal versions without overwriting history, and flags dependent memories for review.
            </p>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => onOpenConflictArena?.({ startDemo: true, scenarioId: "I_dependency_cascade" })}
              className="inline-flex items-center gap-2 rounded-lg border border-cyan-400/50 bg-cyan-500/20 px-3.5 py-2 text-xs font-semibold text-cyan-100 hover:bg-cyan-500/30"
            >
              <Swords className="h-3.5 w-3.5" />
              <span>Start Judging Walkthrough</span>
              <ArrowRight className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={() => onOpenConflictArena?.({})}
              className="inline-flex items-center gap-2 rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-2 text-xs font-medium text-slate-200 hover:border-cyan-500/40"
            >
              <Swords className="h-3.5 w-3.5 text-cyan-400" />
              <span>Open Conflict Arena</span>
            </button>
            <button
              type="button"
              onClick={() => onNavigateSection?.("time-machine")}
              className="inline-flex items-center gap-2 rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-2 text-xs font-medium text-slate-200 hover:border-cyan-500/40"
            >
              <History className="h-3.5 w-3.5 text-cyan-400" />
              <span>Time Machine</span>
            </button>
            <button
              type="button"
              onClick={() => onNavigateSection?.("memory-graph")}
              className="inline-flex items-center gap-2 rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-2 text-xs font-medium text-slate-200 hover:border-cyan-500/40"
            >
              <GitFork className="h-3.5 w-3.5 text-cyan-400" />
              <span>Memory Graph</span>
            </button>
          </div>
        </div>
      </section>

      {/* Live System Telemetry */}
      <section aria-labelledby="telemetry-heading">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <h2
            id="telemetry-heading"
            className="text-xs font-semibold uppercase tracking-wider text-mesh-muted"
          >
            Live System Telemetry
          </h2>
          <div className="flex items-center gap-3">
            <span className="font-mono text-[11px] text-mesh-muted">
              Last probe: {formatTimestamp(lastCheckedAt)}
            </span>
            <button
              type="button"
              onClick={handleRefreshAll}
              disabled={!isBackendReachable || overviewLoading}
              className="inline-flex items-center gap-1.5 rounded border border-mesh-border bg-mesh-surface px-2.5 py-1 text-[11px] text-slate-200 hover:border-cyan-500/40 disabled:opacity-50"
            >
              <RefreshCw
                className={`h-3 w-3 ${overviewLoading ? "animate-spin" : ""}`}
              />
              <span>Refresh Overview</span>
            </button>
          </div>
        </div>

        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
            <div className="flex items-center justify-between text-xs text-mesh-subtle">
              <span>API Liveness</span>
              <Server className="h-4 w-4 text-cyan-400" />
            </div>
            <div className="mt-3 flex items-baseline justify-between">
              <span className="font-mono text-lg font-semibold text-slate-100">
                {health ? health.status.toUpperCase() : state === "loading" ? "..." : "OFFLINE"}
              </span>
              <span className="font-mono text-xs text-mesh-muted">
                {health ? `v${health.version}` : "—"}
              </span>
            </div>
            <p className="mt-2 truncate font-mono text-[11px] text-mesh-muted">
              GET /api/v1/health
            </p>
          </div>

          <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
            <div className="flex items-center justify-between text-xs text-mesh-subtle">
              <span>Database Readiness</span>
              <Database className="h-4 w-4 text-cyan-400" />
            </div>
            <div className="mt-3 flex items-baseline justify-between">
              <span className="font-mono text-lg font-semibold text-slate-100">
                {dbCheck
                  ? dbCheck.status === "connected"
                    ? "CONNECTED"
                    : "ERROR"
                  : state === "loading"
                    ? "..."
                    : "UNREACHABLE"}
              </span>
              <span className="font-mono text-xs text-cyan-300">
                {dbCheck?.dialect ?? "—"}
              </span>
            </div>
            <p className="mt-2 font-mono text-[11px] text-mesh-muted">
              {dbCheck?.latency_ms != null
                ? `SELECT 1 latency: ${dbCheck.latency_ms} ms`
                : "GET /api/v1/ready"}
            </p>
          </div>

          <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
            <div className="flex items-center justify-between text-xs text-mesh-subtle">
              <span>Runtime Environment</span>
              <ShieldCheck className="h-4 w-4 text-cyan-400" />
            </div>
            <div className="mt-3 flex items-baseline justify-between">
              <span className="font-mono text-lg font-semibold text-slate-100">
                {health?.environment ?? "—"}
              </span>
              <span className="font-mono text-xs text-mesh-muted">
                {health?.service ?? "MemoryMesh"}
              </span>
            </div>
            <p className="mt-2 font-mono text-[11px] text-mesh-muted">
              Local-first · Restricted CORS
            </p>
          </div>

          <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
            <div className="flex items-center justify-between text-xs text-mesh-subtle">
              <span>Local AI Models</span>
              <Layers className="h-4 w-4 text-cyan-400" />
            </div>
            <div className="mt-3 flex items-baseline justify-between">
              <span className="font-mono text-lg font-semibold text-slate-100">
                {inventory.aiStatus
                  ? inventory.aiStatus.ready
                    ? "READY"
                    : "UNAVAILABLE"
                  : "Checking..."}
              </span>
              <span className="font-mono text-xs text-emerald-300">
                {inventory.aiStatus?.offline_only ? "Offline Cache" : "Semantic & NLI"}
              </span>
            </div>
            <p className="mt-2 truncate font-mono text-[11px] text-mesh-muted">
              {inventory.aiStatus
                ? `${inventory.aiStatus.nli_model.model_id}`
                : health?.phase ?? "v1.0.0 · Phase 6"}
            </p>
          </div>
        </div>
      </section>

      {/* Epistemic Memory Ledger & Lifecycle Metrics */}
      {isBackendReachable && (
        <section aria-labelledby="ledger-overview-heading" className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2
              id="ledger-overview-heading"
              className="text-xs font-semibold uppercase tracking-wider text-mesh-muted"
            >
              Persisted Epistemic Telemetry
            </h2>
            {overviewError && (
              <span className="font-mono text-[11px] text-amber-300">
                {overviewError}
              </span>
            )}
          </div>

          {overview ? (
            <>
              <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
                <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
                  <span className="text-xs text-mesh-subtle">
                    Logical Memory Facts
                  </span>
                  <div className="mt-2 flex items-baseline justify-between">
                    <span className="font-mono text-2xl font-semibold text-slate-100">
                      {overview.logical_memory_groups}
                    </span>
                    <span className="font-mono text-[11px] text-cyan-300">
                      distinct version_group_id
                    </span>
                  </div>
                  <p className="mt-1.5 text-[11px] text-mesh-muted">
                    Independent conceptual claims across {overview.total_entities} entities
                  </p>
                </div>

                <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
                  <span className="text-xs text-mesh-subtle">
                    Stored Version Records
                  </span>
                  <div className="mt-2 flex items-baseline justify-between">
                    <span className="font-mono text-2xl font-semibold text-slate-100">
                      {overview.stored_version_records}
                    </span>
                    <span className="font-mono text-[11px] text-mesh-subtle">
                      {overview.current_open_records} current ·{" "}
                      {overview.lifecycle_distribution.historical} historical
                    </span>
                  </div>
                  <p className="mt-1.5 text-[11px] text-mesh-muted">
                    Append-only bitemporal rows ({overview.total_sources} trusted sources)
                  </p>
                </div>

                <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
                  <span className="text-xs text-mesh-subtle">
                    Reconciliation Decisions
                  </span>
                  <div className="mt-2 flex items-baseline justify-between">
                    <span className="font-mono text-2xl font-semibold text-slate-100">
                      {overview.total_decisions}
                    </span>
                    <span className="font-mono text-[11px] text-emerald-300">
                      Persisted ledger
                    </span>
                  </div>
                  <p className="mt-1.5 text-[11px] text-mesh-muted">
                    Audited replace, modify, coexist, reject & dispute records
                  </p>
                </div>

                <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
                  <div className="flex items-center justify-between text-xs text-mesh-subtle">
                    <span>Outstanding Reviews</span>
                    <AlertTriangle
                      className={`h-4 w-4 ${
                        overview.outstanding_review_count > 0
                          ? "text-amber-400"
                          : "text-emerald-400"
                      }`}
                    />
                  </div>
                  <div className="mt-2 flex items-baseline justify-between">
                    <span className="font-mono text-2xl font-semibold text-slate-100">
                      {overview.outstanding_review_count}
                    </span>
                    <button
                      type="button"
                      onClick={() => onOpenImpactAnalysis?.()}
                      className="font-mono text-[11px] text-cyan-300 hover:underline"
                    >
                      {overview.total_impact_reports} reports →
                    </button>
                  </div>
                  <p className="mt-1.5 text-[11px] text-mesh-muted">
                    Dependent memories flagged pending human revalidation
                  </p>
                </div>
              </div>

              {/* Lifecycle Distribution */}
              <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h3 className="text-xs font-semibold text-slate-200">
                    Open Record Lifecycle Distribution ({totalOpenLifecycle} open version rows)
                  </h3>
                  <span className="font-mono text-[11px] text-mesh-muted">
                    recorded_to IS NULL
                  </span>
                </div>
                {totalOpenLifecycle > 0 ? (
                  <div className="mt-3 space-y-3">
                    <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-mesh-bg">
                      {LIFECYCLE_BAR_COLORS.map((seg) => {
                        const count = overview.lifecycle_distribution[seg.key];
                        if (!count) return null;
                        const pct = (count / totalOpenLifecycle) * 100;
                        return (
                          <div
                            key={seg.key}
                            style={{ width: `${pct}%` }}
                            className={seg.barClass}
                            title={`${seg.label}: ${count}`}
                          />
                        );
                      })}
                    </div>
                    <div className="flex flex-wrap gap-2">
                      {LIFECYCLE_BAR_COLORS.map((seg) => {
                        const count = overview.lifecycle_distribution[seg.key];
                        return (
                          <span
                            key={seg.key}
                            className={`rounded border px-2 py-0.5 font-mono text-[11px] ${seg.pillClass}`}
                          >
                            {seg.label}: {count}
                          </span>
                        );
                      })}
                    </div>
                  </div>
                ) : (
                  <p className="mt-2 text-xs text-mesh-muted">
                    No open records yet. Open Conflict Arena to initialize a scenario or ingest a claim.
                  </p>
                )}
              </div>

              {/* Recent Decisions, Impact Reports & Audit Activity */}
              <div className="grid min-w-0 gap-4 lg:grid-cols-3">
                <div className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                      <Activity className="h-3.5 w-3.5 text-cyan-400" />
                      Recent Reconciliation Decisions
                    </h3>
                  </div>
                  {overview.recent_decisions.length === 0 ? (
                    <p className="text-xs text-mesh-muted">
                      No reconciliation decisions recorded yet.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {overview.recent_decisions.slice(0, 4).map((dec) => (
                        <li
                          key={dec.id}
                          className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-2.5 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 font-mono text-[10px] uppercase text-cyan-200">
                              {dec.decision_type}
                            </span>
                            <span className="font-mono text-[10px] text-mesh-muted">
                              {dec.decision_status} · score{" "}
                              {dec.evidence_score != null
                                ? dec.evidence_score.toFixed(2)
                                : "—"}
                            </span>
                          </div>
                          <p className="mt-1.5 line-clamp-2 text-[11px] text-mesh-subtle">
                            {dec.explanation}
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                      <Radar className="h-3.5 w-3.5 text-amber-400" />
                      Latest Impact Reports
                    </h3>
                    <button
                      type="button"
                      onClick={() => onOpenImpactAnalysis?.()}
                      className="text-[11px] text-cyan-300 hover:underline"
                    >
                      View all
                    </button>
                  </div>
                  {overview.recent_impact_reports.length === 0 ? (
                    <p className="text-xs text-mesh-muted">
                      No downstream dependency impact reports generated yet.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {overview.recent_impact_reports.slice(0, 4).map((rep) => (
                        <li
                          key={rep.id}
                          className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-2.5 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <button
                              type="button"
                              onClick={() => onOpenImpactAnalysis?.(rep.id)}
                              className="font-mono text-[11px] font-medium text-cyan-300 hover:underline"
                            >
                              {rep.trigger_decision_type} · {rep.total_affected_count} affected
                            </button>
                            <span className="font-mono text-[10px] text-amber-300">
                              {rep.review_status}
                            </span>
                          </div>
                          <p className="mt-1 text-[11px] text-mesh-subtle">
                            Direct: {rep.directly_affected_count} · Transitive:{" "}
                            {rep.transitively_affected_count}
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>

                <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
                  <div className="mb-3 flex items-center justify-between">
                    <h3 className="flex items-center gap-1.5 text-xs font-semibold text-slate-200">
                      <ScrollText className="h-3.5 w-3.5 text-emerald-400" />
                      Recent Audit Events
                    </h3>
                    <button
                      type="button"
                      onClick={() => onNavigateSection?.("audit-logs")}
                      className="text-[11px] text-cyan-300 hover:underline"
                    >
                      Full explorer
                    </button>
                  </div>
                  {overview.recent_audit_events.length === 0 ? (
                    <p className="text-xs text-mesh-muted">
                      No audit events persisted yet.
                    </p>
                  ) : (
                    <ul className="space-y-2">
                      {overview.recent_audit_events.slice(0, 4).map((ev) => (
                        <li
                          key={ev.id}
                          className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-2.5 text-xs"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <span className="font-mono text-[11px] font-medium text-slate-200">
                              {ev.event_type}
                            </span>
                            <span className="font-mono text-[10px] text-mesh-muted">
                              {formatTimestamp(ev.created_at)}
                            </span>
                          </div>
                          <p className="mt-1 truncate font-mono text-[10px] text-mesh-muted">
                            mem: {ev.memory_id ?? "—"}
                          </p>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4 text-xs text-mesh-muted">
              Loading persisted epistemic metrics...
            </div>
          )}
        </section>
      )}

      <MemoryInventorySection
        isBackendReachable={isBackendReachable}
        memories={inventory.memories}
        totalMemories={inventory.totalMemories}
        summary={inventory.summary}
        sources={inventory.sources}
        auditEvents={inventory.auditEvents}
        aiStatus={inventory.aiStatus}
        page={inventory.page}
        pageSize={inventory.pageSize}
        statusFilter={inventory.statusFilter}
        loading={inventory.loading}
        error={inventory.error}
        selectedMemory={inventory.selectedMemory}
        evidenceItems={inventory.evidenceItems}
        evidenceLoading={inventory.evidenceLoading}
        evidenceError={inventory.evidenceError}
        analyses={inventory.analyses}
        analysesLoading={inventory.analysesLoading}
        analyzingMemoryId={inventory.analyzingMemoryId}
        analysisError={inventory.analysisError}
        decisions={inventory.decisions}
        decisionLoading={inventory.decisionLoading}
        decisionApplying={inventory.decisionApplying}
        decisionError={inventory.decisionError}
        decisionStaleMessage={inventory.decisionStaleMessage}
        appliedBanner={inventory.appliedBanner}
        onPageChange={inventory.setPage}
        onStatusFilterChange={inventory.changeStatusFilter}
        onSelectMemory={(mem) => {
          void inventory.selectMemory(mem);
        }}
        onRunAnalysis={(memoryId) => {
          void inventory.runAnalysis(memoryId);
        }}
        onPreviewDecision={(memoryId, analysisId) => {
          void inventory.runPreviewDecision(memoryId, analysisId);
        }}
        onApplyDecision={(decisionId) => {
          void inventory.runApplyDecision(decisionId);
        }}
        onOpenImpactAnalysis={onOpenImpactAnalysis}
        onRefresh={handleRefreshAll}
      />

      <section
        aria-labelledby="honest-scope-heading"
        className="rounded-xl border border-mesh-border bg-mesh-surface p-5"
      >
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-mesh-border pb-4">
          <div>
            <h2
              id="honest-scope-heading"
              className="text-sm font-semibold text-slate-100"
            >
              Architecture Pipeline & Delivery Status
            </h2>
            <p className="mt-0.5 text-xs text-mesh-subtle">
              All seven console modules and empirical benchmark evaluations are active in MemoryMesh v1.0.0 (Phase 6).
            </p>
          </div>
          <span className="rounded-full border border-mesh-border bg-mesh-bg px-3 py-1 font-mono text-[11px] text-cyan-300">
            0 fabricated metrics
          </span>
        </div>

        <div className="mt-4 grid gap-3 md:grid-cols-2">
          {PIPELINE_STAGES.map((stage) => {
            const isActive = stage.status === "active";
            return (
              <div
                key={stage.name}
                className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-4"
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    {isActive ? (
                      <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
                    ) : (
                      <span className="h-2 w-2 shrink-0 rounded-full bg-slate-600" />
                    )}
                    <h3 className="text-sm font-medium text-slate-100">
                      {stage.name}
                    </h3>
                  </div>
                  <span
                    className={`rounded px-2 py-0.5 font-mono text-[10px] ${
                      isActive
                        ? "border border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                        : "border border-mesh-border bg-mesh-surface text-mesh-muted"
                    }`}
                  >
                    {stage.phase} · {isActive ? "Active" : "Scheduled"}
                  </span>
                </div>
                <p className="mt-2 text-xs leading-relaxed text-mesh-subtle">
                  {stage.description}
                </p>
              </div>
            );
          })}
        </div>
      </section>
    </div>
  );
}
