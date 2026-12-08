export type NavSectionId =
  | "overview"
  | "memory-graph"
  | "conflict-arena"
  | "time-machine"
  | "impact-analysis"
  | "benchmarks"
  | "audit-logs";

export type ConnectionState =
  | "loading"
  | "connected"
  | "degraded"
  | "disconnected";

export interface HealthResponse {
  status: "ok";
  service: string;
  version: string;
  environment: string;
  phase: string;
  timestamp: string;
}

export interface DatabaseCheckResult {
  status: "connected" | "error";
  dialect: string;
  latency_ms: number | null;
  error: string | null;
}

export interface ReadinessResponse {
  status: "ready" | "not_ready";
  service: string;
  version: string;
  environment: string;
  phase: string;
  timestamp: string;
  checks: {
    database: DatabaseCheckResult;
  };
}

export interface SystemStatusSnapshot {
  state: ConnectionState;
  health: HealthResponse | null;
  readiness: ReadinessResponse | null;
  errorMessage: string | null;
  lastCheckedAt: string | null;
}

export interface NavItemConfig {
  id: NavSectionId;
  label: string;
  phase: string;
  implemented: boolean;
  summary: string;
}
