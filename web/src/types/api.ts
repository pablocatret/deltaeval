export type RunSummary = {
  id: string;
  name: string;
  status: string;
  dataset_name: string;
  summary: Record<string, unknown>;
  artifact_count: number;
  trace_count: number;
  failure_count: number;
  gate_passed: boolean | null;
  global_score: number | null;
  metadata?: Record<string, unknown>;
};

export type EvaluatorSummary = {
  name: string;
  capability_type: string;
  label: string;
  description: string;
};

export type RuntimePresetSummary = {
  name: string;
  capability_type: string;
  mode: string;
  label: string;
  description: string;
};

export type TraceNode = {
  id: string;
  name: string;
  kind: string;
  status: string;
  input_payload: Record<string, unknown>;
  output_payload: Record<string, unknown>;
  events: Array<Record<string, unknown>>;
  tool_calls: Array<Record<string, unknown>>;
  retrieval_hits: Array<Record<string, unknown>>;
  cost: number;
  tokens: number;
  children: TraceNode[];
};

export type RunDetail = {
  run: RunSummary & Record<string, unknown>;
  traces: Array<Record<string, unknown>>;
  artifacts: Array<Record<string, unknown>>;
  feedback: Array<Record<string, unknown>>;
  scorecard: Scorecard | null;
};

export type TraceTreeResponse = {
  run_id: string;
  spans: TraceNode[];
};

export type Scorecard = {
  id?: string;
  run_id: string;
  global_score: number;
  summary: {
    metrics?: Record<string, number>;
    failure_count?: number;
    failure_categories?: string[];
  };
  failures?: Array<Record<string, unknown>>;
  metric_results?: Array<Record<string, unknown>>;
};

export type DatasetListItem = {
  id: string;
  name: string;
  dataset_kind: string;
  version_label?: string | null;
  description?: string;
  example_count: number;
  parent_dataset_id?: string | null;
};

export type DatasetDetail = {
  dataset: Record<string, unknown>;
  stats: {
    example_count: number;
    splits: Record<string, number>;
    dataset_kind: string;
    version_label?: string | null;
  };
};

export type FailureCluster = {
  category: string;
  count: number;
  run_ids: string[];
  metrics: string[];
  example_ids: string[];
};

export type ComparisonReport = {
  id: string;
  baseline_run_id: string;
  candidate_run_id: string;
  deltas: Array<{
    metric_name: string;
    baseline_score: number;
    candidate_score: number;
    delta: number;
    regression: boolean;
  }>;
  summary: {
    regression_count?: number;
    improvement_count?: number;
  };
};

export type ReleaseGateEvaluation = {
  gate_id: string;
  metric_name: string;
  score: number | null;
  passed: boolean;
  severity: string;
};

export type ReleaseControlRow = {
  run_id: string;
  run_name: string;
  dataset_name: string;
  gate_passed: boolean | null;
  gate_status: "pending" | "passed" | "blocked";
  global_score: number | null;
  failure_count: number;
  gates: ReleaseGateEvaluation[];
  latest_decision?: ReleaseDecision | null;
};

export type PageMeta = {
  limit: number;
  offset: number;
  total: number;
  next_offset: number | null;
};

export type PaginatedResponse<T> = {
  items: T[];
  page: PageMeta;
};

export type RunJob = {
  id: string;
  run_id: string;
  run_spec_name: string;
  runtime_name: string;
  evaluator_names: string[];
  actor: string;
  status: string;
  attempts: number;
  max_attempts: number;
  idempotency_key?: string | null;
  last_error?: string | null;
  started_at?: string | null;
  ended_at?: string | null;
  claimed_at?: string | null;
  heartbeat_at?: string | null;
  timeout_seconds?: number | null;
  lease_expires_at?: string | null;
  cancel_requested_at?: string | null;
};

export type RunJobSubmissionPayload = RunSubmissionPayload & {
  idempotency_key?: string | null;
  max_attempts?: number;
  timeout_seconds?: number | null;
};

export type RunJobSubmissionResult = {
  job: RunJob;
  run: RunSummary & Record<string, unknown>;
  idempotent: boolean;
};

export type RunJobProcessResult = {
  processed: boolean;
  job: RunJob | null;
  run: (RunSummary & Record<string, unknown>) | null;
  scorecard?: Scorecard | null;
  gate_report?: Record<string, unknown> | null;
  error?: string | null;
};

export type RunJobRecoverResult = {
  recovered: number;
  jobs: RunJob[];
};

export type FailureMode = {
  id: string;
  name: string;
  description: string;
  severity: string;
  example_ids: string[];
  span_ids?: string[];
  evidence?: Array<Record<string, unknown>>;
  probable_cause?: string;
  recommended_action?: string;
  metric_source?: string | null;
  metric_name?: string | null;
  category?: string | null;
};

export type RagGoldCandidate = {
  run_id: string;
  example_id?: string | null;
  span_id: string;
  candidate_id: string;
  selected: boolean;
  selection_reason: "attributed" | "term_overlap" | "unselected" | string;
  supporting_terms: string[];
  hit: Record<string, unknown>;
  feedback: FeedbackRecord[];
};

export type RagGoldDatasetPayload = {
  run_id: string;
  name: string;
  include_attributed_only?: boolean;
  min_score?: number;
  parent_dataset_id?: string | null;
};

export type ReleaseDecision = {
  id: string;
  run_id: string;
  scorecard_id?: string | null;
  decision: "approved" | "blocked" | "override";
  policy_version: string;
  reviewer: string;
  notes: string;
  override_reason: string;
  gate_passed: boolean | null;
  gate_report: Record<string, unknown>;
  created_at?: string | null;
};

export type ReleaseDecisionPayload = {
  run_id: string;
  decision: "approved" | "blocked" | "override";
  scorecard_id?: string | null;
  policy_version?: string;
  reviewer?: string | null;
  notes?: string;
  override_reason?: string;
};

export type ApiErrorPayload = {
  code: string;
  message: string;
};

export type DatasetCreatePayload = {
  name: string;
  description?: string;
  dataset_kind?: string;
  version_label?: string | null;
  examples: Array<{
    input: Record<string, unknown>;
    expected_output: Record<string, unknown>;
    labels?: Record<string, unknown>;
    split?: string;
  }>;
};

export type RunSubmissionPayload = {
  name: string;
  dataset_name: string;
  task: {
    name: string;
    description?: string;
    input_keys: string[];
    output_keys: string[];
    constraints?: Record<string, unknown>;
    tags?: string[];
  };
  evaluator_names: string[];
  runtime_name: string;
  environment?: string;
  thresholds?: Record<string, number>;
  release_gates?: Array<{
    metric_name: string;
    minimum?: number | null;
    maximum?: number | null;
    severity?: string;
    description?: string;
  }>;
};

export type MaterializeDatasetPayload = {
  source_trace_ids: string[];
  name: string;
  parent_dataset_id?: string | null;
};

export type ReplayPayload = {
  baseline_run_id: string;
  run_spec_name: string;
  runtime_name: string;
  evaluator_names: string[];
};

export type ComparisonPayload = {
  baseline_run_id: string;
  candidate_run_id: string;
};

export type FeedbackPayload = {
  run_id: string;
  label: string;
  notes?: string;
  severity?: string;
  span_id?: string | null;
  example_id?: string | null;
  tags?: string[];
  gold_override?: Record<string, unknown>;
};

export type DatasetMutationResult = {
  id: string;
  name: string;
  description?: string;
  dataset_kind: string;
  version_label?: string | null;
  parent_dataset_id?: string | null;
  source_provenance?: Record<string, unknown>;
};

export type RunSubmissionResult = {
  run: RunSummary & Record<string, unknown>;
  scorecard: Scorecard;
  gate_report: Record<string, unknown>;
};

export type ReplayResult = {
  run: RunSummary & Record<string, unknown>;
  scorecard: Scorecard;
  comparison: ComparisonReport;
  gate_report: Record<string, unknown>;
};

export type FeedbackRecord = {
  id: string;
  run_id: string;
  label: string;
  notes: string;
  severity: string;
  span_id?: string | null;
  example_id?: string | null;
  tags: string[];
  gold_override?: Record<string, unknown>;
};

export type DemoSeedResult = {
  seeded: boolean;
  summary: {
    dataset: string;
    baseline_run_id: string;
    candidate_run_id: string;
    comparison_id: string;
    feedback_id?: string;
    release_decision_id: string;
    run_job_id: string;
    db_path?: string | null;
  };
};

export type DemoStatus = {
  status: string;
  auth_enabled: boolean;
  auth_mode: "api_key" | "disabled" | string;
  bootstrap_mutations_enabled: boolean;
  demo_mutations_enabled: boolean;
  demo_seed_configured: boolean;
  cors_origins: string[];
  llm_judge?: LLMJudgeStatus;
};

export type LLMJudgeStatus = {
  status: string;
  enabled: boolean;
  configured: boolean;
  model: string;
  base_url_host: string;
  private_network_allowed: boolean;
  prompt_version: string;
};
