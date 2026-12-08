import {
  AlertCircle,
  Brain,
  CheckCircle2,
  Cpu,
  GitMerge,
  Info,
  Loader2,
  Scale,
  ShieldAlert,
} from "lucide-react";
import type {
  AIStatusResponse,
  ClaimAnalysisResponse,
  MemoryFactItem,
  ReconciliationDecisionResponse,
} from "../types/memory";

interface AnalysisInspectorPanelProps {
  selectedMemory: MemoryFactItem;
  aiStatus: AIStatusResponse | null;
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
  onRunAnalysis: (memoryId: string) => void;
  onPreviewDecision: (memoryId: string, analysisId: string) => void;
  onApplyDecision: (decisionId: string) => void;
  onOpenImpactAnalysis?: (reportId?: string) => void;
}

const CLASSIFICATION_BADGES: Record<string, string> = {
  potential_conflict: "border-rose-500/40 bg-rose-500/15 text-rose-200",
  potential_duplicate: "border-cyan-500/40 bg-cyan-500/15 text-cyan-200",
  potential_temporal_update: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  different_context: "border-slate-500/40 bg-slate-500/15 text-slate-200",
  model_disagreement: "border-purple-500/40 bg-purple-500/15 text-purple-200",
  insufficient_information: "border-amber-500/30 bg-amber-500/10 text-amber-300",
  unrelated: "border-slate-600/40 bg-slate-700/20 text-slate-300",
  no_existing_candidate: "border-slate-600/40 bg-slate-700/20 text-slate-300",
};

const DECISION_BADGES: Record<string, string> = {
  replace: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  modify: "border-cyan-500/40 bg-cyan-500/15 text-cyan-200",
  coexist: "border-emerald-500/40 bg-emerald-500/15 text-emerald-200",
  reject: "border-rose-500/40 bg-rose-500/15 text-rose-200",
  merge: "border-cyan-500/40 bg-cyan-500/15 text-cyan-200",
  dispute: "border-rose-500/40 bg-rose-500/15 text-rose-200",
  needs_review: "border-amber-500/40 bg-amber-500/15 text-amber-200",
  admit: "border-emerald-500/40 bg-emerald-500/15 text-emerald-200",
};

function formatScore(val: number | undefined): string {
  if (val === undefined || Number.isNaN(val)) {
    return "—";
  }
  return val.toFixed(3);
}

export function AnalysisInspectorPanel({
  selectedMemory,
  aiStatus,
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
  onRunAnalysis,
  onPreviewDecision,
  onApplyDecision,
  onOpenImpactAnalysis,
}: AnalysisInspectorPanelProps) {
  const isAnalyzingThis = analyzingMemoryId === selectedMemory.id;
  const isAnyAnalyzing = analyzingMemoryId !== null;
  const modelsUnavailable = aiStatus !== null && !aiStatus.ready;
  const latestAnalysis = analyses[0] ?? null;
  const latestDecision = decisions[0] ?? null;

  return (
    <div className="mt-4 border-t border-mesh-border pt-4 space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Brain className="h-4 w-4 text-cyan-400" />
          <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
            Semantic & NLI Analysis
          </h4>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isAnyAnalyzing || modelsUnavailable}
            onClick={() => onRunAnalysis(selectedMemory.id)}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3 py-1.5 text-xs font-medium text-cyan-100 hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {isAnalyzingThis ? (
              <>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>Analyzing...</span>
              </>
            ) : (
              <>
                <Cpu className="h-3.5 w-3.5" />
                <span>Analyze Memory</span>
              </>
            )}
          </button>

          {latestAnalysis && (
            <button
              type="button"
              disabled={decisionLoading || decisionApplying || selectedMemory.recorded_to !== null}
              onClick={() => onPreviewDecision(selectedMemory.id, latestAnalysis.id)}
              className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-100 hover:bg-emerald-500/25 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {decisionLoading ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  <span>Previewing...</span>
                </>
              ) : (
                <>
                  <Scale className="h-3.5 w-3.5" />
                  <span>Preview Decision</span>
                </>
              )}
            </button>
          )}
        </div>
      </div>

      {/* Prominent non-reconciliation notice */}
      <div className="flex items-start gap-2 rounded-lg border border-cyan-500/25 bg-cyan-500/5 px-3 py-2 text-[11px] text-cyan-200">
        <Info className="mt-0.5 h-3.5 w-3.5 shrink-0 text-cyan-400" />
        <span>
          Analysis identifies potential relationships. Reconciliation previews do not
          mutate memory until explicitly applied.
        </span>
      </div>

      {modelsUnavailable && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200"
        >
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" />
          <div>
            <div className="font-medium">Local AI Models Unavailable</div>
            <div className="mt-0.5 text-[11px] text-amber-200/80">
              Run <code className="font-mono">python -m scripts.prepare_models</code> to
              cache embedding and NLI weights before running claim analysis.
            </div>
          </div>
        </div>
      )}

      {analysisError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{analysisError}</span>
        </div>
      )}

      {isAnalyzingThis && (
        <div className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-3 text-xs text-mesh-subtle">
          Running local Sentence Transformer retrieval and cross-encoder NLI inference...
        </div>
      )}

      {/* Phase 3 Reconciliation Decision Preview / Applied Card */}
      {decisionStaleMessage && (
        <div
          role="alert"
          className="rounded-lg border border-amber-500/40 bg-amber-500/10 p-3 text-xs text-amber-200 space-y-1.5"
        >
          <div className="font-semibold">Stale Analysis or Decision Preview (HTTP 409)</div>
          <p className="text-[11px] text-amber-200/85">{decisionStaleMessage}</p>
          <p className="text-[11px] text-amber-300">
            Recovery: Click <strong>Analyze Memory</strong> again, then generate a fresh{" "}
            <strong>Preview Decision</strong>.
          </p>
        </div>
      )}

      {decisionError && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 p-3 text-xs text-rose-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" />
          <span>{decisionError}</span>
        </div>
      )}

      {appliedBanner && (
        <div
          role="status"
          className="flex items-center gap-2 rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200"
        >
          <CheckCircle2 className="h-4 w-4 shrink-0 text-emerald-400" />
          <span>{appliedBanner}</span>
        </div>
      )}

      {latestDecision && (
        <div className="rounded-lg border border-emerald-500/30 bg-mesh-bg/80 p-3.5 space-y-3 text-xs">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-mesh-border pb-2.5">
            <div className="flex items-center gap-2">
              <GitMerge className="h-4 w-4 text-emerald-400" />
              <div>
                <div className="text-[10px] uppercase tracking-wider text-mesh-muted">
                  Reconciliation Decision ({latestDecision.decision_status})
                </div>
                <div className="mt-1 flex items-center gap-2">
                  <span
                    className={`rounded border px-2 py-0.5 font-mono text-[11px] uppercase ${
                      DECISION_BADGES[latestDecision.decision_type] ??
                      "border-mesh-border text-slate-200"
                    }`}
                  >
                    {latestDecision.decision_type}
                  </span>
                  <span className="font-mono text-[10px] text-mesh-muted">
                    {latestDecision.policy_version}
                  </span>
                </div>
              </div>
            </div>

            {latestDecision.decision_status === "preview" && (
              <button
                type="button"
                disabled={decisionApplying || decisionLoading}
                onClick={() => onApplyDecision(latestDecision.id)}
                className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-400/50 bg-emerald-500/20 px-3 py-1.5 text-xs font-medium text-emerald-100 hover:bg-emerald-500/30 disabled:opacity-50"
              >
                {decisionApplying ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    <span>Applying...</span>
                  </>
                ) : (
                  <span>Apply Decision</span>
                )}
              </button>
            )}
          </div>

          <p className="text-slate-200 leading-relaxed">{latestDecision.explanation}</p>

          {/* Evidence Strength Breakdown */}
          <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2.5 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-emerald-300">
                Heuristic Evidence Strength (Not Factual Truth)
              </span>
              <span className="font-mono text-[11px] text-slate-100">
                {latestDecision.evidence_score !== null
                  ? latestDecision.evidence_score.toFixed(3)
                  : "Unknown (abstained)"}
              </span>
            </div>
            {latestDecision.evidence_breakdown.component_scores && (
              <div className="grid grid-cols-2 gap-x-3 gap-y-0.5 font-mono text-[10px] text-mesh-subtle">
                {Object.entries(latestDecision.evidence_breakdown.component_scores).map(
                  ([k, v]) => (
                    <div key={k}>
                      {k}: {Number(v).toFixed(2)}
                    </div>
                  )
                )}
              </div>
            )}
            {latestDecision.evidence_breakdown.supporting_evidence &&
              latestDecision.evidence_breakdown.supporting_evidence.length > 0 && (
                <div className="text-[11px] text-emerald-300/90">
                  Supporting:{" "}
                  {latestDecision.evidence_breakdown.supporting_evidence.join(" · ")}
                </div>
              )}
            {latestDecision.evidence_breakdown.conflicting_evidence &&
              latestDecision.evidence_breakdown.conflicting_evidence.length > 0 && (
                <div className="text-[11px] text-rose-300/90">
                  Conflicting:{" "}
                  {latestDecision.evidence_breakdown.conflicting_evidence.join(" · ")}
                </div>
              )}
          </div>

          {/* Proposed Status & Valid-Time Changes */}
          <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2.5 space-y-1 font-mono text-[10px] text-slate-300">
            <div className="text-[10px] font-sans font-semibold uppercase tracking-wider text-cyan-300">
              Proposed Lifecycle & Valid-Time Changes
            </div>
            {latestDecision.proposed_changes.incoming && (
              <div>
                Incoming: {latestDecision.proposed_changes.incoming.from_status} →{" "}
                <span className="text-cyan-300">
                  {latestDecision.proposed_changes.incoming.to_status}
                </span>
              </div>
            )}
            {(latestDecision.proposed_changes.candidates ?? []).map((c) => (
              <div key={c.memory_id}>
                Candidate {c.memory_id.slice(0, 8)}…: {c.action}
                {c.to_status ? ` → ${c.to_status}` : ""}
                {c.new_valid_to ? ` (valid_to=${c.new_valid_to})` : ""}
              </div>
            ))}
          </div>

          {/* Dependency Impact Preview / Applied Summary */}
          {(() => {
            const appliedRes = latestDecision.applied_result as
              | {
                  impact_triggered?: boolean;
                  impact_report_id?: string | null;
                  directly_affected_count?: number;
                  transitively_affected_count?: number;
                  total_affected_count?: number;
                }
              | null;
            const previewImpact = latestDecision.proposed_changes.impact_preview;

            if (latestDecision.decision_status === "applied" && appliedRes) {
              const total = appliedRes.total_affected_count ?? 0;
              const direct = appliedRes.directly_affected_count ?? 0;
              const trans = appliedRes.transitively_affected_count ?? 0;
              const reportId = appliedRes.impact_report_id ?? undefined;
              return (
                <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2.5 space-y-1.5 text-[11px]">
                  <div className="font-semibold text-amber-300">
                    Dependency Impact (Applied)
                  </div>
                  {total > 0 ? (
                    <div className="text-amber-100">
                      This change affected {total} dependent{" "}
                      {total === 1 ? "memory" : "memories"} ({direct} direct,{" "}
                      {trans} transitive).
                    </div>
                  ) : (
                    <div className="text-mesh-subtle">
                      No dependent memories were affected by this decision.
                    </div>
                  )}
                  {reportId && onOpenImpactAnalysis && (
                    <button
                      type="button"
                      onClick={() => onOpenImpactAnalysis(reportId)}
                      className="font-mono text-[10px] text-cyan-300 hover:underline"
                    >
                      Inspect Impact Report →
                    </button>
                  )}
                </div>
              );
            }

            if (previewImpact) {
              const total = previewImpact.total_affected_count;
              const direct = previewImpact.directly_affected_count;
              const trans = previewImpact.transitively_affected_count;
              return (
                <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2.5 space-y-1 text-[11px]">
                  <div className="font-semibold text-amber-300">
                    Dependency Impact Preview (Non-Mutating)
                  </div>
                  {total > 0 ? (
                    <div className="text-amber-100">
                      This change may affect {total} dependent{" "}
                      {total === 1 ? "memory" : "memories"} ({direct} direct,{" "}
                      {trans} transitive).
                    </div>
                  ) : (
                    <div className="text-mesh-subtle">
                      No dependent memories affected ({previewImpact.reason}).
                    </div>
                  )}
                </div>
              );
            }
            return null;
          })()}
        </div>
      )}

      {analysesLoading ? (
        <p className="text-xs text-mesh-subtle">Loading saved analyses...</p>
      ) : latestAnalysis ? (
        <div className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-mesh-border bg-mesh-bg/70 p-3">
            <div>
              <div className="text-[10px] uppercase tracking-wider text-mesh-muted">
                Analysis Classification
              </div>
              <span
                className={`mt-1 inline-block rounded border px-2 py-0.5 font-mono text-[11px] ${
                  CLASSIFICATION_BADGES[latestAnalysis.overall_classification] ??
                  "border-mesh-border bg-mesh-surface text-slate-200"
                }`}
              >
                {latestAnalysis.overall_classification}
              </span>
            </div>

            <div className="text-right font-mono text-[11px] text-mesh-subtle">
              <div>{latestAnalysis.candidate_count} candidates</div>
              <div>{latestAnalysis.duration_ms} ms</div>
            </div>
          </div>

          <div className="rounded-lg border border-mesh-border bg-mesh-bg/50 p-2.5 font-mono text-[10px] text-mesh-muted space-y-0.5">
            <div>
              Emb: {latestAnalysis.embedding_model_id} (
              {latestAnalysis.embedding_model_revision.slice(0, 8)})
            </div>
            <div>
              NLI: {latestAnalysis.nli_model_id} (
              {latestAnalysis.nli_model_revision.slice(0, 8)})
            </div>
          </div>

          {latestAnalysis.candidates.length === 0 ? (
            <div className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-3 text-xs text-mesh-subtle">
              {latestAnalysis.explanations[0] ??
                "No candidate memories met retrieval criteria."}
            </div>
          ) : (
            <div className="space-y-3">
              {latestAnalysis.candidates.map((cand) => (
                <div
                  key={cand.id}
                  className="rounded-lg border border-mesh-border bg-mesh-bg/70 p-3 space-y-2.5 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-mesh-border pb-2">
                    <div className="font-medium text-slate-100">
                      {cand.candidate?.entity_name ?? cand.candidate_memory_id} ·{" "}
                      <span className="font-mono text-cyan-300">
                        {cand.candidate?.normalized_predicate ?? "claim"}
                      </span>
                    </div>
                    <span
                      className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${
                        CLASSIFICATION_BADGES[cand.classification] ??
                        "border-mesh-border text-slate-200"
                      }`}
                    >
                      {cand.classification}
                    </span>
                  </div>

                  {cand.candidate && (
                    <p className="text-slate-200">{cand.candidate.statement}</p>
                  )}

                  {/* Channel 1: AI Model Output */}
                  <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2.5 space-y-1.5">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-cyan-300">
                      AI Model Output (Not Factual Truth Probability)
                    </div>
                    <div className="flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-slate-200">
                      <span>cos_sim={cand.semantic_similarity.toFixed(3)}</span>
                      <span>
                        NLI(fwd)={cand.nli_result.forward.predicted_label}
                      </span>
                      <span>
                        NLI(rev)={cand.nli_result.reverse.predicted_label}
                      </span>
                      <span>
                        mutual_entail={String(cand.nli_result.mutual_entailment)}
                      </span>
                    </div>
                    <div className="font-mono text-[10px] text-mesh-subtle">
                      Fwd scores: E={formatScore(cand.nli_result.forward.scores.entailment)}{" "}
                      · C={formatScore(cand.nli_result.forward.scores.contradiction)} · N=
                      {formatScore(cand.nli_result.forward.scores.neutral)}
                    </div>
                  </div>

                  {/* Channel 2: Deterministic Structured Evidence */}
                  <div className="rounded border border-mesh-border bg-mesh-surface/70 p-2.5 space-y-1">
                    <div className="text-[10px] font-semibold uppercase tracking-wider text-emerald-300">
                      Deterministic Structured Evidence
                    </div>
                    <div className="font-mono text-[11px] text-slate-300 space-y-0.5">
                      <div>
                        Value: {cand.structured_comparison.outcome} (
                        {cand.structured_comparison.predicate_cardinality})
                      </div>
                      <div>Context: {cand.context_comparison.relationship}</div>
                      <div>Temporal: {cand.temporal_comparison.relationship}</div>
                    </div>
                  </div>

                  {cand.candidate?.primary_source && (
                    <div className="font-mono text-[10px] text-mesh-subtle">
                      Candidate Source: {cand.candidate.primary_source.name} (weight{" "}
                      {cand.candidate.primary_source.trust_weight})
                    </div>
                  )}

                  <p className="text-[11px] leading-relaxed text-mesh-subtle">
                    {cand.explanation}
                  </p>
                </div>
              ))}
            </div>
          )}
        </div>
      ) : (
        <p className="text-xs text-mesh-subtle">
          No analysis persisted for this memory yet. Click{" "}
          <span className="text-cyan-300">Analyze Memory</span> to evaluate it against
          existing claims.
        </p>
      )}
    </div>
  );
}
