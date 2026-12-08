import { useEffect, useMemo, useRef } from "react";
import "@xyflow/react/dist/style.css";
import {
  Background,
  Controls,
  MarkerType,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesInitialized,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import { Maximize2 } from "lucide-react";
import type { GraphEdgeItem, GraphNodeItem } from "../types/memory";

interface KnowledgeGraphCanvasProps {
  nodes: GraphNodeItem[];
  edges: GraphEdgeItem[];
  selectedNodeId: string | null;
  selectedEdgeId: string | null;
  highlightedNodeIds?: string[];
  highlightedEdgeIds?: string[];
  onSelectNode: (node: GraphNodeItem) => void;
  onSelectEdge: (edge: GraphEdgeItem) => void;
  heightClass?: string;
}

const NODE_STYLE_MAP: Record<string, string> = {
  active:
    "border-emerald-400/75 bg-emerald-950/75 text-emerald-100 shadow-sm",
  historical:
    "border-slate-500/70 bg-slate-900/80 text-slate-300",
  disputed:
    "border-rose-500/80 bg-rose-950/80 text-rose-100",
  quarantined:
    "border-rose-600/80 bg-rose-950/85 text-rose-200",
  needs_review:
    "border-amber-400/80 bg-amber-950/75 text-amber-100",
  pending:
    "border-cyan-500/60 bg-slate-900/85 text-cyan-100",
  source:
    "border-purple-400/75 bg-purple-950/70 text-purple-100",
  entity:
    "border-sky-400/70 bg-sky-950/70 text-sky-100",
};

const EDGE_COLOR_MAP: Record<string, string> = {
  depends_on: "#f59e0b",
  supersedes: "#38bdf8",
  contradicts: "#f43f5e",
  supports: "#10b981",
  duplicates: "#94a3b8",
  related_to: "#64748b",
  belongs_to: "#0284c7",
  sourced_from: "#a855f7",
};

const MAX_ROWS_PER_COL = 7;
const COL_STEP_X = 290;
const ROW_STEP_Y = 115;
const EMPTY_IDS: string[] = [];

function placeLane(
  items: GraphNodeItem[],
  startX: number,
  startY: number,
  positions: Map<string, { x: number; y: number }>
): number {
  if (items.length === 0) {
    return startX;
  }
  const cols = Math.ceil(items.length / MAX_ROWS_PER_COL);
  items.forEach((n, idx) => {
    const col = Math.floor(idx / MAX_ROWS_PER_COL);
    const row = idx % MAX_ROWS_PER_COL;
    positions.set(n.id, {
      x: startX + col * COL_STEP_X,
      y: startY + row * ROW_STEP_Y,
    });
  });
  return startX + cols * COL_STEP_X;
}

function computeDeterministicLayout(
  graphNodes: GraphNodeItem[],
  graphEdges: GraphEdgeItem[]
): Map<string, { x: number; y: number }> {
  const positions = new Map<string, { x: number; y: number }>();

  const sources = graphNodes
    .filter((n) => n.node_type === "source")
    .sort((a, b) => a.label.localeCompare(b.label) || a.id.localeCompare(b.id));
  const entities = graphNodes
    .filter((n) => n.node_type === "entity")
    .sort((a, b) => a.label.localeCompare(b.label) || a.id.localeCompare(b.id));
  const memories = graphNodes.filter(
    (n) => n.node_type === "memory" || n.node_type === "memory_version"
  );
  const others = graphNodes.filter(
    (n) =>
      n.node_type !== "source" &&
      n.node_type !== "entity" &&
      n.node_type !== "memory" &&
      n.node_type !== "memory_version"
  );

  let cursorX = 40;
  cursorX = placeLane(sources, cursorX, 40, positions);
  if (sources.length > 0) cursorX += 30;

  cursorX = placeLane(entities, cursorX, 40, positions);
  if (entities.length > 0) cursorX += 30;

  // Compute dependency tier for memories so prerequisites appear left of dependents
  const memIds = new Set(memories.map((m) => m.id));
  const prereqOf = new Map<string, string[]>();
  for (const e of graphEdges) {
    if (e.edge_type === "depends_on" && memIds.has(e.source) && memIds.has(e.target)) {
      const list = prereqOf.get(e.source) ?? [];
      list.push(e.target);
      prereqOf.set(e.source, list);
    }
  }

  const tierCache = new Map<string, number>();
  const computeTier = (id: string, visiting = new Set<string>()): number => {
    const cached = tierCache.get(id);
    if (cached !== undefined) {
      return cached;
    }
    if (visiting.has(id)) {
      return 0;
    }
    visiting.add(id);
    const deps = prereqOf.get(id) ?? [];
    const tier =
      deps.length === 0
        ? 0
        : Math.max(...deps.map((d) => computeTier(d, visiting))) + 1;
    visiting.delete(id);
    tierCache.set(id, tier);
    return tier;
  };

  const buckets = new Map<number, GraphNodeItem[]>();
  for (const m of memories) {
    const t = computeTier(m.id);
    const arr = buckets.get(t) ?? [];
    arr.push(m);
    buckets.set(t, arr);
  }

  for (const [, items] of [...buckets.entries()].sort((a, b) => a[0] - b[0])) {
    // Cluster memories by entity + predicate + version so related facts stay visually grouped
    items.sort(
      (a, b) =>
        (a.entity_name ?? "").localeCompare(b.entity_name ?? "") ||
        (a.predicate ?? "").localeCompare(b.predicate ?? "") ||
        (a.version_number ?? 0) - (b.version_number ?? 0) ||
        a.id.localeCompare(b.id)
    );
    cursorX = placeLane(items, cursorX, 40, positions);
    cursorX += 30;
  }

  if (others.length > 0) {
    placeLane(others, cursorX, 40, positions);
  }

  return positions;
}

function buildNodeClassName(
  n: GraphNodeItem,
  isSelected: boolean,
  isHighlighted: boolean
): string {
  const styleKey =
    n.node_type === "source"
      ? "source"
      : n.node_type === "entity"
        ? "entity"
        : n.status ?? "pending";
  return `!w-60 !rounded-xl !border !px-3 !py-2.5 !text-xs ${
    NODE_STYLE_MAP[styleKey] ?? NODE_STYLE_MAP.pending
  } ${
    isSelected
      ? "!ring-2 !ring-cyan-400"
      : isHighlighted
        ? "!ring-2 !ring-amber-400"
        : ""
  }`;
}

function ViewportController({ topologyKey }: { topologyKey: string }) {
  const { fitView } = useReactFlow();
  const nodesInitialized = useNodesInitialized();
  const lastFittedRef = useRef<string>("");

  useEffect(() => {
    if (!topologyKey) {
      return;
    }
    const fitSignature = `${topologyKey}#${nodesInitialized ? "init" : "pending"}`;
    if (lastFittedRef.current === fitSignature) {
      return;
    }
    lastFittedRef.current = fitSignature;
    let cancelled = false;
    const raf = window.requestAnimationFrame(() => {
      if (!cancelled) {
        void fitView({
          padding: 0.16,
          duration: 150,
          minZoom: 0.08,
          maxZoom: 1.25,
        });
      }
    });
    return () => {
      cancelled = true;
      window.cancelAnimationFrame(raf);
    };
  }, [topologyKey, nodesInitialized, fitView]);

  return (
    <button
      type="button"
      onClick={() =>
        void fitView({
          padding: 0.16,
          duration: 200,
          minZoom: 0.08,
          maxZoom: 1.25,
        })
      }
      title="Fit graph to viewport"
      aria-label="Fit graph to viewport"
      className="absolute right-3 top-3 z-10 inline-flex items-center gap-1 rounded-md border border-mesh-border bg-mesh-surface/90 px-2 py-1 font-mono text-[10px] text-slate-200 shadow hover:border-cyan-500/50 hover:text-cyan-200"
    >
      <Maximize2 className="h-3 w-3" />
      <span>Fit View</span>
    </button>
  );
}

function KnowledgeGraphCanvasInner({
  nodes: rawNodes,
  edges: rawEdges,
  selectedNodeId,
  selectedEdgeId,
  highlightedNodeIds = EMPTY_IDS,
  highlightedEdgeIds = EMPTY_IDS,
  onSelectNode,
  onSelectEdge,
  heightClass = "h-[540px]",
}: KnowledgeGraphCanvasProps) {
  const highlightedNodeKey = highlightedNodeIds.join("|");
  const highlightedEdgeKey = highlightedEdgeIds.join("|");
  const highlightedNodeSet = useMemo(
    () => new Set(highlightedNodeKey ? highlightedNodeKey.split("|") : []),
    [highlightedNodeKey]
  );
  const highlightedEdgeSet = useMemo(
    () => new Set(highlightedEdgeKey ? highlightedEdgeKey.split("|") : []),
    [highlightedEdgeKey]
  );
  const layout = useMemo(
    () => computeDeterministicLayout(rawNodes, rawEdges),
    [rawNodes, rawEdges]
  );

  // Topology key tracks node set + positions + edge set ONLY (ignores selection/highlight changes)
  const topologyKey = useMemo(() => {
    const nodeSig = rawNodes
      .map((n) => {
        const p = layout.get(n.id);
        return `${n.id}@${p?.x ?? 0},${p?.y ?? 0}`;
      })
      .join("|");
    const edgeSig = rawEdges.map((e) => e.id).join("|");
    return `${nodeSig}::${edgeSig}`;
  }, [rawNodes, rawEdges, layout]);

  const initialFlowNodes: Node[] = useMemo(
    () =>
      rawNodes.map((n) => {
        const pos = layout.get(n.id) ?? { x: 0, y: 0 };
        const badgeText =
          n.node_type === "source"
            ? "SOURCE"
            : n.node_type === "entity"
              ? "ENTITY"
              : (n.status ?? "MEMORY").toUpperCase();
        const isSelected = selectedNodeId === n.id;
        const isHighlighted =
          highlightedNodeSet.has(n.id) ||
          (n.memory_id ? highlightedNodeSet.has(n.memory_id) : false);

        return {
          id: n.id,
          position: pos,
          selected: isSelected,
          sourcePosition: Position.Right,
          targetPosition: Position.Left,
          data: {
            label: (
              <div className="text-left space-y-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="rounded bg-black/35 px-1.5 py-0.5 font-mono text-[9px] uppercase tracking-wider">
                    {badgeText}
                  </span>
                  {n.version_number !== null && (
                    <span className="font-mono text-[9px] opacity-80">
                      v{n.version_number}
                    </span>
                  )}
                </div>
                <div className="font-medium text-[11px] leading-snug break-words">
                  {n.label}
                </div>
              </div>
            ),
          },
          className: buildNodeClassName(n, isSelected, isHighlighted),
        };
      }),
    [rawNodes, layout, selectedNodeId, highlightedNodeSet]
  );

  const isDenseGraph = rawEdges.length > 20;

  const initialFlowEdges: Edge[] = useMemo(
    () =>
      rawEdges.map((e) => {
        const color = EDGE_COLOR_MAP[e.edge_type] ?? "#64748b";
        const isSelected = selectedEdgeId === e.id;
        const isHighlighted = highlightedEdgeSet.has(e.id);
        const showLabel =
          e.edge_origin === "persisted" || !isDenseGraph || isSelected || isHighlighted;
        return {
          id: e.id,
          source: e.source,
          target: e.target,
          selected: isSelected,
          label: showLabel ? e.edge_type : undefined,
          animated: isHighlighted,
          markerEnd: {
            type: MarkerType.ArrowClosed,
            color: isHighlighted ? "#fbbf24" : color,
            width: 16,
            height: 16,
          },
          style: {
            stroke: isHighlighted ? "#fbbf24" : color,
            strokeWidth:
              isSelected || isHighlighted ? 2.8 : e.edge_origin === "persisted" ? 2 : 1.25,
            strokeDasharray: e.edge_origin === "derived" ? "5 4" : undefined,
            opacity:
              isSelected || isHighlighted
                ? 1
                : e.edge_origin === "derived" && isDenseGraph
                  ? 0.45
                  : 0.9,
          },
          labelStyle: {
            fill: "#e2e8f0",
            fontSize: 10,
            fontFamily: "monospace",
          },
          labelBgStyle: {
            fill: "#0f172a",
            fillOpacity: 0.9,
          },
        };
      }),
    [rawEdges, selectedEdgeId, highlightedEdgeSet, isDenseGraph]
  );

  const [flowNodes, setFlowNodes, onNodesChange] = useNodesState(initialFlowNodes);
  const [flowEdges, setFlowEdges, onEdgesChange] = useEdgesState(initialFlowEdges);

  // Sync structural node updates while preserving internal measured dimensions on selection
  useEffect(() => {
    setFlowNodes((prev) => {
      const prevById = new Map(prev.map((n) => [n.id, n]));
      return initialFlowNodes.map((next) => {
        const old = prevById.get(next.id);
        if (!old) {
          return next;
        }
        return {
          ...old,
          position: next.position,
          selected: next.selected,
          data: next.data,
          className: next.className,
        };
      });
    });
  }, [initialFlowNodes, setFlowNodes]);

  useEffect(() => {
    setFlowEdges(initialFlowEdges);
  }, [initialFlowEdges, setFlowEdges]);

  return (
    <div
      className={`relative w-full min-w-0 min-h-[340px] overflow-hidden rounded-xl border border-mesh-border bg-[#070b14] ${heightClass}`}
      data-testid="knowledge-graph-canvas"
    >
      <ReactFlow
        nodes={flowNodes}
        edges={flowEdges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        fitView
        fitViewOptions={{ padding: 0.16, minZoom: 0.08, maxZoom: 1.25 }}
        minZoom={0.08}
        maxZoom={1.75}
        nodesDraggable={false}
        nodesConnectable={false}
        onNodeClick={(_ev, node) => {
          const found = rawNodes.find((n) => n.id === node.id);
          if (found) {
            onSelectNode(found);
          }
        }}
        onEdgeClick={(_ev, edge) => {
          const found = rawEdges.find((e) => e.id === edge.id);
          if (found) {
            onSelectEdge(found);
          }
        }}
      >
        <ViewportController topologyKey={topologyKey} />
        <Background color="#1e293b" gap={18} />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}

export function KnowledgeGraphCanvas(props: KnowledgeGraphCanvasProps) {
  return (
    <ReactFlowProvider>
      <KnowledgeGraphCanvasInner {...props} />
    </ReactFlowProvider>
  );
}
