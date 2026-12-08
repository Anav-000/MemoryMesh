import {
  Activity,
  Clock,
  FlaskConical,
  GitFork,
  History,
  Radar,
  ScrollText,
  Swords,
} from "lucide-react";
import type { NavItemConfig, NavSectionId } from "../types/system";

export const NAV_ITEMS: NavItemConfig[] = [
  {
    id: "overview",
    label: "Overview",
    phase: "v1.0.0 · Live",
    implemented: true,
    summary:
      "Runtime health, logical vs version telemetry, recent decisions, and memory inventory.",
  },
  {
    id: "memory-graph",
    label: "Memory Graph",
    phase: "v1.0.0 · Live",
    implemented: true,
    summary:
      "Interactive dependency, contradiction, and provenance topology across stored memories.",
  },
  {
    id: "conflict-arena",
    label: "Conflict Arena",
    phase: "v1.0.0 · Live",
    implemented: true,
    summary:
      "Interactive workbench for conflicting, duplicated, outdated, and unreliable claims.",
  },
  {
    id: "time-machine",
    label: "Time Machine",
    phase: "v1.0.0 · Live",
    implemented: true,
    summary:
      "Bi-temporal memory inspection separating validity time from recorded transaction time.",
  },
  {
    id: "impact-analysis",
    label: "Impact Analysis",
    phase: "v1.0.0 · Live",
    implemented: true,
    summary:
      "Downstream dependency propagation showing memories invalidated or flagged by updates.",
  },
  {
    id: "benchmarks",
    label: "Benchmarks",
    phase: "v1.0.0 · Live",
    implemented: true,
    summary:
      "Empirical evaluation comparing MemoryMesh against semantic-only, recency-weighted, and NLI baselines.",
  },
  {
    id: "audit-logs",
    label: "Audit Logs",
    phase: "v1.0.0 · Live",
    implemented: true,
    summary:
      "Filterable application-level append-only ledger of ingestion, AI analysis, reconciliation, and review events.",
  },
];

export const NAV_ICONS: Record<NavSectionId, typeof Activity> = {
  overview: Activity,
  "memory-graph": GitFork,
  "conflict-arena": Swords,
  "time-machine": History,
  "impact-analysis": Radar,
  benchmarks: FlaskConical,
  "audit-logs": ScrollText,
};

export const CLOCK_ICON = Clock;
