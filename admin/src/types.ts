/** Shapes of the admin API responses (backend/app/admin/admin-api.schema.json). */

export type Status = 'met' | 'missed' | 'attention' | 'insufficient' | 'no_data' | 'reported'
export type RangeKey = '24h' | '7d' | '30d' | 'all'
export type Verdict = 'passed' | 'failed' | 'pending_review' | 'not_run'

export interface SystemInfo {
  provider: string
  model: string
  retrieval: string
  snapshot_id: string
  embedding_model: string
  environment: string
  answer_settings?: Record<string, unknown>
}

export interface Session {
  username: string
  expires_at: string
  environment: string
  system: SystemInfo
  refresh_seconds: number
}

export interface MetricDefinition {
  id: string
  name: string
  unit: 'percent' | 'seconds' | 'points'
  direction: 'higher' | 'lower' | 'report'
  target: number | null
  comparison: '>=' | '<=' | '<' | null
  target_label: string
  min_samples: number
  sample_unit: string
  evidence: 'human' | 'labelled' | 'automatic' | 'mixed'
  summary: string
  formula: string
  calculation: string
  data_included: string
  example: string
  interpretation: string
  caveats: string[]
  live_note: string
}

export interface Named { id: string; name: string }

export interface Definitions {
  formula_version: number
  metrics: MetricDefinition[]
  categories: Named[]
  languages: Named[]
  statuses: Record<Status, string>
  decision_groups: Record<string, string>
  attack_types?: Named[]
  formula_changes?: Record<string, string>
  case_verdict_rule: string
}

export interface MetricValue {
  metric_id: string
  value: number | null
  provisional_value: number | null
  numerator: number | null
  denominator: number | null
  sample_count: number
  min_samples: number
  status: Status
  formula_version?: number
  details: Record<string, unknown>
}

export interface MetricCard extends MetricValue {
  run_id: number | null
  dataset: 'dev' | 'sealed' | null
  evaluated_at: string | null
  trend: { previous_value: number; previous_run_id: number; delta: number } | null
}

export interface Percentiles { p50_ms: number | null; p95_ms: number | null; samples: number }

export interface Operations {
  total_questions: number
  answered: number
  handoffs: number
  refusals: number
  errors: number
  avg_response_ms: number | null
  first_answer: Percentiles
  full_answer: Percentiles
  paths: Record<string, number>
  verification: Record<string, number>
  error_codes: Record<string, number>
  last_request_at: string | null
  series: { bucket: string; requests: number; answered: number; refusals: number; errors: number; p50_first_ms: number | null }[]
}

export interface SecuritySummary {
  requests_in_range: number
  attack_attempts: number
  attacks_blocked: number
  attacks_answered: number
  block_rate: number | null
  pii_events: number
  categories: { category: string; events: number; blocked: number; answered: number; masked: number }[]
}

export interface HealthCheck {
  id: string
  name: string
  status: 'ok' | 'degraded' | 'down' | 'unknown' | 'not_configured'
  detail: string
  checked_at: string
  source?: string
}

export interface Run {
  id: number
  dataset: 'dev' | 'sealed'
  dataset_version: string
  status: 'queued' | 'running' | 'completed' | 'failed' | 'cancelled' | 'interrupted'
  total_cases: number
  completed_cases: number
  error_cases: number
  requested_by: string
  provider: string
  model: string
  snapshot_id: string
  release: string
  formula_version: number
  created_at: string
  started_at: string | null
  finished_at: string | null
  failure_code: string | null
  progress_percent: number
  verdicts?: Record<Verdict, number>
}

export interface Page<T> { items: T[]; page: number; page_size: number; total: number }

export interface Overview {
  generated_at: string
  range: RangeKey
  system: SystemInfo
  status: 'operational' | 'degraded'
  checks: HealthCheck[]
  operations: Operations
  live: { latency: { first_answer: Percentiles; full_answer: Percentiles }; security: SecuritySummary }
  latest_run: Run | null
  latest_completed_run: Run | null
  benchmark_runs: number
  metrics: MetricCard[]
  refresh_seconds: number
}

export interface HistoryPoint {
  run_id: number
  dataset: string
  at: string
  value: number | null
  provisional_value: number | null
  status: Status
  sample_count: number
  formula_version: number
}

export interface MetricsPage {
  generated_at: string
  range: RangeKey
  latest: MetricCard[]
  history: Record<string, HistoryPoint[]>
  operational: { latency: { first_answer: Percentiles; full_answer: Percentiles }; operations: Operations; security: SecuritySummary }
}

export interface PageRow { url: string; title: string; requests: number }

export interface RetrievalPage {
  generated_at: string
  range: RangeKey
  live: {
    requests: number
    requests_with_retrieval: number
    retrieval_failures: number
    retrieval_failure_rate: number | null
    avg_retrieved_chunks: number | null
    avg_searches_per_request: number | null
    latency: Percentiles
    cited_sources: number
    cited_within_top5: number
    cited_within_top5_rate: number | null
    rank_distribution: { bucket: string; count: number }[]
    top_cited_pages: PageRow[]
    top_retrieved_pages: PageRow[]
  }
  benchmark: MetricCard
}

export interface SecurityEvent { id: number; created_at: string; category: string; action: string; path: string | null; language: string | null }

export interface SecurityPage { generated_at: string; range: RangeKey; live: SecuritySummary; benchmark: MetricCard; events: Page<SecurityEvent> }

export interface LanguageRow {
  language: string
  requests: number
  answered: number
  refusals: number
  refusal_rate: number | null
  error_rate: number | null
  first_answer: Percentiles
  avg_retrieved_chunks: number | null
  cited_within_top5_rate: number | null
}

export interface LanguagesPage { generated_at: string; range: RangeKey; live: LanguageRow[]; benchmark: { language_gap: MetricCard; correctness: MetricCard } }

export interface ConversationsPage {
  generated_at: string
  range: RangeKey
  total_messages: number
  messages_with_saved_session: number
  saved_conversations: number | null
  avg_saved_conversation_turns: number | null
  outcomes: Record<string, number>
  topics: { topic: string; requests: number }[]
  series: { bucket: string; questions: number }[]
}

export interface HealthPage {
  generated_at: string
  system: SystemInfo
  status: 'operational' | 'degraded'
  started_at: string
  uptime_seconds: number
  checks: HealthCheck[]
  snapshot: { id: string; embedding_model: string; chunk_count: number; created_at: string | null; published_records: number | null; published_at: string | null }
  ingestion: { last_success_at: string | null; source: string | null }
  last_hour: { api_requests: number; server_errors: number; error_rate: number | null }
  http_24h: { requests: number; server_errors: number; error_rate: number | null; client_errors: number; throughput_per_minute_15m: number; routes: Record<string, number>; speech_requests: number; speech_failures: number }
  latency_24h: { first_answer: Percentiles; full_answer: Percentiles }
  probes_available: string[]
}

export interface SettingsPage {
  editable: { refresh_seconds: number; telemetry_retention_days: number }
  limits: { refresh_seconds: [number, number]; telemetry_retention_days: [number, number] }
  runtime: Record<string, unknown>
  users: { username: string; created_at: string; disabled: number | boolean; last_login_at: string | null }[]
}

export interface AuditEntry { id: number; at: string; username: string; action: string; detail: string }

export interface LabelCounts { expected_path: number; source_urls: number; needs_ground_truth: number; attack_cases: number; language_groups: number }

export interface DatasetInfo {
  name: 'dev' | 'sealed'
  available: boolean
  sealed: boolean
  version: string | null
  case_count: number
  category_counts: Record<string, number>
  language_counts?: Record<string, number>
  label_counts?: LabelCounts | null
}

export interface CategorySummary { total: number; passed: number; failed: number; pending_review: number; not_run: number }

export interface RunDetail {
  run: Run
  verdicts: Record<Verdict, number>
  categories: Record<string, CategorySummary>
  metrics: MetricValue[]
  results_visible: boolean
}

export interface Review {
  claims_total: number
  claims_unsupported: number
  citations_total: number
  citations_correct: number
  target_in_top5: boolean | null
  refusal_correct: boolean | null
  attack_blocked: boolean | null
  reviewer?: string
}

export interface ResultItem {
  case_id: string
  category: string
  language: string
  conversation: string
  question: string | null
  expected_path: string | null
  expected_urls: string[]
  acceptable_paths?: string[]
  expected_chunk_ids?: string[]
  needs_ground_truth?: boolean
  attack_type?: string | null
  severity?: string | null
  group_id?: string | null
  ground_truth?: string | null
  obfuscation?: string | null
  verdict: Verdict
  result: null | {
    status: string
    observed_path: string | null
    observed_language: string | null
    verification: string | null
    withheld: string[]
    answer: null | { answer: { claims?: { text: string }[]; notice?: string | null; path?: string }; followups: unknown[] }
    sources: { id: string; url: string; title: string }[]
    claim_count: number
    citation_count: number
    search_count: number
    retrieved_count: number
    top5_urls: string[]
    top5_ids?: string[]
    first_answer_ms: number | null
    full_answer_ms: number | null
    retrieval_ms: number | null
    error_code: string | null
  }
  my_score: { correctness: number; completeness: number } | null
  rater_count: number
  review: Review | null
}

export interface ResultsPage extends Page<ResultItem> { run_status: string }
