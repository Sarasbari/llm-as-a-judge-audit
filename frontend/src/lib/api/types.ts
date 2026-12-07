export interface RunRecord {
  run_id: string;
  run_type: string;
  status: string;
  config_snapshot: Record<string, unknown>;
  created_at_utc: string;
  completed_at_utc: string | null;
}

export interface DashboardSummary {
  total_runs: number;
  total_items: number;
  total_candidates: number;
  total_evaluations: number;
  total_human_annotations: number;
  total_network_calls: number;
  recent_runs: RunRecord[];
}

export interface BuiltinDatasetSummary {
  dataset_id: string;
  name: string;
  track: string;
  record_count: number;
  unique_questions: number;
  source: string;
  immutable_version: string;
}

export interface UploadedDatasetVersion {
  version_id: string;
  dataset_id: string;
  track: string;
  filename: string;
  sha256: string;
  record_count: number;
  provenance: Record<string, unknown>;
  artifact_path: string;
  created_at_utc: string;
}

export interface DatasetsListResponse {
  builtin: BuiltinDatasetSummary[];
  uploaded_versions: UploadedDatasetVersion[];
}

export interface ProviderSummary {
  type: string;
  base_url: string;
  api_key_env: string | null;
  credential_configured: boolean;
  timeout_seconds: number;
  verified_at: string;
  docs_url: string;
}

export interface ModelEntry {
  provider: string;
  model_id: string;
  model_family: string;
  supports_json_mode: boolean;
  supports_strict_schema: boolean;
  max_output_tokens: number;
  rpm_limit: number;
  tpm_limit: number;
  input_cost_per_1m_usd: number | null;
  output_cost_per_1m_usd: number | null;
  pricing_tier: string;
  verified_at: string;
  docs_url: string;
}

export interface ModelsRegistryResponse {
  providers: Record<string, ProviderSummary>;
  models: Record<string, ModelEntry>;
  roles: Record<string, string>;
}

export interface WebJobRecord {
  job_id: string;
  run_id: string;
  job_type: string;
  payload: Record<string, unknown>;
  state: "queued" | "running" | "paused" | "completed" | "failed" | "cancelled";
  idempotency_key: string;
  attempt_number: number;
  progress_completed: number;
  progress_total: number | null;
  control_signal: string | null;
  error: Record<string, unknown> | null;
  created_at_utc: string;
  updated_at_utc: string;
}

export interface RunDetailResponse extends RunRecord {
  candidate_pair_count: number;
  judge_evaluation_count: number;
  usage: {
    network_calls: number;
    total_tokens: number;
    total_cost_usd: number;
    cost_available: boolean;
  };
  role_usage: Record<string, Record<string, unknown>>;
  jobs: WebJobRecord[];
}

export interface BlindSessionResponse {
  session_id: string;
  run_id: string;
  item_id: string;
  is_regrade: boolean;
  question_text: string;
  option_1_text: string;
  option_2_text: string;
  expires_at_utc: string;
}

export interface AnnotationQueueResponse {
  primary_count: number;
  regrade_count: number;
  ungraded_item_ids: string[];
  regrade_candidate_ids: string[];
  intra_rater_kappa: number | null;
}

export interface HealthResponse {
  status: "ok";
  db_path_configured: boolean;
  db_ready: boolean;
}

