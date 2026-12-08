import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Info,
  Loader2,
  RefreshCw,
  ScrollText,
  Search,
} from "lucide-react";
import { ApiClientError, fetchAuditEventsFiltered } from "../services/apiClient";
import type { AuditEventItem } from "../types/memory";

const AUDIT_EVENT_TYPES = [
  "",
  "memory_ingested",
  "claim_analyzed",
  "reconciliation_previewed",
  "reconciliation_applied",
  "dependency_registered",
  "impact_report_created",
  "memory_flagged_for_review",
  "impact_review_resolved",
  "source_created",
];

function formatUtcTimestamp(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return iso;
  }
  return date.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}

export function AuditLogsPage() {
  const [events, setEvents] = useState<AuditEventItem[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [eventType, setEventType] = useState("");
  const [memoryIdInput, setMemoryIdInput] = useState("");
  const [requestIdInput, setRequestIdInput] = useState("");
  const [appliedFilters, setAppliedFilters] = useState({
    eventType: "",
    memoryId: "",
    requestId: "",
  });

  const [page, setPage] = useState(0);
  const pageSize = 20;
  const [expandedEventIds, setExpandedEventIds] = useState<Record<string, boolean>>(
    {}
  );

  const loadEvents = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchAuditEventsFiltered(
          {
            eventType: appliedFilters.eventType || undefined,
            memoryId: appliedFilters.memoryId || undefined,
            requestId: appliedFilters.requestId || undefined,
            limit: pageSize,
            offset: page * pageSize,
          },
          signal
        );
        setEvents(res.items);
        setTotal(res.total);
      } catch (err) {
        if (err instanceof ApiClientError && err.code === "request_aborted") {
          return;
        }
        setError(
          err instanceof Error
            ? err.message
            : "Failed to load audit log events."
        );
      } finally {
        setLoading(false);
      }
    },
    [appliedFilters, page]
  );

  useEffect(() => {
    const controller = new AbortController();
    void loadEvents(controller.signal);
    return () => controller.abort();
  }, [loadEvents]);

  const handleApplyFilters = (e: FormEvent) => {
    e.preventDefault();
    setPage(0);
    setAppliedFilters({
      eventType,
      memoryId: memoryIdInput.trim(),
      requestId: requestIdInput.trim(),
    });
  };

  const handleResetFilters = () => {
    setEventType("");
    setMemoryIdInput("");
    setRequestIdInput("");
    setPage(0);
    setAppliedFilters({ eventType: "", memoryId: "", requestId: "" });
  };

  const toggleExpanded = (id: string) => {
    setExpandedEventIds((prev) => ({ ...prev, [id]: !prev[id] }));
  };

  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="space-y-5">
      <section className="rounded-xl border border-mesh-border bg-mesh-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-mesh-border pb-4">
          <div className="flex items-center gap-2.5">
            <ScrollText className="h-5 w-5 text-cyan-400" />
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Application Audit Trail Explorer
              </h2>
              <p className="text-xs text-mesh-subtle">
                Filter persisted ingestion, AI analysis, reconciliation, dependency, and review resolution events.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void loadEvents()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/40 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Refresh</span>
          </button>
        </div>

        <p className="mt-3 flex items-start gap-2 rounded-lg border border-mesh-border bg-mesh-bg/50 px-3 py-2 text-[11px] text-mesh-muted">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
          <span>
            Audit logs are application-level append-only SQLite records (not cryptographically immutable or WORM hardware-signed).
          </span>
        </p>

        <form onSubmit={handleApplyFilters} className="mt-4 grid gap-3 md:grid-cols-4">
          <label className="block text-xs">
            <span className="text-[11px] text-mesh-subtle">Event Type</span>
            <select
              aria-label="Filter by Event Type"
              value={eventType}
              onChange={(e) => setEventType(e.target.value)}
              className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 font-mono text-xs text-slate-100"
            >
              {AUDIT_EVENT_TYPES.map((type) => (
                <option key={type || "all"} value={type}>
                  {type || "All Event Types"}
                </option>
              ))}
            </select>
          </label>

          <label className="block text-xs">
            <span className="text-[11px] text-mesh-subtle">Memory ID (UUID)</span>
            <input
              type="text"
              aria-label="Filter by Memory ID"
              value={memoryIdInput}
              onChange={(e) => setMemoryIdInput(e.target.value)}
              placeholder="Optional memory UUID"
              className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 font-mono text-xs text-slate-100"
            />
          </label>

          <label className="block text-xs">
            <span className="text-[11px] text-mesh-subtle">Request ID</span>
            <input
              type="text"
              aria-label="Filter by Request ID"
              value={requestIdInput}
              onChange={(e) => setRequestIdInput(e.target.value)}
              placeholder="Optional correlation ID"
              className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 font-mono text-xs text-slate-100"
            />
          </label>

          <div className="flex items-end gap-2">
            <button
              type="submit"
              className="inline-flex flex-1 items-center justify-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/20 px-3 py-2 text-xs font-medium text-cyan-100 hover:bg-cyan-500/30"
            >
              <Search className="h-3.5 w-3.5" />
              <span>Filter</span>
            </button>
            <button
              type="button"
              onClick={handleResetFilters}
              className="rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-2 text-xs text-slate-300 hover:border-cyan-500/40"
            >
              Reset
            </button>
          </div>
        </form>
      </section>

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-200"
        >
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      <section className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs text-mesh-subtle">
          <span>
            Showing <strong className="font-mono text-slate-100">{events.length}</strong>{" "}
            of <strong className="font-mono text-slate-100">{total}</strong> audit events
          </span>
          <div className="flex items-center gap-2 font-mono text-[11px]">
            <button
              type="button"
              onClick={() => setPage((p) => Math.max(0, p - 1))}
              disabled={page === 0 || loading}
              className="inline-flex items-center gap-1 rounded border border-mesh-border bg-mesh-bg px-2 py-1 text-slate-200 disabled:opacity-40"
            >
              <ChevronLeft className="h-3.5 w-3.5" />
              Prev
            </button>
            <span>
              Page {page + 1} / {totalPages}
            </span>
            <button
              type="button"
              onClick={() => setPage((p) => Math.min(totalPages - 1, p + 1))}
              disabled={page + 1 >= totalPages || loading}
              className="inline-flex items-center gap-1 rounded border border-mesh-border bg-mesh-bg px-2 py-1 text-slate-200 disabled:opacity-40"
            >
              Next
              <ChevronRight className="h-3.5 w-3.5" />
            </button>
          </div>
        </div>

        {loading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-xs text-mesh-muted">
            <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
            <span>Loading audit records...</span>
          </div>
        ) : events.length === 0 ? (
          <div className="rounded-lg border border-dashed border-mesh-border bg-mesh-bg/40 p-8 text-center text-xs text-mesh-muted">
            No audit events match the active filters.
          </div>
        ) : (
          <div className="space-y-2.5">
            {events.map((ev) => {
              const isExpanded = Boolean(expandedEventIds[ev.id]);
              return (
                <article
                  key={ev.id}
                  className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[11px] font-semibold text-cyan-200">
                        {ev.event_type}
                      </span>
                      <span className="font-mono text-[11px] text-mesh-muted">
                        {formatUtcTimestamp(ev.created_at)}
                      </span>
                    </div>

                    <button
                      type="button"
                      onClick={() => toggleExpanded(ev.id)}
                      className="inline-flex items-center gap-1 font-mono text-[11px] text-cyan-300 hover:underline"
                    >
                      {isExpanded ? (
                        <>
                          <ChevronUp className="h-3.5 w-3.5" />
                          Hide Payload
                        </>
                      ) : (
                        <>
                          <ChevronDown className="h-3.5 w-3.5" />
                          Inspect Payload
                        </>
                      )}
                    </button>
                  </div>

                  <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[10px] text-mesh-muted">
                    <span>event_id: {ev.id}</span>
                    <span>memory_id: {ev.memory_id ?? "—"}</span>
                    <span>request_id: {ev.request_id ?? "—"}</span>
                  </div>

                  {isExpanded && (
                    <pre className="mt-2.5 max-h-60 overflow-auto rounded border border-mesh-border bg-slate-950/70 p-2.5 font-mono text-[11px] text-slate-200">
                      {JSON.stringify(ev.event_data, null, 2)}
                    </pre>
                  )}
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}
