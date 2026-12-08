import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  FileText,
  GitBranch,
  Loader2,
  Plus,
  Radar,
  RefreshCw,
} from "lucide-react";
import { KnowledgeGraphCanvas } from "../components/KnowledgeGraphCanvas";
import {
  formatMemoryValueInline,
  formatMemoryValuePretty,
  isStructuredValue,
} from "../services/valueFormatter";
import {
  ApiClientError,
  fetchImpactReports,
  fetchMemories,
  fetchMemoryEvidence,
  fetchOutstandingReviews,
  registerDependency,
  resolveImpactReview,
} from "../services/apiClient";
import type {
  EvidenceItem,
  GraphEdgeItem,
  GraphNodeItem,
  ImpactItem,
  ImpactReportItem,
  MemoryFactItem,
  OutstandingReviewEntry,
} from "../types/memory";

interface ImpactAnalysisPageProps {
  initialReportId?: string | null;
}

function resolveEffectiveItemStatus(
  item: ImpactItem,
  memories: MemoryFactItem[]
): string {
  if (item.current_memory_status) {
    return item.current_memory_status;
  }
  const openMem = memories.find(
    (m) =>
      m.version_group_id === item.affected_version_group_id &&
      m.recorded_to === null
  );
  if (openMem) {
    return openMem.status;
  }
  if (item.review_status === "confirmed_by_human_review") {
    return "active";
  }
  if (
    item.review_status === "resolved_by_reconciliation" ||
    item.review_status === "retracted_historical"
  ) {
    return "historical";
  }
  return item.resulting_status;
}

export function ImpactAnalysisPage({ initialReportId }: ImpactAnalysisPageProps) {
  const [reports, setReports] = useState<ImpactReportItem[]>([]);
  const [reviews, setReviews] = useState<OutstandingReviewEntry[]>([]);
  const [memories, setMemories] = useState<MemoryFactItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedReportId, setSelectedReportId] = useState<string | null>(
    initialReportId ?? null
  );
  const [selectedReviewId, setSelectedReviewId] = useState<string | null>(null);
  const [selectedEvidence, setSelectedEvidence] = useState<EvidenceItem[]>([]);

  // Dependency creation form state
  const [depDependentId, setDepDependentId] = useState("");
  const [depPrereqId, setDepPrereqId] = useState("");
  const [depPinned, setDepPinned] = useState(false);
  const [depRationale, setDepRationale] = useState("");
  const [depSubmitting, setDepSubmitting] = useState(false);
  const [depFeedback, setDepFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  // Review resolution state
  const [resolveOutcome, setResolveOutcome] = useState<
    "resolved_by_reconciliation" | "confirmed_still_valid" | "retracted_historical"
  >("resolved_by_reconciliation");
  const [reconcilingMemId, setReconcilingMemId] = useState("");
  const [humanConfirmed, setHumanConfirmed] = useState(false);
  const [resolveRationale, setResolveRationale] = useState("");
  const [resolveSubmitting, setResolveSubmitting] = useState(false);
  const [resolveFeedback, setResolveFeedback] = useState<{
    kind: "success" | "error";
    text: string;
  } | null>(null);

  const loadAll = useCallback(async (signal?: AbortSignal) => {
    setLoading(true);
    setError(null);
    try {
      const [repRes, revRes, memRes] = await Promise.all([
        fetchImpactReports(25, signal),
        fetchOutstandingReviews(signal),
        fetchMemories({ limit: 100, offset: 0 }, signal),
      ]);
      setReports(repRes.items);
      setReviews(revRes.items);
      setMemories(memRes.items);
      setSelectedReportId((prev) => prev ?? repRes.items[0]?.id ?? null);
    } catch (err) {
      if (signal?.aborted || (err as Error).name === "AbortError") {
        return;
      }
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Failed to load impact reports and reviews."
      );
    } finally {
      if (!signal?.aborted) {
        setLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    if (initialReportId) {
      setSelectedReportId(initialReportId);
    }
  }, [initialReportId]);

  useEffect(() => {
    const controller = new AbortController();
    void loadAll(controller.signal);
    return () => controller.abort();
  }, [loadAll]);

  const selectedReport =
    reports.find((r) => r.id === selectedReportId) ?? reports[0] ?? null;

  const selectedReview =
    reviews.find((r) => r.item.id === selectedReviewId) ?? reviews[0] ?? null;

  useEffect(() => {
    const targetId = selectedReview?.current_memory.id;
    if (!targetId) {
      setSelectedEvidence([]);
      return;
    }
    const controller = new AbortController();
    fetchMemoryEvidence(targetId, controller.signal)
      .then((res) => setSelectedEvidence(res.items))
      .catch(() => {});
    return () => controller.abort();
  }, [selectedReview?.current_memory.id]);

  // Build focused subgraph for the selected impact report using current memory & review state
  const reportSubgraph = useMemo(() => {
    if (!selectedReport) {
      return {
        nodes: [] as GraphNodeItem[],
        edges: [] as GraphEdgeItem[],
        pendingNodeIds: [] as string[],
      };
    }

    const statusByGroup = new Map<string, string>();
    statusByGroup.set(selectedReport.trigger_memory_group_id, "active");
    const pendingNodeIds: string[] = [selectedReport.new_version_id];
    for (const item of selectedReport.items) {
      const effStatus = resolveEffectiveItemStatus(item, memories);
      statusByGroup.set(item.affected_version_group_id, effStatus);
      if (effStatus === "needs_review" || effStatus === "disputed") {
        pendingNodeIds.push(item.affected_memory_id);
      }
    }

    const nodes: GraphNodeItem[] = [
      {
        id: `memory:${selectedReport.trigger_memory_group_id}`,
        node_type: "memory",
        label: `Trigger: ${selectedReport.trigger_decision_type} → ${formatMemoryValueInline(selectedReport.new_value)}`,
        status: "active",
        entity_id: null,
        entity_name: null,
        predicate: null,
        value: selectedReport.new_value,
        statement: selectedReport.trigger_reason,
        version_number: null,
        version_group_id: selectedReport.trigger_memory_group_id,
        source_type: null,
        trust_weight: null,
        decision_type: selectedReport.trigger_decision_type,
        memory_id: selectedReport.new_version_id,
        recorded_from: null,
        recorded_to: null,
        valid_from: null,
        valid_to: null,
        metadata: {},
      },
    ];
    const seenNodes = new Set(nodes.map((n) => n.id));
    const edges: GraphEdgeItem[] = [];
    const seenEdges = new Set<string>();

    for (const item of selectedReport.items) {
      const nid = `memory:${item.affected_version_group_id}`;
      const effectiveStatus = statusByGroup.get(item.affected_version_group_id) ?? item.resulting_status;
      if (!seenNodes.has(nid)) {
        seenNodes.add(nid);
        nodes.push({
          id: nid,
          node_type: "memory",
          label: `${item.entity_name} · ${item.normalized_predicate}: ${formatMemoryValueInline(item.current_value)}`,
          status: effectiveStatus as GraphNodeItem["status"],
          entity_id: null,
          entity_name: item.entity_name,
          predicate: item.normalized_predicate,
          value: item.current_value,
          statement: item.impact_reason,
          version_number: null,
          version_group_id: item.affected_version_group_id,
          source_type: null,
          trust_weight: null,
          decision_type: null,
          memory_id: item.affected_memory_id,
          recorded_from: null,
          recorded_to: null,
          valid_from: null,
          valid_to: null,
          metadata: {},
        });
      }
      for (const hop of item.dependency_path) {
        const src = `memory:${hop.from_group_id}`;
        const dst = `memory:${hop.to_group_id}`;
        if (!seenNodes.has(src)) {
          seenNodes.add(src);
          nodes.push({
            id: src,
            node_type: "memory",
            label: `Group ${hop.from_group_id.slice(0, 8)}`,
            status: (statusByGroup.get(hop.from_group_id) ?? "needs_review") as GraphNodeItem["status"],
            entity_id: null,
            entity_name: null,
            predicate: null,
            value: null,
            statement: null,
            version_number: null,
            version_group_id: hop.from_group_id,
            source_type: null,
            trust_weight: null,
            decision_type: null,
            memory_id: hop.from_memory_id,
            recorded_from: null,
            recorded_to: null,
            valid_from: null,
            valid_to: null,
            metadata: {},
          });
        }
        if (!seenNodes.has(dst)) {
          seenNodes.add(dst);
          nodes.push({
            id: dst,
            node_type: "memory",
            label: `Group ${hop.to_group_id.slice(0, 8)}`,
            status: (statusByGroup.get(hop.to_group_id) ?? "active") as GraphNodeItem["status"],
            entity_id: null,
            entity_name: null,
            predicate: null,
            value: null,
            statement: null,
            version_number: null,
            version_group_id: hop.to_group_id,
            source_type: null,
            trust_weight: null,
            decision_type: null,
            memory_id: hop.to_memory_id,
            recorded_from: null,
            recorded_to: null,
            valid_from: null,
            valid_to: null,
            metadata: {},
          });
        }
        const eid = `impact-edge:${src}->${dst}:${hop.relationship_id}`;
        if (!seenEdges.has(eid)) {
          seenEdges.add(eid);
          edges.push({
            id: eid,
            source: src,
            target: dst,
            edge_type: "depends_on",
            edge_origin: "persisted",
            relationship_id: hop.relationship_id,
            from_memory_id: hop.from_memory_id,
            to_memory_id: hop.to_memory_id,
            version_pinned: hop.version_pinned,
            resolved_via: hop.resolved_via,
            rationale: hop.rationale,
            metadata: {},
          });
        }
      }
    }
    return { nodes, edges, pendingNodeIds };
  }, [selectedReport, memories]);

  const sameMemorySelected =
    Boolean(depDependentId) && depDependentId === depPrereqId;

  const handleCreateDependency = async (event: FormEvent) => {
    event.preventDefault();
    if (!depDependentId || !depPrereqId || sameMemorySelected) {
      return;
    }
    setDepSubmitting(true);
    setDepFeedback(null);
    try {
      const created = await registerDependency({
        dependent_memory_id: depDependentId,
        prerequisite_memory_id: depPrereqId,
        version_pinned: depPinned,
        rationale: depRationale.trim() || null,
      });
      setDepFeedback({
        kind: "success",
        text: `Registered dependency (${created.resolved_via}): ${created.from_memory_id.slice(0, 8)} depends_on ${created.to_memory_id.slice(0, 8)}.`,
      });
      setDepRationale("");
      await loadAll();
    } catch (err) {
      setDepFeedback({
        kind: "error",
        text:
          err instanceof ApiClientError
            ? err.message
            : "Failed to register memory dependency.",
      });
    } finally {
      setDepSubmitting(false);
    }
  };

  const handleResolveReview = async (event: FormEvent) => {
    event.preventDefault();
    if (!selectedReview?.item.id) {
      return;
    }
    setResolveSubmitting(true);
    setResolveFeedback(null);
    try {
      const res = await resolveImpactReview(selectedReview.item.id, {
        review_outcome: resolveOutcome,
        resolution_rationale: resolveRationale.trim(),
        reconciling_memory_id:
          resolveOutcome === "resolved_by_reconciliation"
            ? reconcilingMemId || null
            : null,
        human_review_confirmed:
          resolveOutcome === "resolved_by_reconciliation" ? false : humanConfirmed,
      });
      setResolveFeedback({
        kind: "success",
        text: `Review resolved (${res.review_status}); new status: ${res.resulting_memory.status}.`,
      });
      setSelectedReviewId(null);
      setReconcilingMemId("");
      setResolveRationale("");
      setHumanConfirmed(false);
      await loadAll();
    } catch (err) {
      setResolveFeedback({
        kind: "error",
        text:
          err instanceof ApiClientError
            ? err.message
            : "Failed to resolve impacted review.",
      });
    } finally {
      setResolveSubmitting(false);
    }
  };

  const activeMemories = memories.filter(
    (m) => m.status === "active" && m.recorded_to === null
  );

  return (
    <div className="space-y-6">
      {/* Header & Real Counts */}
      <div className="rounded-xl border border-mesh-border bg-mesh-surface p-5">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-mesh-border pb-4">
          <div className="flex items-center gap-2.5">
            <Radar className="h-5 w-5 text-amber-400" />
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Dependency Impact Analysis & Revalidation
              </h2>
              <p className="text-xs text-mesh-subtle">
                Reconciliation-triggered impact reports, transitive dependency chains,
                and audited memory revalidation workflow.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-100 hover:bg-cyan-500/25 disabled:opacity-50"
          >
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            <span>Refresh Impact Data</span>
          </button>
        </div>

        <div className="mt-4 grid gap-3 sm:grid-cols-3 text-xs">
          <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3">
            <div className="text-mesh-muted">Persisted Impact Reports</div>
            <div className="mt-1 font-mono text-lg font-semibold text-slate-100">
              {reports.length}
            </div>
          </div>
          <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3">
            <div className="text-mesh-muted">Open / Partially Resolved Reports</div>
            <div className="mt-1 font-mono text-lg font-semibold text-amber-300">
              {
                reports.filter(
                  (r) => r.review_status === "open" || r.review_status === "partially_resolved"
                ).length
              }
            </div>
          </div>
          <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-3">
            <div className="text-mesh-muted">Outstanding Memory Reviews</div>
            <div className="mt-1 font-mono text-lg font-semibold text-cyan-300">
              {reviews.length}
            </div>
          </div>
        </div>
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

      {loading && reports.length === 0 && reviews.length === 0 && (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-mesh-border bg-mesh-surface p-8 text-xs text-mesh-muted">
          <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
          <span>Loading persisted impact reports and outstanding reviews...</span>
        </div>
      )}

      {/* Impact Reports & Detail */}
      <div className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-4 space-y-3 text-xs">
          <h3 className="border-b border-mesh-border pb-2 font-semibold uppercase tracking-wider text-slate-200">
            Impact Reports ({reports.length})
          </h3>
          {reports.length === 0 ? (
            <p className="text-mesh-subtle">
              No impact reports persisted yet. Apply a material reconciliation change
              (replace, modify, or dispute) to generate an impact report.
            </p>
          ) : (
            <div className="space-y-2 max-h-[420px] overflow-y-auto pr-1">
              {reports.map((rep) => {
                const active = rep.id === selectedReport?.id;
                return (
                  <button
                    key={rep.id}
                    type="button"
                    onClick={() => setSelectedReportId(rep.id)}
                    className={`w-full rounded-lg border p-3 text-left transition-colors ${
                      active
                        ? "border-cyan-500/50 bg-cyan-500/10"
                        : "border-mesh-border bg-mesh-bg/60 hover:border-slate-600"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-mono uppercase text-[10px] text-cyan-300">
                        {rep.trigger_decision_type}
                      </span>
                      <span className="rounded border border-mesh-border px-1.5 py-0.5 font-mono text-[10px] text-amber-200">
                        {rep.review_status}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-200 line-clamp-2">
                      {rep.trigger_reason}
                    </p>
                    <div className="mt-1.5 font-mono text-[10px] text-mesh-subtle">
                      Direct: {rep.directly_affected_count} · Transitive:{" "}
                      {rep.transitively_affected_count} · Total:{" "}
                      {rep.total_affected_count}
                    </div>
                  </button>
                );
              })}
            </div>
          )}
        </div>

        <div className="lg:col-span-2 rounded-xl border border-mesh-border bg-mesh-surface p-5 space-y-4 text-xs">
          {selectedReport ? (
            <>
              <div className="flex flex-wrap items-start justify-between gap-2 border-b border-mesh-border pb-3">
                <div>
                  <div className="text-[10px] font-semibold uppercase tracking-wider text-mesh-muted">
                    Report {selectedReport.id}
                  </div>
                  <h3 className="mt-1 text-sm font-semibold text-slate-100">
                    {selectedReport.trigger_reason}
                  </h3>
                  <div className="mt-1 font-mono text-[11px] text-mesh-subtle">
                    Old value: {JSON.stringify(selectedReport.old_value)} → New value:{" "}
                    <span className="text-cyan-300">
                      {JSON.stringify(selectedReport.new_value)}
                    </span>
                  </div>
                </div>
                <div className="text-right font-mono text-[11px] text-mesh-subtle">
                  <div>Direct: {selectedReport.directly_affected_count}</div>
                  <div>Transitive: {selectedReport.transitively_affected_count}</div>
                  {selectedReport.truncated && (
                    <div className="text-amber-300">Traversal truncated at limit</div>
                  )}
                </div>
              </div>

              {selectedReport.items.length === 0 ? (
                <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-4 text-mesh-subtle">
                  No dependent memories were affected by this reconciliation decision.
                </div>
              ) : (
                <>
                  {reportSubgraph.nodes.length > 0 && (
                    <div className="space-y-2">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-mesh-subtle">
                        <span>
                          Impact Dependency Graph (displays <strong className="text-slate-200">current memory status</strong> alongside original impact snapshot)
                        </span>
                        <span className="font-mono text-[10px] text-cyan-300">
                          Report status: {selectedReport.review_status}
                        </span>
                      </div>
                      <KnowledgeGraphCanvas
                        nodes={reportSubgraph.nodes}
                        edges={reportSubgraph.edges}
                        selectedNodeId={null}
                        selectedEdgeId={null}
                        highlightedNodeIds={reportSubgraph.pendingNodeIds}
                        highlightedEdgeIds={reportSubgraph.edges.map((e) => e.id)}
                        onSelectNode={() => {}}
                        onSelectEdge={() => {}}
                        heightClass="h-[260px]"
                      />
                    </div>
                  )}
                  <div className="space-y-2.5">
                    {selectedReport.items.map((item) => {
                      const effectiveStatus = resolveEffectiveItemStatus(item, memories);
                      const isResolved = item.review_status !== "pending_review";
                      return (
                        <div
                          key={item.id ?? item.affected_memory_id}
                          className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-3 space-y-1.5"
                        >
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <div className="font-semibold text-slate-100">
                              {item.entity_name}.{item.normalized_predicate} ={" "}
                              {isStructuredValue(item.current_value) ? (
                                <pre className="mt-1 overflow-auto whitespace-pre-wrap break-words rounded border border-mesh-border bg-mesh-surface/70 p-2 font-mono text-[11px] font-normal text-cyan-300">
                                  {formatMemoryValuePretty(item.current_value)}
                                </pre>
                              ) : (
                                <span className="font-mono text-cyan-300 break-words">
                                  {formatMemoryValueInline(item.current_value)}
                                </span>
                              )}
                            </div>
                            <div className="flex flex-wrap items-center gap-1.5 font-mono text-[10px]">
                              <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-amber-200">
                                {item.impact_classification} (depth {item.impact_depth})
                              </span>
                              <span className="rounded border border-mesh-border bg-mesh-surface px-1.5 py-0.5 text-slate-300">
                                Snapshot: {item.previous_status} → {item.resulting_status}
                              </span>
                              <span
                                className={`rounded border px-1.5 py-0.5 ${
                                  isResolved
                                    ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                                    : "border-amber-500/40 bg-amber-500/10 text-amber-200"
                                }`}
                              >
                                Current: {effectiveStatus} ({item.review_status})
                              </span>
                            </div>
                          </div>
                          <p className="text-slate-300">{item.impact_reason}</p>
                          {item.resolution_note && (
                            <div className="rounded border border-emerald-500/25 bg-emerald-500/5 px-2 py-1 text-[11px] text-emerald-200">
                              Resolution note: {item.resolution_note}
                            </div>
                          )}
                          <div className="font-mono text-[10px] text-mesh-subtle">
                            Path:{" "}
                            {item.dependency_path
                              .map(
                                (h) =>
                                  `${h.from_group_id.slice(0, 8)} ──depends_on(${h.resolved_via})──► ${h.to_group_id.slice(0, 8)}`
                              )
                              .join(" | ")}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </>
              )}
            </>
          ) : (
            <p className="text-mesh-subtle">
              Select an impact report on the left to inspect dependency paths and affected records.
            </p>
          )}
        </div>
      </div>

      {/* Outstanding Reviews + Revalidation + Dependency Registration */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Outstanding Reviews & Revalidation */}
        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-5 space-y-4 text-xs">
          <div className="flex items-center gap-2 border-b border-mesh-border pb-3">
            <AlertTriangle className="h-4 w-4 text-amber-400" />
            <h3 className="font-semibold text-slate-100">
              Outstanding Memory Reviews ({reviews.length})
            </h3>
          </div>

          {reviews.length === 0 ? (
            <p className="text-mesh-subtle">
              No memories are currently flagged for dependency review.
            </p>
          ) : (
            <div className="space-y-3">
              <div className="space-y-2 max-h-48 overflow-y-auto">
                {reviews.map((rev) => {
                  const isSel = rev.item.id === selectedReview?.item.id;
                  return (
                    <button
                      key={rev.item.id ?? rev.current_memory.id}
                      type="button"
                      onClick={() => setSelectedReviewId(rev.item.id)}
                      className={`w-full rounded-lg border p-2.5 text-left ${
                        isSel
                          ? "border-amber-400/60 bg-amber-500/10"
                          : "border-mesh-border bg-mesh-bg/60"
                      }`}
                    >
                      <div className="flex items-center justify-between">
                        <span className="font-semibold text-slate-100">
                          {rev.current_memory.entity.canonical_name}.
                          {rev.current_memory.normalized_predicate}
                        </span>
                        <span className="font-mono text-[10px] text-amber-300">
                          depth {rev.item.impact_depth}
                        </span>
                      </div>
                      <p className="mt-1 text-slate-300">{rev.current_memory.statement}</p>
                    </button>
                  );
                })}
              </div>

              {selectedReview && (
                <form
                  onSubmit={(e) => void handleResolveReview(e)}
                  className="space-y-3 rounded-lg border border-mesh-border bg-mesh-bg/60 p-3"
                >
                  <div className="font-semibold text-slate-200">
                    Revalidate: {selectedReview.current_memory.entity.canonical_name}.
                    {selectedReview.current_memory.normalized_predicate}
                  </div>
                  <div className="text-[11px] text-mesh-subtle">
                    Trigger: {selectedReview.trigger_reason}
                  </div>

                  {selectedEvidence.length > 0 && (
                    <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2 space-y-1">
                      <div className="flex items-center gap-1 text-[10px] font-semibold uppercase text-mesh-muted">
                        <FileText className="h-3 w-3 text-cyan-300" />
                        <span>Current Evidence</span>
                      </div>
                      {selectedEvidence.map((ev) => (
                        <div key={ev.id} className="text-[11px] text-slate-300">
                          {ev.original_text} ({ev.source.name}, w={ev.source.trust_weight})
                        </div>
                      ))}
                    </div>
                  )}

                  <label className="block">
                    <span className="font-medium text-slate-300">Resolution Mode</span>
                    <select
                      value={resolveOutcome}
                      onChange={(e) =>
                        setResolveOutcome(
                          e.target.value as typeof resolveOutcome
                        )
                      }
                      className="mt-1 w-full rounded border border-mesh-border bg-mesh-bg px-2.5 py-1.5 text-xs text-slate-100"
                    >
                      <option value="resolved_by_reconciliation">
                        Link Newly Reconciled Active Claim (Recommended)
                      </option>
                      <option value="confirmed_still_valid">
                        Audited Human Review: Confirmed Still Valid
                      </option>
                      <option value="retracted_historical">
                        Audited Human Review: Retract to Historical
                      </option>
                    </select>
                  </label>

                  {resolveOutcome === "resolved_by_reconciliation" ? (
                    <label className="block">
                      <span className="font-medium text-slate-300">
                        Reconciled Active Claim
                      </span>
                      <select
                        value={reconcilingMemId}
                        onChange={(e) => setReconcilingMemId(e.target.value)}
                        className="mt-1 w-full rounded border border-mesh-border bg-mesh-bg px-2.5 py-1.5 text-xs text-slate-100"
                      >
                        <option value="">Select active claim...</option>
                        {activeMemories.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.entity.canonical_name}.{m.normalized_predicate} ={" "}
                            {JSON.stringify(m.value)}
                          </option>
                        ))}
                      </select>
                    </label>
                  ) : (
                    <label className="flex items-start gap-2 rounded border border-amber-500/30 bg-amber-500/5 p-2 text-[11px] text-amber-200">
                      <input
                        type="checkbox"
                        checked={humanConfirmed}
                        onChange={(e) => setHumanConfirmed(e.target.checked)}
                        className="mt-0.5"
                      />
                      <span>
                        Confirm audited human review (recorded explicitly as human review,
                        not AI-verified factual truth).
                      </span>
                    </label>
                  )}

                  <label className="block">
                    <span className="font-medium text-slate-300">
                      Revalidation Rationale (min 12 chars)
                    </span>
                    <textarea
                      rows={2}
                      required
                      minLength={12}
                      value={resolveRationale}
                      onChange={(e) => setResolveRationale(e.target.value)}
                      placeholder="Explain evidence checked against updated prerequisite..."
                      className="mt-1 w-full rounded border border-mesh-border bg-mesh-bg px-2.5 py-1.5 text-xs text-slate-100"
                    />
                  </label>

                  {resolveFeedback && (
                    <div
                      className={`rounded border p-2 text-[11px] ${
                        resolveFeedback.kind === "success"
                          ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
                          : "border-rose-500/30 bg-rose-500/10 text-rose-200"
                      }`}
                    >
                      {resolveFeedback.text}
                    </div>
                  )}

                  <button
                    type="submit"
                    disabled={resolveSubmitting || resolveRationale.trim().length < 12}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/20 px-3 py-1.5 text-xs font-medium text-emerald-100 hover:bg-emerald-500/30 disabled:opacity-50"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    <span>{resolveSubmitting ? "Resolving..." : "Resolve Review"}</span>
                  </button>
                </form>
              )}
            </div>
          )}
        </div>

        {/* Dependency Registration Form */}
        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-5 space-y-4 text-xs">
          <div className="flex items-center gap-2 border-b border-mesh-border pb-3">
            <GitBranch className="h-4 w-4 text-cyan-400" />
            <h3 className="font-semibold text-slate-100">
              Register Dependency (A depends_on B)
            </h3>
          </div>

          <form onSubmit={(e) => void handleCreateDependency(e)} className="space-y-3">
            <label className="block">
              <span className="font-medium text-slate-300">
                Dependent Memory A (may require review)
              </span>
              <select
                required
                value={depDependentId}
                onChange={(e) => setDepDependentId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 text-xs text-slate-100"
              >
                <option value="">Select dependent memory A...</option>
                {memories.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.entity.canonical_name}.{m.normalized_predicate} ({m.status}, v
                    {m.version_number})
                  </option>
                ))}
              </select>
            </label>

            <label className="block">
              <span className="font-medium text-slate-300">
                Prerequisite Memory B (underlying fact)
              </span>
              <select
                required
                value={depPrereqId}
                onChange={(e) => setDepPrereqId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 text-xs text-slate-100"
              >
                <option value="">Select prerequisite memory B...</option>
                {memories.map((m) => (
                  <option key={m.id} value={m.id}>
                    {m.entity.canonical_name}.{m.normalized_predicate} ({m.status}, v
                    {m.version_number})
                  </option>
                ))}
              </select>
            </label>

            {sameMemorySelected && (
              <div
                role="alert"
                className="rounded border border-rose-500/40 bg-rose-500/10 p-2 text-[11px] text-rose-200"
              >
                Self-dependency rejected: dependent A and prerequisite B must be distinct memories.
              </div>
            )}

            <label className="block">
              <span className="font-medium text-slate-300">
                Dependency Description (optional)
              </span>
              <input
                type="text"
                maxLength={500}
                value={depRationale}
                onChange={(e) => setDepRationale(e.target.value)}
                placeholder="e.g., Compatibility check depends on production Python version."
                className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 text-xs text-slate-100"
              />
            </label>

            <label className="inline-flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={depPinned}
                onChange={(e) => setDepPinned(e.target.checked)}
              />
              <span>Pin strictly to selected prerequisite version ID (uncheck for logical version tracking)</span>
            </label>

            {depFeedback && (
              <div
                role={depFeedback.kind === "error" ? "alert" : "status"}
                className={`rounded border p-2.5 text-[11px] ${
                  depFeedback.kind === "success"
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-200"
                    : "border-rose-500/30 bg-rose-500/10 text-rose-200"
                }`}
              >
                {depFeedback.text}
              </div>
            )}

            <button
              type="submit"
              disabled={
                depSubmitting || !depDependentId || !depPrereqId || sameMemorySelected
              }
              className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/20 px-3 py-2 text-xs font-medium text-cyan-100 hover:bg-cyan-500/30 disabled:opacity-50"
            >
              <Plus className="h-3.5 w-3.5" />
              <span>{depSubmitting ? "Registering..." : "Create Dependency"}</span>
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
