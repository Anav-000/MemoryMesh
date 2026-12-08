import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  GitFork,
  History,
  Info,
  Loader2,
  Play,
  Radar,
  RefreshCw,
  ShieldAlert,
  Sparkles,
  Swords,
  Wand2,
} from "lucide-react";
import {
  ApiClientError,
  analyzeMemory,
  applyDecision,
  fetchAIStatus,
  fetchScenarios,
  fetchSources,
  ingestMemory,
  initializeScenario,
  previewReconciliation,
} from "../services/apiClient";
import {
  formatClaimValueForInput,
  parseClaimValueInput,
} from "../services/claimValueParser";
import { translateReasonCodes } from "../services/decisionTranslator";
import {
  parseDomainClaimSentence,
  type AssistedClaimDraft,
} from "../services/structuredParser";
import type {
  AIStatusResponse,
  ClaimAnalysisResponse,
  MemoryIngestResponse,
  ReconciliationDecisionResponse,
  ScenarioCatalogItem,
  ScenarioInitializeResponse,
  SourceItem,
} from "../types/memory";

export interface ConflictArenaPageProps {
  initialMode?: "scenario" | "custom";
  initialScenarioId?: string | null;
  startDemo?: boolean;
  onOpenMemoryGraph?: (options?: { entityId?: string }) => void;
  onOpenImpactAnalysis?: (reportId?: string) => void;
  onOpenTimeMachine?: (options?: {
    entityName?: string;
    validAt?: string;
    knownAt?: string;
  }) => void;
  onOpenAuditLogs?: () => void;
}

const DECISION_BADGE_STYLES: Record<string, string> = {
  replace: "border-cyan-400/50 bg-cyan-500/15 text-cyan-200",
  modify: "border-sky-400/50 bg-sky-500/15 text-sky-200",
  coexist: "border-emerald-400/50 bg-emerald-500/15 text-emerald-200",
  merge: "border-teal-400/50 bg-teal-500/15 text-teal-200",
  admit: "border-emerald-400/50 bg-emerald-500/15 text-emerald-200",
  reject: "border-rose-400/50 bg-rose-500/15 text-rose-200",
  dispute: "border-orange-400/50 bg-orange-500/15 text-orange-200",
  needs_review: "border-amber-400/50 bg-amber-500/15 text-amber-200",
};

const JUDGING_STEPS = [
  {
    step: 1,
    title: "Initialize Scenario I (Dependency Cascade)",
    detail:
      "Creates isolated synthetic baseline 'Python 3.10' plus 2 direct + 1 transitive dependent claims.",
  },
  {
    step: 2,
    title: "Ingest, Analyze & Preview Upgrade Claim",
    detail:
      "Executes real MiniLM embeddings + DeBERTa NLI contradiction scoring on 'Python 3.12' upgrade.",
  },
  {
    step: 3,
    title: "Inspect AI Comparison & Dependency Impact",
    detail:
      "Review cosine similarity, NLI contradiction score, translated reason codes, and 3 flagged dependents.",
  },
  {
    step: 4,
    title: "Apply Replacement Decision",
    detail:
      "Persistently closes prior version valid_to, activates Python 3.12, and creates an Impact Report.",
  },
  {
    step: 5,
    title: "Verify Knowledge Graph Propagation",
    detail:
      "Inspect the 'supersedes' link and amber 'needs_review' dependent nodes in Memory Graph.",
  },
  {
    step: 6,
    title: "Verify Bitemporal Time Machine",
    detail:
      "Query valid_at BEFORE upgrade vs NOW to see Python 3.10 historically vs Python 3.12 today.",
  },
  {
    step: 7,
    title: "Initialize & Analyze Scenario B (Reject Weaker Claim)",
    detail:
      "Contrast recency: a low-trust blog rumor receives 'reject' instead of overwriting authoritative truth.",
  },
  {
    step: 8,
    title: "Apply Conservative Quarantine",
    detail:
      "Quarantines the rumor with a contradicts edge so default retrieval ignores it.",
  },
  {
    step: 9,
    title: "Inspect Audit Trail & Model Provenance",
    detail:
      "Verify Analysis ID, Decision ID, model revisions, and append-only audit events.",
  },
];

function createUuid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `arena-${Date.now()}-${Math.random().toString(16).slice(2, 10)}`;
}

export function ConflictArenaPage({
  initialMode = "scenario",
  initialScenarioId = null,
  startDemo = false,
  onOpenMemoryGraph,
  onOpenImpactAnalysis,
  onOpenTimeMachine,
  onOpenAuditLogs,
}: ConflictArenaPageProps) {
  const [mode, setMode] = useState<"scenario" | "custom">(initialMode);
  const [scenarios, setScenarios] = useState<ScenarioCatalogItem[]>([]);
  const [sources, setSources] = useState<SourceItem[]>([]);
  const [aiStatus, setAiStatus] = useState<AIStatusResponse | null>(null);
  const [bootLoading, setBootLoading] = useState(true);
  const [bootError, setBootError] = useState<string | null>(null);

  const [selectedScenarioId, setSelectedScenarioId] = useState<string>(
    initialScenarioId ?? "I_dependency_cascade"
  );
  const [initializingScenario, setInitializingScenario] = useState(false);
  const [activeScenarioRun, setActiveScenarioRun] =
    useState<ScenarioInitializeResponse | null>(null);

  // Judging walkthrough state
  const [demoModeOpen, setDemoModeOpen] = useState(startDemo);
  const [demoStep, setDemoStep] = useState(1);

  // Assisted deterministic parser state
  const [showAssistedParser, setShowAssistedParser] = useState(false);
  const [assistedSentence, setAssistedSentence] = useState("");
  const [assistedResult, setAssistedResult] = useState<AssistedClaimDraft | null>(
    null
  );

  // Editable Claim Form state
  const [entityName, setEntityName] = useState("");
  const [entityType, setEntityType] = useState("server");
  const [predicate, setPredicate] = useState("runtime_version");
  const [valueInput, setValueInput] = useState("");
  const [statement, setStatement] = useState("");
  const [contextInput, setContextInput] = useState('{"environment": "production"}');
  const [validFrom, setValidFrom] = useState(() => new Date().toISOString());
  const [validTo, setValidTo] = useState("");
  const [sourceId, setSourceId] = useState("");
  const [originalText, setOriginalText] = useState("");
  const [sourceRef, setSourceRef] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  // Pipeline execution & inspection state
  const [pipelineStage, setPipelineStage] = useState<
    "idle" | "ingesting" | "analyzing" | "previewing"
  >("idle");
  const [pipelineError, setPipelineError] = useState<string | null>(null);
  const [elapsedTotalMs, setElapsedTotalMs] = useState<number | null>(null);
  const [ingestResult, setIngestResult] = useState<MemoryIngestResponse | null>(null);
  const [analysisResult, setAnalysisResult] = useState<ClaimAnalysisResponse | null>(
    null
  );
  const [decisionResult, setDecisionResult] =
    useState<ReconciliationDecisionResponse | null>(null);

  // Decision apply & stale handling
  const [applying, setApplying] = useState(false);
  const [applyError, setApplyError] = useState<string | null>(null);
  const [staleConflictMsg, setStaleConflictMsg] = useState<string | null>(null);
  const [appliedReplay, setAppliedReplay] = useState(false);

  // Expandable technical trace
  const [showRawTrace, setShowRawTrace] = useState(false);
  const [copiedTrace, setCopiedTrace] = useState(false);

  const loadBootstrap = useCallback(async (signal?: AbortSignal) => {
    setBootLoading(true);
    setBootError(null);
    try {
      const [scenRes, srcRes, aiRes] = await Promise.all([
        fetchScenarios(signal),
        fetchSources(signal),
        fetchAIStatus(signal),
      ]);
      setScenarios(scenRes.items);
      setSources(srcRes.items);
      setAiStatus(aiRes);
      if (srcRes.items.length > 0) {
        setSourceId((prev) => prev || srcRes.items[0].id);
      }
      if (scenRes.items.length > 0 && !initialScenarioId) {
        const defaultScen =
          scenRes.items.find((s) => s.scenario_id === "I_dependency_cascade") ??
          scenRes.items[0];
        setSelectedScenarioId((prev) => prev || defaultScen.scenario_id);
      }
    } catch (err) {
      if (err instanceof ApiClientError && err.code === "request_aborted") {
        return;
      }
      setBootError(
        err instanceof Error
          ? err.message
          : "Failed to load Conflict Arena configuration."
      );
    } finally {
      setBootLoading(false);
    }
  }, [initialScenarioId]);

  useEffect(() => {
    const controller = new AbortController();
    void loadBootstrap(controller.signal);
    return () => controller.abort();
  }, [loadBootstrap]);

  const applyScenarioDraftToForm = (run: ScenarioInitializeResponse) => {
    const draft = run.challenger_claim;
    setEntityName(draft.entity_name);
    setEntityType(draft.entity_type);
    setPredicate(draft.predicate);
    setValueInput(formatClaimValueForInput(draft.value, draft.predicate));
    setStatement(draft.statement);
    setContextInput(JSON.stringify(draft.context, null, 2));
    setValidFrom(draft.valid_from);
    setValidTo(draft.valid_to ?? "");
    setSourceId(draft.source_id);
    setOriginalText(draft.original_text);
    setSourceRef(draft.source_ref ?? "");
    setAssistedSentence(draft.natural_language_example);
    setFormError(null);
  };

  const handleInitializeScenario = async (targetScenarioId?: string) => {
    const scenarioToInit = targetScenarioId ?? selectedScenarioId;
    if (!scenarioToInit || initializingScenario) {
      return;
    }
    setInitializingScenario(true);
    setPipelineError(null);
    setApplyError(null);
    setStaleConflictMsg(null);
    setIngestResult(null);
    setAnalysisResult(null);
    setDecisionResult(null);
    setElapsedTotalMs(null);
    setAppliedReplay(false);

    try {
      const res = await initializeScenario(scenarioToInit);
      setActiveScenarioRun(res);
      setMode("scenario");
      setSelectedScenarioId(res.scenario_id);
      applyScenarioDraftToForm(res);
      // Merge newly created synthetic sources into dropdown cleanly
      setSources((prev) => {
        const seen = new Set(prev.map((s) => s.id));
        const merged = [...prev];
        for (const s of res.sources) {
          if (!seen.has(s.id)) {
            merged.unshift(s);
          }
        }
        return merged;
      });
      if (demoModeOpen) {
        if (res.scenario_id === "I_dependency_cascade" && demoStep < 2) {
          setDemoStep(2);
        } else if (res.scenario_id === "B_reject" && demoStep < 8) {
          setDemoStep(7);
        }
      }
    } catch (err) {
      setPipelineError(
        err instanceof Error
          ? err.message
          : "Unable to initialize selected scenario."
      );
    } finally {
      setInitializingScenario(false);
    }
  };

  const handleExtractFromSentence = () => {
    const draft = parseDomainClaimSentence(assistedSentence);
    setAssistedResult(draft);
    if (draft.entityName) setEntityName(draft.entityName);
    if (draft.entityType) setEntityType(draft.entityType);
    if (draft.predicate) setPredicate(draft.predicate);
    if (draft.value) setValueInput(draft.value);
    if (draft.context) setContextInput(JSON.stringify(draft.context, null, 2));
    if (draft.validFromIso) setValidFrom(draft.validFromIso);
    if (draft.validToIso) setValidTo(draft.validToIso);
    if (!statement.trim() && assistedSentence.trim()) {
      setStatement(assistedSentence.trim());
    }
    if (!originalText.trim() && assistedSentence.trim()) {
      setOriginalText(assistedSentence.trim());
    }
  };

  const runAnalysisAndPreviewForMemory = async (
    memoryId: string,
    startedAt: number
  ) => {
    setPipelineStage("analyzing");
    const analysis = await analyzeMemory(memoryId);
    setAnalysisResult(analysis);

    setPipelineStage("previewing");
    const preview = await previewReconciliation(memoryId, analysis.id);
    setDecisionResult(preview);
    setElapsedTotalMs(Math.round(performance.now() - startedAt));

    if (demoModeOpen) {
      if (activeScenarioRun?.scenario_id === "I_dependency_cascade" && demoStep < 4) {
        setDemoStep(3);
      } else if (activeScenarioRun?.scenario_id === "B_reject" && demoStep < 8) {
        setDemoStep(8);
      }
    }
  };

  const handleRunPipeline = async (e: FormEvent) => {
    e.preventDefault();
    if (pipelineStage !== "idle" || applying) {
      return;
    }

    setFormError(null);
    setPipelineError(null);
    setApplyError(null);
    setStaleConflictMsg(null);
    setAppliedReplay(false);

    if (!entityName.trim() || !predicate.trim() || !statement.trim() || !sourceId) {
      setFormError(
        "Entity name, predicate, statement, and provenance source are all required."
      );
      return;
    }

    let parsedContext: Record<string, unknown>;
    try {
      const raw = contextInput.trim() ? JSON.parse(contextInput) : {};
      if (typeof raw !== "object" || raw === null || Array.isArray(raw)) {
        setFormError("Context must be a JSON object (e.g. {\"environment\": \"production\"}).");
        return;
      }
      parsedContext = raw as Record<string, unknown>;
    } catch {
      setFormError("Context field contains invalid JSON syntax.");
      return;
    }

    const parsedValue = parseClaimValueInput(valueInput, predicate);
    const t0 = performance.now();
    setPipelineStage("ingesting");
    setAnalysisResult(null);
    setDecisionResult(null);

    try {
      const ingested = await ingestMemory({
        entity_name: entityName.trim(),
        entity_type: entityType.trim() || "concept",
        predicate: predicate.trim(),
        value: parsedValue,
        statement: statement.trim(),
        context: parsedContext,
        valid_from: validFrom.trim() || null,
        valid_to: validTo.trim() || null,
        source_id: sourceId,
        original_text: (originalText.trim() || statement.trim()),
        source_ref: sourceRef.trim() || null,
        idempotency_key: `arena-${createUuid()}`,
      });
      setIngestResult(ingested);
      await runAnalysisAndPreviewForMemory(ingested.memory.id, t0);
    } catch (err) {
      if (err instanceof ApiClientError && err.code === "ai_model_unavailable") {
        setPipelineError(
          `Local AI models unavailable: ${err.message} Ingested claim remains persisted without fabricated analysis.`
        );
      } else {
        setPipelineError(
          err instanceof Error ? err.message : "Pipeline execution failed."
        );
      }
    } finally {
      setPipelineStage("idle");
    }
  };

  const handleRefreshStalePreview = async () => {
    if (!ingestResult || pipelineStage !== "idle") {
      return;
    }
    setPipelineError(null);
    setApplyError(null);
    setStaleConflictMsg(null);
    const t0 = performance.now();
    try {
      await runAnalysisAndPreviewForMemory(ingestResult.memory.id, t0);
    } catch (err) {
      setPipelineError(
        err instanceof Error ? err.message : "Failed to refresh preview."
      );
    } finally {
      setPipelineStage("idle");
    }
  };

  const handleApplyDecision = async () => {
    if (!decisionResult || applying || pipelineStage !== "idle") {
      return;
    }
    setApplying(true);
    setApplyError(null);
    setStaleConflictMsg(null);
    try {
      const res = await applyDecision(decisionResult.id);
      setDecisionResult(res.decision);
      setAppliedReplay(res.idempotent_replay);
      if (demoModeOpen) {
        if (activeScenarioRun?.scenario_id === "I_dependency_cascade") {
          setDemoStep(5);
        } else if (activeScenarioRun?.scenario_id === "B_reject") {
          setDemoStep(9);
        }
      }
    } catch (err) {
      if (err instanceof ApiClientError && err.statusCode === 409) {
        setStaleConflictMsg(
          `Preview became stale because memory state changed before application (${err.message}). Re-analyze to generate a fresh preview.`
        );
      } else {
        setApplyError(
          err instanceof Error ? err.message : "Failed to apply decision."
        );
      }
    } finally {
      setApplying(false);
    }
  };

  const handleCopyTrace = async () => {
    const tracePayload = {
      scenario_run_tag: activeScenarioRun?.run_tag ?? null,
      ingested_memory_id: ingestResult?.memory.id ?? null,
      analysis: analysisResult,
      decision: decisionResult,
    };
    try {
      await navigator.clipboard.writeText(JSON.stringify(tracePayload, null, 2));
      setCopiedTrace(true);
      window.setTimeout(() => setCopiedTrace(false), 2000);
    } catch {
      setCopiedTrace(false);
    }
  };

  const activeScenarioMeta = scenarios.find(
    (s) => s.scenario_id === selectedScenarioId
  );
  const translatedReasons = decisionResult
    ? translateReasonCodes(decisionResult.reason_codes)
    : [];
  const appliedImpactReportId =
    typeof decisionResult?.applied_result?.impact_report_id === "string"
      ? decisionResult.applied_result.impact_report_id
      : null;

  const isRunning = pipelineStage !== "idle";

  return (
    <div className="space-y-5">
      {/* Header Control Bar + Judging Mode Toggle */}
      <section className="rounded-xl border border-mesh-border bg-mesh-surface p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap items-center gap-2.5">
            <div className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-200">
              <Swords className="h-3.5 w-3.5" />
              <span>Conflict Arena</span>
            </div>
            {aiStatus && (
              <span
                className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 font-mono text-[11px] ${
                  aiStatus.ready
                    ? "border-emerald-500/30 bg-emerald-500/10 text-emerald-300"
                    : "border-rose-500/40 bg-rose-500/10 text-rose-300"
                }`}
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    aiStatus.ready ? "bg-emerald-400" : "bg-rose-400"
                  }`}
                />
                {aiStatus.ready
                  ? `Local AI Ready (${aiStatus.nli_model.model_id})`
                  : "Local AI Models Unavailable"}
              </span>
            )}
            {elapsedTotalMs != null && (
              <span className="rounded border border-mesh-border bg-mesh-bg px-2 py-0.5 font-mono text-[11px] text-cyan-300">
                Pipeline time: {elapsedTotalMs} ms
              </span>
            )}
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => setDemoModeOpen((v) => !v)}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                demoModeOpen
                  ? "border-cyan-400/60 bg-cyan-500/20 text-cyan-100"
                  : "border-mesh-border bg-mesh-elevated text-slate-200 hover:border-cyan-500/40"
              }`}
            >
              <Sparkles className="h-3.5 w-3.5 text-cyan-300" />
              <span>
                {demoModeOpen ? "Hide Judging Walkthrough" : "Judging Walkthrough (9 Steps)"}
              </span>
            </button>
          </div>
        </div>

        {/* 9-Step Judging Walkthrough Panel */}
        {demoModeOpen && (
          <div className="mt-4 rounded-xl border border-cyan-500/35 bg-cyan-950/20 p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div>
                <h2 className="text-xs font-semibold uppercase tracking-wider text-cyan-200">
                  Interactive Judging Demonstration Mode — Step {demoStep} of 9
                </h2>
                <p className="mt-0.5 text-xs text-slate-300">
                  {JUDGING_STEPS[demoStep - 1]?.title}:{" "}
                  <span className="text-mesh-subtle">
                    {JUDGING_STEPS[demoStep - 1]?.detail}
                  </span>
                </p>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {demoStep === 1 && (
                  <button
                    type="button"
                    onClick={() => void handleInitializeScenario("I_dependency_cascade")}
                    disabled={initializingScenario}
                    className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500/25 px-3 py-1.5 text-xs font-semibold text-cyan-100 hover:bg-cyan-500/35 disabled:opacity-50"
                  >
                    <Play className="h-3 w-3" />
                    Step 1: Initialize Scenario I
                  </button>
                )}
                {demoStep === 5 && (
                  <button
                    type="button"
                    onClick={() => {
                      setDemoStep(6);
                      onOpenMemoryGraph?.({
                        entityId: ingestResult?.memory.entity.id,
                      });
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/50 bg-cyan-500/20 px-3 py-1.5 text-xs font-semibold text-cyan-100"
                  >
                    <GitFork className="h-3 w-3" />
                    Step 5: Inspect Memory Graph →
                  </button>
                )}
                {demoStep === 6 && (
                  <button
                    type="button"
                    onClick={() => {
                      setDemoStep(7);
                      onOpenTimeMachine?.({
                        entityName:
                          activeScenarioRun?.challenger_claim.entity_name ??
                          entityName,
                        validAt: activeScenarioRun?.pre_upgrade_timestamp,
                      });
                    }}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-400/50 bg-cyan-500/20 px-3 py-1.5 text-xs font-semibold text-cyan-100"
                  >
                    <History className="h-3 w-3" />
                    Step 6: Query Pre-Upgrade History →
                  </button>
                )}
                {demoStep === 7 && (
                  <button
                    type="button"
                    onClick={() => void handleInitializeScenario("B_reject")}
                    disabled={initializingScenario}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-rose-400/50 bg-rose-500/20 px-3 py-1.5 text-xs font-semibold text-rose-100"
                  >
                    <Play className="h-3 w-3" />
                    Step 7: Load Scenario B (Reject)
                  </button>
                )}
                {demoStep === 9 && (
                  <button
                    type="button"
                    onClick={() => onOpenAuditLogs?.()}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-400/50 bg-emerald-500/20 px-3 py-1.5 text-xs font-semibold text-emerald-100"
                  >
                    Step 9: Open Audit Logs →
                  </button>
                )}
              </div>
            </div>

            <div className="grid grid-cols-3 gap-1 sm:grid-cols-9">
              {JUDGING_STEPS.map((s) => (
                <button
                  key={s.step}
                  type="button"
                  onClick={() => setDemoStep(s.step)}
                  className={`rounded border px-2 py-1 text-left font-mono text-[10px] transition-colors ${
                    demoStep === s.step
                      ? "border-cyan-400 bg-cyan-500/25 text-cyan-100"
                      : demoStep > s.step
                        ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                        : "border-mesh-border bg-mesh-bg/60 text-mesh-muted"
                  }`}
                >
                  #{s.step}
                </button>
              ))}
            </div>
          </div>
        )}
      </section>

      {bootLoading && scenarios.length === 0 && (
        <div className="flex items-center justify-center gap-2 rounded-xl border border-mesh-border bg-mesh-surface p-6 text-xs text-mesh-muted">
          <Loader2 className="h-4 w-4 animate-spin text-cyan-400" />
          <span>Loading Conflict Arena scenarios and provenance sources...</span>
        </div>
      )}

      {bootError && (
        <div
          role="alert"
          className="flex items-center justify-between gap-3 rounded-xl border border-rose-500/40 bg-rose-500/10 p-4 text-xs text-rose-200"
        >
          <div className="flex items-center gap-2">
            <AlertCircle className="h-4 w-4 shrink-0 text-rose-400" />
            <span>{bootError}</span>
          </div>
          <button
            type="button"
            onClick={() => void loadBootstrap()}
            className="rounded border border-rose-400/40 bg-rose-500/20 px-2.5 py-1 text-xs"
          >
            Retry
          </button>
        </div>
      )}

      {/* 3-Panel Responsive Workbench */}
      <div className="grid gap-5 xl:grid-cols-12">
        {/* LEFT PANEL: Scenario / Claim Entry */}
        <section
          aria-label="Scenario and Incoming Claim Panel"
          className="space-y-4 rounded-xl border border-mesh-border bg-mesh-surface p-4 xl:col-span-4"
        >
          <div className="flex items-center justify-between border-b border-mesh-border pb-3">
            <h2 className="text-sm font-semibold text-slate-100">
              1. Claim & Scenario Setup
            </h2>
            <div className="inline-flex rounded-lg border border-mesh-border bg-mesh-bg p-0.5 text-[11px]">
              <button
                type="button"
                onClick={() => setMode("scenario")}
                className={`rounded-md px-2.5 py-1 font-medium ${
                  mode === "scenario"
                    ? "bg-cyan-500/20 text-cyan-200"
                    : "text-mesh-muted hover:text-slate-200"
                }`}
              >
                Guided Scenario
              </button>
              <button
                type="button"
                onClick={() => setMode("custom")}
                className={`rounded-md px-2.5 py-1 font-medium ${
                  mode === "custom"
                    ? "bg-cyan-500/20 text-cyan-200"
                    : "text-mesh-muted hover:text-slate-200"
                }`}
              >
                Custom Claim
              </button>
            </div>
          </div>

          {mode === "scenario" && (
            <div className="space-y-3 rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 text-xs">
              <label className="block space-y-1">
                <span className="font-medium text-slate-300">
                  Conflict Scenario Blueprint
                </span>
                <select
                  aria-label="Select Conflict Scenario"
                  value={selectedScenarioId}
                  onChange={(e) => setSelectedScenarioId(e.target.value)}
                  disabled={bootLoading || initializingScenario}
                  className="w-full rounded-lg border border-mesh-border bg-mesh-surface px-2.5 py-2 text-xs text-slate-100"
                >
                  {scenarios.map((s) => (
                    <option key={s.scenario_id} value={s.scenario_id}>
                      Scenario {s.code}: {s.title} (expects {s.expected_decision})
                    </option>
                  ))}
                </select>
              </label>

              {activeScenarioMeta && (
                <div className="space-y-1 text-[11px] text-mesh-subtle">
                  <p>{activeScenarioMeta.summary}</p>
                  <p className="text-cyan-300/90">
                    Watch for: {activeScenarioMeta.what_to_watch}
                  </p>
                </div>
              )}

              <button
                type="button"
                onClick={() => void handleInitializeScenario()}
                disabled={initializingScenario || bootLoading || isRunning}
                className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-2 text-xs font-semibold text-cyan-100 hover:bg-cyan-500/25 disabled:opacity-50"
              >
                {initializingScenario ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Play className="h-3.5 w-3.5" />
                )}
                <span>Initialize Isolated Scenario</span>
              </button>

              {activeScenarioRun && (
                <div className="space-y-2 rounded-lg border border-cyan-500/30 bg-cyan-950/20 p-2.5 text-[11px]">
                  <div className="flex items-center justify-between gap-2">
                    <span className="rounded bg-cyan-500/20 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-cyan-200">
                      [SYNTHETIC ARENA]
                    </span>
                    <span className="font-mono text-[10px] text-mesh-muted">
                      run {activeScenarioRun.run_tag}
                    </span>
                  </div>
                  <p className="text-slate-300">
                    Initialized {activeScenarioRun.baseline_memories.length} baseline
                    {activeScenarioRun.dependent_memories.length > 0
                      ? ` + ${activeScenarioRun.dependent_memories.length} dependent`
                      : ""}{" "}
                    claims. Challenger is staged below (not yet ingested).
                  </p>
                </div>
              )}
            </div>
          )}

          {/* Optional Bounded Deterministic NL Extraction */}
          <div className="rounded-lg border border-mesh-border bg-mesh-bg/40 p-3">
            <button
              type="button"
              onClick={() => setShowAssistedParser((v) => !v)}
              className="flex w-full items-center justify-between text-xs font-medium text-slate-200"
            >
              <span className="inline-flex items-center gap-1.5">
                <Wand2 className="h-3.5 w-3.5 text-cyan-400" />
                Assisted Domain Sentence Parser
              </span>
              {showAssistedParser ? (
                <ChevronUp className="h-3.5 w-3.5 text-mesh-muted" />
              ) : (
                <ChevronDown className="h-3.5 w-3.5 text-mesh-muted" />
              )}
            </button>

            {showAssistedParser && (
              <div className="mt-2.5 space-y-2 text-xs">
                <p className="text-[11px] text-amber-300/90">
                  Bounded pattern parser (NOT an LLM). Never invents context, dates, or sources — verify every field below before ingestion.
                </p>
                <textarea
                  rows={2}
                  value={assistedSentence}
                  onChange={(e) => setAssistedSentence(e.target.value)}
                  placeholder="e.g. Server X runs Python 3.12 in production since 2025-02-01"
                  className="w-full rounded-lg border border-mesh-border bg-mesh-surface px-2.5 py-1.5 text-xs text-slate-100"
                />
                <button
                  type="button"
                  onClick={handleExtractFromSentence}
                  className="inline-flex items-center gap-1.5 rounded border border-mesh-border bg-mesh-elevated px-2.5 py-1 text-[11px] text-slate-200 hover:border-cyan-500/40"
                >
                  <Wand2 className="h-3 w-3 text-cyan-400" />
                  Extract Structured Draft
                </button>
                {assistedResult && (
                  <div className="space-y-1 text-[11px]">
                    <p className="text-emerald-300">
                      Matched:{" "}
                      {assistedResult.matchedFields.length > 0
                        ? assistedResult.matchedFields.join(", ")
                        : "none"}
                    </p>
                    {assistedResult.warnings.map((w, idx) => (
                      <p key={idx} className="text-amber-300">
                        • {w}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>

          {/* Incoming Claim Editor Form */}
          <form onSubmit={handleRunPipeline} className="space-y-2.5 text-xs">
            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-[11px] text-mesh-subtle">Entity Name</span>
                <input
                  type="text"
                  aria-label="Entity Name"
                  value={entityName}
                  onChange={(e) => setEntityName(e.target.value)}
                  placeholder="Server A"
                  className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-mesh-subtle">Entity Type</span>
                <input
                  type="text"
                  aria-label="Entity Type"
                  value={entityType}
                  onChange={(e) => setEntityType(e.target.value)}
                  placeholder="server"
                  className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                />
              </label>
            </div>

            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-[11px] text-mesh-subtle">Predicate</span>
                <input
                  type="text"
                  aria-label="Predicate"
                  value={predicate}
                  onChange={(e) => setPredicate(e.target.value)}
                  placeholder="runtime_version"
                  className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-mesh-subtle">
                  Value (string or JSON)
                </span>
                <input
                  type="text"
                  aria-label="Claim Value"
                  value={valueInput}
                  onChange={(e) => setValueInput(e.target.value)}
                  placeholder="Python 3.12"
                  className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-1.5 font-mono text-xs text-slate-100"
                />
              </label>
            </div>

            <label className="block space-y-1">
              <span className="text-[11px] text-mesh-subtle">
                Natural-Language Statement (embedded & checked via NLI)
              </span>
              <textarea
                rows={2}
                aria-label="Statement"
                value={statement}
                onChange={(e) => setStatement(e.target.value)}
                placeholder="Server A runs Python 3.12 in production."
                className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-1.5 text-xs text-slate-100"
              />
            </label>

            <label className="block space-y-1">
              <span className="text-[11px] text-mesh-subtle">
                Context Scope (JSON object)
              </span>
              <textarea
                rows={2}
                aria-label="Context JSON"
                value={contextInput}
                onChange={(e) => setContextInput(e.target.value)}
                className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-1.5 font-mono text-[11px] text-slate-100"
              />
            </label>

            <div className="grid grid-cols-2 gap-2">
              <label className="space-y-1">
                <span className="text-[11px] text-mesh-subtle">Valid From (UTC ISO)</span>
                <input
                  type="text"
                  aria-label="Valid From"
                  value={validFrom}
                  onChange={(e) => setValidFrom(e.target.value)}
                  className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2 py-1.5 font-mono text-[11px] text-slate-100"
                />
              </label>
              <label className="space-y-1">
                <span className="text-[11px] text-mesh-subtle">Valid To (optional)</span>
                <input
                  type="text"
                  aria-label="Valid To"
                  value={validTo}
                  onChange={(e) => setValidTo(e.target.value)}
                  placeholder="Open-ended"
                  className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2 py-1.5 font-mono text-[11px] text-slate-100"
                />
              </label>
            </div>

            <label className="block space-y-1">
              <span className="text-[11px] text-mesh-subtle">Provenance Source</span>
              <select
                aria-label="Provenance Source"
                value={sourceId}
                onChange={(e) => setSourceId(e.target.value)}
                className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-1.5 text-xs text-slate-100"
              >
                {sources.map((src) => (
                  <option key={src.id} value={src.id}>
                    {src.name} ({src.source_type} · trust {src.trust_weight.toFixed(2)})
                  </option>
                ))}
              </select>
            </label>

            <label className="block space-y-1">
              <span className="text-[11px] text-mesh-subtle">Original Evidence Text</span>
              <input
                type="text"
                aria-label="Original Evidence Text"
                value={originalText}
                onChange={(e) => setOriginalText(e.target.value)}
                placeholder="Verbatim log, ticket, or quote"
                className="w-full rounded-lg border border-mesh-border bg-mesh-bg px-2.5 py-1.5 text-xs text-slate-100"
              />
            </label>

            {formError && (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-[11px] text-rose-200"
              >
                {formError}
              </div>
            )}

            {pipelineError && (
              <div
                role="alert"
                className="rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-[11px] text-rose-200"
              >
                {pipelineError}
              </div>
            )}

            <button
              type="submit"
              disabled={isRunning || applying || bootLoading}
              className="inline-flex w-full items-center justify-center gap-2 rounded-lg bg-cyan-500 px-3.5 py-2.5 text-xs font-semibold text-slate-950 transition-colors hover:bg-cyan-400 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isRunning ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  <span>
                    {pipelineStage === "ingesting"
                      ? "1/3 Ingesting claim..."
                      : pipelineStage === "analyzing"
                        ? "2/3 Running MiniLM + DeBERTa..."
                        : "3/3 Previewing reconciliation..."}
                  </span>
                </>
              ) : (
                <>
                  <Swords className="h-3.5 w-3.5" />
                  <span>Ingest, Analyze & Preview</span>
                </>
              )}
            </button>
          </form>
        </section>

        {/* CENTER PANEL: AI Semantic + NLI Comparison */}
        <section
          aria-label="AI Analysis and Evidence Comparison Panel"
          className="space-y-4 rounded-xl border border-mesh-border bg-mesh-surface p-4 xl:col-span-4"
        >
          <div className="border-b border-mesh-border pb-3">
            <h2 className="text-sm font-semibold text-slate-100">
              2. Semantic & NLI Contradiction Analysis
            </h2>
            <p className="mt-0.5 text-[11px] text-mesh-subtle">
              Distinguishes semantic similarity, NLI contradiction probability, context overlap, and valid time.
            </p>
          </div>

          {!analysisResult ? (
            <div className="rounded-xl border border-dashed border-mesh-border bg-mesh-bg/40 p-6 text-center text-xs text-mesh-muted">
              {isRunning ? (
                <div className="flex flex-col items-center gap-2">
                  <Loader2 className="h-5 w-5 animate-spin text-cyan-400" />
                  <p className="text-slate-200">
                    Executing local SentenceTransformer + DeBERTa NLI inference...
                  </p>
                </div>
              ) : (
                <p>
                  Submit a claim on the left to inspect candidate retrieval, cosine similarity, bidirectional NLI scores, and structured comparison.
                </p>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-mesh-border bg-mesh-bg/60 p-3 text-xs">
                <div>
                  <span className="text-[11px] text-mesh-muted">
                    Overall AI Classification
                  </span>
                  <p className="font-mono text-sm font-semibold text-cyan-200">
                    {analysisResult.overall_classification}
                  </p>
                </div>
                <div className="text-right font-mono text-[11px] text-mesh-muted">
                  <div>{analysisResult.candidate_count} candidate(s)</div>
                  <div>inference: {analysisResult.duration_ms.toFixed(1)} ms</div>
                </div>
              </div>

              {analysisResult.explanations.length > 0 && (
                <ul className="space-y-1 rounded-lg border border-mesh-border bg-mesh-bg/40 p-3 text-[11px] text-slate-300">
                  {analysisResult.explanations.map((line, i) => (
                    <li key={i}>• {line}</li>
                  ))}
                </ul>
              )}

              {analysisResult.candidates.length === 0 ? (
                <div className="rounded-lg border border-mesh-border bg-mesh-bg/40 p-4 text-xs text-mesh-subtle">
                  No existing semantic or scope candidates matched this claim. Conservative admission applies if trust thresholds pass.
                </div>
              ) : (
                <div className="space-y-3">
                  {analysisResult.candidates.map((cand) => (
                    <div
                      key={cand.id}
                      className="space-y-2.5 rounded-lg border border-mesh-border bg-mesh-bg/70 p-3 text-xs"
                    >
                      <div className="flex items-start justify-between gap-2 border-b border-mesh-border pb-2">
                        <div>
                          <span className="font-mono text-[10px] text-cyan-300">
                            Rank #{cand.rank_order} · {cand.classification}
                          </span>
                          <p className="mt-0.5 font-medium text-slate-100">
                            {cand.candidate?.statement ?? cand.candidate_memory_id}
                          </p>
                          {cand.candidate && (
                            <p className="mt-0.5 font-mono text-[10px] text-mesh-muted">
                              status: {cand.candidate.status} · source:{" "}
                              {cand.candidate.primary_source?.name ?? "unknown"} (trust{" "}
                              {cand.candidate.primary_source?.trust_weight.toFixed(2) ?? "—"})
                            </p>
                          )}
                        </div>
                      </div>

                      {/* Cosine similarity bar */}
                      <div className="space-y-1">
                        <div className="flex items-center justify-between text-[11px]">
                          <span className="text-mesh-subtle">Semantic Cosine Similarity</span>
                          <span className="font-mono text-slate-200">
                            {cand.semantic_similarity.toFixed(3)}
                          </span>
                        </div>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-mesh-surface">
                          <div
                            style={{
                              width: `${Math.max(0, Math.min(100, cand.semantic_similarity * 100))}%`,
                            }}
                            className="h-full bg-cyan-400"
                          />
                        </div>
                      </div>

                      {/* Bidirectional DeBERTa NLI */}
                      <div className="grid grid-cols-2 gap-2 text-[11px]">
                        <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2">
                          <div className="text-[10px] text-mesh-muted">NLI Forward</div>
                          <div className="font-mono font-semibold text-slate-100">
                            {cand.nli_result.forward.predicted_label}
                          </div>
                          <div className="font-mono text-[10px] text-rose-300">
                            contra{" "}
                            {cand.nli_result.forward.scores.contradiction.toFixed(2)} ·
                            entail{" "}
                            {cand.nli_result.forward.scores.entailment.toFixed(2)}
                          </div>
                        </div>
                        <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2">
                          <div className="text-[10px] text-mesh-muted">NLI Reverse</div>
                          <div className="font-mono font-semibold text-slate-100">
                            {cand.nli_result.reverse.predicted_label}
                          </div>
                          <div className="font-mono text-[10px] text-rose-300">
                            contra{" "}
                            {cand.nli_result.reverse.scores.contradiction.toFixed(2)} ·
                            entail{" "}
                            {cand.nli_result.reverse.scores.entailment.toFixed(2)}
                          </div>
                        </div>
                      </div>

                      <div className="flex flex-wrap gap-1.5 font-mono text-[10px]">
                        <span className="rounded border border-mesh-border bg-mesh-surface px-1.5 py-0.5 text-slate-300">
                          ctx: {cand.context_comparison.relationship}
                        </span>
                        <span className="rounded border border-mesh-border bg-mesh-surface px-1.5 py-0.5 text-slate-300">
                          time: {cand.temporal_comparison.relationship}
                        </span>
                        <span className="rounded border border-mesh-border bg-mesh-surface px-1.5 py-0.5 text-slate-300">
                          struct: {cand.structured_comparison.outcome}
                        </span>
                      </div>

                      <p className="text-[11px] leading-relaxed text-mesh-subtle">
                        {cand.explanation}
                      </p>
                    </div>
                  ))}
                </div>
              )}

              <p className="flex items-start gap-1.5 rounded-lg border border-mesh-border bg-mesh-bg/40 p-2.5 text-[11px] text-mesh-muted">
                <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
                <span>{analysisResult.disclaimer}</span>
              </p>
            </div>
          )}
        </section>

        {/* RIGHT PANEL: Reconciliation Decision, Impact Preview & Apply */}
        <section
          aria-label="Reconciliation Decision and Impact Preview Panel"
          className="space-y-4 rounded-xl border border-mesh-border bg-mesh-surface p-4 xl:col-span-4"
        >
          <div className="border-b border-mesh-border pb-3">
            <h2 className="text-sm font-semibold text-slate-100">
              3. Evidence Reconciliation & Impact
            </h2>
            <p className="mt-0.5 text-[11px] text-mesh-subtle">
              Deterministic policy preview, provenance weighting, dependency cascade preview, and explicit apply.
            </p>
          </div>

          {!decisionResult ? (
            <div className="rounded-xl border border-dashed border-mesh-border bg-mesh-bg/40 p-6 text-center text-xs text-mesh-muted">
              Previewed decision, translated policy reasons, evidence strength, and downstream dependency impact appear here once analysis completes.
            </div>
          ) : (
            <div className="space-y-3.5 text-xs">
              {/* Primary Decision Card */}
              <div className="rounded-xl border border-mesh-border bg-mesh-bg/70 p-3.5 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-md border px-2.5 py-1 font-mono text-xs font-bold uppercase ${
                        DECISION_BADGE_STYLES[decisionResult.decision_type] ??
                        "border-mesh-border bg-mesh-surface text-slate-200"
                      }`}
                    >
                      {decisionResult.decision_type}
                    </span>
                    <span className="rounded border border-mesh-border bg-mesh-surface px-2 py-0.5 font-mono text-[10px] text-mesh-muted">
                      {decisionResult.decision_status}
                    </span>
                  </div>
                  <div className="text-right">
                    <span className="font-mono text-xs font-semibold text-cyan-300">
                      Heuristic Score:{" "}
                      {decisionResult.evidence_score != null
                        ? decisionResult.evidence_score.toFixed(2)
                        : "—"}
                    </span>
                  </div>
                </div>

                {activeScenarioRun && (
                  <div className="flex items-center justify-between rounded border border-mesh-border bg-mesh-surface/70 px-2.5 py-1.5 text-[11px]">
                    <span className="text-mesh-subtle">
                      Scenario Expects:{" "}
                      <strong className="font-mono text-slate-100">
                        {activeScenarioRun.expected_decision}
                      </strong>
                    </span>
                    <span
                      className={`font-mono font-semibold ${
                        decisionResult.decision_type ===
                        activeScenarioRun.expected_decision
                          ? "text-emerald-300"
                          : "text-amber-300"
                      }`}
                    >
                      {decisionResult.decision_type ===
                      activeScenarioRun.expected_decision
                        ? "Matched Expected"
                        : `Actual: ${decisionResult.decision_type}`}
                    </span>
                  </div>
                )}

                <p className="leading-relaxed text-slate-200">
                  {decisionResult.explanation}
                </p>

                {decisionResult.evidence_breakdown.truth_disclaimer && (
                  <p className="rounded border border-amber-500/25 bg-amber-500/5 px-2.5 py-1.5 text-[10px] text-amber-200/90">
                    {decisionResult.evidence_breakdown.truth_disclaimer}
                  </p>
                )}
              </div>

              {/* Translated Reason Codes */}
              {translatedReasons.length > 0 && (
                <div className="space-y-1.5 rounded-lg border border-mesh-border bg-mesh-bg/40 p-3">
                  <h3 className="text-[11px] font-semibold uppercase tracking-wider text-mesh-muted">
                    Why This Policy Triggered
                  </h3>
                  <ul className="space-y-2">
                    {translatedReasons.map((r) => (
                      <li key={r.code} className="space-y-0.5">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-medium text-slate-200">{r.label}</span>
                          <span className="font-mono text-[10px] text-cyan-300/80">
                            {r.code}
                          </span>
                        </div>
                        <p className="text-[11px] text-mesh-subtle">{r.explanation}</p>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {/* Evidence Breakdown: Support / Conflict / Uncertainty */}
              {(decisionResult.evidence_breakdown.supporting_evidence?.length ||
                decisionResult.evidence_breakdown.conflicting_evidence?.length ||
                decisionResult.evidence_breakdown.uncertainty_notes?.length) && (
                <div className="space-y-2 rounded-lg border border-mesh-border bg-mesh-bg/40 p-3 text-[11px]">
                  {decisionResult.evidence_breakdown.supporting_evidence &&
                    decisionResult.evidence_breakdown.supporting_evidence.length > 0 && (
                      <div>
                        <span className="font-semibold text-emerald-300">
                          Supporting Evidence:
                        </span>
                        <ul className="mt-0.5 space-y-0.5 text-mesh-subtle">
                          {decisionResult.evidence_breakdown.supporting_evidence.map(
                            (item, idx) => (
                              <li key={idx}>+ {item}</li>
                            )
                          )}
                        </ul>
                      </div>
                    )}
                  {decisionResult.evidence_breakdown.conflicting_evidence &&
                    decisionResult.evidence_breakdown.conflicting_evidence.length > 0 && (
                      <div>
                        <span className="font-semibold text-rose-300">
                          Conflicting Evidence:
                        </span>
                        <ul className="mt-0.5 space-y-0.5 text-mesh-subtle">
                          {decisionResult.evidence_breakdown.conflicting_evidence.map(
                            (item, idx) => (
                              <li key={idx}>- {item}</li>
                            )
                          )}
                        </ul>
                      </div>
                    )}
                  {decisionResult.evidence_breakdown.uncertainty_notes &&
                    decisionResult.evidence_breakdown.uncertainty_notes.length > 0 && (
                      <div>
                        <span className="font-semibold text-amber-300">
                          Uncertainty & Missing Info:
                        </span>
                        <ul className="mt-0.5 space-y-0.5 text-mesh-subtle">
                          {decisionResult.evidence_breakdown.uncertainty_notes.map(
                            (item, idx) => (
                              <li key={idx}>? {item}</li>
                            )
                          )}
                        </ul>
                      </div>
                    )}
                </div>
              )}

              {/* Downstream Dependency Impact Preview */}
              {decisionResult.proposed_changes.impact_preview && (
                <div
                  className={`rounded-lg border p-3 text-[11px] ${
                    decisionResult.proposed_changes.impact_preview.triggers_impact
                      ? "border-amber-500/40 bg-amber-500/10"
                      : "border-mesh-border bg-mesh-bg/40"
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 font-semibold text-slate-100">
                      <AlertTriangle
                        className={`h-3.5 w-3.5 ${
                          decisionResult.proposed_changes.impact_preview.triggers_impact
                            ? "text-amber-400"
                            : "text-mesh-muted"
                        }`}
                      />
                      Dependency Impact Preview
                    </span>
                    <span className="font-mono text-[10px] text-amber-200">
                      {decisionResult.proposed_changes.impact_preview.directly_affected_count}{" "}
                      direct ·{" "}
                      {decisionResult.proposed_changes.impact_preview.transitively_affected_count}{" "}
                      transitive
                    </span>
                  </div>
                  <p className="mt-1 text-mesh-subtle">
                    {decisionResult.proposed_changes.impact_preview.reason}
                  </p>
                  {decisionResult.proposed_changes.impact_preview.affected_summary.length >
                    0 && (
                    <ul className="mt-2 space-y-1">
                      {decisionResult.proposed_changes.impact_preview.affected_summary.map(
                        (dep) => (
                          <li
                            key={dep.affected_memory_id}
                            className="rounded border border-mesh-border bg-mesh-surface/70 px-2 py-1 text-[10px]"
                          >
                            <span className="font-mono text-amber-300">
                              [{dep.impact_classification} · hop {dep.impact_depth}]
                            </span>{" "}
                            <span className="text-slate-200">
                              {dep.entity_name}.{dep.normalized_predicate}
                            </span>
                          </li>
                        )
                      )}
                    </ul>
                  )}
                </div>
              )}

              {/* Stale Preview 409 Recovery */}
              {staleConflictMsg && (
                <div
                  role="alert"
                  className="space-y-2 rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-[11px] text-amber-200"
                >
                  <div className="flex items-start gap-2">
                    <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
                    <span>{staleConflictMsg}</span>
                  </div>
                  <button
                    type="button"
                    onClick={() => void handleRefreshStalePreview()}
                    disabled={isRunning}
                    className="inline-flex items-center gap-1.5 rounded border border-amber-400/50 bg-amber-500/20 px-2.5 py-1 text-[11px] font-semibold text-amber-100"
                  >
                    <RefreshCw className="h-3 w-3" />
                    Re-analyze & Refresh Preview
                  </button>
                </div>
              )}

              {applyError && (
                <div
                  role="alert"
                  className="rounded-lg border border-rose-500/40 bg-rose-500/10 p-2.5 text-[11px] text-rose-200"
                >
                  {applyError}
                </div>
              )}

              {/* Explicit Apply Button vs Applied Result Links */}
              {decisionResult.decision_status === "preview" ? (
                <button
                  type="button"
                  onClick={() => void handleApplyDecision()}
                  disabled={applying || isRunning}
                  className="inline-flex w-full items-center justify-center gap-2 rounded-lg border border-emerald-400/50 bg-emerald-500/20 px-3.5 py-2.5 text-xs font-semibold text-emerald-100 hover:bg-emerald-500/30 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  {applying ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      <span>Applying Decision Transactionally...</span>
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      <span>Apply Reconciliation Decision</span>
                    </>
                  )}
                </button>
              ) : (
                <div className="space-y-2.5 rounded-lg border border-emerald-500/40 bg-emerald-500/10 p-3">
                  <div className="flex items-center justify-between gap-2 text-emerald-200">
                    <span className="inline-flex items-center gap-1.5 font-semibold">
                      <CheckCircle2 className="h-4 w-4 text-emerald-400" />
                      Decision Applied
                    </span>
                    {appliedReplay && (
                      <span className="font-mono text-[10px] text-emerald-300">
                        idempotent replay
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() =>
                        onOpenMemoryGraph?.({
                          entityId: ingestResult?.memory.entity.id,
                        })
                      }
                      className="inline-flex items-center gap-1 rounded border border-cyan-500/40 bg-mesh-surface px-2.5 py-1 text-[11px] text-cyan-200 hover:border-cyan-400"
                    >
                      <GitFork className="h-3 w-3" />
                      Memory Graph
                    </button>
                    {appliedImpactReportId && (
                      <button
                        type="button"
                        onClick={() => onOpenImpactAnalysis?.(appliedImpactReportId)}
                        className="inline-flex items-center gap-1 rounded border border-amber-500/40 bg-mesh-surface px-2.5 py-1 text-[11px] text-amber-200 hover:border-amber-400"
                      >
                        <Radar className="h-3 w-3" />
                        Impact Report
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() =>
                        onOpenTimeMachine?.({
                          entityName:
                            ingestResult?.memory.entity.canonical_name ?? entityName,
                          validAt: activeScenarioRun?.pre_upgrade_timestamp,
                        })
                      }
                      className="inline-flex items-center gap-1 rounded border border-mesh-border bg-mesh-surface px-2.5 py-1 text-[11px] text-slate-200 hover:border-cyan-400"
                    >
                      <History className="h-3 w-3" />
                      Time Machine
                      <ArrowRight className="h-3 w-3" />
                    </button>
                  </div>
                </div>
              )}

              {/* Technical Trace Drawer */}
              <div className="rounded-lg border border-mesh-border bg-mesh-bg/50 p-3">
                <div className="flex items-center justify-between">
                  <button
                    type="button"
                    onClick={() => setShowRawTrace((v) => !v)}
                    className="flex items-center gap-1.5 font-mono text-[11px] text-slate-300 hover:text-cyan-300"
                  >
                    {showRawTrace ? (
                      <ChevronUp className="h-3.5 w-3.5" />
                    ) : (
                      <ChevronDown className="h-3.5 w-3.5" />
                    )}
                    <span>Technical Trace & Raw JSON</span>
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleCopyTrace()}
                    className="inline-flex items-center gap-1 rounded border border-mesh-border bg-mesh-surface px-2 py-0.5 font-mono text-[10px] text-slate-200 hover:border-cyan-500/40"
                  >
                    {copiedTrace ? (
                      <>
                        <Check className="h-3 w-3 text-emerald-400" />
                        <span>Copied</span>
                      </>
                    ) : (
                      <>
                        <Copy className="h-3 w-3" />
                        <span>Copy JSON</span>
                      </>
                    )}
                  </button>
                </div>

                {showRawTrace && (
                  <div className="mt-2.5 space-y-2">
                    <div className="space-y-0.5 font-mono text-[10px] text-mesh-muted">
                      <div>Analysis ID: {analysisResult?.id ?? "—"}</div>
                      <div>Decision ID: {decisionResult.id}</div>
                      <div>Policy Version: {decisionResult.policy_version}</div>
                      <div>
                        Models: {analysisResult?.embedding_model_id ?? "—"} +{" "}
                        {analysisResult?.nli_model_id ?? "—"}
                      </div>
                      <div>Fingerprint: {decisionResult.state_fingerprint}</div>
                    </div>
                    <pre className="max-h-56 overflow-auto rounded border border-mesh-border bg-slate-950/70 p-2 font-mono text-[10px] text-slate-300">
                      {JSON.stringify(
                        {
                          decision_type: decisionResult.decision_type,
                          reason_codes: decisionResult.reason_codes,
                          proposed_changes: decisionResult.proposed_changes,
                        },
                        null,
                        2
                      )}
                    </pre>
                  </div>
                )}
              </div>
            </div>
          )}
        </section>
      </div>
    </div>
  );
}
