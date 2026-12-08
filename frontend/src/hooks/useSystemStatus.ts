import { useCallback, useEffect, useRef, useState } from "react";
import { ApiClientError, fetchHealth, fetchReadiness } from "../services/apiClient";
import type { SystemStatusSnapshot } from "../types/system";

const POLL_INTERVAL_MS = 15000;

export function useSystemStatus() {
  const [snapshot, setSnapshot] = useState<SystemStatusSnapshot>({
    state: "loading",
    health: null,
    readiness: null,
    errorMessage: null,
    lastCheckedAt: null,
  });
  const [isRefreshing, setIsRefreshing] = useState<boolean>(false);
  const abortRef = useRef<AbortController | null>(null);

  const runProbe = useCallback(async (isInitial = false) => {
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;

    if (isInitial) {
      setSnapshot((prev) => ({ ...prev, state: "loading", errorMessage: null }));
    } else {
      setIsRefreshing(true);
    }

    const checkedAt = new Date().toISOString();

    try {
      const [healthResult, readinessResult] = await Promise.allSettled([
        fetchHealth(controller.signal),
        fetchReadiness(controller.signal),
      ]);

      if (controller.signal.aborted) {
        return;
      }

      const health =
        healthResult.status === "fulfilled" ? healthResult.value : null;
      const readiness =
        readinessResult.status === "fulfilled" ? readinessResult.value : null;

      if (
        health &&
        health.status === "ok" &&
        readiness &&
        readiness.status === "ready" &&
        readiness.checks.database.status === "connected"
      ) {
        setSnapshot({
          state: "connected",
          health,
          readiness,
          errorMessage: null,
          lastCheckedAt: checkedAt,
        });
        return;
      }

      if (health && health.status === "ok") {
        const dbError = readiness?.checks.database.error;
        const fallbackMsg =
          readinessResult.status === "rejected" &&
          readinessResult.reason instanceof ApiClientError
            ? readinessResult.reason.message
            : "Database readiness probe reported not_ready.";
        setSnapshot({
          state: "degraded",
          health,
          readiness,
          errorMessage: dbError ? `Database error: ${dbError}` : fallbackMsg,
          lastCheckedAt: checkedAt,
        });
        return;
      }

      const reason =
        healthResult.status === "rejected" &&
        healthResult.reason instanceof ApiClientError
          ? healthResult.reason.message
          : "MemoryMesh backend did not respond to health probe.";

      setSnapshot({
        state: "disconnected",
        health: null,
        readiness: null,
        errorMessage: reason,
        lastCheckedAt: checkedAt,
      });
    } finally {
      if (!controller.signal.aborted) {
        setIsRefreshing(false);
      }
    }
  }, []);

  useEffect(() => {
    void runProbe(true);
    const intervalId = window.setInterval(() => {
      void runProbe(false);
    }, POLL_INTERVAL_MS);

    return () => {
      window.clearInterval(intervalId);
      abortRef.current?.abort();
    };
  }, [runProbe]);

  const refresh = useCallback(() => {
    void runProbe(false);
  }, [runProbe]);

  return {
    ...snapshot,
    isRefreshing,
    refresh,
  };
}
