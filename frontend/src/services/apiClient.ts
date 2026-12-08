import type {
  AIStatusResponse,
  AuditEventListResponse,
  BenchmarkCatalogResponse,
  BenchmarkCasesResponse,
  BenchmarkRunArtifact,
  ClaimAnalysisListResponse,
  ClaimAnalysisResponse,
  DecisionApplyResponse,
  DecisionListResponse,
  DependencyCreatePayload,
  DependencyEdgeDetail,
  EntityListResponse,
  GraphResponse,
  ImpactReportItem,
  ImpactReportListResponse,
  MemoryDependenciesResponse,
  MemoryEvidenceListResponse,
  MemoryIngestPayload,
  MemoryIngestResponse,
  MemoryListResponse,
  MemoryStatus,
  MemoryVersionLineageResponse,
  OutstandingReviewListResponse,
  OverviewMetricsResponse,
  ReconciliationDecisionResponse,
  ResolveImpactReviewPayload,
  ResolveImpactReviewResponse,
  ScenarioCatalogResponse,
  ScenarioInitializeResponse,
  SourceCreatePayload,
  SourceItem,
  SourceListResponse,
  TemporalQueryPayload,
  TemporalQueryResponse,
} from "../types/memory";
import type { HealthResponse, ReadinessResponse } from "../types/system";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? "").replace(/\/$/, "");
const REQUEST_TIMEOUT_MS = 15000;
const ANALYSIS_TIMEOUT_MS = 120000;

interface StructuredErrorPayload {
  error?: {
    code?: string;
    message?: string;
  };
}

export class ApiClientError extends Error {
  readonly statusCode: number | null;
  readonly code: string;

  constructor(message: string, statusCode: number | null = null, code = "network_error") {
    super(message);
    this.name = "ApiClientError";
    this.statusCode = statusCode;
    this.code = code;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  externalSignal?: AbortSignal,
  timeoutMs: number = REQUEST_TIMEOUT_MS
): Promise<T> {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

  const onExternalAbort = () => controller.abort();
  if (externalSignal) {
    if (externalSignal.aborted) {
      controller.abort();
    } else {
      externalSignal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  try {
    const headers: Record<string, string> = {
      Accept: "application/json",
      ...(options.body ? { "Content-Type": "application/json" } : {}),
    };
    const response = await fetch(`${API_BASE_URL}${path}`, {
      ...options,
      headers: {
        ...headers,
        ...(options.headers as Record<string, string> | undefined),
      },
      signal: controller.signal,
    });

    const contentType = response.headers.get("content-type") ?? "";
    const isJson = contentType.includes("application/json");
    const body: unknown = isJson ? await response.json() : null;

    if (!response.ok) {
      const errorBody = body as StructuredErrorPayload | null;
      const message =
        errorBody?.error?.message ?? `Request failed with HTTP ${response.status}`;
      const code = errorBody?.error?.code ?? `http_${response.status}`;
      throw new ApiClientError(message, response.status, code);
    }

    return body as T;
  } catch (error) {
    if (error instanceof ApiClientError) {
      throw error;
    }
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiClientError(
        "Backend request timed out or was cancelled.",
        null,
        "request_aborted"
      );
    }
    throw new ApiClientError(
      "Unable to reach MemoryMesh backend service.",
      null,
      "backend_unreachable"
    );
  } finally {
    window.clearTimeout(timeoutId);
    externalSignal?.removeEventListener("abort", onExternalAbort);
  }
}

export async function fetchHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/api/v1/health", { method: "GET" }, signal);
}

export async function fetchReadiness(signal?: AbortSignal): Promise<ReadinessResponse> {
  const controller = new AbortController();
  const timeoutId = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
  const onExternalAbort = () => controller.abort();
  if (signal) {
    if (signal.aborted) {
      controller.abort();
    } else {
      signal.addEventListener("abort", onExternalAbort, { once: true });
    }
  }

  try {
    const response = await fetch(`${API_BASE_URL}/api/v1/ready`, {
      method: "GET",
      headers: { Accept: "application/json" },
      signal: controller.signal,
    });

    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("application/json")) {
      throw new ApiClientError(
        `Unexpected response from readiness probe (HTTP ${response.status}).`,
        response.status,
        "invalid_response"
      );
    }

    const payload = (await response.json()) as ReadinessResponse;
    if (!response.ok && payload?.status !== "not_ready") {
      throw new ApiClientError(
        `Readiness probe failed with HTTP ${response.status}.`,
        response.status,
        `http_${response.status}`
      );
    }
    return payload;
  } catch (error) {
    if (error instanceof ApiClientError) {
      throw error;
    }
    if (error instanceof DOMException && error.name === "AbortError") {
      throw new ApiClientError(
        "Readiness probe timed out or was cancelled.",
        null,
        "request_aborted"
      );
    }
    throw new ApiClientError(
      "Unable to reach MemoryMesh readiness endpoint.",
      null,
      "backend_unreachable"
    );
  } finally {
    window.clearTimeout(timeoutId);
    signal?.removeEventListener("abort", onExternalAbort);
  }
}

export interface FetchMemoriesParams {
  limit?: number;
  offset?: number;
  status?: MemoryStatus | "";
  predicate?: string;
  entityName?: string;
}

export async function fetchMemories(
  params: FetchMemoriesParams = {},
  signal?: AbortSignal
): Promise<MemoryListResponse> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? 8));
  query.set("offset", String(params.offset ?? 0));
  if (params.status) {
    query.set("status", params.status);
  }
  if (params.predicate?.trim()) {
    query.set("predicate", params.predicate.trim());
  }
  if (params.entityName?.trim()) {
    query.set("entity_name", params.entityName.trim());
  }
  return requestJson<MemoryListResponse>(
    `/api/v1/memories?${query.toString()}`,
    { method: "GET" },
    signal
  );
}

export async function fetchMemoryEvidence(
  memoryId: string,
  signal?: AbortSignal
): Promise<MemoryEvidenceListResponse> {
  return requestJson<MemoryEvidenceListResponse>(
    `/api/v1/memories/${memoryId}/evidence`,
    { method: "GET" },
    signal
  );
}

export async function fetchSources(signal?: AbortSignal): Promise<SourceListResponse> {
  return requestJson<SourceListResponse>(
    "/api/v1/sources?limit=100&offset=0",
    { method: "GET" },
    signal
  );
}

export async function createSource(
  payload: SourceCreatePayload
): Promise<SourceItem> {
  return requestJson<SourceItem>("/api/v1/sources", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function ingestMemory(
  payload: MemoryIngestPayload
): Promise<MemoryIngestResponse> {
  return requestJson<MemoryIngestResponse>("/api/v1/memories/ingest", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchAuditEvents(
  limit = 6,
  signal?: AbortSignal
): Promise<AuditEventListResponse> {
  return requestJson<AuditEventListResponse>(
    `/api/v1/audit/events?limit=${limit}&offset=0`,
    { method: "GET" },
    signal
  );
}

export interface FetchAuditEventsParams {
  eventType?: string;
  memoryId?: string;
  requestId?: string;
  limit?: number;
  offset?: number;
}

export async function fetchAuditEventsFiltered(
  params: FetchAuditEventsParams = {},
  signal?: AbortSignal
): Promise<AuditEventListResponse> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? 25));
  query.set("offset", String(params.offset ?? 0));
  if (params.eventType?.trim()) {
    query.set("event_type", params.eventType.trim());
  }
  if (params.memoryId?.trim()) {
    query.set("memory_id", params.memoryId.trim());
  }
  if (params.requestId?.trim()) {
    query.set("request_id", params.requestId.trim());
  }
  return requestJson<AuditEventListResponse>(
    `/api/v1/audit/events?${query.toString()}`,
    { method: "GET" },
    signal
  );
}

export async function fetchAIStatus(signal?: AbortSignal): Promise<AIStatusResponse> {
  return requestJson<AIStatusResponse>("/api/v1/ai/status", { method: "GET" }, signal);
}

export async function analyzeMemory(
  memoryId: string
): Promise<ClaimAnalysisResponse> {
  return requestJson<ClaimAnalysisResponse>(
    `/api/v1/memories/${memoryId}/analyze`,
    { method: "POST" },
    undefined,
    ANALYSIS_TIMEOUT_MS
  );
}

export async function fetchMemoryAnalyses(
  memoryId: string,
  signal?: AbortSignal
): Promise<ClaimAnalysisListResponse> {
  return requestJson<ClaimAnalysisListResponse>(
    `/api/v1/memories/${memoryId}/analyses?limit=5&offset=0`,
    { method: "GET" },
    signal
  );
}

export async function previewReconciliation(
  memoryId: string,
  analysisId: string
): Promise<ReconciliationDecisionResponse> {
  return requestJson<ReconciliationDecisionResponse>(
    `/api/v1/memories/${memoryId}/reconcile/preview`,
    {
      method: "POST",
      body: JSON.stringify({ analysis_id: analysisId }),
    }
  );
}

export async function applyDecision(
  decisionId: string
): Promise<DecisionApplyResponse> {
  return requestJson<DecisionApplyResponse>(
    `/api/v1/decisions/${decisionId}/apply`,
    { method: "POST" }
  );
}

export async function fetchDecisionsForMemory(
  memoryId: string,
  signal?: AbortSignal
): Promise<DecisionListResponse> {
  return requestJson<DecisionListResponse>(
    `/api/v1/decisions?incoming_memory_id=${memoryId}&limit=5&offset=0`,
    { method: "GET" },
    signal
  );
}

export async function fetchEntities(signal?: AbortSignal): Promise<EntityListResponse> {
  return requestJson<EntityListResponse>(
    "/api/v1/entities?limit=100&offset=0",
    { method: "GET" },
    signal
  );
}

export async function queryTemporalMemories(
  payload: TemporalQueryPayload
): Promise<TemporalQueryResponse> {
  return requestJson<TemporalQueryResponse>("/api/v1/memories/temporal", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

// Phase 4 Graph, Dependencies & Impact API calls

export async function fetchGraph(
  params: {
    entityId?: string;
    status?: string;
    relationshipType?: string;
    includeHistorical?: boolean;
    includeSources?: boolean;
    limit?: number;
  } = {},
  signal?: AbortSignal
): Promise<GraphResponse> {
  const query = new URLSearchParams();
  if (params.entityId) {
    query.set("entity_id", params.entityId);
  }
  if (params.status) {
    query.set("status", params.status);
  }
  if (params.relationshipType) {
    query.set("relationship_type", params.relationshipType);
  }
  query.set("include_historical", String(params.includeHistorical ?? false));
  query.set("include_sources", String(params.includeSources ?? true));
  query.set("limit", String(params.limit ?? 150));
  return requestJson<GraphResponse>(`/api/v1/graph?${query.toString()}`, { method: "GET" }, signal);
}

export async function fetchMemoryNeighborhood(
  memoryId: string,
  params: { depth?: number; includeHistorical?: boolean; includeSources?: boolean } = {},
  signal?: AbortSignal
): Promise<GraphResponse> {
  const query = new URLSearchParams();
  query.set("depth", String(params.depth ?? 2));
  query.set("include_historical", String(params.includeHistorical ?? true));
  query.set("include_sources", String(params.includeSources ?? true));
  return requestJson<GraphResponse>(
    `/api/v1/graph/memories/${memoryId}?${query.toString()}`,
    { method: "GET" },
    signal
  );
}

export async function registerDependency(
  payload: DependencyCreatePayload
): Promise<DependencyEdgeDetail> {
  return requestJson<DependencyEdgeDetail>("/api/v1/dependencies", {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function fetchMemoryDependencies(
  memoryId: string,
  signal?: AbortSignal
): Promise<MemoryDependenciesResponse> {
  return requestJson<MemoryDependenciesResponse>(
    `/api/v1/memories/${memoryId}/dependencies`,
    { method: "GET" },
    signal
  );
}

export async function fetchImpactReports(
  limit = 20,
  signal?: AbortSignal
): Promise<ImpactReportListResponse> {
  return requestJson<ImpactReportListResponse>(
    `/api/v1/impact/reports?limit=${limit}&offset=0`,
    { method: "GET" },
    signal
  );
}

export async function fetchImpactReportById(
  reportId: string,
  signal?: AbortSignal
): Promise<ImpactReportItem> {
  return requestJson<ImpactReportItem>(
    `/api/v1/impact/reports/${reportId}`,
    { method: "GET" },
    signal
  );
}

export async function fetchOutstandingReviews(
  signal?: AbortSignal
): Promise<OutstandingReviewListResponse> {
  return requestJson<OutstandingReviewListResponse>(
    "/api/v1/impact/reviews?limit=50&offset=0",
    { method: "GET" },
    signal
  );
}

export async function resolveImpactReview(
  reportItemId: string,
  payload: ResolveImpactReviewPayload
): Promise<ResolveImpactReviewResponse> {
  return requestJson<ResolveImpactReviewResponse>(
    `/api/v1/impact/reviews/${reportItemId}/resolve`,
    {
      method: "POST",
      body: JSON.stringify(payload),
    }
  );
}

// Phase 5 Overview, Conflict Arena & Version Lineage API calls

export async function fetchOverview(
  signal?: AbortSignal
): Promise<OverviewMetricsResponse> {
  return requestJson<OverviewMetricsResponse>(
    "/api/v1/overview",
    { method: "GET" },
    signal
  );
}

export async function fetchScenarios(
  signal?: AbortSignal
): Promise<ScenarioCatalogResponse> {
  return requestJson<ScenarioCatalogResponse>(
    "/api/v1/scenarios",
    { method: "GET" },
    signal
  );
}

export async function initializeScenario(
  scenarioId: string
): Promise<ScenarioInitializeResponse> {
  return requestJson<ScenarioInitializeResponse>(
    `/api/v1/scenarios/${scenarioId}/initialize`,
    { method: "POST" },
    undefined,
    ANALYSIS_TIMEOUT_MS
  );
}

export async function fetchMemoryVersions(
  memoryId: string,
  signal?: AbortSignal
): Promise<MemoryVersionLineageResponse> {
  return requestJson<MemoryVersionLineageResponse>(
    `/api/v1/memories/${memoryId}/versions`,
    { method: "GET" },
    signal
  );
}

// Phase 6 Empirical Benchmark Laboratory (read-only persisted artifacts)

export async function fetchBenchmarkCatalog(
  signal?: AbortSignal
): Promise<BenchmarkCatalogResponse> {
  return requestJson<BenchmarkCatalogResponse>(
    "/api/v1/benchmarks",
    { method: "GET" },
    signal
  );
}

export async function fetchLatestBenchmark(
  signal?: AbortSignal
): Promise<BenchmarkRunArtifact> {
  return requestJson<BenchmarkRunArtifact>(
    "/api/v1/benchmarks/latest",
    { method: "GET" },
    signal
  );
}

export async function fetchBenchmarkCases(
  runId: string,
  params: {
    method?: string;
    category?: string;
    passed?: boolean | "";
    limit?: number;
    offset?: number;
  } = {},
  signal?: AbortSignal
): Promise<BenchmarkCasesResponse> {
  const query = new URLSearchParams();
  query.set("limit", String(params.limit ?? 50));
  query.set("offset", String(params.offset ?? 0));
  if (params.method) {
    query.set("method", params.method);
  }
  if (params.category) {
    query.set("category", params.category);
  }
  if (params.passed !== "" && params.passed !== undefined) {
    query.set("passed", String(params.passed));
  }
  return requestJson<BenchmarkCasesResponse>(
    `/api/v1/benchmarks/${runId}/cases?${query.toString()}`,
    { method: "GET" },
    signal
  );
}
