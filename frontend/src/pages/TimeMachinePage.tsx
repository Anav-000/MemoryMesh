import { useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  AlertTriangle,
  Clock,
  Columns2,
  FileText,
  GitCommitHorizontal,
  History,
  Info,
  Loader2,
  Search,
} from "lucide-react";
import { StructuredValueBlock } from "../components/StructuredValueBlock";
import { formatMemoryValuePretty } from "../services/valueFormatter";
import {
  ApiClientError,
  fetchEntities,
  fetchMemoryVersions,
  queryTemporalMemories,
} from "../services/apiClient";
import type {
  EntityItem,
  MemoryVersionLineageResponse,
  TemporalMemoryItem,
  TemporalQueryResponse,
} from "../types/memory";

export interface TimeMachinePageProps {
  initialEntityName?: string | null;
  initialValidAt?: string | null;
}

const OUTCOME_BADGES: Record<string, string> = {
  currently_authoritative_fact:
    "border-emerald-500/40 bg-emerald-500/15 text-emerald-200",
  historically_valid_fact:
    "border-cyan-500/40 bg-cyan-500/15 text-cyan-200",
  unresolved_conflict: "border-rose-500/40 bg-rose-500/15 text-rose-200",
  unknown_fact: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  no_matching_memory: "border-slate-500/40 bg-slate-500/15 text-slate-300",
};

function formatUtc(iso: string | null | undefined): string {
  if (!iso) {
    return "Open-ended / Current";
  }
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) {
    return iso;
  }
  return d.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}

function TemporalVersionCard({
  item,
  isDisputed = false,
  onInspectLineage,
  lineageLoadingId,
}: {
  item: TemporalMemoryItem;
  isDisputed?: boolean;
  onInspectLineage?: (memoryId: string) => void;
  lineageLoadingId?: string | null;
}) {
  const { memory, evidences, decision_references } = item;
  return (
    <div
      className={`rounded-xl border p-4 space-y-3 text-xs ${
        isDisputed
          ? "border-rose-500/40 bg-rose-500/5"
          : "border-mesh-border bg-mesh-surface"
      }`}
    >
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-mesh-border pb-2.5">
        <div>
          <div className="flex items-center gap-2">
            <span className="font-semibold text-slate-100">
              {memory.entity.canonical_name}
            </span>
            <span className="font-mono text-cyan-300">
              {memory.normalized_predicate}
            </span>
            <span className="rounded border border-mesh-border bg-mesh-bg px-1.5 py-0.5 font-mono text-[10px] text-mesh-subtle">
              v{memory.version_number}
            </span>
          </div>
          <p className="mt-1 text-slate-200">{memory.statement}</p>
        </div>

        <div className="flex items-center gap-2">
          <span
            className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${
              memory.recorded_to === null
                ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                : "border-slate-500/40 bg-slate-800/70 text-slate-300"
            }`}
          >
            {memory.recorded_to === null ? "Current Recorded" : "Older Recorded"}
          </span>
          <span className="rounded border border-mesh-border bg-mesh-bg px-2 py-0.5 font-mono text-[10px] text-slate-200">
            {memory.status}
          </span>
          {onInspectLineage && (
            <button
              type="button"
              onClick={() => onInspectLineage(memory.id)}
              disabled={lineageLoadingId === memory.id}
              className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 font-mono text-[10px] text-cyan-200 hover:bg-cyan-500/20 disabled:opacity-50"
            >
              <GitCommitHorizontal className="h-3 w-3" />
              {lineageLoadingId === memory.id ? "Loading..." : "Version Lineage"}
            </button>
          )}
        </div>
      </div>

      <div className="grid gap-2 sm:grid-cols-3 font-mono text-[11px]">
        <div className="min-w-0 space-y-1.5">
          <StructuredValueBlock
            value={memory.value}
            label="Value"
            compact
          />
          <div className="px-1 text-[10px] text-mesh-muted break-words">
            ctx={memory.canonical_context_key}
          </div>
          <div className="px-1 text-[10px] text-mesh-muted break-all">
            id={memory.id.slice(0, 8)}… · group={memory.version_group_id.slice(0, 8)}…
          </div>
        </div>

        <div className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-2.5">
          <div className="text-[10px] uppercase text-mesh-muted">
            Valid Time [start, end)
          </div>
          <div className="mt-1 text-slate-200">{formatUtc(memory.valid_from)}</div>
          <div className="text-mesh-subtle">to {formatUtc(memory.valid_to)}</div>
        </div>

        <div className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-2.5">
          <div className="text-[10px] uppercase text-mesh-muted">
            Recorded Time [start, end)
          </div>
          <div className="mt-1 text-slate-200">{formatUtc(memory.recorded_from)}</div>
          <div className="text-mesh-subtle">to {formatUtc(memory.recorded_to)}</div>
        </div>
      </div>

      {evidences.length > 0 && (
        <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 space-y-1.5">
          <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-mesh-muted">
            <FileText className="h-3.5 w-3.5 text-cyan-400" />
            <span>Preserved Evidence & Source Provenance</span>
          </div>
          {evidences.map((ev) => (
            <div key={ev.id} className="space-y-0.5 text-[11px]">
              <p className="text-slate-200">{ev.original_text}</p>
              <div className="font-mono text-[10px] text-mesh-subtle">
                Source: <span className="text-cyan-300">{ev.source.name}</span> (
                {ev.source.source_type}, heuristic weight {ev.source.trust_weight})
              </div>
            </div>
          ))}
        </div>
      )}

      {decision_references.length > 0 && (
        <div className="font-mono text-[10px] text-mesh-muted">
          Applied Decisions: {decision_references.join(", ")}
        </div>
      )}
    </div>
  );
}

export function TimeMachinePage({
  initialEntityName = null,
  initialValidAt = null,
}: TimeMachinePageProps) {
  const [entities, setEntities] = useState<EntityItem[]>([]);
  const [entityName, setEntityName] = useState(initialEntityName ?? "Server A");
  const [predicate, setPredicate] = useState(initialEntityName ? "" : "python_version");
  const [contextInput, setContextInput] = useState(
    initialEntityName ? "" : '{"environment":"production"}'
  );
  const [validAtInput, setValidAtInput] = useState(initialValidAt ?? "");
  const [knownAtInput, setKnownAtInput] = useState("");
  const [compareKnownAtMode, setCompareKnownAtMode] = useState(false);
  const [knownAtCompareInput, setKnownAtCompareInput] = useState("");
  const [includeDisputed, setIncludeDisputed] = useState(true);

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<TemporalQueryResponse | null>(null);
  const [compareResult, setCompareResult] = useState<TemporalQueryResponse | null>(
    null
  );

  // Version lineage timeline drawer state
  const [lineage, setLineage] = useState<MemoryVersionLineageResponse | null>(null);
  const [lineageLoadingId, setLineageLoadingId] = useState<string | null>(null);
  const [lineageError, setLineageError] = useState<string | null>(null);

  useEffect(() => {
    if (initialEntityName) {
      setEntityName(initialEntityName);
      setPredicate("");
      setContextInput("");
    }
    if (initialValidAt !== null && initialValidAt !== undefined) {
      setValidAtInput(initialValidAt);
    }
  }, [initialEntityName, initialValidAt]);

  useEffect(() => {
    const controller = new AbortController();
    fetchEntities(controller.signal)
      .then((res) => {
        setEntities(res.items);
      })
      .catch(() => {});
    return () => controller.abort();
  }, []);

  const handleInspectLineage = async (memoryId: string) => {
    setLineageLoadingId(memoryId);
    setLineageError(null);
    try {
      const res = await fetchMemoryVersions(memoryId);
      setLineage(res);
    } catch (err) {
      setLineageError(
        err instanceof Error
          ? err.message
          : "Failed to load chronological version lineage."
      );
    } finally {
      setLineageLoadingId(null);
    }
  };

  const handleRetrieve = async (event: FormEvent) => {
    event.preventDefault();
    setError(null);
    setLineage(null);
    setCompareResult(null);

    let parsedContext: Record<string, unknown> | null = null;
    if (contextInput.trim()) {
      try {
        const raw: unknown = JSON.parse(contextInput.trim());
        if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
          setError("Context filter must be a valid JSON object.");
          return;
        }
        parsedContext = raw as Record<string, unknown>;
      } catch {
        setError("Context filter contains invalid JSON syntax.");
        return;
      }
    }

    const parseTs = (raw: string, label: string): string | null | undefined => {
      if (!raw.trim()) {
        return null;
      }
      const dt = new Date(raw.trim());
      if (Number.isNaN(dt.getTime())) {
        setError(`${label} must be a valid ISO-8601 UTC timestamp.`);
        return undefined;
      }
      return dt.toISOString();
    };

    const validAtIso = parseTs(validAtInput, "valid_at");
    if (validAtIso === undefined) {
      return;
    }
    const knownAtIso = parseTs(knownAtInput, "known_at");
    if (knownAtIso === undefined) {
      return;
    }
    let knownAtCompareIso: string | null = null;
    if (compareKnownAtMode) {
      const parsedCompare = parseTs(knownAtCompareInput, "compare known_at");
      if (parsedCompare === undefined) {
        return;
      }
      knownAtCompareIso = parsedCompare;
    }

    setLoading(true);
    try {
      const primaryPromise = queryTemporalMemories({
        entity_name: entityName.trim() || null,
        predicate: predicate.trim() || null,
        context: parsedContext,
        valid_at: validAtIso,
        known_at: knownAtIso,
        include_disputed: includeDisputed,
      });

      if (compareKnownAtMode) {
        const [primaryRes, secondaryRes] = await Promise.all([
          primaryPromise,
          queryTemporalMemories({
            entity_name: entityName.trim() || null,
            predicate: predicate.trim() || null,
            context: parsedContext,
            valid_at: validAtIso,
            known_at: knownAtCompareIso,
            include_disputed: includeDisputed,
          }),
        ]);
        setResult(primaryRes);
        setCompareResult(secondaryRes);
      } else {
        const response = await primaryPromise;
        setResult(response);
      }
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Failed to execute bitemporal Time Machine query."
      );
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-mesh-border bg-mesh-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-mesh-border pb-4">
          <div className="flex items-center gap-2.5">
            <History className="h-5 w-5 text-cyan-400" />
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Bitemporal Memory Time Machine
              </h2>
              <p className="text-xs text-mesh-subtle">
                Reconstruct what was valid in the real world (
                <code className="font-mono text-cyan-300">valid_at</code>) using only
                what MemoryMesh had recorded at (
                <code className="font-mono text-cyan-300">known_at</code>).
              </p>
            </div>
          </div>
          <span className="rounded border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-1 font-mono text-[11px] text-emerald-300">
            v1.0.0 · Live
          </span>
        </div>

        {/* Bitemporal Semantics Explainer */}
        <div className="mt-4 grid gap-3 rounded-lg border border-cyan-500/20 bg-cyan-500/5 p-3 text-[11px] md:grid-cols-2">
          <div className="flex items-start gap-2">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
            <div>
              <span className="font-semibold text-cyan-200">
                Validity Time (valid_at)
              </span>
              <p className="mt-0.5 text-mesh-subtle">
                When a claim was true in the real world. Set this before an upgrade to answer what version ran then.
              </p>
            </div>
          </div>
          <div className="flex items-start gap-2">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-400" />
            <div>
              <span className="font-semibold text-emerald-200">
                Transaction Knowledge Time (known_at)
              </span>
              <p className="mt-0.5 text-mesh-subtle">
                When MemoryMesh recorded the version. Enables auditing delayed corrections without rewriting history.
              </p>
            </div>
          </div>
        </div>

        <form onSubmit={handleRetrieve} className="mt-4 space-y-4">
          <div className="grid gap-4 md:grid-cols-3">
            <label className="block text-xs">
              <span className="font-medium text-slate-300">Entity</span>
              <input
                type="text"
                list="tm-entities-list"
                value={entityName}
                onChange={(e) => setEntityName(e.target.value)}
                placeholder="Server A"
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
              <datalist id="tm-entities-list">
                {entities.map((ent) => (
                  <option key={ent.id} value={ent.canonical_name} />
                ))}
              </datalist>
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-300">Predicate (optional)</span>
              <input
                type="text"
                value={predicate}
                onChange={(e) => setPredicate(e.target.value)}
                placeholder="python_version"
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-300">
                Context Filter (JSON, optional)
              </span>
              <input
                type="text"
                value={contextInput}
                onChange={(e) => setContextInput(e.target.value)}
                placeholder='{"environment":"production"}'
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </label>
          </div>

          <div className="grid gap-4 md:grid-cols-2">
            <label className="block text-xs">
              <div className="flex items-center justify-between">
                <span className="font-medium text-slate-300">
                  Valid At (Real-world ISO UTC, blank = now)
                </span>
                <button
                  type="button"
                  onClick={() => setValidAtInput(new Date().toISOString())}
                  className="font-mono text-[10px] text-cyan-300 hover:underline"
                >
                  Set Now
                </button>
              </div>
              <input
                type="text"
                value={validAtInput}
                onChange={(e) => setValidAtInput(e.target.value)}
                placeholder="2026-11-25T00:00:00Z"
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </label>

            <label className="block text-xs">
              <div className="flex items-center justify-between">
                <span className="font-medium text-slate-300">
                  {compareKnownAtMode
                    ? "Known At A (Earlier knowledge ISO UTC)"
                    : "Known At (Recorded knowledge ISO UTC, blank = now)"}
                </span>
                <button
                  type="button"
                  onClick={() => setKnownAtInput(new Date().toISOString())}
                  className="font-mono text-[10px] text-cyan-300 hover:underline"
                >
                  Set Now
                </button>
              </div>
              <input
                type="text"
                value={knownAtInput}
                onChange={(e) => setKnownAtInput(e.target.value)}
                placeholder="2026-11-26T00:00:00Z"
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </label>
          </div>

          {compareKnownAtMode && (
            <label className="block text-xs">
              <div className="flex items-center justify-between">
                <span className="font-medium text-cyan-200">
                  Known At B (Later knowledge ISO UTC, blank = now)
                </span>
                <button
                  type="button"
                  onClick={() => setKnownAtCompareInput(new Date().toISOString())}
                  className="font-mono text-[10px] text-cyan-300 hover:underline"
                >
                  Set Now
                </button>
              </div>
              <input
                type="text"
                value={knownAtCompareInput}
                onChange={(e) => setKnownAtCompareInput(e.target.value)}
                placeholder="Blank = current knowledge snapshot"
                className="mt-1 w-full rounded-lg border border-cyan-500/40 bg-mesh-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </label>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-4">
              <label className="inline-flex items-center gap-2 text-xs text-slate-300">
                <input
                  type="checkbox"
                  checked={includeDisputed}
                  onChange={(e) => setIncludeDisputed(e.target.checked)}
                  className="rounded border-mesh-border bg-mesh-bg text-cyan-500"
                />
                <span>Include disputed claims</span>
              </label>

              <label className="inline-flex items-center gap-2 text-xs text-cyan-200">
                <input
                  type="checkbox"
                  checked={compareKnownAtMode}
                  onChange={(e) => setCompareKnownAtMode(e.target.checked)}
                  className="rounded border-mesh-border bg-mesh-bg text-cyan-500"
                />
                <Columns2 className="h-3.5 w-3.5" />
                <span>Compare two known_at snapshots</span>
              </label>
            </div>

            <button
              type="submit"
              disabled={loading}
              className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/20 px-4 py-2 text-xs font-medium text-cyan-100 hover:bg-cyan-500/30 disabled:opacity-50"
            >
              {loading ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  <span>Querying...</span>
                </>
              ) : (
                <>
                  <Search className="h-3.5 w-3.5" />
                  <span>
                    {compareKnownAtMode
                      ? "Compare Historical Snapshots"
                      : "Retrieve Historical State"}
                  </span>
                </>
              )}
            </button>
          </div>
        </form>
      </div>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-200"
        >
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {/* Dual Known-At Side-by-Side Comparison View OR Single Result View */}
      {result && compareKnownAtMode && compareResult ? (
        <div className="grid gap-4 lg:grid-cols-2">
          {[
            { label: "Snapshot A (Earlier Known At)", data: result },
            { label: "Snapshot B (Later Known At)", data: compareResult },
          ].map(({ label, data }) => (
            <section
              key={label}
              className="space-y-3 rounded-xl border border-mesh-border bg-mesh-surface p-4"
            >
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-mesh-border pb-2.5 text-xs">
                <div>
                  <h3 className="font-semibold text-slate-100">{label}</h3>
                  <div className="font-mono text-[10px] text-mesh-muted">
                    known_at: {formatUtc(data.known_at)}
                  </div>
                </div>
                <span
                  className={`rounded border px-2 py-0.5 font-mono text-[10px] ${
                    OUTCOME_BADGES[data.outcome_state] ??
                    "border-mesh-border text-slate-200"
                  }`}
                >
                  {data.outcome_state}
                </span>
              </div>

              {data.items.length === 0 && data.disputed_items.length === 0 ? (
                <p className="text-xs text-mesh-muted">
                  No authoritative claims recorded at this knowledge timestamp.
                </p>
              ) : (
                <div className="space-y-3">
                  {data.items.map((item) => (
                    <TemporalVersionCard
                      key={item.memory.id}
                      item={item}
                      onInspectLineage={handleInspectLineage}
                      lineageLoadingId={lineageLoadingId}
                    />
                  ))}
                  {data.disputed_items.map((item) => (
                    <TemporalVersionCard
                      key={item.memory.id}
                      item={item}
                      isDisputed
                      onInspectLineage={handleInspectLineage}
                      lineageLoadingId={lineageLoadingId}
                    />
                  ))}
                </div>
              )}
            </section>
          ))}
        </div>
      ) : (
        result && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-mesh-border bg-mesh-surface p-4 text-xs">
              <div className="flex items-center gap-3">
                <Clock className="h-4 w-4 text-cyan-400" />
                <div>
                  <div className="text-[10px] uppercase tracking-wider text-mesh-muted">
                    Temporal Outcome
                  </div>
                  <span
                    className={`mt-1 inline-block rounded border px-2 py-0.5 font-mono text-[11px] ${
                      OUTCOME_BADGES[result.outcome_state] ??
                      "border-mesh-border text-slate-200"
                    }`}
                  >
                    {result.outcome_state}
                  </span>
                </div>
              </div>

              <div className="font-mono text-[11px] text-mesh-subtle text-right">
                <div>valid_at: {formatUtc(result.valid_at)}</div>
                <div>known_at: {formatUtc(result.known_at)}</div>
              </div>
            </div>

            {result.conflicts.length > 0 && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
                <div className="space-y-1">
                  <div className="font-semibold">Unresolved Conflict Detected</div>
                  {result.conflicts.map((c) => (
                    <div key={c}>{c}</div>
                  ))}
                </div>
              </div>
            )}

            {result.items.length === 0 && result.disputed_items.length === 0 ? (
              <div className="rounded-xl border border-mesh-border bg-mesh-surface p-6 text-center text-xs text-mesh-subtle">
                <p className="font-medium text-slate-300">
                  No authoritative or disputed memory matched ({result.outcome_state}).
                </p>
                <p className="mt-1">
                  Pending, quarantined, and needs_review claims are excluded from
                  authoritative Time Machine answers.
                </p>
              </div>
            ) : (
              <div className="space-y-3">
                {result.items.map((item) => (
                  <TemporalVersionCard
                    key={item.memory.id}
                    item={item}
                    onInspectLineage={handleInspectLineage}
                    lineageLoadingId={lineageLoadingId}
                  />
                ))}
                {result.disputed_items.map((item) => (
                  <TemporalVersionCard
                    key={item.memory.id}
                    item={item}
                    isDisputed
                    onInspectLineage={handleInspectLineage}
                    lineageLoadingId={lineageLoadingId}
                  />
                ))}
              </div>
            )}
          </div>
        )
      )}

      {lineageError && (
        <div
          role="alert"
          className="rounded-xl border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          {lineageError}
        </div>
      )}

      {/* Chronological Bitemporal Version Lineage Timeline */}
      {lineage && (
        <section className="rounded-xl border border-cyan-500/30 bg-mesh-surface p-4 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-mesh-border pb-2.5">
            <h3 className="flex items-center gap-2 font-semibold text-slate-100">
              <GitCommitHorizontal className="h-4 w-4 text-cyan-400" />
              Chronological Version Lineage ({lineage.total} versions)
            </h3>
            <span className="font-mono text-[10px] text-mesh-muted">
              group {lineage.version_group_id}
            </span>
          </div>

          <ol className="space-y-2.5 border-l-2 border-cyan-500/30 pl-4">
            {lineage.versions.map((ver) => (
              <li
                key={ver.memory.id}
                className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 space-y-1.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="rounded bg-cyan-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-cyan-200">
                      v{ver.memory.version_number}
                    </span>
                    <span className="font-mono text-[11px] font-semibold text-slate-100 whitespace-pre-wrap break-words">
                      {formatMemoryValuePretty(ver.memory.value)}
                    </span>
                    <span className="rounded border border-mesh-border bg-mesh-surface px-1.5 py-0.5 font-mono text-[10px] text-slate-300">
                      {ver.memory.status}
                    </span>
                    <span
                      className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                        ver.memory.recorded_to === null
                          ? "border-emerald-500/35 bg-emerald-500/10 text-emerald-300"
                          : "border-slate-600/50 bg-slate-800/60 text-slate-300"
                      }`}
                    >
                      {ver.memory.recorded_to === null ? "current" : "older tx"}
                    </span>
                  </div>
                  <span className="font-mono text-[10px] text-mesh-muted">
                    {formatUtc(ver.memory.valid_from)} → {formatUtc(ver.memory.valid_to)}
                  </span>
                </div>
                <p className="text-[11px] text-mesh-subtle">{ver.memory.statement}</p>
                <div className="font-mono text-[10px] text-mesh-muted">
                  recorded: {formatUtc(ver.memory.recorded_from)} →{" "}
                  {formatUtc(ver.memory.recorded_to)}
                </div>
              </li>
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}
