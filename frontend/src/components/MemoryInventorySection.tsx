import { useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Database,
  FileText,
  Layers,
  Plus,
  RefreshCw,
  ScrollText,
  Shield,
  X,
} from "lucide-react";
import { AnalysisInspectorPanel } from "./AnalysisInspectorPanel";
import { StructuredValueBlock } from "./StructuredValueBlock";
import { formatMemoryValueInline } from "../services/valueFormatter";
import { ApiClientError, createSource, ingestMemory } from "../services/apiClient";
import { parseClaimValueInput } from "../services/claimValueParser";
import type {
  AIStatusResponse,
  AuditEventItem,
  ClaimAnalysisResponse,
  EvidenceItem,
  MemoryFactItem,
  MemoryStatus,
  MemoryStatusSummary,
  ReconciliationDecisionResponse,
  SourceItem,
  SourceType,
} from "../types/memory";

interface MemoryInventorySectionProps {
  isBackendReachable: boolean;
  memories: MemoryFactItem[];
  totalMemories: number;
  summary: MemoryStatusSummary;
  sources: SourceItem[];
  auditEvents: AuditEventItem[];
  aiStatus: AIStatusResponse | null;
  page: number;
  pageSize: number;
  statusFilter: MemoryStatus | "";
  loading: boolean;
  error: string | null;
  selectedMemory: MemoryFactItem | null;
  evidenceItems: EvidenceItem[];
  evidenceLoading: boolean;
  evidenceError: string | null;
  analyses: ClaimAnalysisResponse[];
  analysesLoading: boolean;
  analyzingMemoryId: string | null;
  analysisError: string | null;
  decisions: ReconciliationDecisionResponse[];
  decisionLoading: boolean;
  decisionApplying: boolean;
  decisionError: string | null;
  decisionStaleMessage: string | null;
  appliedBanner: string | null;
  onPageChange: (nextPage: number) => void;
  onStatusFilterChange: (nextStatus: MemoryStatus | "") => void;
  onSelectMemory: (memory: MemoryFactItem | null) => void;
  onRunAnalysis: (memoryId: string) => void;
  onPreviewDecision: (memoryId: string, analysisId: string) => void;
  onApplyDecision: (decisionId: string) => void;
  onOpenImpactAnalysis?: (reportId?: string) => void;
  onRefresh: () => void;
}

const STATUS_BADGE_STYLES: Record<MemoryStatus, string> = {
  pending: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  active: "border-emerald-500/30 bg-emerald-500/10 text-emerald-300",
  historical: "border-slate-500/30 bg-slate-500/10 text-slate-300",
  disputed: "border-rose-500/30 bg-rose-500/10 text-rose-300",
  quarantined: "border-rose-600/40 bg-rose-600/15 text-rose-200",
  needs_review: "border-cyan-500/30 bg-cyan-500/10 text-cyan-300",
};

function formatUtcTimestamp(iso: string | null | undefined): string {
  if (!iso) {
    return "—";
  }
  const parsed = new Date(iso);
  if (Number.isNaN(parsed.getTime())) {
    return iso;
  }
  return parsed.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}

function formatMemoryValue(value: unknown): string {
  if (typeof value === "string") {
    return value;
  }
  return JSON.stringify(value);
}

export function MemoryInventorySection({
  isBackendReachable,
  memories,
  totalMemories,
  summary,
  sources,
  auditEvents,
  aiStatus,
  page,
  pageSize,
  statusFilter,
  loading,
  error,
  selectedMemory,
  evidenceItems,
  evidenceLoading,
  evidenceError,
  analyses,
  analysesLoading,
  analyzingMemoryId,
  analysisError,
  decisions,
  decisionLoading,
  decisionApplying,
  decisionError,
  decisionStaleMessage,
  appliedBanner,
  onPageChange,
  onStatusFilterChange,
  onSelectMemory,
  onRunAnalysis,
  onPreviewDecision,
  onApplyDecision,
  onOpenImpactAnalysis,
  onRefresh,
}: MemoryInventorySectionProps) {
  const [showIngestForm, setShowIngestForm] = useState(false);
  const [showSourceForm, setShowSourceForm] = useState(false);

  // Source creation form state
  const [sourceName, setSourceName] = useState("");
  const [sourceType, setSourceType] = useState<SourceType>("system");
  const [trustWeight, setTrustWeight] = useState("0.85");
  const [sourceDescription, setSourceDescription] = useState("");
  const [sourceSubmitting, setSourceSubmitting] = useState(false);
  const [sourceMessage, setSourceMessage] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  // Claim ingestion form state
  const [entityName, setEntityName] = useState("");
  const [entityType, setEntityType] = useState("server");
  const [predicate, setPredicate] = useState("");
  const [valueInput, setValueInput] = useState("");
  const [statement, setStatement] = useState("");
  const [contextInput, setContextInput] = useState('{"environment":"production"}');
  const [validFromInput, setValidFromInput] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [originalText, setOriginalText] = useState("");
  const [idempotencyKey, setIdempotencyKey] = useState("");
  const [ingestSubmitting, setIngestSubmitting] = useState(false);
  const [ingestFeedback, setIngestFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  useEffect(() => {
    if (!sourceId && sources.length > 0) {
      setSourceId(sources[0].id);
    }
  }, [sources, sourceId]);

  const totalPages = Math.max(1, Math.ceil(totalMemories / pageSize));

  const handleCreateSource = async (event: FormEvent) => {
    event.preventDefault();
    setSourceMessage(null);
    const parsedWeight = Number(trustWeight);
    if (!Number.isFinite(parsedWeight) || parsedWeight < 0 || parsedWeight > 1) {
      setSourceMessage({
        kind: "error",
        text: "Trust weight must be a number between 0.0 and 1.0.",
      });
      return;
    }

    setSourceSubmitting(true);
    try {
      const created = await createSource({
        name: sourceName,
        source_type: sourceType,
        description: sourceDescription || null,
        trust_weight: parsedWeight,
      });
      setSourceId(created.id);
      setSourceName("");
      setSourceDescription("");
      setSourceMessage({
        kind: "success",
        text: `Registered source "${created.name}" (${created.id.slice(0, 8)}...).`,
      });
      setShowSourceForm(false);
      onRefresh();
    } catch (err) {
      setSourceMessage({
        kind: "error",
        text:
          err instanceof ApiClientError
            ? err.message
            : "Failed to register provenance source.",
      });
    } finally {
      setSourceSubmitting(false);
    }
  };

  const handleIngestClaim = async (event: FormEvent) => {
    event.preventDefault();
    setIngestFeedback(null);

    let parsedContext: Record<string, unknown> = {};
    try {
      const rawCtx: unknown = JSON.parse(contextInput.trim() || "{}");
      if (typeof rawCtx !== "object" || rawCtx === null || Array.isArray(rawCtx)) {
        setIngestFeedback({
          kind: "error",
          text: "Context must be a valid JSON object (e.g., {\"environment\":\"production\"}).",
        });
        return;
      }
      parsedContext = rawCtx as Record<string, unknown>;
    } catch {
      setIngestFeedback({
        kind: "error",
        text: "Context contains invalid JSON syntax.",
      });
      return;
    }

    const parsedValue = parseClaimValueInput(valueInput, predicate);

    let isoValidFrom: string | null = null;
    if (validFromInput.trim()) {
      const parsedDate = new Date(validFromInput.trim());
      if (Number.isNaN(parsedDate.getTime())) {
        setIngestFeedback({
          kind: "error",
          text: "Valid-from timestamp must be a valid ISO-8601 date/time.",
        });
        return;
      }
      isoValidFrom = parsedDate.toISOString();
    }

    setIngestSubmitting(true);
    try {
      const result = await ingestMemory({
        entity_name: entityName,
        entity_type: entityType,
        predicate,
        value: parsedValue,
        statement,
        context: parsedContext,
        valid_from: isoValidFrom,
        source_id: sourceId,
        original_text: originalText,
        idempotency_key: idempotencyKey.trim() || null,
      });

      setIngestFeedback({
        kind: "success",
        text: result.idempotent_replay
          ? `Idempotent replay matched existing memory ${result.memory.id} (status: ${result.memory.status}).`
          : `Ingested memory ${result.memory.id} as status="${result.memory.status}".`,
      });
      setEntityName("");
      setPredicate("");
      setValueInput("");
      setStatement("");
      setOriginalText("");
      setIdempotencyKey("");
      onSelectMemory(result.memory);
      onRefresh();
    } catch (err) {
      setIngestFeedback({
        kind: "error",
        text:
          err instanceof ApiClientError
            ? err.message
            : "Failed to ingest structured claim.",
      });
    } finally {
      setIngestSubmitting(false);
    }
  };

  return (
    <section aria-labelledby="memory-inventory-heading" className="min-w-0 space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2
            id="memory-inventory-heading"
            className="text-xs font-semibold uppercase tracking-wider text-mesh-muted"
          >
            Memory Inventory & Provenance Ledger
          </h2>
          <p className="mt-0.5 text-xs text-mesh-subtle">
            Bitemporal version rows persisted in SQLite. New claims enter as{" "}
            <code className="font-mono text-amber-300">pending</code> with unknown
            confidence until AI analysis and reconciliation.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={!isBackendReachable}
            onClick={() => {
              setShowSourceForm((prev) => !prev);
              setSourceMessage(null);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-mesh-border bg-mesh-elevated px-3 py-1.5 text-xs font-medium text-slate-200 hover:border-cyan-500/40 disabled:opacity-50"
          >
            <Shield className="h-3.5 w-3.5 text-cyan-400" />
            <span>{showSourceForm ? "Close Source Form" : "Register Source"}</span>
          </button>

          <button
            type="button"
            disabled={!isBackendReachable}
            onClick={() => {
              setShowIngestForm((prev) => !prev);
              setIngestFeedback(null);
            }}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-200 hover:bg-cyan-500/25 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>{showIngestForm ? "Hide Ingest Form" : "Ingest Claim"}</span>
          </button>

          <button
            type="button"
            disabled={!isBackendReachable || loading}
            onClick={onRefresh}
            className="inline-flex items-center gap-1.5 rounded-lg border border-mesh-border bg-mesh-surface px-3 py-1.5 text-xs font-medium text-mesh-subtle hover:text-slate-200 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            <span>Reload</span>
          </button>
        </div>
      </div>

      {/* Real Database Inventory Counts */}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
          <div className="flex items-center justify-between text-xs text-mesh-subtle">
            <span>Total Stored Claims</span>
            <Database className="h-4 w-4 text-cyan-400" />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold text-slate-100">
            {summary.total_memories}
          </div>
          <p className="mt-1 font-mono text-[11px] text-mesh-muted">
            {summary.active_memories} active (current) · {summary.historical_memories ?? 0} historical
          </p>
          {(summary.current_recorded_versions !== undefined ||
            summary.logical_facts !== undefined) && (
            <p className="mt-0.5 font-mono text-[10px] text-mesh-subtle">
              {summary.current_recorded_versions ?? "—"} current versions ·{" "}
              {summary.logical_facts ?? "—"} logical facts
            </p>
          )}
        </div>

        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
          <div className="flex items-center justify-between text-xs text-mesh-subtle">
            <span>Pending Claims</span>
            <Clock className="h-4 w-4 text-amber-400" />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold text-amber-300">
            {summary.pending_memories}
          </div>
          <p className="mt-1 font-mono text-[11px] text-mesh-muted">
            Current open claims awaiting reconciliation
          </p>
        </div>

        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
          <div className="flex items-center justify-between text-xs text-mesh-subtle">
            <span>Registered Sources</span>
            <Shield className="h-4 w-4 text-cyan-400" />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold text-slate-100">
            {summary.total_sources}
          </div>
          <p className="mt-1 font-mono text-[11px] text-mesh-muted">
            Configured heuristic trust weights
          </p>
        </div>

        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
          <div className="flex items-center justify-between text-xs text-mesh-subtle">
            <span>Registered Entities</span>
            <Layers className="h-4 w-4 text-cyan-400" />
          </div>
          <div className="mt-2 font-mono text-2xl font-semibold text-slate-100">
            {summary.total_entities}
          </div>
          <p className="mt-1 font-mono text-[11px] text-mesh-muted">
            Exact normalized name + type
          </p>
        </div>
      </div>

      {/* Inline Source Registration Form */}
      {showSourceForm && (
        <form
          onSubmit={handleCreateSource}
          className="rounded-xl border border-mesh-border bg-mesh-surface p-5 space-y-4"
        >
          <div className="flex items-center justify-between border-b border-mesh-border pb-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Register Provenance Source
              </h3>
              <p className="text-xs text-mesh-subtle">
                Trust weight is a configured administrative heuristic in [0.0, 1.0], not
                a verified probability of truth.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowSourceForm(false)}
              className="rounded p-1 text-mesh-muted hover:text-slate-200"
              aria-label="Close source form"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="grid gap-4 md:grid-cols-3">
            <label className="block text-xs">
              <span className="font-medium text-slate-300">Source Name</span>
              <input
                type="text"
                required
                value={sourceName}
                onChange={(e) => setSourceName(e.target.value)}
                placeholder="prod-inventory"
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-300">Source Type</span>
              <select
                value={sourceType}
                onChange={(e) => setSourceType(e.target.value as SourceType)}
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              >
                <option value="system">system</option>
                <option value="document">document</option>
                <option value="telemetry">telemetry</option>
                <option value="human">human</option>
                <option value="agent">agent</option>
                <option value="api">api</option>
                <option value="manual">manual</option>
              </select>
            </label>

            <label className="block text-xs">
              <span className="font-medium text-slate-300">
                Trust Weight (0.0 – 1.0)
              </span>
              <input
                type="number"
                step="0.01"
                min="0"
                max="1"
                required
                value={trustWeight}
                onChange={(e) => setTrustWeight(e.target.value)}
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </label>
          </div>

          <label className="block text-xs">
            <span className="font-medium text-slate-300">Description (optional)</span>
            <input
              type="text"
              value={sourceDescription}
              onChange={(e) => setSourceDescription(e.target.value)}
              placeholder="Automated inventory collector"
              className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
            />
          </label>

          {sourceMessage && (
            <div
              role="alert"
              className={`rounded-lg border px-3 py-2 text-xs ${
                sourceMessage.kind === "success"
                  ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                  : "border-rose-500/30 bg-rose-500/10 text-rose-300"
              }`}
            >
              {sourceMessage.text}
            </div>
          )}

          <div className="flex justify-end">
            <button
              type="submit"
              disabled={sourceSubmitting}
              className="rounded-lg border border-cyan-500/40 bg-cyan-500/20 px-4 py-2 text-xs font-medium text-cyan-100 hover:bg-cyan-500/30 disabled:opacity-50"
            >
              {sourceSubmitting ? "Registering..." : "Create Source"}
            </button>
          </div>
        </form>
      )}

      {/* Structured Claim Ingestion Form */}
      {showIngestForm && (
        <form
          onSubmit={handleIngestClaim}
          className="rounded-xl border border-cyan-500/30 bg-mesh-surface p-5 space-y-4"
        >
          <div className="flex items-center justify-between border-b border-mesh-border pb-3">
            <div>
              <h3 className="text-sm font-semibold text-slate-100">
                Ingest Structured Memory Claim
              </h3>
              <p className="text-xs text-mesh-subtle">
                Stored atomically as <code className="font-mono">pending</code> with
                immutable original evidence and audit event.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setShowIngestForm(false)}
              className="rounded p-1 text-mesh-muted hover:text-slate-200"
              aria-label="Close ingest form"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {sources.length === 0 ? (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
              No provenance sources are registered yet. Register a source first before
              ingesting a claim.
            </div>
          ) : (
            <>
              <div className="grid gap-4 md:grid-cols-3">
                <label className="block text-xs">
                  <span className="font-medium text-slate-300">Entity Name</span>
                  <input
                    type="text"
                    required
                    value={entityName}
                    onChange={(e) => setEntityName(e.target.value)}
                    placeholder="Server A"
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>

                <label className="block text-xs">
                  <span className="font-medium text-slate-300">Entity Type</span>
                  <input
                    type="text"
                    required
                    value={entityType}
                    onChange={(e) => setEntityType(e.target.value)}
                    placeholder="server"
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>

                <label className="block text-xs">
                  <span className="font-medium text-slate-300">Predicate</span>
                  <input
                    type="text"
                    required
                    value={predicate}
                    onChange={(e) => setPredicate(e.target.value)}
                    placeholder="python_version"
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>
              </div>

              <div className="grid gap-4 md:grid-cols-3">
                <label className="block text-xs">
                  <span className="font-medium text-slate-300">Value</span>
                  <input
                    type="text"
                    required
                    value={valueInput}
                    onChange={(e) => setValueInput(e.target.value)}
                    placeholder="3.10"
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>

                <label className="block text-xs">
                  <span className="font-medium text-slate-300">
                    Provenance Source
                  </span>
                  <select
                    required
                    value={sourceId}
                    onChange={(e) => setSourceId(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  >
                    {sources.map((src) => (
                      <option key={src.id} value={src.id}>
                        {src.name} ({src.source_type}, weight {src.trust_weight})
                      </option>
                    ))}
                  </select>
                </label>

                <label className="block text-xs">
                  <span className="font-medium text-slate-300">
                    Valid From (ISO UTC, optional)
                  </span>
                  <input
                    type="text"
                    value={validFromInput}
                    onChange={(e) => setValidFromInput(e.target.value)}
                    placeholder="2026-01-01T00:00:00Z"
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>
              </div>

              <div className="grid gap-4 md:grid-cols-2">
                <label className="block text-xs">
                  <span className="font-medium text-slate-300">
                    Human-Readable Statement
                  </span>
                  <input
                    type="text"
                    required
                    value={statement}
                    onChange={(e) => setStatement(e.target.value)}
                    placeholder="Server A uses Python 3.10."
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>

                <label className="block text-xs">
                  <span className="font-medium text-slate-300">
                    Structured Context (JSON object)
                  </span>
                  <input
                    type="text"
                    required
                    value={contextInput}
                    onChange={(e) => setContextInput(e.target.value)}
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>
              </div>

              <div className="grid gap-4 md:grid-cols-3">
                <label className="block text-xs md:col-span-2">
                  <span className="font-medium text-slate-300">
                    Original Evidence Text
                  </span>
                  <textarea
                    required
                    rows={2}
                    value={originalText}
                    onChange={(e) => setOriginalText(e.target.value)}
                    placeholder="Production inventory confirms Server A runs Python 3.10."
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>

                <label className="block text-xs">
                  <span className="font-medium text-slate-300">
                    Idempotency Key (optional)
                  </span>
                  <input
                    type="text"
                    value={idempotencyKey}
                    onChange={(e) => setIdempotencyKey(e.target.value)}
                    placeholder="ingest-server-a-001"
                    className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-3 py-2 font-mono text-xs text-slate-100 focus:border-cyan-500 focus:outline-none"
                  />
                </label>
              </div>

              {ingestFeedback && (
                <div
                  role="alert"
                  className={`flex items-center gap-2 rounded-lg border px-3 py-2 text-xs ${
                    ingestFeedback.kind === "success"
                      ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                      : "border-rose-500/30 bg-rose-500/10 text-rose-300"
                  }`}
                >
                  {ingestFeedback.kind === "success" ? (
                    <CheckCircle2 className="h-4 w-4 shrink-0" />
                  ) : (
                    <AlertCircle className="h-4 w-4 shrink-0" />
                  )}
                  <span>{ingestFeedback.text}</span>
                </div>
              )}

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={ingestSubmitting}
                  className="rounded-lg border border-cyan-500/40 bg-cyan-500/20 px-4 py-2 text-xs font-medium text-cyan-100 hover:bg-cyan-500/30 disabled:opacity-50"
                >
                  {ingestSubmitting ? "Ingesting Claim..." : "Submit Claim"}
                </button>
              </div>
            </>
          )}
        </form>
      )}

      {error && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-xl border border-rose-500/30 bg-rose-500/10 p-4 text-xs text-rose-200"
        >
          <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
          <span>{error}</span>
        </div>
      )}

      {/* Paginated Memory Table + Detail Drawer */}
      <div className="grid min-w-0 gap-5 xl:grid-cols-3">
        <div className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-mesh-border px-5 py-3.5">
            <h3 className="text-sm font-semibold text-slate-100">
              Stored Memory Claims ({totalMemories})
            </h3>

            <div className="flex items-center gap-2">
              <label className="flex items-center gap-2 text-xs text-mesh-subtle">
                <span>Status:</span>
                <select
                  aria-label="Filter memories by status"
                  value={statusFilter}
                  onChange={(e) =>
                    onStatusFilterChange(e.target.value as MemoryStatus | "")
                  }
                  className="rounded-md border border-mesh-border bg-mesh-bg px-2.5 py-1 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                >
                  <option value="">All</option>
                  <option value="pending">pending</option>
                  <option value="active">active</option>
                  <option value="historical">historical</option>
                  <option value="disputed">disputed</option>
                  <option value="quarantined">quarantined</option>
                  <option value="needs_review">needs_review</option>
                </select>
              </label>
            </div>
          </div>

          {loading ? (
            <div className="p-8 text-center text-xs text-mesh-subtle">
              Loading stored memories from backend...
            </div>
          ) : memories.length === 0 ? (
            <div className="p-8 text-center">
              <p className="text-sm font-medium text-slate-300">
                No memory claims found
              </p>
              <p className="mt-1 text-xs text-mesh-subtle">
                Ingest a structured claim above or run{" "}
                <code className="font-mono text-cyan-300">
                  python -m scripts.seed_demo
                </code>{" "}
                to populate synthetic demo records.
              </p>
            </div>
          ) : (
            <div className="min-w-0 overflow-x-auto">
              <table className="w-full border-collapse text-left text-xs">
                <thead>
                  <tr className="border-b border-mesh-border bg-mesh-bg/60 text-[11px] uppercase tracking-wider text-mesh-muted">
                    <th className="px-4 py-2.5 font-medium">Entity</th>
                    <th className="px-4 py-2.5 font-medium">Predicate</th>
                    <th className="px-4 py-2.5 font-medium">Value</th>
                    <th className="px-4 py-2.5 font-medium">Context</th>
                    <th className="px-4 py-2.5 font-medium">Status</th>
                    <th className="px-4 py-2.5 font-medium">Source</th>
                    <th className="px-4 py-2.5 font-medium">Recorded Time</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-mesh-border">
                  {memories.map((mem) => {
                    const isSelected = selectedMemory?.id === mem.id;
                    return (
                      <tr
                        key={mem.id}
                        onClick={() => onSelectMemory(mem)}
                        className={`cursor-pointer transition-colors ${
                          isSelected
                            ? "bg-cyan-500/10"
                            : "hover:bg-mesh-elevated/60"
                        }`}
                      >
                        <td className="px-4 py-3 font-medium text-slate-100">
                          <div>{mem.entity.canonical_name}</div>
                          <div className="font-mono text-[10px] text-mesh-muted">
                            {mem.entity.entity_type}
                          </div>
                        </td>
                        <td className="px-4 py-3 font-mono text-cyan-300">
                          {mem.normalized_predicate}
                        </td>
                        <td
                          className="max-w-[180px] truncate px-4 py-3 font-mono text-slate-200"
                          title={formatMemoryValueInline(mem.value)}
                        >
                          {formatMemoryValue(mem.value)}
                        </td>
                        <td
                          className="max-w-[180px] truncate px-4 py-3 font-mono text-[11px] text-mesh-subtle"
                          title={mem.canonical_context_key}
                        >
                          {mem.canonical_context_key}
                        </td>
                        <td className="px-4 py-3">
                          <div className="flex flex-col items-start gap-1">
                            <span
                              className={`inline-block rounded border px-2 py-0.5 font-mono text-[10px] ${
                                STATUS_BADGE_STYLES[mem.status]
                              }`}
                            >
                              {mem.status}
                            </span>
                            <span className="font-mono text-[10px] text-mesh-muted">
                              v{mem.version_number} ·{" "}
                              {mem.recorded_to === null ? "current" : "closed tx"}
                            </span>
                          </div>
                        </td>
                        <td className="px-4 py-3 text-slate-300">
                          {mem.primary_source ? (
                            <div>
                              <div>{mem.primary_source.name}</div>
                              <div className="font-mono text-[10px] text-mesh-muted">
                                w={mem.primary_source.trust_weight}
                              </div>
                            </div>
                          ) : (
                            "—"
                          )}
                        </td>
                        <td className="whitespace-nowrap px-4 py-3 font-mono text-[11px] text-mesh-subtle">
                          {formatUtcTimestamp(mem.recorded_from)}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}

          <div className="flex items-center justify-between border-t border-mesh-border px-5 py-3 text-xs text-mesh-subtle">
            <span>
              Page {page + 1} of {totalPages} ({totalMemories} matching)
            </span>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={page === 0 || loading}
                onClick={() => onPageChange(Math.max(0, page - 1))}
                className="inline-flex items-center gap-1 rounded border border-mesh-border bg-mesh-bg px-2.5 py-1 hover:text-slate-100 disabled:opacity-40"
              >
                <ChevronLeft className="h-3.5 w-3.5" />
                <span>Prev</span>
              </button>
              <button
                type="button"
                disabled={page + 1 >= totalPages || loading}
                onClick={() => onPageChange(page + 1)}
                className="inline-flex items-center gap-1 rounded border border-mesh-border bg-mesh-bg px-2.5 py-1 hover:text-slate-100 disabled:opacity-40"
              >
                <span>Next</span>
                <ChevronRight className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>

        {/* Memory Detail & Evidence Provenance Panel */}
        <div className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-5">
          <div className="flex items-center justify-between border-b border-mesh-border pb-3">
            <div className="flex items-center gap-2">
              <FileText className="h-4 w-4 text-cyan-400" />
              <h3 className="text-sm font-semibold text-slate-100">
                Memory Provenance Detail
              </h3>
            </div>
            {selectedMemory && (
              <button
                type="button"
                onClick={() => onSelectMemory(null)}
                className="rounded p-1 text-mesh-muted hover:text-slate-200"
                aria-label="Clear selected memory"
              >
                <X className="h-4 w-4" />
              </button>
            )}
          </div>

          {!selectedMemory ? (
            <p className="mt-4 text-xs leading-relaxed text-mesh-subtle">
              Select any row in the memory inventory table to inspect its original
              evidence text, source provenance, valid-time window, and recorded-time
              window.
            </p>
          ) : (
            <div className="mt-4 space-y-4 text-xs">
              {/* Identity, Version & Lifecycle Status */}
              <div className="space-y-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span
                    className={`inline-block rounded border px-2 py-0.5 font-mono text-[10px] ${
                      STATUS_BADGE_STYLES[selectedMemory.status]
                    }`}
                  >
                    {selectedMemory.status}
                  </span>
                  <span className="rounded border border-mesh-border bg-mesh-bg px-1.5 py-0.5 font-mono text-[10px] text-slate-200">
                    v{selectedMemory.version_number}
                  </span>
                  <span
                    className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                      selectedMemory.recorded_to === null
                        ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                        : "border-slate-500/40 bg-slate-800/70 text-slate-300"
                    }`}
                  >
                    {selectedMemory.recorded_to === null
                      ? "Current Recorded Version"
                      : "Older / Closed Recorded Version"}
                  </span>
                </div>
                <div className="text-sm font-semibold text-slate-100">
                  {selectedMemory.entity.canonical_name} ·{" "}
                  <span className="font-mono text-cyan-300">
                    {selectedMemory.normalized_predicate}
                  </span>
                </div>
              </div>

              <div>
                <div className="text-[11px] uppercase tracking-wider text-mesh-muted">
                  Statement
                </div>
                <p className="mt-1 rounded-lg border border-mesh-border bg-mesh-bg/70 p-3 text-slate-200 whitespace-pre-wrap break-words">
                  {selectedMemory.statement}
                </p>
              </div>

              <StructuredValueBlock
                value={selectedMemory.value}
                label="Complete Memory Value"
              />

              <StructuredValueBlock
                value={selectedMemory.context}
                label="Structured Context"
                compact
              />

              <div className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-2.5 font-mono text-[10px] text-mesh-subtle space-y-1 break-all">
                <div>Memory ID: {selectedMemory.id}</div>
                <div>Version Group: {selectedMemory.version_group_id}</div>
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-3">
                  <div className="text-[10px] uppercase tracking-wider text-mesh-muted">
                    Valid Time [start, end)
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-slate-200">
                    {formatUtcTimestamp(selectedMemory.valid_from)}
                  </div>
                  <div className="font-mono text-[11px] text-mesh-subtle">
                    to{" "}
                    {selectedMemory.valid_to
                      ? formatUtcTimestamp(selectedMemory.valid_to)
                      : "Open-ended"}
                  </div>
                </div>

                <div className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-3">
                  <div className="text-[10px] uppercase tracking-wider text-mesh-muted">
                    Recorded Time [start, end)
                  </div>
                  <div className="mt-1 font-mono text-[11px] text-slate-200">
                    {formatUtcTimestamp(selectedMemory.recorded_from)}
                  </div>
                  <div className="font-mono text-[11px] text-mesh-subtle">
                    to{" "}
                    {selectedMemory.recorded_to
                      ? formatUtcTimestamp(selectedMemory.recorded_to)
                      : "Current"}
                  </div>
                </div>
              </div>

              <div className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-3">
                <div className="flex items-center justify-between">
                  <span className="text-[10px] uppercase tracking-wider text-mesh-muted">
                    Confidence Score
                  </span>
                  <span className="font-mono text-[11px] text-slate-300">
                    {selectedMemory.confidence_score !== null
                      ? `${selectedMemory.confidence_score} (${selectedMemory.confidence_method ?? "unspecified"})`
                      : "Unknown (awaiting reconciliation)"}
                  </span>
                </div>
              </div>

              <div>
                <div className="text-[11px] uppercase tracking-wider text-mesh-muted">
                  Original Evidence & Source Provenance
                </div>
                {evidenceLoading ? (
                  <p className="mt-2 text-mesh-subtle">Loading evidence...</p>
                ) : evidenceError ? (
                  <p className="mt-2 text-rose-300">{evidenceError}</p>
                ) : evidenceItems.length === 0 ? (
                  <p className="mt-2 text-mesh-subtle">
                    No evidence records returned.
                  </p>
                ) : (
                  <div className="mt-2 space-y-2.5">
                    {evidenceItems.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-3 space-y-2"
                      >
                        <p className="text-slate-200 leading-relaxed">
                          {ev.original_text}
                        </p>
                        <div className="border-t border-mesh-border pt-2 font-mono text-[11px] text-mesh-subtle space-y-1">
                          <div>
                            Source: <span className="text-cyan-300">{ev.source.name}</span>{" "}
                            ({ev.source.source_type}, heuristic weight{" "}
                            {ev.source.trust_weight})
                          </div>
                          <div>
                            Event time:{" "}
                            {ev.source_event_at
                              ? formatUtcTimestamp(ev.source_event_at)
                              : "Not specified"}
                          </div>
                          <div>
                            Ingested: {formatUtcTimestamp(ev.ingested_at)}
                          </div>
                          <div className="truncate">
                            SHA-256: {ev.content_hash}
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              <AnalysisInspectorPanel
                selectedMemory={selectedMemory}
                aiStatus={aiStatus}
                analyses={analyses}
                analysesLoading={analysesLoading}
                analyzingMemoryId={analyzingMemoryId}
                analysisError={analysisError}
                decisions={decisions}
                decisionLoading={decisionLoading}
                decisionApplying={decisionApplying}
                decisionError={decisionError}
                decisionStaleMessage={decisionStaleMessage}
                appliedBanner={appliedBanner}
                onRunAnalysis={onRunAnalysis}
                onPreviewDecision={onPreviewDecision}
                onApplyDecision={onApplyDecision}
                onOpenImpactAnalysis={onOpenImpactAnalysis}
              />
            </div>
          )}
        </div>
      </div>

      {/* Recent Audit Events */}
      <div className="rounded-xl border border-mesh-border bg-mesh-surface p-5">
        <div className="flex items-center justify-between border-b border-mesh-border pb-3">
          <div className="flex items-center gap-2">
            <ScrollText className="h-4 w-4 text-cyan-400" />
            <h3 className="text-sm font-semibold text-slate-100">
              Recent Ingestion & Audit Events
            </h3>
          </div>
          <span className="font-mono text-[11px] text-mesh-muted">
            Append-only API ledger
          </span>
        </div>

        {auditEvents.length === 0 ? (
          <p className="mt-3 text-xs text-mesh-subtle">
            No audit events recorded yet.
          </p>
        ) : (
          <div className="mt-3 grid gap-2 md:grid-cols-2">
            {auditEvents.map((ev) => (
              <div
                key={ev.id}
                className="flex items-center justify-between gap-3 rounded-lg border border-mesh-border bg-mesh-bg/60 px-3.5 py-2.5 text-xs"
              >
                <div className="min-w-0">
                  <div className="font-mono font-medium text-cyan-300">
                    {ev.event_type}
                  </div>
                  <div className="truncate font-mono text-[10px] text-mesh-muted">
                    {ev.memory_id ? `memory:${ev.memory_id}` : "system-level event"}
                  </div>
                </div>
                <div className="shrink-0 font-mono text-[10px] text-mesh-subtle">
                  {formatUtcTimestamp(ev.created_at)}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </section>
  );
}
