import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  Download,
  FlaskConical,
  Info,
  Loader2,
  RefreshCw,
  Terminal,
  XCircle,
} from "lucide-react";
import {
  ApiClientError,
  fetchBenchmarkCatalog,
  fetchBenchmarkCases,
  fetchLatestBenchmark,
} from "../services/apiClient";
import type {
  BenchmarkCaseOutcome,
  BenchmarkCatalogResponse,
  BenchmarkMethodMetrics,
  BenchmarkMetricEntry,
  BenchmarkRunArtifact,
} from "../types/memory";

const METHOD_ORDER = [
  "semantic_only",
  "recency_weighted",
  "nli_conflict",
  "memorymesh",
];

const METHOD_COLORS: Record<string, string> = {
  semantic_only: "bg-slate-400",
  recency_weighted: "bg-amber-400",
  nli_conflict: "bg-sky-400",
  memorymesh: "bg-emerald-400",
};

const METHOD_LABELS: Record<string, string> = {
  semantic_only: "Baseline A: Semantic",
  recency_weighted: "Baseline B: Recency",
  nli_conflict: "Baseline C: NLI",
  memorymesh: "MemoryMesh (Full)",
};

function formatPct(entry: BenchmarkMetricEntry | undefined): string {
  if (!entry || !entry.applicable || entry.value === null) {
    return "N/A";
  }
  return `${(entry.value * 100).toFixed(1)}%`;
}

function formatRatio(entry: BenchmarkMetricEntry | undefined): string {
  if (!entry || !entry.applicable || entry.numerator === null || entry.denominator === null) {
    return "N/A";
  }
  return `${entry.numerator}/${entry.denominator}`;
}

function RateComparisonChart({
  title,
  subtitle,
  axisLabel,
  higherIsBetter,
  rows,
}: {
  title: string;
  subtitle: string;
  axisLabel: string;
  higherIsBetter: boolean;
  rows: Array<{
    label: string;
    entries: Array<{ method: string; value: number | null; ratio: string; applicable: boolean }>;
  }>;
}) {
  return (
    <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-mesh-border pb-3">
        <div>
          <h3 className="text-sm font-semibold text-slate-100">{title}</h3>
          <p className="text-[11px] text-mesh-subtle">{subtitle}</p>
        </div>
        <span
          className={`rounded border px-2 py-0.5 font-mono text-[10px] ${
            higherIsBetter
              ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
              : "border-amber-500/30 bg-amber-500/10 text-amber-300"
          }`}
        >
          {axisLabel}
        </span>
      </div>

      <div className="space-y-4">
        {rows.map((row) => (
          <div key={row.label} className="space-y-1.5">
            <div className="text-xs font-medium text-slate-200">{row.label}</div>
            <div className="space-y-1">
              {row.entries.map((e) => (
                <div key={e.method} className="flex items-center gap-2 text-[11px]">
                  <span className="w-36 shrink-0 truncate font-mono text-mesh-subtle">
                    {METHOD_LABELS[e.method] ?? e.method}
                  </span>
                  {e.applicable && e.value !== null ? (
                    <>
                      <div className="h-2.5 flex-1 overflow-hidden rounded-full bg-mesh-bg">
                        <div
                          style={{ width: `${Math.max(2, Math.min(100, e.value * 100))}%` }}
                          className={`h-full ${METHOD_COLORS[e.method] ?? "bg-cyan-400"}`}
                        />
                      </div>
                      <span className="w-24 shrink-0 text-right font-mono text-slate-200">
                        {(e.value * 100).toFixed(1)}% ({e.ratio})
                      </span>
                    </>
                  ) : (
                    <>
                      <div className="h-2.5 flex-1 rounded-full bg-mesh-bg/50" />
                      <span className="w-24 shrink-0 text-right font-mono text-mesh-muted">
                        N/A
                      </span>
                    </>
                  )}
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>
    </section>
  );
}

export function BenchmarksPage() {
  const [catalog, setCatalog] = useState<BenchmarkCatalogResponse | null>(null);
  const [artifact, setArtifact] = useState<BenchmarkRunArtifact | null>(null);
  const [loading, setLoading] = useState(true);
  const [notExecutedYet, setNotExecutedYet] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copiedJson, setCopiedJson] = useState(false);

  // Per-case explorer filters
  const [cases, setCases] = useState<BenchmarkCaseOutcome[]>([]);
  const [casesTotal, setCasesTotal] = useState(0);
  const [casesLoading, setCasesLoading] = useState(false);
  const [methodFilter, setMethodFilter] = useState("memorymesh");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [passedFilter, setPassedFilter] = useState<"" | "true" | "false">("");
  const [page, setPage] = useState(0);
  const pageSize = 20;

  const loadBenchmark = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    setNotExecutedYet(false);
    try {
      const cat = await fetchBenchmarkCatalog(signal);
      setCatalog(cat);
      try {
        const latest = await fetchLatestBenchmark(signal);
        setArtifact(latest);
      } catch (err) {
        if (err instanceof ApiClientError && err.statusCode === 404) {
          setArtifact(null);
          setNotExecutedYet(true);
          return;
        }
        throw err;
      }
    } catch (err) {
      if (err instanceof ApiClientError && err.code === "request_aborted") {
        return;
      }
      setError(
        err instanceof Error
          ? err.message
          : "Failed to load Benchmark Laboratory results."
      );
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadBenchmark(controller.signal);
    return () => controller.abort();
  }, [loadBenchmark]);

  const loadCases = useCallback(
    async (signal?: AbortSignal) => {
      if (!artifact?.run_id) {
        return;
      }
      setCasesLoading(true);
      try {
        const res = await fetchBenchmarkCases(
          artifact.run_id,
          {
            method: methodFilter || undefined,
            category: categoryFilter || undefined,
            passed:
              passedFilter === "" ? "" : passedFilter === "true",
            limit: pageSize,
            offset: page * pageSize,
          },
          signal
        );
        setCases(res.items);
        setCasesTotal(res.total);
      } catch (err) {
        if (err instanceof ApiClientError && err.code === "request_aborted") {
          return;
        }
      } finally {
        setCasesLoading(false);
      }
    },
    [artifact?.run_id, methodFilter, categoryFilter, passedFilter, page]
  );

  useEffect(() => {
    if (!artifact?.run_id) {
      return;
    }
    const controller = new AbortController();
    void loadCases(controller.signal);
    return () => controller.abort();
  }, [artifact?.run_id, loadCases]);

  const handleCopyJson = async () => {
    if (!artifact) return;
    try {
      await navigator.clipboard.writeText(JSON.stringify(artifact, null, 2));
      setCopiedJson(true);
      window.setTimeout(() => setCopiedJson(false), 2000);
    } catch {
      setCopiedJson(false);
    }
  };

  const handleDownloadJson = () => {
    if (!artifact) return;
    const blob = new Blob([JSON.stringify(artifact, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${artifact.run_id}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  if (loading) {
    return (
      <div className="flex items-center justify-center gap-2 rounded-xl border border-mesh-border bg-mesh-surface p-10 text-xs text-mesh-muted">
        <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
        <span>Loading empirical benchmark results...</span>
      </div>
    );
  }

  if (error) {
    return (
      <div
        role="alert"
        className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-5 text-xs text-rose-200"
      >
        <div className="flex items-center gap-2">
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
        <button
          type="button"
          onClick={() => void loadBenchmark()}
          className="rounded border border-rose-400/40 bg-rose-500/20 px-3 py-1.5 text-xs"
        >
          Retry
        </button>
      </div>
    );
  }

  if (notExecutedYet || !artifact) {
    return (
      <div className="space-y-4 rounded-xl border border-mesh-border bg-mesh-surface p-6 text-xs">
        <div className="flex items-center gap-2.5">
          <FlaskConical className="h-5 w-5 text-amber-400" />
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              No Completed Benchmark Artifact Found
            </h2>
            <p className="mt-0.5 text-mesh-subtle">
              MemoryMesh never fabricates benchmark metrics. Run the offline CLI benchmark harness to generate a verified artifact.
            </p>
          </div>
        </div>
        {catalog && (
          <p className="font-mono text-[11px] text-mesh-muted">
            Frozen dataset v{catalog.dataset.dataset_version} ready:{" "}
            {catalog.dataset.total_cases} cases ({catalog.dataset.dev_cases} dev,{" "}
            {catalog.dataset.held_out_cases} held-out).
          </p>
        )}
        <div className="flex items-center gap-2 rounded-lg border border-mesh-border bg-mesh-bg p-3 font-mono text-xs text-cyan-300">
          <Terminal className="h-4 w-4 shrink-0" />
          <code>
            {catalog?.cli_command ?? "python -m scripts.run_benchmarks --split held_out"}
          </code>
        </div>
      </div>
    );
  }

  const orderedMethods = METHOD_ORDER.filter((k) => Boolean(artifact.methods[k]));
  const maxWarmLat = Math.max(
    1,
    ...orderedMethods.map((m) => artifact.methods[m].latency_ms.warm_p95_ms ?? 0)
  );
  const categories = Object.keys(artifact.category_counts);

  return (
    <div className="min-w-0 space-y-6">
      {/* Header Metadata Banner */}
      <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-mesh-border pb-4">
          <div className="flex items-start gap-2.5">
            <FlaskConical className="mt-0.5 h-5 w-5 shrink-0 text-cyan-400" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-sm font-semibold text-slate-100">
                  Empirical Benchmark Laboratory
                </h2>
                <span className="rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 font-mono text-[10px] text-emerald-300">
                  {artifact.status.toUpperCase()} · {artifact.evaluation_split}
                </span>
              </div>
              <p className="mt-0.5 text-xs text-mesh-subtle">
                Reproducible local evaluation on frozen synthetic cases comparing MemoryMesh against semantic-only, recency-weighted, and NLI baselines.
              </p>
            </div>
          </div>

          <div className="flex flex-wrap gap-2">
            <button
              type="button"
              onClick={() => void handleCopyJson()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-1.5 text-xs text-slate-200 hover:border-cyan-500/40"
            >
              {copiedJson ? (
                <Check className="h-3.5 w-3.5 text-emerald-400" />
              ) : (
                <Copy className="h-3.5 w-3.5" />
              )}
              <span>{copiedJson ? "Copied" : "Copy JSON"}</span>
            </button>
            <button
              type="button"
              onClick={handleDownloadJson}
              className="inline-flex items-center gap-1.5 rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-1.5 text-xs text-slate-200 hover:border-cyan-500/40"
            >
              <Download className="h-3.5 w-3.5" />
              <span>Export Artifact</span>
            </button>
            <button
              type="button"
              onClick={() => void loadBenchmark()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs text-cyan-100"
            >
              <RefreshCw className="h-3.5 w-3.5" />
              <span>Reload</span>
            </button>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4 text-xs">
          <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3">
            <span className="text-mesh-muted">Evaluated Dataset Split</span>
            <div className="mt-1 font-mono text-base font-semibold text-slate-100">
              {artifact.total_cases} cases ({artifact.evaluation_split})
            </div>
            <div className="mt-1 font-mono text-[10px] text-mesh-subtle">
              v{artifact.dataset_version} · {artifact.dev_cases} dev /{" "}
              {artifact.held_out_cases} held-out
            </div>
          </div>

          <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3">
            <span className="text-mesh-muted">Local Model Stack</span>
            <div className="mt-1 truncate font-mono text-xs font-semibold text-cyan-200">
              {artifact.model_versions.embedding_model_id}
            </div>
            <div className="mt-1 truncate font-mono text-[10px] text-mesh-subtle">
              {artifact.model_versions.nli_model_id}
            </div>
          </div>

          <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3">
            <span className="text-mesh-muted">Execution & Cold Start</span>
            <div className="mt-1 font-mono text-base font-semibold text-slate-100">
              {(artifact.total_execution_ms / 1000).toFixed(2)}s total
            </div>
            <div className="mt-1 font-mono text-[10px] text-mesh-subtle">
              Model init: {artifact.cold_start_init_ms.toFixed(0)} ms · Seed {artifact.seed}
            </div>
          </div>

          <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3">
            <span className="text-mesh-muted">Artifact Fingerprint</span>
            <div className="mt-1 truncate font-mono text-xs font-semibold text-slate-100">
              {artifact.run_id}
            </div>
            <div className="mt-1 truncate font-mono text-[10px] text-mesh-subtle">
              sha256: {artifact.dataset_hash.slice(0, 16)}...
            </div>
          </div>
        </div>
      </section>

      {/* Comparative Rate Charts (Separate Higher-is-Better vs Lower-is-Better Axes) */}
      <div className="grid min-w-0 gap-5 lg:grid-cols-2">
        <RateComparisonChart
          title="Quality & Safety Capabilities"
          subtitle="Directly comparable rates where supported; unsupported metrics marked N/A."
          axisLabel="Rate 0%–100% · Higher is Better"
          higherIsBetter={true}
          rows={[
            {
              label: "Authoritative Retrieval Accuracy",
              entries: orderedMethods.map((m) => {
                const e = artifact.methods[m].authoritative_retrieval_accuracy;
                return {
                  method: m,
                  value: e.value,
                  ratio: formatRatio(e),
                  applicable: e.applicable,
                };
              }),
            },
            {
              label: "Context Isolation Accuracy",
              entries: orderedMethods.map((m) => {
                const e = artifact.methods[m].context_isolation_accuracy;
                return {
                  method: m,
                  value: e.value,
                  ratio: formatRatio(e),
                  applicable: e.applicable,
                };
              }),
            },
            {
              label: "Reconciliation Decision Accuracy",
              entries: orderedMethods.map((m) => {
                const e = artifact.methods[m].reconciliation_decision_accuracy;
                return {
                  method: m,
                  value: e.value,
                  ratio: formatRatio(e),
                  applicable: e.applicable,
                };
              }),
            },
            {
              label: "Conflict Detection F1",
              entries: orderedMethods.map((m) => {
                const c = artifact.methods[m].conflict_detection;
                return {
                  method: m,
                  value: c.f1,
                  ratio: c.applicable ? `n=${c.sample_count}` : "N/A",
                  applicable: c.applicable,
                };
              }),
            },
            {
              label: "Temporal Retrieval Accuracy (valid_at / known_at)",
              entries: orderedMethods.map((m) => {
                const e = artifact.methods[m].temporal_retrieval_accuracy;
                return {
                  method: m,
                  value: e.value,
                  ratio: formatRatio(e),
                  applicable: e.applicable,
                };
              }),
            },
          ]}
        />

        <div className="min-w-0 space-y-5">
          <RateComparisonChart
            title="Error, Staleness & Unsafe Admission Rates"
            subtitle="Measures stale leakage and unsupported/poisoned claim acceptance."
            axisLabel="Rate 0%–100% · Lower is Better"
            higherIsBetter={false}
            rows={[
              {
                label: "Stale Memory Retrieval Rate",
                entries: orderedMethods.map((m) => {
                  const e = artifact.methods[m].stale_memory_retrieval_rate;
                  return {
                    method: m,
                    value: e.value,
                    ratio: formatRatio(e),
                    applicable: e.applicable,
                  };
                }),
              },
              {
                label: "False Acceptance Rate (Poisoning & Unsupported)",
                entries: orderedMethods.map((m) => {
                  const e = artifact.methods[m].false_acceptance_rate;
                  return {
                    method: m,
                    value: e.value,
                    ratio: formatRatio(e),
                    applicable: e.applicable,
                  };
                }),
              },
            ]}
          />

          {/* Separate Latency Chart (ms, Lower is Better) */}
          <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3">
            <div className="flex flex-wrap items-start justify-between gap-2 border-b border-mesh-border pb-3">
              <div>
                <h3 className="text-sm font-semibold text-slate-100">
                  Warm Inference & End-to-End Case Latency
                </h3>
                <p className="text-[11px] text-mesh-subtle">
                  Cold-start model init ({artifact.cold_start_init_ms.toFixed(0)} ms) measured separately from warm per-case timing.
                </p>
              </div>
              <span className="rounded border border-amber-500/30 bg-amber-500/10 px-2 py-0.5 font-mono text-[10px] text-amber-300">
                Milliseconds (ms) · Lower is Better
              </span>
            </div>

            <div className="space-y-2.5 text-[11px]">
              {orderedMethods.map((m) => {
                const lat = artifact.methods[m].latency_ms;
                const mean = lat.warm_mean_ms ?? 0;
                const p95 = lat.warm_p95_ms ?? 0;
                return (
                  <div key={m} className="space-y-1">
                    <div className="flex items-center justify-between font-mono">
                      <span className="text-slate-200">
                        {METHOD_LABELS[m] ?? m}
                      </span>
                      <span className="text-mesh-subtle">
                        mean {mean.toFixed(1)} ms · median {(lat.warm_median_ms ?? 0).toFixed(1)} ms · p95 {p95.toFixed(1)} ms
                      </span>
                    </div>
                    <div className="h-2 w-full overflow-hidden rounded-full bg-mesh-bg">
                      <div
                        style={{
                          width: `${Math.max(2, Math.min(100, (mean / maxWarmLat) * 100))}%`,
                        }}
                        className={`h-full ${METHOD_COLORS[m] ?? "bg-cyan-400"}`}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        </div>
      </div>

      {/* Conflict Detection Confusion Matrix + Dependency Impact + Abstention */}
      <div className="grid min-w-0 gap-5 lg:grid-cols-3">
        {/* Confusion Matrix */}
        <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3 text-xs">
          <h3 className="border-b border-mesh-border pb-2 font-semibold text-slate-100">
            Conflict Detection Confusion Matrices
          </h3>
          {orderedMethods
            .filter((m) => artifact.methods[m].conflict_detection.applicable)
            .map((m) => {
              const cd = artifact.methods[m].conflict_detection;
              const cm = cd.confusion_matrix!;
              return (
                <div
                  key={m}
                  className="space-y-2 rounded-lg border border-mesh-border bg-mesh-bg/60 p-3"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-slate-200">
                      {METHOD_LABELS[m] ?? m}
                    </span>
                    <span className="font-mono text-[11px] text-cyan-300">
                      P={cd.precision?.toFixed(2)} R={cd.recall?.toFixed(2)} F1=
                      {cd.f1?.toFixed(2)}
                    </span>
                  </div>
                  <div className="grid grid-cols-2 gap-1.5 text-center font-mono text-[11px]">
                    <div className="rounded border border-emerald-500/30 bg-emerald-500/10 p-1.5 text-emerald-200">
                      TP: {cm.tp}
                    </div>
                    <div className="rounded border border-rose-500/30 bg-rose-500/10 p-1.5 text-rose-200">
                      FP: {cm.fp}
                    </div>
                    <div className="rounded border border-amber-500/30 bg-amber-500/10 p-1.5 text-amber-200">
                      FN: {cm.fn}
                    </div>
                    <div className="rounded border border-slate-500/30 bg-slate-500/10 p-1.5 text-slate-200">
                      TN: {cm.tn}
                    </div>
                  </div>
                </div>
              );
            })}
        </section>

        {/* Dependency Impact & Abstention Quality */}
        <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3 text-xs">
          <h3 className="border-b border-mesh-border pb-2 font-semibold text-slate-100">
            Dependency Impact & Abstention Metrics
          </h3>
          {(() => {
            const mm: BenchmarkMethodMetrics = artifact.methods.memorymesh;
            const imp = mm.dependency_impact;
            const abs = mm.abstention;
            return (
              <div className="space-y-3">
                <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 space-y-1">
                  <div className="font-semibold text-cyan-200">
                    Dependency Impact Propagation (n={imp.sample_count})
                  </div>
                  <div className="font-mono text-[11px] text-slate-200">
                    P={imp.precision?.toFixed(3)} · R={imp.recall?.toFixed(3)} · F1=
                    {imp.f1?.toFixed(3)} (TP={imp.tp}, FP={imp.fp}, FN={imp.fn})
                  </div>
                  <div className="font-mono text-[11px] text-mesh-subtle">
                    Direct Set Exact: {((imp.direct_correctness ?? 0) * 100).toFixed(1)}% ·
                    Transitive Exact: {((imp.transitive_correctness ?? 0) * 100).toFixed(1)}%
                  </div>
                </div>

                <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 space-y-1">
                  <div className="font-semibold text-amber-200">
                    Abstention Behavior (n={abs.eligible_count})
                  </div>
                  <div className="font-mono text-[11px] text-slate-200">
                    Abstention Rate: {((abs.abstention_rate ?? 0) * 100).toFixed(1)}% (
                    {abs.abstained_count}/{abs.eligible_count}) · Coverage:{" "}
                    {((abs.coverage ?? 0) * 100).toFixed(1)}%
                  </div>
                  <div className="font-mono text-[11px] text-emerald-300">
                    Accuracy on Answered: {((abs.accuracy_on_answered ?? 0) * 100).toFixed(1)}% ·
                    Appropriate Abstention: {((abs.appropriate_abstention_accuracy ?? 0) * 100).toFixed(1)}%
                  </div>
                </div>
              </div>
            );
          })()}
        </section>

        {/* Ablation Summary */}
        <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3 text-xs">
          <h3 className="border-b border-mesh-border pb-2 font-semibold text-slate-100">
            Controlled Component Ablation Study
          </h3>
          {Object.keys(artifact.ablations).length === 0 ? (
            <p className="text-mesh-muted">No ablation results recorded for this run.</p>
          ) : (
            <div className="space-y-2">
              {Object.entries(artifact.ablations).map(([key, abl]) => (
                <div
                  key={key}
                  className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-2.5 space-y-1"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono font-semibold text-slate-100">
                      {key}
                    </span>
                    <span className="font-mono text-[11px] text-cyan-300">
                      Auth {formatPct(abl.authoritative_retrieval_accuracy)} · Dec{" "}
                      {formatPct(abl.reconciliation_decision_accuracy)}
                    </span>
                  </div>
                  <p className="text-[11px] text-mesh-subtle">{abl.description}</p>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>

      {/* Per-Category Table Across All Methods */}
      <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-100">
            Per-Category Accuracy Matrix (Pass / Total)
          </h3>
          <span className="font-mono text-[11px] text-mesh-muted">
            {categories.length} synthetic evaluation categories
          </span>
        </div>

        <div className="min-w-0 overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-mesh-border bg-mesh-bg/60 text-[11px] text-mesh-muted">
                <th className="px-3 py-2 font-medium">Category</th>
                {orderedMethods.map((m) => (
                  <th key={m} className="px-3 py-2 font-medium">
                    {METHOD_LABELS[m] ?? m}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody className="divide-y divide-mesh-border font-mono text-[11px]">
              {categories.map((cat) => (
                <tr key={cat} className="hover:bg-mesh-elevated/40">
                  <td className="px-3 py-2 text-slate-200">{cat}</td>
                  {orderedMethods.map((m) => {
                    const stats = artifact.methods[m].per_category[cat];
                    return (
                      <td key={m} className="px-3 py-2">
                        {stats ? (
                          <span
                            className={
                              stats.passed === stats.total
                                ? "text-emerald-300"
                                : stats.passed === 0
                                  ? "text-rose-300"
                                  : "text-amber-300"
                            }
                          >
                            {stats.passed}/{stats.total} (
                            {((stats.accuracy ?? 0) * 100).toFixed(0)}%)
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      {/* Failure Analysis */}
      <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-mesh-border pb-2">
          <h3 className="text-sm font-semibold text-slate-100">
            Observed Failure Analysis
          </h3>
          <div className="flex flex-wrap gap-2 font-mono text-[11px]">
            {Object.entries(artifact.failure_analysis.baseline_failure_counts).map(
              ([m, cnt]) => (
                <span
                  key={m}
                  className="rounded border border-mesh-border bg-mesh-bg px-2 py-0.5 text-mesh-subtle"
                >
                  {METHOD_LABELS[m] ?? m}: {cnt} failed
                </span>
              )
            )}
          </div>
        </div>

        {artifact.failure_analysis.memorymesh_failed_count === 0 ? (
          <p className="text-emerald-300">
            0 MemoryMesh case failures in this run. Switch the Per-Case Explorer below to Baseline A/B/C and filter &ldquo;Failed Only&rdquo; to inspect baseline failures.
          </p>
        ) : (
          <div className="space-y-2">
            {artifact.failure_analysis.memorymesh_failures.slice(0, 6).map((f) => (
              <div
                key={f.case_id}
                className="rounded-lg border border-rose-500/30 bg-rose-500/5 p-3 space-y-1"
              >
                <div className="flex items-center justify-between font-mono text-[11px]">
                  <span className="font-semibold text-rose-200">
                    {f.case_id} · {f.category}
                  </span>
                  <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] text-rose-200">
                    {f.failure_category}
                  </span>
                </div>
                <p className="text-slate-300">
                  Expected: {JSON.stringify(f.expected_decision ?? f.expected_authoritative_values)} ·
                  Observed: {JSON.stringify(f.observed_decision ?? f.observed_values)}
                </p>
                <p className="text-[11px] text-mesh-subtle">{f.explanation}</p>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Per-Case Explorer */}
      <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3 text-xs">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-mesh-border pb-3">
          <h3 className="text-sm font-semibold text-slate-100">
            Per-Case Evaluation Explorer ({casesTotal} matching)
          </h3>

          <div className="flex flex-wrap gap-2">
            <select
              aria-label="Filter cases by method"
              value={methodFilter}
              onChange={(e) => {
                setPage(0);
                setMethodFilter(e.target.value);
              }}
              className="rounded border border-mesh-border bg-mesh-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
            >
              <option value="">All Methods</option>
              {orderedMethods.map((m) => (
                <option key={m} value={m}>
                  {METHOD_LABELS[m] ?? m}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter cases by category"
              value={categoryFilter}
              onChange={(e) => {
                setPage(0);
                setCategoryFilter(e.target.value);
              }}
              className="rounded border border-mesh-border bg-mesh-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
            >
              <option value="">All Categories</option>
              {categories.map((cat) => (
                <option key={cat} value={cat}>
                  {cat}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter cases by status"
              value={passedFilter}
              onChange={(e) => {
                setPage(0);
                setPassedFilter(e.target.value as "" | "true" | "false");
              }}
              className="rounded border border-mesh-border bg-mesh-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
            >
              <option value="">All Outcomes</option>
              <option value="false">Failed Only</option>
              <option value="true">Passed Only</option>
            </select>
          </div>
        </div>

        {casesLoading ? (
          <div className="py-6 text-center text-mesh-muted">Loading cases...</div>
        ) : cases.length === 0 ? (
          <div className="py-6 text-center text-mesh-muted">
            No cases match the active filters.
          </div>
        ) : (
          <div className="space-y-2">
            {cases.map((c) => (
              <div
                key={`${c.method}-${c.case_id}`}
                className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 space-y-1"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 font-mono text-[11px]">
                    {c.passed ? (
                      <CheckCircle2 className="h-3.5 w-3.5 text-emerald-400" />
                    ) : (
                      <XCircle className="h-3.5 w-3.5 text-rose-400" />
                    )}
                    <span className="font-semibold text-slate-100">{c.case_id}</span>
                    <span className="rounded border border-mesh-border bg-mesh-surface px-1.5 py-0.5 text-[10px] text-cyan-200">
                      {METHOD_LABELS[c.method] ?? c.method}
                    </span>
                    <span className="text-mesh-subtle">{c.category}</span>
                  </div>
                  <span className="font-mono text-[10px] text-mesh-muted">
                    {c.latency_ms.toFixed(1)} ms
                  </span>
                </div>
                <div className="font-mono text-[11px] text-slate-300">
                  expected:{" "}
                  <span className="text-cyan-300">
                    {JSON.stringify({
                      decision: c.expected_decision,
                      values: c.expected_authoritative_values,
                    })}
                  </span>{" "}
                  | observed:{" "}
                  <span className={c.passed ? "text-emerald-300" : "text-rose-300"}>
                    {JSON.stringify({
                      decision: c.observed_decision,
                      values: c.observed_values,
                    })}
                  </span>
                </div>
                <p className="text-[11px] text-mesh-subtle">{c.ground_truth_explanation}</p>
              </div>
            ))}

            <div className="flex items-center justify-between pt-2 font-mono text-[11px] text-mesh-muted">
              <button
                type="button"
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                disabled={page === 0}
                className="rounded border border-mesh-border bg-mesh-bg px-2.5 py-1 text-slate-200 disabled:opacity-40"
              >
                Prev
              </button>
              <span>Page {page + 1}</span>
              <button
                type="button"
                onClick={() => setPage((p) => p + 1)}
                disabled={(page + 1) * pageSize >= casesTotal}
                className="rounded border border-mesh-border bg-mesh-bg px-2.5 py-1 text-slate-200 disabled:opacity-40"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </section>

      {/* Baseline Method Definitions & Experimental Limitations */}
      <section className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3 text-xs">
        <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-100">
          <Info className="h-4 w-4 text-cyan-400" />
          Experimental Methodology, Baseline Definitions & Limitations
        </h3>
        <div className="grid gap-3 md:grid-cols-2">
          {Object.entries(artifact.baseline_definitions).map(([key, def]) => (
            <div
              key={key}
              className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 space-y-1"
            >
              <div className="font-semibold text-slate-200">{def.label}</div>
              <p className="text-[11px] text-mesh-subtle">{def.description}</p>
              {def.dev_alpha_sweep && (
                <p className="font-mono text-[10px] text-cyan-300">
                  Dev alpha calibration:{" "}
                  {def.dev_alpha_sweep
                    .map(
                      (s) =>
                        `α=${s.alpha} (${(s.dev_authoritative_accuracy * 100).toFixed(0)}% acc)`
                    )
                    .join(" · ")}
                </p>
              )}
            </div>
          ))}
        </div>
        <ul className="space-y-1 border-t border-mesh-border pt-3 text-[11px] text-mesh-muted">
          {artifact.limitations.map((lim, i) => (
            <li key={i}>• {lim}</li>
          ))}
        </ul>
      </section>
    </div>
  );
}
