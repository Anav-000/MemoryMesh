import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiClientError,
  analyzeMemory,
  applyDecision,
  fetchAIStatus,
  fetchAuditEvents,
  fetchDecisionsForMemory,
  fetchMemories,
  fetchMemoryAnalyses,
  fetchMemoryEvidence,
  fetchSources,
  previewReconciliation,
} from "../services/apiClient";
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
} from "../types/memory";

const PAGE_SIZE = 8;

const EMPTY_SUMMARY: MemoryStatusSummary = {
  total_memories: 0,
  pending_memories: 0,
  active_memories: 0,
  total_sources: 0,
  total_entities: 0,
};

export function useMemoryInventory(
  isBackendReachable: boolean,
  onMutated?: () => void
) {
  const [memories, setMemories] = useState<MemoryFactItem[]>([]);
  const [totalMemories, setTotalMemories] = useState(0);
  const [summary, setSummary] = useState<MemoryStatusSummary>(EMPTY_SUMMARY);
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEventItem[]>([]);
  const [aiStatus, setAiStatus] = useState<AIStatusResponse | null>(null);
  const [page, setPage] = useState(0);
  const [statusFilter, setStatusFilter] = useState<MemoryStatus | "">("");

  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [selectedMemory, setSelectedMemory] = useState<MemoryFactItem | null>(null);
  const [evidenceItems, setEvidenceItems] = useState<EvidenceItem[]>([]);
  const [evidenceLoading, setEvidenceLoading] = useState(false);
  const [evidenceError, setEvidenceError] = useState<string | null>(null);

  const [analyses, setAnalyses] = useState<ClaimAnalysisResponse[]>([]);
  const [analysesLoading, setAnalysesLoading] = useState(false);
  const [analyzingMemoryId, setAnalyzingMemoryId] = useState<string | null>(null);
  const [analysisError, setAnalysisError] = useState<string | null>(null);

  const [decisions, setDecisions] = useState<ReconciliationDecisionResponse[]>([]);
  const [decisionLoading, setDecisionLoading] = useState(false);
  const [decisionApplying, setDecisionApplying] = useState(false);
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [decisionStaleMessage, setDecisionStaleMessage] = useState<string | null>(null);
  const [appliedBanner, setAppliedBanner] = useState<string | null>(null);

  const abortRef = useRef<AbortController | null>(null);
  const detailAbortRef = useRef<AbortController | null>(null);

  const loadInventory = useCallback(async () => {
    if (!isBackendReachable) {
      return;
    }

    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    setLoading(true);
    setError(null);

    try {
      const [memoryRes, sourceRes, auditRes, aiStatusRes] = await Promise.all([
        fetchMemories(
          {
            limit: PAGE_SIZE,
            offset: page * PAGE_SIZE,
            status: statusFilter,
          },
          controller.signal
        ),
        fetchSources(controller.signal),
        fetchAuditEvents(6, controller.signal),
        fetchAIStatus(controller.signal).catch(() => null),
      ]);

      if (controller.signal.aborted) {
        return;
      }

      setMemories(memoryRes.items);
      setTotalMemories(memoryRes.total);
      setSummary(memoryRes.summary);
      setSources(sourceRes.items);
      setAuditEvents(auditRes.items);
      if (aiStatusRes !== null) {
        setAiStatus(aiStatusRes);
      }
      setSelectedMemory((prev) => {
        if (!prev) {
          return prev;
        }
        return memoryRes.items.find((m) => m.id === prev.id) ?? prev;
      });
    } catch (err) {
      if (controller.signal.aborted) {
        return;
      }
      const message =
        err instanceof ApiClientError
          ? err.message
          : "Failed to load memory inventory.";
      setError(message);
    } finally {
      if (!controller.signal.aborted) {
        setLoading(false);
      }
    }
  }, [isBackendReachable, page, statusFilter]);

  useEffect(() => {
    void loadInventory();
    return () => {
      abortRef.current?.abort();
    };
  }, [loadInventory]);

  const selectMemory = useCallback(async (memory: MemoryFactItem | null) => {
    detailAbortRef.current?.abort();
    setSelectedMemory(memory);
    setEvidenceItems([]);
    setEvidenceError(null);
    setAnalyses([]);
    setAnalysisError(null);
    setDecisions([]);
    setDecisionError(null);
    setDecisionStaleMessage(null);
    setAppliedBanner(null);

    if (!memory) {
      setEvidenceLoading(false);
      setAnalysesLoading(false);
      return;
    }

    const controller = new AbortController();
    detailAbortRef.current = controller;
    setEvidenceLoading(true);
    setAnalysesLoading(true);

    try {
      const [evRes, anRes, decRes] = await Promise.allSettled([
        fetchMemoryEvidence(memory.id, controller.signal),
        fetchMemoryAnalyses(memory.id, controller.signal),
        fetchDecisionsForMemory(memory.id, controller.signal),
      ]);
      if (controller.signal.aborted) {
        return;
      }
      if (evRes.status === "fulfilled") {
        setEvidenceItems(evRes.value.items);
      } else {
        setEvidenceError(
          evRes.reason instanceof ApiClientError
            ? evRes.reason.message
            : "Failed to load evidence provenance."
        );
      }
      if (anRes.status === "fulfilled") {
        setAnalyses(anRes.value.items);
      }
      if (decRes.status === "fulfilled") {
        setDecisions(decRes.value.items);
      }
    } finally {
      if (!controller.signal.aborted) {
        setEvidenceLoading(false);
        setAnalysesLoading(false);
      }
    }
  }, []);

  const runAnalysis = useCallback(
    async (memoryId: string) => {
      if (analyzingMemoryId !== null) {
        return;
      }
      setAnalyzingMemoryId(memoryId);
      setAnalysisError(null);
      setDecisionStaleMessage(null);
      try {
        const result = await analyzeMemory(memoryId);
        setAnalyses((prev) => [
          result,
          ...prev.filter((item) => item.id !== result.id),
        ]);
        void loadInventory();
      } catch (err) {
        setAnalysisError(
          err instanceof ApiClientError ? err.message : "Claim analysis failed."
        );
      } finally {
        setAnalyzingMemoryId(null);
      }
    },
    [analyzingMemoryId, loadInventory]
  );

  const runPreviewDecision = useCallback(
    async (memoryId: string, analysisId: string) => {
      if (decisionLoading || decisionApplying) {
        return;
      }
      setDecisionLoading(true);
      setDecisionError(null);
      setDecisionStaleMessage(null);
      setAppliedBanner(null);
      try {
        const preview = await previewReconciliation(memoryId, analysisId);
        setDecisions((prev) => [
          preview,
          ...prev.filter((d) => d.id !== preview.id),
        ]);
      } catch (err) {
        if (err instanceof ApiClientError && err.statusCode === 409) {
          setDecisionStaleMessage(err.message);
        } else {
          setDecisionError(
            err instanceof ApiClientError
              ? err.message
              : "Failed to generate reconciliation preview."
          );
        }
      } finally {
        setDecisionLoading(false);
      }
    },
    [decisionLoading, decisionApplying]
  );

  const runApplyDecision = useCallback(
    async (decisionId: string) => {
      if (decisionApplying || decisionLoading) {
        return;
      }
      setDecisionApplying(true);
      setDecisionError(null);
      setDecisionStaleMessage(null);
      setAppliedBanner(null);
      try {
        const res = await applyDecision(decisionId);
        setDecisions((prev) => [
          res.decision,
          ...prev.filter((d) => d.id !== res.decision.id),
        ]);
        setAppliedBanner(
          res.idempotent_replay
            ? `Decision ${res.decision.decision_type} was already applied (idempotent replay).`
            : `Applied ${res.decision.decision_type.toUpperCase()} reconciliation decision cleanly.`
        );
        await loadInventory();
        onMutated?.();
      } catch (err) {
        if (err instanceof ApiClientError && err.statusCode === 409) {
          setDecisionStaleMessage(err.message);
          setDecisions((prev) =>
            prev.map((d) =>
              d.id === decisionId ? { ...d, decision_status: "stale" } : d
            )
          );
        } else {
          setDecisionError(
            err instanceof ApiClientError
              ? err.message
              : "Failed to apply reconciliation decision."
          );
        }
      } finally {
        setDecisionApplying(false);
      }
    },
    [decisionApplying, decisionLoading, loadInventory, onMutated]
  );

  useEffect(() => {
    return () => {
      detailAbortRef.current?.abort();
    };
  }, []);

  const changeStatusFilter = useCallback((nextStatus: MemoryStatus | "") => {
    setPage(0);
    setStatusFilter(nextStatus);
  }, []);

  return {
    memories,
    totalMemories,
    summary,
    sources,
    auditEvents,
    aiStatus,
    page,
    pageSize: PAGE_SIZE,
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
    setPage,
    changeStatusFilter,
    selectMemory,
    runAnalysis,
    runPreviewDecision,
    runApplyDecision,
    refreshInventory: loadInventory,
  };
}
