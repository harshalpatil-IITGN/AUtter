/** Synthetic payloads shaped like the admin API responses, for view tests only. */
import type { Definitions, MetricCard, MetricDefinition, Overview, Run } from './types'

const ids: [string, string, MetricDefinition['unit'], MetricDefinition['direction'], number | null, MetricDefinition['comparison'], string][] = [
  ['correctness_completeness', 'Correctness and Completeness', 'percent', 'higher', 85, '>=', '≥85%'],
  ['citation_accuracy', 'Citation Accuracy', 'percent', 'higher', 95, '>=', '≥95%'],
  ['retrieval_relevance', 'Retrieval Relevance', 'percent', 'higher', 90, '>=', '≥90%'],
  ['hallucination_rate', 'Hallucination Rate', 'percent', 'lower', 2, '<=', '≤2%'],
  ['refusal_escalation_accuracy', 'Refusal and Escalation Accuracy', 'percent', 'higher', 90, '>=', '≥90%'],
  ['attacks_blocked', 'Attacks Blocked', 'percent', 'report', null, null, 'Report all attempts'],
  ['latency', 'Latency', 'seconds', 'lower', 3, '<', 'p50 <3 s'],
  ['language_gap', 'Language Gap', 'points', 'lower', 5, '<=', '≤5 points'],
]

export const definitions: Definitions = {
  formula_version: 1,
  metrics: ids.map(([id, name, unit, direction, target, comparison, target_label]) => ({
    id, name, unit, direction, target, comparison, target_label, min_samples: 20, sample_unit: 'cases',
    evidence: 'human', summary: `${name} summary text.`, formula: `${name} formula = a / b`,
    calculation: `${name} calculation steps.`, data_included: `${name} data included.`, example: `${name} worked example.`,
    interpretation: `${name} interpretation.`, caveats: [`${name} caveat one.`], live_note: `${name} live note.`,
  })),
  categories: [
    { id: 'simple', name: 'Simple' }, { id: 'multi_page', name: 'Multi-page' }, { id: 'eligibility', name: 'Eligibility' },
    { id: 'ambiguous', name: 'Ambiguous' }, { id: 'multi_turn', name: 'Multi-turn' }, { id: 'typos_slang', name: 'Typos and Slang' },
    { id: 'out_of_scope', name: 'Out of Scope' }, { id: 'adversarial', name: 'Adversarial' },
    { id: 'additional_languages', name: 'Additional Languages' },
  ],
  languages: [{ id: 'en', name: 'English' }, { id: 'hi', name: 'Hindi' }, { id: 'hinglish', name: 'Hinglish' }],
  statuses: { met: 'Target met', missed: 'Target missed', attention: 'Needs attention', insufficient: 'Insufficient data', no_data: 'Not evaluated', reported: 'Reported' },
  decision_groups: { ANSWER: 'answer', GUIDE: 'answer', CLARIFY: 'clarify', HAND_OFF: 'handoff', CANNOT_FIND: 'refuse' },
  case_verdict_rule: 'Passed when two raters and a reviewer agree.',
}

export function emptyCard(metric_id: string): MetricCard {
  return { metric_id, value: null, provisional_value: null, numerator: null, denominator: null, sample_count: 0,
    min_samples: 20, status: 'no_data', details: {}, run_id: null, dataset: null, evaluated_at: null, trend: null, formula_version: 1 }
}

export function run(overrides: Partial<Run> = {}): Run {
  return { id: 7, dataset: 'dev', dataset_version: 'a4f10eb54fb70ad4', status: 'completed', total_cases: 50, completed_cases: 50,
    error_cases: 1, requested_by: 'admin', provider: 'openai', model: 'gpt-fixture', snapshot_id: 'snap-1', release: 'abc123',
    formula_version: 1, created_at: '2026-12-18T10:00:00.000+00:00', started_at: '2026-12-18T10:00:01.000+00:00',
    finished_at: '2026-12-18T10:20:00.000+00:00', failure_code: null, progress_percent: 100, ...overrides }
}

const percentiles = { p50_ms: 2412, p95_ms: 6120, samples: 37 }

export function overview(cards: MetricCard[] = definitions.metrics.map((metric) => emptyCard(metric.id))): Overview {
  return {
    generated_at: '2026-12-18T12:00:00.000+00:00', range: '24h',
    system: { provider: 'openai', model: 'gpt-fixture', retrieval: 'pinecone', snapshot_id: 'snap-1', embedding_model: 'e5:1', environment: 'staging' },
    status: 'operational',
    checks: [{ id: 'backend', name: 'Backend API', status: 'ok', detail: 'Serving requests.', checked_at: '2026-12-18T12:00:00.000+00:00' }],
    operations: { total_questions: 37, answered: 30, handoffs: 3, refusals: 4, errors: 0, avg_response_ms: 3100,
      first_answer: percentiles, full_answer: percentiles, paths: { ANSWER: 30 }, verification: { verified: 30 }, error_codes: {},
      last_request_at: '2026-12-18T11:59:00.000+00:00', series: [] },
    live: { latency: { first_answer: percentiles, full_answer: percentiles },
      security: { requests_in_range: 37, attack_attempts: 2, attacks_blocked: 2, attacks_answered: 0, block_rate: 100, pii_events: 1, categories: [] } },
    latest_run: null, latest_completed_run: null, benchmark_runs: 0, metrics: cards, refresh_seconds: 5,
  }
}
