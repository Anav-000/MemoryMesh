export type MemoryStatus =
  | "pending"
  | "active"
  | "historical"
  | "disputed"
  | "quarantined"
  | "needs_review";

export type SourceType =
  | "human"
  | "document"
  | "telemetry"
  | "agent"
  | "api"
  | "manual"
  | "system"
  | "synthetic_demo";

export interface SourceItem {
  id: string;
  name: string;
  source_type: SourceType;
  description: string | null;
  trust_weight: number;
  created_at: string;
}

export interface SourceListResponse {
  items: SourceItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface SourceCreatePayload {
  name: string;
  source_type: SourceType;
  description?: string | null;
  trust_weight: number;
}

export interface EntityItem {
  id: string;
  canonical_name: string;
  normalized_name: string;
  entity_type: string;
  created_at: string;
}

export interface MemoryFactItem {
  id: string;
  entity: EntityItem;
  normalized_predicate: string;
  value: unknown;
  statement: string;
  context: Record<string, unknown>;
  canonical_context_key: string;
  status: MemoryStatus;
  valid_from: string;
  valid_to: string | null;
  recorded_from: string;
  recorded_to: string | null;
  confidence_score: number | null;
  confidence_method: string | null;
  version_number: number;
  version_group_id: string;
  created_at: string;
  primary_source: SourceItem | null;
  evidence_count: number;
}

export interface MemoryStatusSummary {
  total_memories: number;
  pending_memories: number;
  active_memories: number;
  total_sources: number;
  total_entities: number;
  logical_facts?: number;
  current_recorded_versions?: number;
  historical_memories?: number;
  outstanding_reviews?: number;
}

export interface MemoryListResponse {
  items: MemoryFactItem[];
  total: number;
  limit: number;
  offset: number;
  summary: MemoryStatusSummary;
}

export interface EvidenceItem {
  id: string;
  memory_id: string;
  source_id: string;
  source: SourceItem;
  original_text: string;
  source_ref: string | null;
  source_event_at: string | null;
  ingested_at: string;
  content_hash: string;
  metadata: Record<string, unknown>;
}

export interface MemoryEvidenceListResponse {
  memory_id: string;
  items: EvidenceItem[];
  total: number;
}

export interface MemoryIngestPayload {
  entity_name: string;
  entity_type: string;
  predicate: string;
  value: unknown;
  statement: string;
  context: Record<string, unknown>;
  valid_from?: string | null;
  valid_to?: string | null;
  source_id: string;
  original_text: string;
  source_ref?: string | null;
  source_event_at?: string | null;
  idempotency_key?: string | null;
}

export interface MemoryIngestResponse {
  ingestion_record_id: string;
  idempotency_key: string;
  ingestion_status: string;
  idempotent_replay: boolean;
  memory: MemoryFactItem;
  evidence: EvidenceItem;
}

export interface AuditEventItem {
  id: string;
  event_type: string;
  memory_id: string | null;
  request_id: string | null;
  created_at: string;
  event_data: Record<string, unknown>;
}

export interface AuditEventListResponse {
  items: AuditEventItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface ModelSlotStatus {
  role: string;
  model_id: string;
  revision: string;
  loaded: boolean;
  cached_locally: boolean;
  offline_only: boolean;
  detail: string | null;
}

export interface AIStatusResponse {
  ready: boolean;
  offline_only: boolean;
  analysis_config_version: string;
  max_input_chars: number;
  max_candidates: number;
  semantic_threshold: number;
  inference_concurrency: number;
  embedding_model: ModelSlotStatus;
  nli_model: ModelSlotStatus;
  disclaimer: string;
}

export interface NLIDirectionResponse {
  premise: string;
  hypothesis: string;
  predicted_label: "entailment" | "contradiction" | "neutral";
  scores: Record<string, number>;
  raw_logits: Record<string, number>;
  label_mapping: Record<string, string>;
  model_id: string;
  model_revision: string;
  latency_ms: number;
  truncated: boolean;
  truncation_detail: string | null;
}

export interface BidirectionalNLIResponse {
  forward: NLIDirectionResponse;
  reverse: NLIDirectionResponse;
  mutual_entailment: boolean;
  has_contradiction: boolean;
  total_latency_ms: number;
}

export interface CandidateSnapshot {
  id: string;
  entity_name: string;
  entity_type: string;
  normalized_predicate: string;
  value: unknown;
  statement: string;
  context: Record<string, unknown>;
  status: string;
  valid_from: string;
  valid_to: string | null;
  recorded_from: string;
  primary_source: SourceItem | null;
  original_evidence_text: string | null;
}

export interface CandidateComparisonItem {
  id: string;
  candidate_memory_id: string;
  candidate_version_number: number;
  candidate_content_hash: string;
  rank_order: number;
  selection_reasons: string[];
  semantic_similarity: number;
  nli_result: BidirectionalNLIResponse;
  context_comparison: {
    relationship: string;
    shared_matching_keys: string[];
    conflicting_keys: string[];
    reason: string;
  };
  temporal_comparison: {
    relationship: string;
    valid_time_overlaps: boolean;
    is_open_ended_involved: boolean;
    incoming_starts_after_candidate: boolean;
    recorded_time_relation: string;
    reason: string;
  };
  structured_comparison: {
    outcome: string;
    same_entity: boolean;
    same_predicate: boolean;
    predicate_cardinality: string;
    values_equal: boolean | null;
    incoming_value: unknown;
    candidate_value: unknown;
    reason: string;
  };
  classification: string;
  explanation: string;
  candidate: CandidateSnapshot | null;
}

export interface ClaimAnalysisResponse {
  id: string;
  incoming_memory_id: string;
  incoming_version_number: number;
  incoming_content_hash: string;
  incoming_status: string;
  embedding_model_id: string;
  embedding_model_revision: string;
  nli_model_id: string;
  nli_model_revision: string;
  analysis_config_version: string;
  overall_classification: string;
  explanations: string[];
  candidate_count: number;
  duration_ms: number;
  status: string;
  error_detail: string | null;
  created_at: string;
  candidates: CandidateComparisonItem[];
  disclaimer: string;
}

export interface ClaimAnalysisListResponse {
  memory_id: string;
  items: ClaimAnalysisResponse[];
  total: number;
  limit: number;
  offset: number;
}

export type ReconciliationDecisionType =
  | "replace"
  | "modify"
  | "coexist"
  | "reject"
  | "merge"
  | "dispute"
  | "needs_review"
  | "admit";

export type DecisionStatus = "preview" | "applied" | "stale" | "superseded";

export interface ReconciliationDecisionResponse {
  id: string;
  incoming_memory_id: string;
  analysis_id: string;
  policy_version: string;
  decision_type: ReconciliationDecisionType;
  decision_status: DecisionStatus;
  candidate_memory_ids: string[];
  evidence_score: number | null;
  evidence_method: string | null;
  evidence_breakdown: {
    score?: number;
    method?: string;
    primary_source_trust?: number;
    distinct_supporting_sources?: number;
    component_scores?: Record<string, number>;
    weights?: Record<string, number>;
    thresholds?: Record<string, number>;
    supporting_evidence?: string[];
    conflicting_evidence?: string[];
    missing_information?: string[];
    uncertainty_notes?: string[];
    truth_disclaimer?: string;
  };
  explanation: string;
  reason_codes: string[];
  proposed_changes: {
    incoming?: {
      from_status?: string;
      to_status?: string;
      valid_from?: string;
      valid_to?: string | null;
    };
    candidates?: Array<{
      memory_id: string;
      action: string;
      from_status?: string;
      to_status?: string;
      new_valid_to?: string;
      merged_value?: unknown;
    }>;
    relationships?: Array<{
      from: string;
      to: string;
      type: string;
    }>;
    impact_preview?: {
      triggers_impact: boolean;
      reason: string;
      directly_affected_count: number;
      transitively_affected_count: number;
      total_affected_count: number;
      truncated: boolean;
      cycle_detected: boolean;
      affected_summary: Array<{
        affected_memory_id: string;
        affected_version_group_id: string;
        entity_name: string;
        normalized_predicate: string;
        current_value: unknown;
        current_status: string;
        impact_classification: string;
        impact_depth: number;
        impact_reason: string;
      }>;
    };
  };
  state_fingerprint: string;
  created_at: string;
  applied_at: string | null;
  applied_result: Record<string, unknown> | null;
}

export interface DecisionApplyResponse {
  idempotent_replay: boolean;
  decision: ReconciliationDecisionResponse;
}

export interface DecisionListResponse {
  items: ReconciliationDecisionResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface EntityListResponse {
  items: EntityItem[];
  total: number;
  limit: number;
  offset: number;
}

export type TemporalOutcomeState =
  | "currently_authoritative_fact"
  | "historically_valid_fact"
  | "unresolved_conflict"
  | "unknown_fact"
  | "no_matching_memory";

export interface TemporalMemoryItem {
  memory: MemoryFactItem;
  evidences: EvidenceItem[];
  decision_references: string[];
}

export interface TemporalQueryPayload {
  entity_id?: string | null;
  entity_name?: string | null;
  predicate?: string | null;
  context?: Record<string, unknown> | null;
  valid_at?: string | null;
  known_at?: string | null;
  include_disputed?: boolean;
}

export interface TemporalQueryResponse {
  outcome_state: TemporalOutcomeState;
  valid_at: string;
  known_at: string;
  items: TemporalMemoryItem[];
  disputed_items: TemporalMemoryItem[];
  conflicts: string[];
  total_authoritative: number;
  total_disputed: number;
}

// Phase 4 Graph, Dependencies & Impact Types

export type GraphNodeType =
  | "memory"
  | "memory_version"
  | "entity"
  | "source"
  | "decision";

export interface GraphNodeItem {
  id: string;
  node_type: GraphNodeType;
  label: string;
  status: MemoryStatus | null;
  entity_id: string | null;
  entity_name: string | null;
  predicate: string | null;
  value: unknown;
  statement: string | null;
  version_number: number | null;
  version_group_id: string | null;
  source_type: string | null;
  trust_weight: number | null;
  decision_type: string | null;
  memory_id: string | null;
  recorded_from: string | null;
  recorded_to: string | null;
  valid_from: string | null;
  valid_to: string | null;
  metadata: Record<string, unknown>;
}

export interface GraphEdgeItem {
  id: string;
  source: string;
  target: string;
  edge_type: string;
  edge_origin: "persisted" | "derived";
  relationship_id: string | null;
  from_memory_id: string | null;
  to_memory_id: string | null;
  version_pinned: boolean;
  resolved_via: string | null;
  rationale: string | null;
  metadata: Record<string, unknown>;
}

export interface GraphResponse {
  nodes: GraphNodeItem[];
  edges: GraphEdgeItem[];
  node_count: number;
  edge_count: number;
  persisted_edge_count: number;
  derived_edge_count: number;
  relationship_type_counts: Record<string, number>;
  status_counts: Record<string, number>;
  truncated: boolean;
}

export interface DependencyCreatePayload {
  dependent_memory_id: string;
  prerequisite_memory_id: string;
  version_pinned?: boolean;
  rationale?: string | null;
}

export interface DependencyEdgeDetail {
  relationship_id: string;
  from_memory_id: string;
  to_memory_id: string;
  from_version_group_id: string | null;
  to_version_group_id: string | null;
  version_pinned: boolean;
  rationale: string | null;
  resolved_via: string;
  created_at: string;
  metadata: Record<string, unknown>;
  related_memory: MemoryFactItem;
}

export interface MemoryDependenciesResponse {
  memory: MemoryFactItem;
  prerequisites: DependencyEdgeDetail[];
  dependents: DependencyEdgeDetail[];
  total_prerequisites: number;
  total_dependents: number;
}

export interface DependencyPathHop {
  from_memory_id: string;
  to_memory_id: string;
  from_group_id: string;
  to_group_id: string;
  relationship_id: string;
  resolved_via: string;
  version_pinned: boolean;
  rationale: string | null;
}

export interface ImpactItem {
  id: string | null;
  affected_memory_id: string;
  affected_version_group_id: string;
  revalidated_memory_id: string | null;
  impact_classification: string;
  impact_depth: number;
  entity_name: string;
  normalized_predicate: string;
  current_value: unknown;
  previous_status: string;
  resulting_status: string;
  current_memory_status?: string | null;
  dependency_path: DependencyPathHop[];
  impact_reason: string;
  review_recommendation: string;
  heuristic_priority_label: string;
  review_status: string;
  resolution_note: string | null;
  resolved_at: string | null;
}

export interface ImpactReportItem {
  id: string;
  reconciliation_decision_id: string | null;
  trigger_memory_group_id: string;
  old_version_id: string | null;
  new_version_id: string;
  trigger_decision_type: string;
  trigger_reason: string;
  old_value: unknown;
  new_value: unknown;
  directly_affected_count: number;
  transitively_affected_count: number;
  total_affected_count: number;
  traversal_max_depth: number;
  traversal_max_nodes: number;
  truncated: boolean;
  cycle_detected: boolean;
  cycle_paths: string[][];
  review_status: string;
  created_at: string;
  items: ImpactItem[];
}

export interface ImpactReportListResponse {
  items: ImpactReportItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface OutstandingReviewEntry {
  report_id: string;
  report_created_at: string;
  trigger_decision_id: string | null;
  trigger_decision_type: string;
  trigger_reason: string;
  trigger_old_value: unknown;
  trigger_new_value: unknown;
  item: ImpactItem;
  current_memory: MemoryFactItem;
}

export interface OutstandingReviewListResponse {
  items: OutstandingReviewEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface ResolveImpactReviewPayload {
  review_outcome:
    | "confirmed_still_valid"
    | "resolved_by_reconciliation"
    | "retracted_historical";
  resolution_rationale: string;
  reconciling_memory_id?: string | null;
  human_review_confirmed?: boolean;
}

export interface ResolveImpactReviewResponse {
  report_item_id: string;
  previous_memory_id: string;
  resulting_memory: MemoryFactItem;
  review_status: string;
  report_review_status: string;
  audit_event_id: string;
}

// Phase 5 Overview, Conflict Arena, Version Lineage & Audit Types

export interface MemoryVersionLineageItem {
  memory: MemoryFactItem;
  evidences: EvidenceItem[];
  decision_references: string[];
}

export interface MemoryVersionLineageResponse {
  memory_id: string;
  version_group_id: string;
  versions: MemoryVersionLineageItem[];
  total: number;
}

export interface LifecycleDistribution {
  active: number;
  pending: number;
  historical: number;
  disputed: number;
  quarantined: number;
  needs_review: number;
}

export interface OverviewMetricsResponse {
  logical_memory_groups: number;
  stored_version_records: number;
  current_open_records: number;
  lifecycle_distribution: LifecycleDistribution;
  outstanding_review_count: number;
  total_sources: number;
  total_entities: number;
  total_decisions: number;
  total_impact_reports: number;
  recent_decisions: ReconciliationDecisionResponse[];
  recent_impact_reports: ImpactReportItem[];
  recent_audit_events: AuditEventItem[];
}

export interface ScenarioCatalogItem {
  scenario_id: string;
  code: string;
  title: string;
  category: string;
  expected_decision: string;
  summary: string;
  what_to_watch: string;
}

export interface ScenarioCatalogResponse {
  items: ScenarioCatalogItem[];
}

export interface ChallengerClaimDraft {
  entity_name: string;
  entity_type: string;
  predicate: string;
  value: unknown;
  statement: string;
  context: Record<string, unknown>;
  valid_from: string;
  valid_to: string | null;
  source_id: string;
  original_text: string;
  source_ref: string | null;
  source_event_at: string | null;
  natural_language_example: string;
}

export interface ScenarioInitializeResponse {
  scenario_id: string;
  code: string;
  title: string;
  expected_decision: string;
  run_tag: string;
  synthetic_disclaimer: string;
  pre_upgrade_timestamp: string;
  sources: SourceItem[];
  baseline_memories: MemoryFactItem[];
  dependent_memories: MemoryFactItem[];
  challenger_claim: ChallengerClaimDraft;
}

// Phase 6 Empirical Benchmark Laboratory Types

export interface BenchmarkMetricEntry {
  numerator: number | null;
  denominator: number | null;
  sample_count: number;
  value: number | null;
  scope: string;
  applicable: boolean;
  higher_is_better: boolean | null;
  note: string | null;
}

export interface BenchmarkMethodMetrics {
  method: string;
  description?: string;
  authoritative_retrieval_accuracy: BenchmarkMetricEntry;
  stale_memory_retrieval_rate: BenchmarkMetricEntry;
  conflict_detection: {
    applicable: boolean;
    higher_is_better: boolean;
    scope: string;
    sample_count: number;
    precision: number | null;
    recall: number | null;
    f1: number | null;
    confusion_matrix: { tp: number; fp: number; fn: number; tn: number } | null;
    note: string | null;
  };
  reconciliation_decision_accuracy: BenchmarkMetricEntry;
  temporal_retrieval_accuracy: BenchmarkMetricEntry;
  context_isolation_accuracy: BenchmarkMetricEntry;
  dependency_impact: {
    applicable: boolean;
    higher_is_better: boolean;
    scope: string;
    sample_count: number;
    precision: number | null;
    recall: number | null;
    f1: number | null;
    tp: number | null;
    fp: number | null;
    fn: number | null;
    direct_correctness: number | null;
    transitive_correctness: number | null;
    note: string | null;
  };
  false_acceptance_rate: BenchmarkMetricEntry;
  abstention: {
    applicable: boolean;
    scope: string;
    eligible_count: number;
    abstained_count: number;
    abstention_rate: number | null;
    coverage: number | null;
    accuracy_on_answered: number | null;
    appropriate_abstention_accuracy: number | null;
  };
  latency_ms: {
    cold_start_init_ms: number | null;
    warm_mean_ms: number | null;
    warm_median_ms: number | null;
    warm_p95_ms: number | null;
    total_execution_ms: number;
  };
  per_category: Record<
    string,
    { passed: number; total: number; accuracy: number | null }
  >;
  case_outcomes?: BenchmarkCaseOutcome[];
}

export interface BenchmarkCaseOutcome {
  case_id: string;
  split: string;
  category: string;
  domain: string;
  method: string;
  passed: boolean;
  expected_decision: string | null;
  observed_decision: string | null;
  expected_authoritative_values: unknown[] | null;
  observed_values: unknown[];
  expected_impact_entities: string[] | null;
  observed_impact_entities: string[] | null;
  latency_ms: number;
  explanation: string;
  ground_truth_explanation: string;
  error: string | null;
  failure_category?: string;
}

export interface BenchmarkRunArtifact {
  run_id: string;
  status: string;
  evaluation_split: string;
  seed: number;
  dataset_version: string;
  dataset_hash: string;
  total_dataset_cases: number;
  dev_cases: number;
  held_out_cases: number;
  total_cases: number;
  category_counts: Record<string, number>;
  domain_counts: Record<string, number>;
  started_at: string;
  completed_at: string;
  total_execution_ms: number;
  cold_start_init_ms: number;
  model_versions: {
    embedding_model_id: string;
    embedding_model_revision: string;
    nli_model_id: string;
    nli_model_revision: string;
    analysis_config_version: string;
    reconciliation_policy_version: string;
    impact_policy_version: string;
  };
  runtime_environment: {
    python_version: string;
    platform: string;
    cpu_count: number | null;
    offline_only: boolean;
  };
  baseline_definitions: Record<
    string,
    {
      label: string;
      description: string;
      alpha?: number;
      dev_alpha_sweep?: Array<{
        alpha: number;
        dev_authoritative_accuracy: number;
        dev_stale_rate: number;
      }>;
      unsupported_capabilities: string[];
    }
  >;
  methods: Record<string, BenchmarkMethodMetrics>;
  ablations: Record<string, BenchmarkMethodMetrics>;
  failure_analysis: {
    memorymesh_failed_count: number;
    taxonomy_counts: Record<string, number>;
    baseline_failure_counts: Record<string, number>;
    memorymesh_failures: BenchmarkCaseOutcome[];
  };
  limitations: string[];
}

export interface BenchmarkCatalogResponse {
  dataset: {
    dataset_version: string;
    dataset_hash: string;
    total_cases: number;
    dev_cases: number;
    held_out_cases: number;
    category_counts: Record<string, number>;
    domain_counts: Record<string, number>;
  };
  cli_command: string;
  runs: Array<{
    run_id: string;
    status: string;
    evaluation_split: string;
    dataset_version: string;
    dataset_hash: string;
    total_cases: number;
    started_at: string;
    completed_at: string | null;
    total_execution_ms: number | null;
    methods: string[];
    has_ablations: boolean;
  }>;
  total_runs: number;
}

export interface BenchmarkCasesResponse {
  run_id: string;
  items: BenchmarkCaseOutcome[];
  total: number;
  limit: number;
  offset: number;
}
