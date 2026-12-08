import { useCallback, useEffect, useRef, useState } from "react";
import {
  AlertCircle,
  FileText,
  GitFork,
  Info,
  Loader2,
  RefreshCw,
} from "lucide-react";
import { KnowledgeGraphCanvas } from "../components/KnowledgeGraphCanvas";
import { StructuredValueBlock } from "../components/StructuredValueBlock";
import {
  ApiClientError,
  fetchEntities,
  fetchGraph,
  fetchMemoryDependencies,
  fetchMemoryEvidence,
} from "../services/apiClient";
import type {
  EntityItem,
  EvidenceItem,
  GraphEdgeItem,
  GraphNodeItem,
  GraphResponse,
  MemoryDependenciesResponse,
} from "../types/memory";

interface MemoryGraphPageProps {
  initialEntityId?: string | null;
}

function formatUtcGraphTimestamp(iso: string | null | undefined): string {
  if (!iso) {
    return "Open / Current";
  }
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) {
    return iso;
  }
  return d.toISOString().replace("T", " ").slice(0, 19) + " UTC";
}

export function MemoryGraphPage({ initialEntityId = null }: MemoryGraphPageProps) {
  const [entities, setEntities] = useState<EntityItem[]>([]);
  const [entityId, setEntityId] = useState(initialEntityId ?? "");
  const [statusFilter, setStatusFilter] = useState("");
  const [relationshipType, setRelationshipType] = useState("");
  const [includeHistorical, setIncludeHistorical] = useState(false);
  const [includeSources, setIncludeSources] = useState(true);

  const [graph, setGraph] = useState<GraphResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedNode, setSelectedNode] = useState<GraphNodeItem | null>(null);
  const [selectedEdge, setSelectedEdge] = useState<GraphEdgeItem | null>(null);
  const [nodeEvidence, setNodeEvidence] = useState<EvidenceItem[]>([]);
  const [nodeDeps, setNodeDeps] = useState<MemoryDependenciesResponse | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);

  const activeNodeIdRef = useRef<string | null>(null);

  const loadNodeDetails = useCallback(async (node: GraphNodeItem) => {
    if (!node.memory_id) {
      setNodeEvidence([]);
      setNodeDeps(null);
      setDetailLoading(false);
      return;
    }
    setDetailLoading(true);
    try {
      const [evRes, depRes] = await Promise.all([
        fetchMemoryEvidence(node.memory_id),
        fetchMemoryDependencies(node.memory_id),
      ]);
      if (activeNodeIdRef.current !== node.id) {
        return;
      }
      setNodeEvidence(evRes.items);
      setNodeDeps(depRes);
    } catch {
      // Non-fatal detail error keeps graph interactive
    } finally {
      if (activeNodeIdRef.current === node.id) {
        setDetailLoading(false);
      }
    }
  }, []);

  const loadGraph = useCallback(
    async (signal?: AbortSignal) => {
      setLoading(true);
      setError(null);
      try {
        const res = await fetchGraph(
          {
            entityId: entityId || undefined,
            status: statusFilter || undefined,
            relationshipType: relationshipType || undefined,
            includeHistorical,
            includeSources,
            limit: 150,
          },
          signal
        );
        setGraph(res);

        // Synchronize inspector selection against newly fetched graph nodes/edges
        setSelectedNode((prev) => {
          if (!prev) {
            return null;
          }
          const exactMatch = res.nodes.find((n) => n.id === prev.id);
          const memoryMatch =
            exactMatch ??
            (prev.memory_id
              ? res.nodes.find((n) => n.memory_id === prev.memory_id)
              : undefined);
          if (!memoryMatch) {
            activeNodeIdRef.current = null;
            setNodeEvidence([]);
            setNodeDeps(null);
            return null;
          }
          activeNodeIdRef.current = memoryMatch.id;
          if (memoryMatch.memory_id !== prev.memory_id) {
            void loadNodeDetails(memoryMatch);
          }
          return memoryMatch;
        });

        setSelectedEdge((prev) => {
          if (!prev) {
            return null;
          }
          return res.edges.find((e) => e.id === prev.id) ?? null;
        });
      } catch (err) {
        if (signal?.aborted || (err as Error).name === "AbortError") {
          return;
        }
        setError(
          err instanceof ApiClientError
            ? err.message
            : "Failed to load dynamic knowledge graph."
        );
      } finally {
        if (!signal?.aborted) {
          setLoading(false);
        }
      }
    },
    [
      entityId,
      statusFilter,
      relationshipType,
      includeHistorical,
      includeSources,
      loadNodeDetails,
    ]
  );

  useEffect(() => {
    if (initialEntityId !== null && initialEntityId !== undefined) {
      setEntityId(initialEntityId);
    }
  }, [initialEntityId]);

  useEffect(() => {
    const controller = new AbortController();
    fetchEntities(controller.signal)
      .then((res) => setEntities(res.items))
      .catch(() => {});
    return () => controller.abort();
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void loadGraph(controller.signal);
    return () => controller.abort();
  }, [loadGraph]);

  const handleSelectNode = async (node: GraphNodeItem) => {
    activeNodeIdRef.current = node.id;
    setSelectedEdge(null);
    setSelectedNode(node);
    setNodeEvidence([]);
    setNodeDeps(null);
    await loadNodeDetails(node);
  };

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-mesh-border bg-mesh-surface p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-mesh-border pb-4">
          <div className="flex items-center gap-2.5">
            <GitFork className="h-5 w-5 text-cyan-400" />
            <div>
              <h2 className="text-sm font-semibold text-slate-100">
                Dynamic Knowledge Graph
              </h2>
              <p className="text-xs text-mesh-subtle">
                Live NetworkX topology built exclusively from persisted entities,
                sources, memory versions, and explicit relationships.
              </p>
            </div>
          </div>

          <button
            type="button"
            onClick={() => void loadGraph()}
            disabled={loading}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-100 hover:bg-cyan-500/25 disabled:opacity-50"
          >
            {loading ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            <span>Refresh Graph</span>
          </button>
        </div>

        {/* Filters */}
        <div className="grid gap-3 md:grid-cols-4 text-xs">
          <label className="block">
            <span className="font-medium text-slate-300">Entity</span>
            <select
              value={entityId}
              onChange={(e) => setEntityId(e.target.value)}
              className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 text-xs text-slate-100"
            >
              <option value="">All entities</option>
              {entities.map((ent) => (
                <option key={ent.id} value={ent.id}>
                  {ent.canonical_name} ({ent.entity_type})
                </option>
              ))}
            </select>
          </label>

          <label className="block">
            <span className="font-medium text-slate-300">Memory Status</span>
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 text-xs text-slate-100"
            >
              <option value="">All statuses</option>
              <option value="active">active</option>
              <option value="needs_review">needs_review</option>
              <option value="disputed">disputed</option>
              <option value="historical">historical</option>
              <option value="pending">pending</option>
              <option value="quarantined">quarantined</option>
            </select>
          </label>

          <label className="block">
            <span className="font-medium text-slate-300">Edge Type</span>
            <select
              value={relationshipType}
              onChange={(e) => setRelationshipType(e.target.value)}
              className="mt-1 w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-2 text-xs text-slate-100"
            >
              <option value="">All relationships</option>
              <option value="depends_on">depends_on (persisted)</option>
              <option value="supersedes">supersedes (persisted)</option>
              <option value="contradicts">contradicts (persisted)</option>
              <option value="supports">supports (persisted)</option>
              <option value="duplicates">duplicates (persisted)</option>
              <option value="belongs_to">belongs_to (derived)</option>
              <option value="sourced_from">sourced_from (derived)</option>
            </select>
          </label>

          <div className="flex flex-col justify-end gap-2 pb-1">
            <label className="inline-flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={includeHistorical}
                onChange={(e) => setIncludeHistorical(e.target.checked)}
                className="rounded border-mesh-border bg-mesh-bg"
              />
              <span>Include historical versions</span>
            </label>
            <label className="inline-flex items-center gap-2 text-slate-300">
              <input
                type="checkbox"
                checked={includeSources}
                onChange={(e) => setIncludeSources(e.target.checked)}
                className="rounded border-mesh-border bg-mesh-bg"
              />
              <span>Include source nodes</span>
            </label>
          </div>
        </div>

        {/* Real Node/Edge Counts & Legend */}
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-mesh-border bg-mesh-bg/60 px-3 py-2 text-[11px]">
          <div className="flex flex-wrap items-center gap-3 font-mono text-mesh-subtle">
            <span>
              Nodes: <strong className="text-slate-100">{graph?.node_count ?? 0}</strong>
            </span>
            <span>
              Edges: <strong className="text-slate-100">{graph?.edge_count ?? 0}</strong>{" "}
              ({graph?.persisted_edge_count ?? 0} persisted,{" "}
              {graph?.derived_edge_count ?? 0} derived)
            </span>
            {graph?.truncated && (
              <span className="text-amber-300">Truncated to node limit</span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2 text-[10px]">
            <span className="rounded border border-emerald-400/75 bg-emerald-950/75 px-1.5 py-0.5 text-emerald-100">
              Active
            </span>
            <span className="rounded border border-amber-400/80 bg-amber-950/75 px-1.5 py-0.5 text-amber-100">
              Needs Review
            </span>
            <span className="rounded border border-rose-500/80 bg-rose-950/80 px-1.5 py-0.5 text-rose-100">
              Disputed / Quarantined
            </span>
            <span className="rounded border border-slate-500/70 bg-slate-900/80 px-1.5 py-0.5 text-slate-300">
              Historical
            </span>
            <span className="rounded border border-purple-400/75 bg-purple-950/70 px-1.5 py-0.5 text-purple-100">
              Source
            </span>
          </div>
        </div>

        <div className="flex items-start gap-2 rounded-lg border border-cyan-500/20 bg-cyan-500/5 px-3 py-2 text-[11px] text-cyan-200">
          <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
          <span>
            Direction convention: solid <code className="font-mono">A ──depends_on──► B</code> means
            dependent memory A may require review when prerequisite B changes. Dashed edges represent derived
            entity/provenance structure.
          </span>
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

      {loading && !graph ? (
        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-10 text-center text-xs text-mesh-subtle">
          Building knowledge graph from SQLite records...
        </div>
      ) : graph && graph.nodes.length === 0 ? (
        <div className="rounded-xl border border-mesh-border bg-mesh-surface p-10 text-center text-xs text-mesh-subtle">
          <p className="font-medium text-slate-300">No graph nodes match current filters.</p>
          <p className="mt-1">Adjust entity, status, or edge filters above.</p>
        </div>
      ) : graph ? (
        <div className="grid min-w-0 gap-6 lg:grid-cols-3">
          <div className="min-w-0 lg:col-span-2">
            <KnowledgeGraphCanvas
              nodes={graph.nodes}
              edges={graph.edges}
              selectedNodeId={selectedNode?.id ?? null}
              selectedEdgeId={selectedEdge?.id ?? null}
              onSelectNode={(node) => {
                void handleSelectNode(node);
              }}
              onSelectEdge={(edge) => {
                activeNodeIdRef.current = null;
                setSelectedNode(null);
                setNodeEvidence([]);
                setNodeDeps(null);
                setSelectedEdge(edge);
              }}
            />
          </div>

          <div className="min-w-0 rounded-xl border border-mesh-border bg-mesh-surface p-4 text-xs space-y-3">
            <h3 className="border-b border-mesh-border pb-2 text-xs font-semibold uppercase tracking-wider text-slate-200">
              Graph Node / Edge Inspector
            </h3>

            {selectedNode ? (
              <div className="space-y-3">
                <div className="space-y-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-[10px] uppercase text-cyan-300">
                      {selectedNode.node_type}
                      {selectedNode.status ? ` · ${selectedNode.status}` : ""}
                    </span>
                    {selectedNode.version_number !== null && (
                      <span className="rounded border border-mesh-border bg-mesh-bg px-1.5 py-0.5 font-mono text-[10px] text-slate-200">
                        v{selectedNode.version_number}
                      </span>
                    )}
                    {(selectedNode.node_type === "memory" ||
                      selectedNode.node_type === "memory_version") && (
                      <span
                        className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                          selectedNode.recorded_to === null
                            ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                            : "border-slate-500/40 bg-slate-800/70 text-slate-300"
                        }`}
                      >
                        {selectedNode.recorded_to === null
                          ? "Current Recorded Version"
                          : "Older Recorded Version"}
                      </span>
                    )}
                  </div>

                  {selectedNode.entity_name && selectedNode.predicate ? (
                    <div className="font-semibold text-slate-100">
                      {selectedNode.entity_name} ·{" "}
                      <span className="font-mono text-cyan-300">
                        {selectedNode.predicate}
                      </span>
                    </div>
                  ) : (
                    <div className="font-semibold text-slate-100">
                      {selectedNode.label}
                    </div>
                  )}

                  {selectedNode.statement && (
                    <p className="text-slate-300 leading-relaxed whitespace-pre-wrap break-words">
                      {selectedNode.statement}
                    </p>
                  )}
                </div>

                {selectedNode.value !== null && selectedNode.value !== undefined && (
                  <StructuredValueBlock
                    value={selectedNode.value}
                    label="Complete Memory Value"
                    compact
                  />
                )}

                {typeof selectedNode.metadata?.canonical_context_key === "string" && (
                  <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-2 font-mono text-[10px] text-slate-300 break-words">
                    <span className="text-mesh-muted">Context: </span>
                    {selectedNode.metadata.canonical_context_key}
                  </div>
                )}

                <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-2.5 font-mono text-[10px] text-mesh-subtle space-y-1 break-all">
                  <div>Node ID: {selectedNode.id}</div>
                  {selectedNode.memory_id && (
                    <div>Memory ID: {selectedNode.memory_id}</div>
                  )}
                  {selectedNode.version_group_id && (
                    <div>Version Group: {selectedNode.version_group_id}</div>
                  )}
                  {selectedNode.trust_weight !== null && (
                    <div>Heuristic Trust Weight: {selectedNode.trust_weight}</div>
                  )}
                  {selectedNode.valid_from && (
                    <div>
                      Valid: {formatUtcGraphTimestamp(selectedNode.valid_from)} →{" "}
                      {selectedNode.valid_to
                        ? formatUtcGraphTimestamp(selectedNode.valid_to)
                        : "Open-ended"}
                    </div>
                  )}
                  {selectedNode.recorded_from && (
                    <div>
                      Recorded: {formatUtcGraphTimestamp(selectedNode.recorded_from)} →{" "}
                      {selectedNode.recorded_to
                        ? formatUtcGraphTimestamp(selectedNode.recorded_to)
                        : "Current (Open)"}
                    </div>
                  )}
                </div>

                {detailLoading && (
                  <div className="text-mesh-subtle">Loading evidence & dependencies...</div>
                )}

                {nodeEvidence.length > 0 && (
                  <div className="space-y-1.5 border-t border-mesh-border pt-2">
                    <div className="flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wider text-mesh-muted">
                      <FileText className="h-3.5 w-3.5 text-purple-300" />
                      <span>Preserved Evidence ({nodeEvidence.length})</span>
                    </div>
                    {nodeEvidence.map((ev) => (
                      <div
                        key={ev.id}
                        className="rounded border border-mesh-border bg-mesh-bg/60 p-2 text-[11px]"
                      >
                        <p className="text-slate-200 whitespace-pre-wrap break-words">
                          {ev.original_text}
                        </p>
                        <div className="mt-1 font-mono text-[10px] text-purple-300">
                          {ev.source.name} ({ev.source.source_type}, w={ev.source.trust_weight})
                        </div>
                      </div>
                    ))}
                  </div>
                )}

                {nodeDeps && (
                  <div className="space-y-1.5 border-t border-mesh-border pt-2 text-[11px]">
                    <div className="font-semibold text-slate-200">
                      Dependencies ({nodeDeps.total_prerequisites} prerequisites,{" "}
                      {nodeDeps.total_dependents} dependents)
                    </div>
                    {nodeDeps.prerequisites.map((p) => (
                      <div key={p.relationship_id} className="text-cyan-200">
                        Depends on: {p.related_memory.entity.canonical_name}.
                        {p.related_memory.normalized_predicate} ({p.resolved_via})
                      </div>
                    ))}
                    {nodeDeps.dependents.map((d) => (
                      <div key={d.relationship_id} className="text-amber-200">
                        Impacts: {d.related_memory.entity.canonical_name}.
                        {d.related_memory.normalized_predicate} ({d.resolved_via})
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ) : selectedEdge ? (
              <div className="space-y-2.5">
                <div>
                  <span className="rounded border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 font-mono text-[10px] uppercase text-amber-200">
                    {selectedEdge.edge_type} ({selectedEdge.edge_origin})
                  </span>
                </div>
                <div className="rounded-lg border border-mesh-border bg-mesh-bg/60 p-2.5 font-mono text-[10px] text-slate-300 space-y-1 break-all">
                  <div>Source: {selectedEdge.source}</div>
                  <div>Target: {selectedEdge.target}</div>
                  <div>Origin: {selectedEdge.edge_origin}</div>
                  {selectedEdge.resolved_via && (
                    <div>Resolved Via: {selectedEdge.resolved_via}</div>
                  )}
                  <div>Version Pinned: {String(selectedEdge.version_pinned)}</div>
                  {selectedEdge.rationale && (
                    <div className="font-sans text-[11px] text-slate-200 pt-1 break-words">
                      Rationale: {selectedEdge.rationale}
                    </div>
                  )}
                </div>
              </div>
            ) : (
              <p className="text-mesh-subtle leading-relaxed">
                Select any node or directed edge in the graph to inspect persisted
                memory values, statements, temporal windows, source provenance, and dependency resolution details.
              </p>
            )}
          </div>
        </div>
      ) : null}
    </div>
  );
}
