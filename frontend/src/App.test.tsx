import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import App from "./App";

if (typeof globalThis.ResizeObserver === "undefined") {
  globalThis.ResizeObserver = class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
}

const MOCK_HEALTH = {
  status: "ok",
  service: "MemoryMesh",
  version: "1.0.0",
  environment: "development",
  phase: "phase-7-release-v1",
  timestamp: "2026-12-04T15:00:00Z",
};

const MOCK_READY = {
  status: "ready",
  service: "MemoryMesh",
  version: "1.0.0",
  environment: "development",
  phase: "phase-7-release-v1",
  timestamp: "2026-12-04T15:00:00Z",
  checks: {
    database: {
      status: "connected",
      dialect: "sqlite",
      latency_ms: 0.45,
      error: null,
    },
  },
};

const MOCK_AI_STATUS_READY = {
  ready: true,
  offline_only: true,
  analysis_config_version: "phase2-v1.0.0",
  max_input_chars: 2000,
  max_candidates: 10,
  semantic_threshold: 0.45,
  inference_concurrency: 2,
  embedding_model: {
    role: "embedding",
    model_id: "sentence-transformers/all-MiniLM-L6-v2",
    revision: "abc12345",
    loaded: true,
    cached_locally: true,
    offline_only: true,
    detail: null,
  },
  nli_model: {
    role: "nli",
    model_id: "cross-encoder/nli-deberta-v3-small",
    revision: "def67890",
    loaded: true,
    cached_locally: true,
    offline_only: true,
    detail: null,
  },
  disclaimer: "NLI scores measure linguistic classification, not factual truth.",
};

const MOCK_SOURCE = {
  id: "11111111-1111-4111-8111-111111111111",
  name: "synthetic-prod-inventory",
  source_type: "system",
  description: "Synthetic production collector",
  trust_weight: 0.92,
  created_at: "2026-12-04T14:00:00Z",
};

const MOCK_MEMORY = {
  id: "22222222-2222-4222-8222-222222222222",
  entity: {
    id: "33333333-3333-4333-8333-333333333333",
    canonical_name: "Server A",
    normalized_name: "server a",
    entity_type: "server",
    created_at: "2026-12-04T14:00:00Z",
  },
  normalized_predicate: "python_version",
  value: "3.10",
  statement: "Server A uses Python 3.10.",
  context: { environment: "production" },
  canonical_context_key: '{"environment":"production"}',
  status: "pending",
  valid_from: "2026-01-01T00:00:00Z",
  valid_to: null,
  recorded_from: "2026-12-04T15:00:00Z",
  recorded_to: null,
  confidence_score: null,
  confidence_method: null,
  version_number: 1,
  version_group_id: "44444444-4444-4444-8444-444444444444",
  created_at: "2026-12-04T15:00:00Z",
  primary_source: MOCK_SOURCE,
  evidence_count: 1,
};

const MOCK_EVIDENCE = {
  id: "55555555-5555-4555-8555-555555555555",
  memory_id: MOCK_MEMORY.id,
  source_id: MOCK_SOURCE.id,
  source: MOCK_SOURCE,
  original_text: "Production inventory confirms Server A runs Python 3.10.",
  source_ref: "inv-2026-01",
  source_event_at: "2026-01-01T00:05:00Z",
  ingested_at: "2026-12-04T15:00:00Z",
  content_hash: "abc123def456",
  metadata: {},
};

const MOCK_ANALYSIS = {
  id: "99999999-9999-4999-8999-999999999999",
  incoming_memory_id: MOCK_MEMORY.id,
  incoming_version_number: 1,
  incoming_content_hash: "hash-inc",
  incoming_status: "pending",
  embedding_model_id: "sentence-transformers/all-MiniLM-L6-v2",
  embedding_model_revision: "abc12345",
  nli_model_id: "cross-encoder/nli-deberta-v3-small",
  nli_model_revision: "def67890",
  analysis_config_version: "phase2-v1.0.0",
  overall_classification: "potential_conflict",
  explanations: ["Single-valued predicate conflict detected."],
  candidate_count: 1,
  duration_ms: 42.5,
  status: "completed",
  error_detail: null,
  created_at: "2026-12-04T15:05:00Z",
  disclaimer:
    "Analysis identifies potential relationships using local ML inference and structured evidence. Memory reconciliation is not yet applied.",
  candidates: [
    {
      id: "88888888-8888-4888-8888-888888888888",
      candidate_memory_id: "12121212-1212-4121-8121-121212121212",
      candidate_version_number: 1,
      candidate_content_hash: "hash-cand",
      rank_order: 1,
      selection_reasons: ["exact_entity_predicate_match", "semantic_similarity"],
      semantic_similarity: 0.912,
      nli_result: {
        forward: {
          premise: "Server A runs Python 3.9.",
          hypothesis: "Server A uses Python 3.10.",
          predicted_label: "contradiction",
          scores: { entailment: 0.01, contradiction: 0.97, neutral: 0.02 },
          raw_logits: { entailment: -2.0, contradiction: 3.1, neutral: -1.5 },
          label_mapping: { "0": "contradiction", "1": "entailment", "2": "neutral" },
          model_id: "cross-encoder/nli-deberta-v3-small",
          model_revision: "def67890",
          latency_ms: 19.2,
          truncated: false,
          truncation_detail: null,
        },
        reverse: {
          premise: "Server A uses Python 3.10.",
          hypothesis: "Server A runs Python 3.9.",
          predicted_label: "contradiction",
          scores: { entailment: 0.02, contradiction: 0.96, neutral: 0.02 },
          raw_logits: { entailment: -1.8, contradiction: 2.9, neutral: -1.4 },
          label_mapping: { "0": "contradiction", "1": "entailment", "2": "neutral" },
          model_id: "cross-encoder/nli-deberta-v3-small",
          model_revision: "def67890",
          latency_ms: 18.9,
          truncated: false,
          truncation_detail: null,
        },
        mutual_entailment: false,
        has_contradiction: true,
        total_latency_ms: 38.1,
      },
      context_comparison: {
        relationship: "same_context",
        shared_matching_keys: ["environment"],
        conflicting_keys: [],
        reason: "Identical context.",
      },
      temporal_comparison: {
        relationship: "overlapping",
        valid_time_overlaps: true,
        is_open_ended_involved: true,
        incoming_starts_after_candidate: false,
        recorded_time_relation: "incoming_recorded_after_candidate",
        reason: "Intervals overlap.",
      },
      structured_comparison: {
        outcome: "unequal_single_valued",
        same_entity: true,
        same_predicate: true,
        predicate_cardinality: "single_valued",
        values_equal: false,
        incoming_value: "3.10",
        candidate_value: "3.9",
        reason: "Values differ.",
      },
      classification: "potential_conflict",
      explanation: "Single-valued predicate conflict in compatible context.",
      candidate: {
        id: "12121212-1212-4121-8121-121212121212",
        entity_name: "Server A",
        entity_type: "server",
        normalized_predicate: "python_version",
        value: "3.9",
        statement: "Server A runs Python 3.9.",
        context: { environment: "production" },
        status: "pending",
        valid_from: "2026-01-01T00:00:00Z",
        valid_to: null,
        recorded_from: "2026-12-04T14:30:00Z",
        primary_source: MOCK_SOURCE,
        original_evidence_text: "Old inventory claimed 3.9.",
      },
    },
  ],
};

const MOCK_DECISION_PREVIEW = {
  id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
  incoming_memory_id: MOCK_MEMORY.id,
  analysis_id: MOCK_ANALYSIS.id,
  policy_version: "reconciliation-v1.0.0",
  decision_type: "replace",
  decision_status: "preview",
  candidate_memory_ids: ["12121212-1212-4121-8121-121212121212"],
  evidence_score: 0.78,
  evidence_method: "weighted_evidence_heuristic_v1",
  evidence_breakdown: {
    score: 0.78,
    method: "weighted_evidence_heuristic_v1",
    policy_version: "reconciliation-v1.0.0",
    primary_source_trust: 0.92,
    distinct_supporting_sources: 1,
    component_scores: {
      source_trust: 0.92,
      independent_support: 0.0,
      evidence_completeness: 1.0,
      context_compatibility: 1.0,
      temporal_specificity: 0.7,
      ai_structured_agreement: 0.9,
      contradiction_penalty: 0.12,
    },
    supporting_evidence: ["Primary trust weight 0.92"],
    conflicting_evidence: ["Supersedes prior version 3.9"],
    missing_information: [],
    uncertainty_notes: ["Supported by single source"],
    truth_disclaimer: "Heuristic evidence score is not a factual truth probability.",
  },
  explanation: "Credible incoming claim supersedes older representation cleanly.",
  reason_codes: ["VALID_TEMPORAL_TRANSITION", "SUFFICIENT_REPLACE_EVIDENCE"],
  proposed_changes: {
    incoming: { from_status: "pending", to_status: "active" },
    candidates: [
      {
        memory_id: "12121212-1212-4121-8121-121212121212",
        action: "close_valid_time_and_preserve_history",
        from_status: "active",
        to_status: "historical",
      },
    ],
    relationships: [{ from: "incoming", to: "candidate_new_version", type: "supersedes" }],
    impact_preview: {
      triggers_impact: true,
      reason: "replace of python_version",
      directly_affected_count: 1,
      transitively_affected_count: 1,
      total_affected_count: 2,
      truncated: false,
      cycle_detected: false,
      affected_summary: [],
    },
  },
  state_fingerprint: "fp-mock-1",
  created_at: "2026-12-04T15:05:00Z",
  applied_at: null,
  applied_result: null,
};

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockConnectedFetch(
  options: {
    emptyInventory?: boolean;
    modelsUnavailable?: boolean;
    analyzeError?: boolean;
    analyzePendingForever?: boolean;
    staleApplyConflict?: boolean;
    temporalNoMatch?: boolean;
    temporalError?: boolean;
    emptyGraph?: boolean;
    graphError?: boolean;
    duplicateDependencyError?: boolean;
    arenaModelsUnavailable?: boolean;
    benchmarkNotFound?: boolean;
  } = {}
) {
  return vi
    .spyOn(globalThis, "fetch")
    .mockImplementation(async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/health")) {
        return jsonResponse(MOCK_HEALTH);
      }
      if (url.endsWith("/api/v1/ready")) {
        return jsonResponse(MOCK_READY);
      }
      if (url.endsWith("/api/v1/benchmarks")) {
        return jsonResponse({
          dataset: {
            dataset_version: "1.0.0",
            dataset_hash: "sha256mock",
            total_cases: 76,
            dev_cases: 18,
            held_out_cases: 58,
            category_counts: { temporal_replacement: 4 },
            domain_counts: { software_infrastructure: 4 },
          },
          cli_command: "python -m scripts.run_benchmarks --split held_out",
          runs: options.benchmarkNotFound ? [] : [{ run_id: "bench-mock-01" }],
          total_runs: options.benchmarkNotFound ? 0 : 1,
        });
      }
      if (url.endsWith("/api/v1/benchmarks/latest")) {
        if (options.benchmarkNotFound) {
          return jsonResponse(
            {
              error: {
                code: "benchmark_not_found",
                message: "No completed benchmark run has been persisted yet.",
              },
            },
            404
          );
        }
        return jsonResponse({
          run_id: "bench-mock-01",
          status: "completed",
          evaluation_split: "held_out",
          seed: 20261206,
          dataset_version: "1.0.0",
          dataset_hash: "abc123def4567890",
          total_dataset_cases: 76,
          dev_cases: 18,
          held_out_cases: 58,
          total_cases: 58,
          category_counts: { temporal_replacement: 4, memory_poisoning_attempt: 5 },
          domain_counts: { software_infrastructure: 58 },
          started_at: "2026-12-05T00:00:00Z",
          completed_at: "2026-12-05T00:01:00Z",
          total_execution_ms: 42000.0,
          cold_start_init_ms: 1850.0,
          model_versions: {
            embedding_model_id: "sentence-transformers/all-MiniLM-L6-v2",
            embedding_model_revision: "abc12345",
            nli_model_id: "cross-encoder/nli-deberta-v3-small",
            nli_model_revision: "def67890",
            analysis_config_version: "phase2-v1.0.0",
            reconciliation_policy_version: "reconciliation-v1.0.0",
            impact_policy_version: "impact-v1.0.0",
          },
          runtime_environment: {
            python_version: "3.12.6",
            platform: "Windows",
            cpu_count: 8,
            offline_only: true,
          },
          baseline_definitions: {
            semantic_only: {
              label: "Baseline A: Semantic",
              description: "MiniLM top-1",
              unsupported_capabilities: ["reconciliation_decision"],
            },
            recency_weighted: {
              label: "Baseline B: Recency",
              description: "score = 0.65 * sim + 0.35 * recency",
              alpha: 0.65,
              dev_alpha_sweep: [{ alpha: 0.65, dev_authoritative_accuracy: 0.56, dev_stale_rate: 0.4 }],
              unsupported_capabilities: ["reconciliation_decision"],
            },
            nli_conflict: {
              label: "Baseline C: NLI",
              description: "DeBERTa entity NLI",
              unsupported_capabilities: ["dependency_impact"],
            },
            memorymesh: {
              label: "MemoryMesh (Full)",
              description: "Full Phase 1-6 pipeline",
              unsupported_capabilities: [],
            },
          },
          methods: {
            semantic_only: {
              method: "semantic_only",
              authoritative_retrieval_accuracy: { numerator: 10, denominator: 40, sample_count: 40, value: 0.25, scope: "auth", applicable: true, higher_is_better: true, note: null },
              stale_memory_retrieval_rate: { numerator: 18, denominator: 24, sample_count: 24, value: 0.75, scope: "stale", applicable: true, higher_is_better: false, note: null },
              conflict_detection: { applicable: false, higher_is_better: true, scope: "cd", sample_count: 0, precision: null, recall: null, f1: null, confusion_matrix: null, note: "N/A" },
              reconciliation_decision_accuracy: { numerator: null, denominator: null, sample_count: 0, value: null, scope: "dec", applicable: false, higher_is_better: true, note: "N/A" },
              temporal_retrieval_accuracy: { numerator: null, denominator: null, sample_count: 0, value: null, scope: "temp", applicable: false, higher_is_better: true, note: "N/A" },
              context_isolation_accuracy: { numerator: 1, denominator: 4, sample_count: 4, value: 0.25, scope: "ctx", applicable: true, higher_is_better: true, note: null },
              dependency_impact: { applicable: false, higher_is_better: true, scope: "imp", sample_count: 0, precision: null, recall: null, f1: null, tp: null, fp: null, fn: null, direct_correctness: null, transitive_correctness: null, note: "N/A" },
              false_acceptance_rate: { numerator: 10, denominator: 10, sample_count: 10, value: 1.0, scope: "far", applicable: true, higher_is_better: false, note: null },
              abstention: { applicable: false, scope: "abs", eligible_count: 0, abstained_count: 0, abstention_rate: null, coverage: null, accuracy_on_answered: null, appropriate_abstention_accuracy: null },
              latency_ms: { cold_start_init_ms: 1850, warm_mean_ms: 12.1, warm_median_ms: 11.4, warm_p95_ms: 19.8, total_execution_ms: 700 },
              per_category: { temporal_replacement: { passed: 0, total: 4, accuracy: 0 }, memory_poisoning_attempt: { passed: 0, total: 5, accuracy: 0 } },
            },
            memorymesh: {
              method: "memorymesh",
              authoritative_retrieval_accuracy: { numerator: 40, denominator: 40, sample_count: 40, value: 1.0, scope: "auth", applicable: true, higher_is_better: true, note: null },
              stale_memory_retrieval_rate: { numerator: 0, denominator: 24, sample_count: 24, value: 0.0, scope: "stale", applicable: true, higher_is_better: false, note: null },
              conflict_detection: { applicable: true, higher_is_better: true, scope: "cd", sample_count: 35, precision: 1.0, recall: 1.0, f1: 1.0, confusion_matrix: { tp: 22, fp: 0, fn: 0, tn: 13 }, note: null },
              reconciliation_decision_accuracy: { numerator: 58, denominator: 58, sample_count: 58, value: 1.0, scope: "dec", applicable: true, higher_is_better: true, note: null },
              temporal_retrieval_accuracy: { numerator: 8, denominator: 8, sample_count: 8, value: 1.0, scope: "temp", applicable: true, higher_is_better: true, note: null },
              context_isolation_accuracy: { numerator: 4, denominator: 4, sample_count: 4, value: 1.0, scope: "ctx", applicable: true, higher_is_better: true, note: null },
              dependency_impact: { applicable: true, higher_is_better: true, scope: "imp", sample_count: 9, precision: 1.0, recall: 1.0, f1: 1.0, tp: 15, fp: 0, fn: 0, direct_correctness: 1.0, transitive_correctness: 1.0, note: null },
              false_acceptance_rate: { numerator: 0, denominator: 15, sample_count: 15, value: 0.0, scope: "far", applicable: true, higher_is_better: false, note: null },
              abstention: { applicable: true, scope: "abs", eligible_count: 58, abstained_count: 5, abstention_rate: 0.0862, coverage: 0.9138, accuracy_on_answered: 1.0, appropriate_abstention_accuracy: 1.0 },
              latency_ms: { cold_start_init_ms: 1850, warm_mean_ms: 210.5, warm_median_ms: 195.0, warm_p95_ms: 350.0, total_execution_ms: 12209 },
              per_category: { temporal_replacement: { passed: 4, total: 4, accuracy: 1.0 }, memory_poisoning_attempt: { passed: 5, total: 5, accuracy: 1.0 } },
            },
          },
          ablations: {
            without_temporal: {
              method: "without_temporal",
              description: "Temporal interval logic disabled",
              authoritative_retrieval_accuracy: { numerator: 32, denominator: 40, sample_count: 40, value: 0.8, scope: "auth", applicable: true, higher_is_better: true, note: null },
              stale_memory_retrieval_rate: { numerator: 4, denominator: 24, sample_count: 24, value: 0.1667, scope: "stale", applicable: true, higher_is_better: false, note: null },
              conflict_detection: { applicable: true, higher_is_better: true, scope: "cd", sample_count: 35, precision: 0.9, recall: 0.85, f1: 0.87, confusion_matrix: { tp: 19, fp: 2, fn: 3, tn: 11 }, note: null },
              reconciliation_decision_accuracy: { numerator: 48, denominator: 58, sample_count: 58, value: 0.8276, scope: "dec", applicable: true, higher_is_better: true, note: null },
              temporal_retrieval_accuracy: { numerator: 4, denominator: 8, sample_count: 8, value: 0.5, scope: "temp", applicable: true, higher_is_better: true, note: null },
              context_isolation_accuracy: { numerator: 4, denominator: 4, sample_count: 4, value: 1.0, scope: "ctx", applicable: true, higher_is_better: true, note: null },
              dependency_impact: { applicable: true, higher_is_better: true, scope: "imp", sample_count: 9, precision: 1.0, recall: 1.0, f1: 1.0, tp: 15, fp: 0, fn: 0, direct_correctness: 1.0, transitive_correctness: 1.0, note: null },
              false_acceptance_rate: { numerator: 0, denominator: 15, sample_count: 15, value: 0.0, scope: "far", applicable: true, higher_is_better: false, note: null },
              abstention: { applicable: true, scope: "abs", eligible_count: 58, abstained_count: 5, abstention_rate: 0.0862, coverage: 0.9138, accuracy_on_answered: 0.85, appropriate_abstention_accuracy: 1.0 },
              latency_ms: { cold_start_init_ms: 1850, warm_mean_ms: 205.0, warm_median_ms: 190.0, warm_p95_ms: 340.0, total_execution_ms: 11890 },
              per_category: {},
            },
          },
          failure_analysis: {
            memorymesh_failed_count: 0,
            taxonomy_counts: {},
            baseline_failure_counts: { semantic_only: 30, memorymesh: 0 },
            memorymesh_failures: [],
          },
          limitations: ["All 76 cases are synthetic."],
        });
      }
      if (url.includes("/api/v1/benchmarks/") && url.includes("/cases")) {
        const failedOnly = url.includes("passed=false");
        return jsonResponse({
          run_id: "bench-mock-01",
          items: [
            {
              case_id: failedOnly ? "HELD-TEMP-01" : "HELD-DUP-01",
              split: "held_out",
              category: failedOnly ? "temporal_replacement" : "semantic_duplicate_paraphrase",
              domain: "software_infrastructure",
              method: failedOnly ? "semantic_only" : "memorymesh",
              passed: !failedOnly,
              expected_decision: "replace",
              observed_decision: failedOnly ? null : "merge",
              expected_authoritative_values: ["PostgreSQL 17"],
              observed_values: failedOnly ? ["PostgreSQL 15"] : ["PostgreSQL 17"],
              expected_impact_entities: null,
              observed_impact_entities: null,
              latency_ms: 12.4,
              explanation: "Comparison trace",
              ground_truth_explanation: "<script>alert('xss')</script> Valid upgrade",
              error: null,
            },
          ],
          total: 1,
          limit: 20,
          offset: 0,
        });
      }
      if (url.endsWith("/api/v1/overview")) {
        return jsonResponse({
          logical_memory_groups: 4,
          stored_version_records: 6,
          current_open_records: 5,
          lifecycle_distribution: {
            active: 2,
            pending: 1,
            historical: 1,
            disputed: 0,
            quarantined: 0,
            needs_review: 1,
          },
          outstanding_review_count: 1,
          total_sources: 2,
          total_entities: 3,
          total_decisions: 2,
          total_impact_reports: 1,
          recent_decisions: [MOCK_DECISION_PREVIEW],
          recent_impact_reports: [],
          recent_audit_events: [
            {
              id: "66666666-6666-4666-8666-666666666666",
              event_type: "memory_ingested",
              memory_id: MOCK_MEMORY.id,
              request_id: "req-1",
              created_at: "2026-12-04T15:00:00Z",
              event_data: { step: "ingest" },
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/scenarios")) {
        return jsonResponse({
          items: [
            {
              scenario_id: "I_dependency_cascade",
              code: "I",
              title: "Dependency Impact Cascade",
              category: "Graph Propagation",
              expected_decision: "replace",
              summary: "Upgrading server Python runtime flags dependent service policies.",
              what_to_watch: "2 direct + 1 transitive dependents transition to needs_review.",
            },
            {
              scenario_id: "B_reject",
              code: "B",
              title: "Unreliable Contradiction (Reject)",
              category: "Provenance Guard",
              expected_decision: "reject",
              summary: "Low-trust rumor contradicts authoritative runtime telemetry.",
              what_to_watch: "Weak source claim is quarantined instead of replacing active truth.",
            },
            {
              scenario_id: "D_merge",
              code: "D",
              title: "Semantic Duplicate & Corroboration",
              category: "Duplicate Merging",
              expected_decision: "merge",
              summary: "Runbook states Python 3.10; inventory confirms Python 3.10.",
              what_to_watch: "Duplicate evidence attaches onto authoritative claim.",
            },
          ],
        });
      }
      if (url.includes("/api/v1/scenarios/D_merge/initialize")) {
        return jsonResponse(
          {
            scenario_id: "D_merge",
            code: "D",
            title: "Semantic Duplicate & Corroboration",
            expected_decision: "merge",
            run_tag: "arenad10",
            synthetic_disclaimer: "[SYNTHETIC ARENA] Isolated Scenario D.",
            pre_upgrade_timestamp: "2026-11-15T00:00:00Z",
            sources: [MOCK_SOURCE],
            baseline_memories: [MOCK_MEMORY],
            dependent_memories: [],
            challenger_claim: {
              entity_name: "ArenaHost-arenad10",
              entity_type: "server",
              predicate: "python_version",
              value: "3.10",
              statement: "[SYNTHETIC ARENA] In production, ArenaHost-arenad10 executes on Python 3.10.",
              context: { environment: "production", arena_run: "arenad10" },
              valid_from: "2026-11-22T00:00:00Z",
              valid_to: null,
              source_id: MOCK_SOURCE.id,
              original_text: "Production inventory re-confirms Python 3.10.",
              source_ref: "arena-arenad10-dup1",
              source_event_at: "2026-11-22T08:00:00Z",
              natural_language_example:
                "ArenaHost-arenad10 executes on Python 3.10 in production.",
            },
          },
          201
        );
      }
      if (url.includes("/api/v1/scenarios/") && url.endsWith("/initialize")) {
        return jsonResponse(
          {
            scenario_id: "I_dependency_cascade",
            code: "I",
            title: "Dependency Impact Cascade",
            expected_decision: "replace",
            run_tag: "arena123",
            synthetic_disclaimer: "[SYNTHETIC ARENA] Isolated demonstration scenario.",
            pre_upgrade_timestamp: "2026-11-15T00:00:00Z",
            sources: [MOCK_SOURCE],
            baseline_memories: [MOCK_MEMORY],
            dependent_memories: [],
            challenger_claim: {
              entity_name: "ArenaHost-arena123",
              entity_type: "server",
              predicate: "python_version",
              value: "3.12",
              statement: "ArenaHost-arena123 now runs Python 3.12 in production.",
              context: { environment: "production" },
              valid_from: "2026-12-01T00:00:00Z",
              valid_to: null,
              source_id: MOCK_SOURCE.id,
              original_text: "Upgrade ticket confirms Python 3.12.",
              source_ref: "chg-arena123",
              source_event_at: "2026-12-01T00:05:00Z",
              natural_language_example:
                "ArenaHost-arena123 runs Python 3.12 in production since 2026-12-01",
            },
          },
          201
        );
      }
      if (url.endsWith("/versions")) {
        return jsonResponse({
          memory_id: MOCK_MEMORY.id,
          version_group_id: MOCK_MEMORY.version_group_id,
          versions: [
            {
              memory: { ...MOCK_MEMORY, status: "historical", valid_to: "2026-12-01T00:00:00Z" },
              evidences: [MOCK_EVIDENCE],
              decision_references: [],
            },
            {
              memory: {
                ...MOCK_MEMORY,
                id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
                version_number: 2,
                status: "active",
                value: "3.12",
              },
              evidences: [MOCK_EVIDENCE],
              decision_references: [MOCK_DECISION_PREVIEW.id],
            },
          ],
          total: 2,
        });
      }
      if (url.endsWith("/api/v1/ai/status")) {
        return jsonResponse(
          options.modelsUnavailable
            ? { ...MOCK_AI_STATUS_READY, ready: false }
            : MOCK_AI_STATUS_READY
        );
      }
      if (url.includes("/api/v1/memories?") || url.endsWith("/api/v1/memories")) {
        if (options.emptyInventory) {
          return jsonResponse({
            items: [],
            total: 0,
            limit: 8,
            offset: 0,
            summary: {
              total_memories: 0,
              pending_memories: 0,
              active_memories: 0,
              total_sources: 0,
              total_entities: 0,
            },
          });
        }
        return jsonResponse({
          items: [MOCK_MEMORY],
          total: 1,
          limit: 8,
          offset: 0,
          summary: {
            total_memories: 1,
            pending_memories: 1,
            active_memories: 0,
            total_sources: 1,
            total_entities: 1,
          },
        });
      }
      if (url.endsWith(`/api/v1/memories/${MOCK_MEMORY.id}/evidence`)) {
        return jsonResponse({
          memory_id: MOCK_MEMORY.id,
          items: [MOCK_EVIDENCE],
          total: 1,
        });
      }
      if (url.endsWith(`/api/v1/memories/${MOCK_MEMORY.id}/analyses`)) {
        return jsonResponse({
          memory_id: MOCK_MEMORY.id,
          items: [],
          total: 0,
          limit: 5,
          offset: 0,
        });
      }
      if (
        url.endsWith(`/api/v1/memories/${MOCK_MEMORY.id}/analyze`) &&
        init?.method === "POST"
      ) {
        if (options.analyzePendingForever) {
          return new Promise(() => {});
        }
        if (options.analyzeError) {
          return jsonResponse(
            {
              error: {
                code: "ai_model_unavailable",
                message: "Local AI models unavailable.",
              },
            },
            503
          );
        }
        return jsonResponse(MOCK_ANALYSIS, 201);
      }
      if (url.includes("/api/v1/decisions?") || url.endsWith("/api/v1/decisions")) {
        return jsonResponse({
          items: [],
          total: 0,
          limit: 5,
          offset: 0,
        });
      }
      if (
        url.endsWith(`/api/v1/memories/${MOCK_MEMORY.id}/reconcile/preview`) &&
        init?.method === "POST"
      ) {
        return jsonResponse(MOCK_DECISION_PREVIEW, 201);
      }
      if (
        url.endsWith(`/api/v1/decisions/${MOCK_DECISION_PREVIEW.id}/apply`) &&
        init?.method === "POST"
      ) {
        if (options.staleApplyConflict) {
          return jsonResponse(
            {
              error: {
                code: "stale_reconciliation_preview",
                message:
                  "Memory state, candidates, source trust, or policy changed after preview creation. Preview marked stale.",
              },
            },
            409
          );
        }
        return jsonResponse({
          idempotent_replay: false,
          decision: {
            ...MOCK_DECISION_PREVIEW,
            decision_status: "applied",
            applied_at: "2026-12-04T15:06:00Z",
            applied_result: { created_version_ids: ["bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"] },
          },
        });
      }
      if (url.includes("/api/v1/entities")) {
        return jsonResponse({
          items: [MOCK_MEMORY.entity],
          total: 1,
          limit: 50,
          offset: 0,
        });
      }
      if (url.includes("/api/v1/memories/temporal") && init?.method === "POST") {
        if (options.temporalError) {
          return jsonResponse(
            { error: { code: "bad_request", message: "Invalid timestamp." } },
            400
          );
        }
        if (options.temporalNoMatch) {
          return jsonResponse({
            outcome_state: "no_matching_memory",
            valid_at: "2026-11-25T00:00:00Z",
            known_at: "2026-12-04T15:10:00Z",
            items: [],
            disputed_items: [],
            conflicts: [],
            total_authoritative: 0,
            total_disputed: 0,
          });
        }
        return jsonResponse({
          outcome_state: "historically_valid_fact",
          valid_at: "2026-11-10T00:00:00Z",
          known_at: "2026-12-04T15:10:00Z",
          items: [
            {
              memory: { ...MOCK_MEMORY, status: "historical", value: "3.10" },
              evidences: [MOCK_EVIDENCE],
              decision_references: [MOCK_DECISION_PREVIEW.id],
            },
          ],
          disputed_items: [],
          conflicts: [],
          total_authoritative: 1,
          total_disputed: 0,
        });
      }
        if (url.includes("/api/v1/graph")) {
          if (options.graphError) {
            return jsonResponse(
              { error: { code: "graph_error", message: "Graph query failed." } },
              500
            );
          }
          if (options.emptyGraph) {
            return jsonResponse({
              nodes: [],
              edges: [],
              node_count: 0,
              edge_count: 0,
              persisted_edge_count: 0,
              derived_edge_count: 0,
              relationship_type_counts: {},
              status_counts: {},
              truncated: false,
            });
          }
          return jsonResponse({
            nodes: [
              {
                id: `memory:${MOCK_MEMORY.version_group_id}`,
                node_type: "memory",
                label: "Server A · python_version: 3.12",
                status: "active",
                entity_id: MOCK_MEMORY.entity.id,
                entity_name: "Server A",
                predicate: "python_version",
                value: "3.12",
                statement: MOCK_MEMORY.statement,
                version_number: 2,
                version_group_id: MOCK_MEMORY.version_group_id,
                source_type: null,
                trust_weight: null,
                decision_type: null,
                memory_id: MOCK_MEMORY.id,
                recorded_from: MOCK_MEMORY.recorded_from,
                recorded_to: null,
                valid_from: MOCK_MEMORY.valid_from,
                valid_to: null,
                metadata: {},
              },
              {
                id: `source:${MOCK_SOURCE.id}`,
                node_type: "source",
                label: "synthetic-prod-inventory (w=0.92)",
                status: null,
                entity_id: null,
                entity_name: null,
                predicate: null,
                value: null,
                statement: MOCK_SOURCE.description,
                version_number: null,
                version_group_id: null,
                source_type: "system",
                trust_weight: 0.92,
                decision_type: null,
                memory_id: null,
                recorded_from: null,
                recorded_to: null,
                valid_from: null,
                valid_to: null,
                metadata: {},
              },
            ],
            edges: [
              {
                id: "derived:sourced_from:1",
                source: `memory:${MOCK_MEMORY.version_group_id}`,
                target: `source:${MOCK_SOURCE.id}`,
                edge_type: "sourced_from",
                edge_origin: "derived",
                relationship_id: null,
                from_memory_id: MOCK_MEMORY.id,
                to_memory_id: null,
                version_pinned: false,
                resolved_via: "evidence_provenance",
                rationale: null,
                metadata: {},
              },
            ],
            node_count: 2,
            edge_count: 1,
            persisted_edge_count: 0,
            derived_edge_count: 1,
            relationship_type_counts: { sourced_from: 1 },
            status_counts: { active: 1 },
            truncated: false,
          });
        }
        if (url.endsWith(`/api/v1/memories/${MOCK_MEMORY.id}/dependencies`)) {
          return jsonResponse({
            memory: MOCK_MEMORY,
            prerequisites: [],
            dependents: [],
            total_prerequisites: 0,
            total_dependents: 0,
          });
        }
        if (url.includes("/api/v1/impact/reports")) {
          return jsonResponse({
            items: [
              {
                id: "cccccccc-cccc-4ccc-8ccc-cccccccccccc",
                reconciliation_decision_id: MOCK_DECISION_PREVIEW.id,
                trigger_memory_group_id: MOCK_MEMORY.version_group_id,
                old_version_id: MOCK_MEMORY.id,
                new_version_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
                trigger_decision_type: "replace",
                trigger_reason: "replace: python_version changed from '3.10' to '3.12'",
                old_value: "3.10",
                new_value: "3.12",
                directly_affected_count: 1,
                transitively_affected_count: 1,
                total_affected_count: 2,
                traversal_max_depth: 8,
                traversal_max_nodes: 200,
                truncated: false,
                cycle_detected: false,
                cycle_paths: [],
                review_status: "open",
                created_at: "2026-12-04T15:06:00Z",
                items: [
                  {
                    id: "dddddddd-dddd-4ddd-8ddd-dddddddddddd",
                    affected_memory_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                    affected_version_group_id: "ffffffff-ffff-4fff-8fff-ffffffffffff",
                    revalidated_memory_id: null,
                    impact_classification: "direct_impact",
                    impact_depth: 1,
                    entity_name: "Deployment Policy Alpha",
                    normalized_predicate: "status",
                    current_value: "approved",
                    previous_status: "active",
                    resulting_status: "needs_review",
                    dependency_path: [
                      {
                        from_memory_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                        to_memory_id: MOCK_MEMORY.id,
                        from_group_id: "ffffffff-ffff-4fff-8fff-ffffffffffff",
                        to_group_id: MOCK_MEMORY.version_group_id,
                        relationship_id: "12345678-1234-4123-8123-123456789012",
                        resolved_via: "version_group",
                        version_pinned: false,
                        rationale: "Policy relies on Python runtime.",
                      },
                    ],
                    impact_reason: "Direct dependency on Server A.python_version",
                    review_recommendation: "Revalidate policy against 3.12.",
                    heuristic_priority_label: "high_direct",
                    review_status: "pending_review",
                    resolution_note: null,
                    resolved_at: null,
                  },
                ],
              },
            ],
            total: 1,
            limit: 25,
            offset: 0,
          });
        }
        if (url.includes("/api/v1/impact/reviews")) {
          return jsonResponse({
            items: [],
            total: 0,
            limit: 50,
            offset: 0,
          });
        }
        if (url.endsWith("/api/v1/dependencies") && init?.method === "POST") {
          if (options.duplicateDependencyError) {
            return jsonResponse(
              {
                error: {
                  code: "duplicate_dependency",
                  message: "Logical dependency already exists.",
                },
              },
              409
            );
          }
          return jsonResponse(
            {
              relationship_id: "12345678-1234-4123-8123-123456789012",
              from_memory_id: MOCK_MEMORY.id,
              to_memory_id: "12121212-1212-4121-8121-121212121212",
              from_version_group_id: MOCK_MEMORY.version_group_id,
              to_version_group_id: MOCK_MEMORY.version_group_id,
              version_pinned: false,
              rationale: "Test link",
              resolved_via: "version_group",
              created_at: "2026-12-04T15:08:00Z",
              metadata: {},
              related_memory: MOCK_MEMORY,
            },
            201
          );
        }
        if (url.includes("/api/v1/sources")) {
        return jsonResponse({
          items: options.emptyInventory ? [] : [MOCK_SOURCE],
          total: options.emptyInventory ? 0 : 1,
          limit: 100,
          offset: 0,
        });
      }
      if (url.includes("/api/v1/audit/events")) {
        return jsonResponse({
          items: options.emptyInventory
            ? []
            : [
                {
                  id: "66666666-6666-4666-8666-666666666666",
                  event_type: "memory_ingested",
                  memory_id: MOCK_MEMORY.id,
                  request_id: "req-1",
                  created_at: "2026-12-04T15:00:00Z",
                  event_data: { step: "ingest" },
                },
              ],
          total: options.emptyInventory ? 0 : 1,
          limit: 6,
          offset: 0,
        });
      }
      if (url.endsWith("/api/v1/memories/ingest") && init?.method === "POST") {
        return jsonResponse(
          {
            ingestion_record_id: "77777777-7777-4777-8777-777777777777",
            idempotency_key: "ui-key-1",
            ingestion_status: "completed",
            idempotent_replay: false,
            memory: MOCK_MEMORY,
            evidence: MOCK_EVIDENCE,
          },
          201
        );
      }
      return jsonResponse({}, 404);
    });
}

function getSidebarButton(label: string) {
  const sidebar = screen.getByRole("complementary", {
    name: "Primary Navigation",
  });
  return within(sidebar).getByRole("button", { name: new RegExp(label, "i") });
}

describe("MemoryMesh Console Shell", () => {
  it("renders MemoryMesh branding, all 7 navigation modules, and loading state", () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(
      () => new Promise(() => {})
    );

    render(<App />);

    expect(screen.getAllByText("MemoryMesh").length).toBeGreaterThan(0);
    expect(screen.getByText("Probing Backend")).toBeInTheDocument();

    const expectedModules = [
      "Overview",
      "Memory Graph",
      "Conflict Arena",
      "Time Machine",
      "Impact Analysis",
      "Benchmarks",
      "Audit Logs",
    ];
    for (const label of expectedModules) {
      expect(getSidebarButton(label)).toBeInTheDocument();
    }
  });

  it("runs Analyze Memory action, shows results and non-reconciliation notice", async () => {
    mockConnectedFetch();
    const user = userEvent.setup();

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Server A")).toBeInTheDocument();
    });

    await user.click(screen.getByText("Server A"));

    await waitFor(() => {
      expect(
        screen.getByText(
          /Analysis identifies potential relationships\. Reconciliation previews do not mutate memory until explicitly applied\./
        )
      ).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Analyze Memory/i }));

    await waitFor(() => {
      expect(screen.getAllByText("potential_conflict").length).toBeGreaterThan(0);
    });
    expect(screen.getByText(/cos_sim=0\.912/)).toBeInTheDocument();
    expect(screen.getByText(/NLI\(fwd\)=contradiction/)).toBeInTheDocument();
    expect(screen.getByText(/Value: unequal_single_valued/)).toBeInTheDocument();
  });

  it("shows loading state during active analysis", async () => {
    mockConnectedFetch({ analyzePendingForever: true });
    const user = userEvent.setup();

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Server A")).toBeInTheDocument();
    });

    await user.click(screen.getByText("Server A"));
    await user.click(screen.getByRole("button", { name: /Analyze Memory/i }));

    expect(screen.getByText("Analyzing...")).toBeInTheDocument();
    expect(
      screen.getByText(/Running local Sentence Transformer retrieval/i)
    ).toBeInTheDocument();
  });

  it("displays analysis error state when backend analysis fails", async () => {
    mockConnectedFetch({ analyzeError: true });
    const user = userEvent.setup();

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Server A")).toBeInTheDocument();
    });

    await user.click(screen.getByText("Server A"));
    await user.click(screen.getByRole("button", { name: /Analyze Memory/i }));

    await waitFor(() => {
      expect(screen.getByText("Local AI models unavailable.")).toBeInTheDocument();
    });
  });

  it("disables Analyze Memory and warns when local AI models are unavailable", async () => {
    mockConnectedFetch({ modelsUnavailable: true });
    const user = userEvent.setup();

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Server A")).toBeInTheDocument();
    });

    await user.click(screen.getByText("Server A"));

    await waitFor(() => {
      expect(screen.getByText("Local AI Models Unavailable")).toBeInTheDocument();
    });
    expect(screen.getByRole("button", { name: /Analyze Memory/i })).toBeDisabled();
  });

  it("displays disconnected state when backend probes fail", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValue(
      new TypeError("Failed to fetch")
    );

    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Disconnected")).toBeInTheDocument();
    });

    expect(
      screen.getByText("Backend Connectivity Unavailable")
    ).toBeInTheDocument();
  });

  it("shows honest missing-benchmark guidance without fabricated defaults when no benchmark has run", async () => {
    mockConnectedFetch({ benchmarkNotFound: true });
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });
    expect(screen.getAllByText(/v1\.0\.0/).length).toBeGreaterThan(0);

    await user.click(getSidebarButton("Benchmarks"));
    expect(
      await screen.findByText(
        "No Completed Benchmark Artifact Found",
        {},
        { timeout: 5000 }
      )
    ).toBeInTheDocument();
    expect(
      screen.getByText(/python -m scripts\.run_benchmarks --split held_out/i)
    ).toBeInTheDocument();
  });

  it("renders Phase 6 Benchmark Laboratory metrics, confusion matrix, ablations, failure filtering, and safe XSS text", async () => {
    mockConnectedFetch();
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Benchmarks"));
    expect(
      await screen.findByText(
        "Empirical Benchmark Laboratory",
        {},
        { timeout: 5000 }
      )
    ).toBeInTheDocument();
    expect(screen.getByText(/58 cases \(held_out\)/i)).toBeInTheDocument();
    expect(screen.getByText("Quality & Safety Capabilities")).toBeInTheDocument();
    expect(
      screen.getByText("Conflict Detection Confusion Matrices")
    ).toBeInTheDocument();
    expect(
      screen.getByText("Controlled Component Ablation Study")
    ).toBeInTheDocument();
    expect(screen.getByText("without_temporal")).toBeInTheDocument();

    // XSS-like text rendered strictly as text node without script execution
    expect(
      await screen.findByText(/<script>alert\('xss'\)<\/script> Valid upgrade/i)
    ).toBeInTheDocument();

    // Filter per-case explorer to Failed Only
    await user.selectOptions(
      screen.getByLabelText("Filter cases by status"),
      "false"
    );
    await waitFor(() => {
      expect(screen.getByText("HELD-TEMP-01")).toBeInTheDocument();
    });
  });

  it("previews and applies a reconciliation decision cleanly", async () => {
    mockConnectedFetch();
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Server A")).toBeInTheDocument();
    });

    await user.click(screen.getByText("Server A"));
    await user.click(screen.getByRole("button", { name: /Analyze Memory/i }));

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Preview Decision/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Preview Decision/i }));

    await waitFor(() => {
      expect(screen.getByText(/Reconciliation Decision \(preview\)/i)).toBeInTheDocument();
    });
    expect(
      screen.getAllByText(
        /Credible incoming claim supersedes older representation cleanly\./i
      ).length
    ).toBeGreaterThan(0);
    expect(screen.getByText("0.780")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Apply Decision/i }));

    await waitFor(() => {
      expect(
        screen.getByText(/Applied REPLACE reconciliation decision cleanly\./i)
      ).toBeInTheDocument();
    });
  });

  it("shows stale preview recovery guidance when Apply Decision returns HTTP 409", async () => {
    mockConnectedFetch({ staleApplyConflict: true });
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Server A")).toBeInTheDocument();
    });

    await user.click(screen.getByText("Server A"));
    await user.click(screen.getByRole("button", { name: /Analyze Memory/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Preview Decision/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Preview Decision/i }));
    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Apply Decision/i })).toBeInTheDocument();
    });

    await user.click(screen.getByRole("button", { name: /Apply Decision/i }));

    await waitFor(() => {
      expect(
        screen.getByText("Stale Analysis or Decision Preview (HTTP 409)")
      ).toBeInTheDocument();
    });
    expect(
      screen.getByText(/Memory state, candidates, source trust, or policy changed/i)
    ).toBeInTheDocument();
  });

  it("navigates to Time Machine and retrieves bitemporal historical state", async () => {
    mockConnectedFetch();
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Time Machine"));

    expect(await screen.findByText("Bitemporal Memory Time Machine")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /Retrieve Historical State/i })
    );

    await waitFor(() => {
      expect(screen.getByText("historically_valid_fact")).toBeInTheDocument();
    });
    expect(
      screen.getByText("Production inventory confirms Server A runs Python 3.10.")
    ).toBeInTheDocument();
  });

  it("displays empty Time Machine state when no authoritative facts match", async () => {
    mockConnectedFetch({ temporalNoMatch: true });
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Time Machine"));
    expect(await screen.findByText("Bitemporal Memory Time Machine")).toBeInTheDocument();
    await user.click(
      screen.getByRole("button", { name: /Retrieve Historical State/i })
    );

    await waitFor(() => {
      expect(screen.getByText("no_matching_memory")).toBeInTheDocument();
    });
    expect(
      screen.getByText(/No authoritative or disputed memory matched \(no_matching_memory\)\./i)
    ).toBeInTheDocument();
  });

  it("navigates to Memory Graph, renders persisted nodes, and handles node selection", async () => {
    mockConnectedFetch();
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Memory Graph"));
    expect(
      await screen.findByText("Dynamic Knowledge Graph", {}, { timeout: 4000 })
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByTestId("knowledge-graph-canvas")).toBeInTheDocument();
    });
    expect(screen.getByText("Server A · python_version: 3.12")).toBeInTheDocument();

    fireEvent.click(screen.getByText("Server A · python_version: 3.12"));
    await waitFor(() => {
      expect(screen.getByText(/Preserved Evidence \(1\)/i)).toBeInTheDocument();
    });
  });

  it("shows empty and error states on Memory Graph page", async () => {
    mockConnectedFetch({ emptyGraph: true });
    const user = userEvent.setup();
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Memory Graph"));
    await waitFor(() => {
      expect(
        screen.getByText("No graph nodes match current filters.")
      ).toBeInTheDocument();
    });

    vi.restoreAllMocks();
    mockConnectedFetch({ graphError: true });
    await user.click(screen.getByRole("button", { name: /Refresh Graph/i }));
    await waitFor(() => {
      expect(screen.getByText("Graph query failed.")).toBeInTheDocument();
    });
  });

  it("navigates to Impact Analysis, displays reports and dependency paths, and guards self-dependency", async () => {
    mockConnectedFetch({ duplicateDependencyError: true });
    const user = userEvent.setup();
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Impact Analysis"));
    expect(
      await screen.findByText(
        "Dependency Impact Analysis & Revalidation",
        {},
        { timeout: 5000 }
      )
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(
        screen.getAllByText(/replace: python_version changed from '3\.10' to '3\.12'/i).length
      ).toBeGreaterThan(0);
    });
    expect(screen.getByText(/Deployment Policy Alpha\.status/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Direct: 1/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Transitive: 1/).length).toBeGreaterThan(0);

    // Select identical dependent & prerequisite memory -> self-dependency safeguard triggers
    const [depSelect, preSelect] = screen.getAllByRole("combobox", {
      name: /Memory/i,
    });
    await user.selectOptions(depSelect, MOCK_MEMORY.id);
    await user.selectOptions(preSelect, MOCK_MEMORY.id);
    expect(
      screen.getByText(/Self-dependency rejected: dependent A and prerequisite B/i)
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Create Dependency/i })
    ).toBeDisabled();
  });

  it("displays Overview logical vs stored version telemetry and lifecycle distribution", async () => {
    mockConnectedFetch();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Logical Memory Facts")).toBeInTheDocument();
    });
    expect(screen.getByText("Stored Version Records")).toBeInTheDocument();
    expect(screen.getByText(/Open Record Lifecycle Distribution/i)).toBeInTheDocument();
  });

  it("executes full Conflict Arena scenario pipeline: initialize -> analyze -> preview -> apply", async () => {
    mockConnectedFetch();
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Conflict Arena"));
    expect(
      await screen.findByRole(
        "button",
        { name: /Initialize Isolated Scenario/i },
        { timeout: 5000 }
      )
    ).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /Initialize Isolated Scenario/i })
    );

    await waitFor(() => {
      expect(screen.getByText("[SYNTHETIC ARENA]")).toBeInTheDocument();
    });

    await user.click(
      screen.getByRole("button", { name: /Ingest, Analyze & Preview/i })
    );

    await waitFor(() => {
      expect(screen.getByText("Matched Expected")).toBeInTheDocument();
    });
    expect(screen.getByText("Valid-Time Upgrade Transition")).toBeInTheDocument();
    expect(screen.getByText(/Heuristic Score: 0\.78/i)).toBeInTheDocument();

    await user.click(
      screen.getByRole("button", { name: /Apply Reconciliation Decision/i })
    );

    await waitFor(() => {
      expect(screen.getByText("Decision Applied")).toBeInTheDocument();
    });
  });

  it("handles HTTP 409 stale preview recovery, custom form validation, and bounded parser warning in Conflict Arena", async () => {
    mockConnectedFetch({ staleApplyConflict: true });
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Conflict Arena"));
    await user.click(
      await screen.findByRole(
        "button",
        { name: /Custom Claim/i },
        { timeout: 5000 }
      )
    );

    // 1. Validate empty submission guard
    await user.click(
      screen.getByRole("button", { name: /Ingest, Analyze & Preview/i })
    );
    expect(
      screen.getByText(/Entity name, predicate, statement, and provenance source are all required/i)
    ).toBeInTheDocument();

    // 2. Bounded parser disclaimer + deterministic extraction
    await user.click(
      screen.getByRole("button", { name: /Assisted Domain Sentence Parser/i })
    );
    expect(
      screen.getByText(/Bounded pattern parser \(NOT an LLM\)/i)
    ).toBeInTheDocument();

    const textarea = screen.getByPlaceholderText(/Server X runs Python 3\.12/i);
    await user.type(textarea, "Server Z runs Python 3.12 in production since 2026-02-01");
    await user.click(
      screen.getByRole("button", { name: /Extract Structured Draft/i })
    );
    expect(screen.getByLabelText("Entity Name")).toHaveValue("Server Z");

    // 3. Invalid JSON context guard
    const ctxArea = screen.getByLabelText("Context JSON");
    await user.clear(ctxArea);
    await user.type(ctxArea, "{{not-valid-json");
    await user.click(
      screen.getByRole("button", { name: /Ingest, Analyze & Preview/i })
    );
    expect(
      screen.getByText(/Context field contains invalid JSON syntax\./i)
    ).toBeInTheDocument();

    // 4. Fix context & trigger 409 stale recovery
    await user.clear(ctxArea);
    fireEvent.change(ctxArea, { target: { value: '{"environment": "production"}' } });
    await user.click(
      screen.getByRole("button", { name: /Ingest, Analyze & Preview/i })
    );
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /Apply Reconciliation Decision/i })
      ).toBeInTheDocument();
    });
    await user.click(
      screen.getByRole("button", { name: /Apply Reconciliation Decision/i })
    );
    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /Re-analyze & Refresh Preview/i })
      ).toBeInTheDocument();
    });
  });

  it("displays model unavailable error cleanly during Conflict Arena analysis", async () => {
    mockConnectedFetch({ analyzeError: true });
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });
    await user.click(getSidebarButton("Conflict Arena"));
    await user.click(
      await screen.findByRole("button", { name: /Initialize Isolated Scenario/i })
    );
    await waitFor(() => {
      expect(screen.getByText("[SYNTHETIC ARENA]")).toBeInTheDocument();
    });
    await user.click(
      screen.getByRole("button", { name: /Ingest, Analyze & Preview/i })
    );

    await waitFor(() => {
      expect(
        screen.getByText(/Local AI models unavailable:/i)
      ).toBeInTheDocument();
    });
  });

  it("navigates to Audit Logs, filters events, and inspects JSON payload", async () => {
    mockConnectedFetch();
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });
    await user.click(getSidebarButton("Audit Logs"));
    expect(
      await screen.findByText(
        "Application Audit Trail Explorer",
        {},
        { timeout: 5000 }
      )
    ).toBeInTheDocument();
    expect(
      screen.getByText(/application-level append-only SQLite records/i)
    ).toBeInTheDocument();

    await waitFor(() => {
      expect(screen.getByRole("button", { name: /Inspect Payload/i })).toBeInTheDocument();
    });
    expect(screen.getAllByText("memory_ingested").length).toBeGreaterThanOrEqual(2);

    await user.click(screen.getByRole("button", { name: /Inspect Payload/i }));
    expect(screen.getByText(/"step": "ingest"/)).toBeInTheDocument();

    await user.selectOptions(
      screen.getByLabelText("Filter by Event Type"),
      "reconciliation_applied"
    );
    await user.click(screen.getByRole("button", { name: /^Filter$/i }));
    await waitFor(() => {
      expect(globalThis.fetch).toHaveBeenCalledWith(
        expect.stringContaining("event_type=reconciliation_applied"),
        expect.anything()
      );
    });
  });

  it("supports Time Machine version lineage timeline and dual known_at snapshot comparison", async () => {
    mockConnectedFetch();
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });
    await user.click(getSidebarButton("Time Machine"));
    expect(
      await screen.findByText(
        "Bitemporal Memory Time Machine",
        {},
        { timeout: 5000 }
      )
    ).toBeInTheDocument();

    // Dual known_at comparison
    await user.click(
      screen.getByLabelText(/Compare two known_at snapshots/i)
    );
    await user.click(
      screen.getByRole("button", { name: /Compare Historical Snapshots/i })
    );

    await waitFor(() => {
      expect(screen.getByText("Snapshot A (Earlier Known At)")).toBeInTheDocument();
      expect(screen.getByText("Snapshot B (Later Known At)")).toBeInTheDocument();
    });

    // Version lineage inspection
    const lineageButtons = screen.getAllByRole("button", {
      name: /Version Lineage/i,
    });
    await user.click(lineageButtons[0]);
    await waitFor(() => {
      expect(
        screen.getByText(/Chronological Version Lineage \(2 versions\)/i)
      ).toBeInTheDocument();
    });
  });

  it("preserves Scenario D python_version '3.10' as a string and numeric predicates as numbers in Conflict Arena", async () => {
    const fetchSpy = mockConnectedFetch();
    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Conflict Arena"));
    const scenarioSelect = await screen.findByLabelText(
      "Select Conflict Scenario",
      {},
      { timeout: 5000 }
    );
    await user.selectOptions(scenarioSelect, "D_merge");
    await user.click(
      screen.getByRole("button", { name: /Initialize Isolated Scenario/i })
    );

    await waitFor(() => {
      expect(screen.getByLabelText("Claim Value")).toHaveValue("3.10");
    });

    await user.click(
      screen.getByRole("button", { name: /Ingest, Analyze & Preview/i })
    );

    await waitFor(() => {
      expect(
        screen.getByRole("button", { name: /Apply Reconciliation Decision/i })
      ).toBeInTheDocument();
    });

    const ingestCalls = fetchSpy.mock.calls.filter(
      ([u, opts]) =>
        String(u).endsWith("/api/v1/memories/ingest") &&
        (opts as RequestInit | undefined)?.method === "POST"
    );
    expect(ingestCalls.length).toBeGreaterThanOrEqual(1);
    const scenarioDBody = JSON.parse(String((ingestCalls[0][1] as RequestInit).body)) as {
      predicate: string;
      value: unknown;
    };
    expect(scenarioDBody.predicate).toBe("python_version");
    expect(scenarioDBody.value).toBe("3.10");
    expect(typeof scenarioDBody.value).toBe("string");

    // Verify numeric predicate continues to serialize as a JSON number
    await user.click(screen.getByRole("button", { name: /Custom Claim/i }));
    const predInput = screen.getByLabelText("Predicate");
    const valInput = screen.getByLabelText("Claim Value");
    await user.clear(predInput);
    await user.type(predInput, "memory_limit_gb");
    await user.clear(valInput);
    await user.type(valInput, "16.5");
    await user.click(
      screen.getByRole("button", { name: /Ingest, Analyze & Preview/i })
    );

    await waitFor(() => {
      const calls = fetchSpy.mock.calls.filter(
        ([u, opts]) =>
          String(u).endsWith("/api/v1/memories/ingest") &&
          (opts as RequestInit | undefined)?.method === "POST"
      );
      expect(calls.length).toBeGreaterThanOrEqual(2);
    });

    const allIngestCalls = fetchSpy.mock.calls.filter(
      ([u, opts]) =>
        String(u).endsWith("/api/v1/memories/ingest") &&
        (opts as RequestInit | undefined)?.method === "POST"
    );
    const numericBody = JSON.parse(
      String((allIngestCalls[allIngestCalls.length - 1][1] as RequestInit).body)
    ) as { predicate: string; value: unknown };
    expect(numericBody.predicate).toBe("memory_limit_gb");
    expect(numericBody.value).toBe(16.5);
    expect(typeof numericBody.value).toBe("number");
  });

  it("synchronizes Memory Graph inspector on entity/historical/source filter changes and shows complete structured JSON values", async () => {
    const nestedConfig = {
      runtime: "python3.12",
      limits: { memory_mb: 2048, workers: 4 },
    };
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/health")) return jsonResponse(MOCK_HEALTH);
      if (url.endsWith("/api/v1/ready")) return jsonResponse(MOCK_READY);
      if (url.endsWith("/api/v1/ai/status")) return jsonResponse(MOCK_AI_STATUS_READY);
      if (url.endsWith("/api/v1/overview")) {
        return jsonResponse({
          logical_memory_groups: 1,
          stored_version_records: 2,
          current_open_records: 1,
          lifecycle_distribution: {
            active: 1,
            pending: 0,
            historical: 0,
            disputed: 0,
            quarantined: 0,
            needs_review: 0,
          },
          outstanding_review_count: 0,
          total_sources: 1,
          total_entities: 1,
          total_decisions: 1,
          total_impact_reports: 0,
          recent_decisions: [],
          recent_impact_reports: [],
          recent_audit_events: [],
        });
      }
      if (url.includes("/api/v1/memories?")) {
        return jsonResponse({
          items: [
            {
              ...MOCK_MEMORY,
              value: nestedConfig,
              status: "active",
              version_number: 2,
            },
          ],
          total: 1,
          limit: 8,
          offset: 0,
          summary: {
            total_memories: 2,
            pending_memories: 0,
            active_memories: 1,
            total_sources: 1,
            total_entities: 1,
            logical_facts: 1,
            current_recorded_versions: 1,
            historical_memories: 0,
            outstanding_reviews: 0,
          },
        });
      }
      if (url.includes("/api/v1/sources")) return jsonResponse({ items: [MOCK_SOURCE], total: 1, limit: 100, offset: 0 });
      if (url.includes("/api/v1/audit/events")) return jsonResponse({ items: [], total: 0, limit: 6, offset: 0 });
      if (url.includes("/api/v1/entities")) {
        return jsonResponse({
          items: [
            MOCK_MEMORY.entity,
            {
              id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
              canonical_name: "Server B",
              normalized_name: "server b",
              entity_type: "server",
              created_at: "2026-12-04T14:00:00Z",
            },
          ],
          total: 2,
          limit: 100,
          offset: 0,
        });
      }
      if (url.includes(`/api/v1/memories/${MOCK_MEMORY.id}/evidence`)) {
        return jsonResponse({ memory_id: MOCK_MEMORY.id, items: [MOCK_EVIDENCE], total: 1 });
      }
      if (url.includes(`/api/v1/memories/${MOCK_MEMORY.id}/analyses`)) {
        return jsonResponse({ memory_id: MOCK_MEMORY.id, items: [], total: 0, limit: 20, offset: 0 });
      }
      if (url.includes(`/api/v1/memories/${MOCK_MEMORY.id}/decisions`)) {
        return jsonResponse({ items: [], total: 0, limit: 20, offset: 0 });
      }
      if (url.includes(`/api/v1/memories/${MOCK_MEMORY.id}/dependencies`)) {
        return jsonResponse({
          memory: MOCK_MEMORY,
          prerequisites: [],
          dependents: [],
          total_prerequisites: 0,
          total_dependents: 0,
        });
      }
      if (url.includes("/api/v1/graph")) {
        if (url.includes("entity_id=eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee")) {
          return jsonResponse({
            nodes: [
              {
                id: "memory:other-group",
                node_type: "memory",
                label: "Server B · status: healthy",
                status: "active",
                entity_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
                entity_name: "Server B",
                predicate: "status",
                value: "healthy",
                statement: "Server B is healthy.",
                version_number: 1,
                version_group_id: "other-group",
                source_type: null,
                trust_weight: null,
                decision_type: null,
                memory_id: "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb",
                recorded_from: "2026-12-04T15:00:00Z",
                recorded_to: null,
                valid_from: "2026-01-01T00:00:00Z",
                valid_to: null,
                metadata: {},
              },
            ],
            edges: [],
            node_count: 1,
            edge_count: 0,
            persisted_edge_count: 0,
            derived_edge_count: 0,
            relationship_type_counts: {},
            status_counts: { active: 1 },
            truncated: false,
          });
        }
        return jsonResponse({
          nodes: [
            {
              id: `memory:${MOCK_MEMORY.version_group_id}`,
              node_type: "memory",
              label: "Server A · runtime_profile: {...}",
              status: "active",
              entity_id: MOCK_MEMORY.entity.id,
              entity_name: "Server A",
              predicate: "runtime_profile",
              value: nestedConfig,
              statement: "Server A uses structured runtime profile.",
              version_number: 2,
              version_group_id: MOCK_MEMORY.version_group_id,
              source_type: null,
              trust_weight: null,
              decision_type: null,
              memory_id: MOCK_MEMORY.id,
              recorded_from: "2026-12-04T15:00:00Z",
              recorded_to: null,
              valid_from: "2026-01-01T00:00:00Z",
              valid_to: null,
              metadata: { canonical_context_key: '{"environment":"production"}' },
            },
          ],
          edges: [],
          node_count: 1,
          edge_count: 0,
          persisted_edge_count: 0,
          derived_edge_count: 0,
          relationship_type_counts: {},
          status_counts: { active: 1 },
          truncated: false,
        });
      }
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    // Outdated "scheduled for Phase 6" must not appear; consistent v1.0.0 labeling must appear
    expect(screen.queryByText(/scheduled for Phase 6/i)).not.toBeInTheDocument();
    expect(screen.getByText(/v1\.0\.0 · Phase 6/i)).toBeInTheDocument();

    // Task 2: Overview inspector shows full nested JSON value + Current Recorded Version badge
    await user.click(await screen.findByText("Server A"));
    expect(await screen.findByText(/Current Recorded Version/i)).toBeInTheDocument();
    expect(screen.getByText(/"memory_mb": 2048/)).toBeInTheDocument();

    // Task 1: Navigate to Memory Graph, select node, then change entity filter -> inspector clears/syncs
    await user.click(getSidebarButton("Memory Graph"));
    expect(await screen.findByText("Server A · runtime_profile: {...}")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Server A · runtime_profile: {...}"));
    expect(await screen.findByText("Server A uses structured runtime profile.")).toBeInTheDocument();
    expect(screen.getByText(/"workers": 4/)).toBeInTheDocument();

    await user.selectOptions(
      screen.getByLabelText("Entity"),
      "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee"
    );
    await waitFor(() => {
      expect(screen.getByText("Server B · status: healthy")).toBeInTheDocument();
    });
    expect(
      screen.queryByText("Server A uses structured runtime profile.")
    ).not.toBeInTheDocument();

    // Toggle historical & source checkboxes independently and verify query params
    await user.click(screen.getByLabelText(/Include historical versions/i));
    await user.click(screen.getByLabelText(/Include source nodes/i));
    await waitFor(() => {
      const graphCalls = fetchSpy.mock.calls
        .map(([u]) => String(u))
        .filter((u) => u.includes("/api/v1/graph?"));
      expect(
        graphCalls.some(
          (u) => u.includes("include_historical=true") && u.includes("include_sources=false")
        )
      ).toBe(true);
    });
  });

  it("updates Impact Analysis graph node status and counters after review resolution while preserving snapshot", async () => {
    let resolved = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = typeof input === "string" ? input : input.toString();
      if (url.endsWith("/api/v1/health")) return jsonResponse(MOCK_HEALTH);
      if (url.endsWith("/api/v1/ready")) return jsonResponse(MOCK_READY);
      if (url.endsWith("/api/v1/ai/status")) return jsonResponse(MOCK_AI_STATUS_READY);
      if (url.endsWith("/api/v1/overview")) {
        return jsonResponse({
          logical_memory_groups: 2,
          stored_version_records: 2,
          current_open_records: 2,
          lifecycle_distribution: {
            active: resolved ? 2 : 1,
            pending: 0,
            historical: 0,
            disputed: 0,
            quarantined: 0,
            needs_review: resolved ? 0 : 1,
          },
          outstanding_review_count: resolved ? 0 : 1,
          total_sources: 1,
          total_entities: 2,
          total_decisions: 1,
          total_impact_reports: 1,
          recent_decisions: [],
          recent_impact_reports: [],
          recent_audit_events: [],
        });
      }
      if (url.includes("/api/v1/memories?")) {
        return jsonResponse({
          items: [],
          total: 0,
          limit: 100,
          offset: 0,
          summary: {
            total_memories: 0,
            pending_memories: 0,
            active_memories: 0,
            total_sources: 1,
            total_entities: 2,
          },
        });
      }
      if (url.includes("/api/v1/sources")) return jsonResponse({ items: [MOCK_SOURCE], total: 1, limit: 100, offset: 0 });
      if (url.includes("/api/v1/audit/events")) return jsonResponse({ items: [], total: 0, limit: 6, offset: 0 });
      if (url.includes("/api/v1/impact/reports")) {
        return jsonResponse({
          items: [
            {
              id: "77777777-7777-4777-8777-777777777777",
              reconciliation_decision_id: "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa",
              trigger_memory_group_id: MOCK_MEMORY.version_group_id,
              old_version_id: null,
              new_version_id: MOCK_MEMORY.id,
              trigger_decision_type: "replace",
              trigger_reason: "replace: python_version changed from '3.10' to '3.12'",
              old_value: "3.10",
              new_value: "3.12",
              directly_affected_count: 1,
              transitively_affected_count: 0,
              total_affected_count: 1,
              traversal_max_depth: 8,
              traversal_max_nodes: 200,
              truncated: false,
              cycle_detected: false,
              cycle_paths: [],
              review_status: resolved ? "resolved" : "open",
              created_at: "2026-12-04T15:06:00Z",
              items: [
                {
                  id: "item-impact-1",
                  affected_memory_id: "66666666-6666-4666-8666-666666666666",
                  affected_version_group_id: "77777777-7777-4777-8777-777777777778",
                  revalidated_memory_id: resolved ? "66666666-6666-4666-8666-666666666667" : null,
                  impact_classification: "direct_impact",
                  impact_depth: 1,
                  entity_name: "Policy Alpha",
                  normalized_predicate: "status",
                  current_value: "approved",
                  previous_status: "active",
                  resulting_status: "needs_review",
                  current_memory_status: resolved ? "active" : "needs_review",
                  dependency_path: [
                    {
                      from_memory_id: "66666666-6666-4666-8666-666666666666",
                      to_memory_id: MOCK_MEMORY.id,
                      from_group_id: "77777777-7777-4777-8777-777777777778",
                      to_group_id: MOCK_MEMORY.version_group_id,
                      relationship_id: "rel-1",
                      resolved_via: "version_group",
                      version_pinned: false,
                      rationale: "Depends on Python version",
                    },
                  ],
                  impact_reason: "Direct dependent flagged.",
                  review_recommendation: "Confirm compatibility.",
                  heuristic_priority_label: "high_direct",
                  review_status: resolved ? "confirmed_by_human_review" : "pending_review",
                  resolution_note: resolved ? "Confirmed compatible with 3.12." : null,
                  resolved_at: resolved ? "2026-12-04T15:10:00Z" : null,
                },
              ],
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        });
      }
      if (url.includes("/api/v1/impact/reviews/") && url.endsWith("/resolve") && init?.method === "POST") {
        resolved = true;
        return jsonResponse({
          report_item_id: "item-impact-1",
          previous_memory_id: "66666666-6666-4666-8666-666666666666",
          resulting_memory: { ...MOCK_MEMORY, id: "66666666-6666-4666-8666-666666666667", status: "active" },
          review_status: "confirmed_by_human_review",
          report_review_status: "resolved",
          audit_event_id: "aud-resolve-1",
        });
      }
      if (url.includes("/api/v1/impact/reviews")) {
        return jsonResponse({
          items: resolved
            ? []
            : [
                {
                  report_id: "77777777-7777-4777-8777-777777777777",
                  report_created_at: "2026-12-04T15:06:00Z",
                  trigger_decision_id: null,
                  trigger_decision_type: "replace",
                  trigger_reason: "replace: python_version changed",
                  trigger_old_value: "3.10",
                  trigger_new_value: "3.12",
                  item: {
                    id: "item-impact-1",
                    affected_memory_id: "66666666-6666-4666-8666-666666666666",
                    affected_version_group_id: "77777777-7777-4777-8777-777777777778",
                    revalidated_memory_id: null,
                    impact_classification: "direct_impact",
                    impact_depth: 1,
                    entity_name: "Policy Alpha",
                    normalized_predicate: "status",
                    current_value: "approved",
                    previous_status: "active",
                    resulting_status: "needs_review",
                    current_memory_status: "needs_review",
                    dependency_path: [],
                    impact_reason: "Direct dependent flagged.",
                    review_recommendation: "Confirm compatibility.",
                    heuristic_priority_label: "high_direct",
                    review_status: "pending_review",
                    resolution_note: null,
                    resolved_at: null,
                  },
                  current_memory: {
                    ...MOCK_MEMORY,
                    id: "66666666-6666-4666-8666-666666666666",
                    status: "needs_review",
                  },
                },
              ],
          total: resolved ? 0 : 1,
          limit: 50,
          offset: 0,
        });
      }
      if (url.includes("/evidence")) {
        return jsonResponse({ memory_id: "66666666-6666-4666-8666-666666666666", items: [MOCK_EVIDENCE], total: 1 });
      }
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<App />);
    await waitFor(() => {
      expect(screen.getByText("Connected")).toBeInTheDocument();
    });

    await user.click(getSidebarButton("Impact Analysis"));
    expect(await screen.findByText(/Outstanding Memory Reviews \(1\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Snapshot: active → needs_review/i)).toBeInTheDocument();
    expect(screen.getByText(/Current: needs_review \(pending_review\)/i)).toBeInTheDocument();

    // Resolve via audited human review
    await user.selectOptions(
      screen.getByLabelText(/Resolution Mode/i),
      "confirmed_still_valid"
    );
    await user.click(screen.getByLabelText(/Confirm audited human review/i));
    await user.type(
      screen.getByLabelText(/Revalidation Rationale/i),
      "Confirmed compatible with 3.12."
    );
    await user.click(screen.getByRole("button", { name: /Resolve Review/i }));

    await waitFor(() => {
      expect(screen.getByText(/Outstanding Memory Reviews \(0\)/i)).toBeInTheDocument();
    });
    expect(screen.getByText(/Snapshot: active → needs_review/i)).toBeInTheDocument();
    expect(
      screen.getByText(/Current: active \(confirmed_by_human_review\)/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/Report status: resolved/i)).toBeInTheDocument();
  });
});
