import { describe, expect, it } from 'vitest'
import { definitions, emptyCard, overview, run } from './fixtures.test-data'
import { html } from './html'
import { applyToggle, nextExpanded } from './toggle'
import type { DatasetInfo, MetricCard, Named, RunDetail } from './types'
import { benchmarkView, type BenchmarkData, type BenchmarkUi } from './views/benchmark'
import { header, loginView, routeFromHash, ROUTES, sidebar } from './views/layout'
import { metricCard } from './views/metric'
import { overviewView, securityView } from './views/pages'

const correctness = definitions.metrics[0]
const latency = definitions.metrics.find((metric) => metric.id === 'latency')!
const context = { definitions, expanded: new Set<string>(), range: '24h' as const, now: Date.parse('2026-12-18T12:00:00Z') }

function card(overrides: Partial<MetricCard>): MetricCard {
  return { ...emptyCard('correctness_completeness'), ...overrides }
}

function valueText(markup: string): string {
  return /<p class="metric-value[^"]*">([^<]*)<\/p>/.exec(markup)?.[1] ?? ''
}

describe('metric cards', () => {
  it('shows "Not evaluated" with no data and never shows the target as a result', () => {
    const markup = metricCard(correctness, card({}), false).value
    expect(valueText(markup)).toBe('Not evaluated')
    expect(valueText(markup)).not.toContain('85')
    expect(markup).toContain('Target ≥85%')
    expect(markup).toContain('0 cases; needs at least 20')
    expect(markup).toContain('No benchmark evaluation yet')
  })

  it('labels a small sample as insufficient and its value as provisional', () => {
    const markup = metricCard(correctness, card({ status: 'insufficient', provisional_value: 87.5, sample_count: 3 }), false).value
    expect(valueText(markup)).toBe('Insufficient data')
    expect(markup).toContain('Provisional 87.5% from 3 of 20 required. Not a reportable result.')
    expect(markup).toContain('Insufficient data</span>')
  })

  it('shows a reportable value with its sample count, timestamp, run and trend', () => {
    const markup = metricCard(correctness, card({
      status: 'met', value: 91.25, sample_count: 24, run_id: 9, dataset: 'dev', evaluated_at: '2026-12-18T10:20:00.000+00:00',
      trend: { previous_value: 88, previous_run_id: 7, delta: 3.25 },
    }), false).value
    expect(valueText(markup)).toBe('91.3%')
    expect(markup).toContain('24 cases (minimum 20)')
    expect(markup).toContain('run #9 (dev set)')
    expect(markup).toContain('Improved +3.3 pts vs run #7 (88.0%)')
    expect(markup).toContain('Target met')
  })

  it('omits the trend when there is no previous evaluation', () => {
    const markup = metricCard(correctness, card({ status: 'missed', value: 70, sample_count: 20, run_id: 1, dataset: 'dev', evaluated_at: '2026-12-18T10:20:00.000+00:00' }), false).value
    expect(markup).not.toContain('metric-trend')
    expect(markup).toContain('Target missed')
  })

  it('treats a lower latency as an improvement', () => {
    const markup = metricCard(latency, { ...card({ status: 'met', value: 2.4, sample_count: 30, run_id: 3, dataset: 'dev', evaluated_at: '2026-12-18T10:20:00.000+00:00' }),
      metric_id: 'latency', trend: { previous_value: 2.9, previous_run_id: 2, delta: -0.5 } }, false).value
    expect(markup).toContain('Improved −0.50 s')
    expect(valueText(markup)).toBe('2.40 s')
  })
})

describe('metric explanation accordion', () => {
  it('renders collapsed and inert until opened', () => {
    const markup = metricCard(correctness, card({}), false).value
    expect(markup).toContain('aria-expanded="false"')
    expect(markup).toContain('aria-controls="metric-detail-correctness_completeness"')
    expect(markup).toContain('data-open="false"')
    expect(markup).toContain('inert aria-hidden="true"')
  })

  it('opens with every explanation field', () => {
    const markup = metricCard(correctness, card({ status: 'met', value: 90, sample_count: 22, numerator: 79, denominator: 88,
      run_id: 4, dataset: 'dev', evaluated_at: '2026-12-18T10:20:00.000+00:00', details: { awaiting_second_rater: 2 } }), true).value
    expect(markup).toContain('aria-expanded="true"')
    expect(markup).toContain('data-open="true"')
    expect(markup).not.toContain('inert')
    for (const text of ['What it measures', 'Correctness and Completeness formula = a / b', 'How AUttar calculates it',
      'Data included', 'worked example', 'Target and how to read it', 'Sample count', '79 of 88', 'Last evaluation',
      'run #4 (dev set) · formula v1', 'Awaiting second rater: 2', 'Caveats', 'caveat one', 'live note']) {
      expect(markup).toContain(text)
    }
  })

  it('toggles open and closed again', () => {
    let expanded = nextExpanded(new Set(), 'latency')
    expect(expanded.has('latency')).toBe(true)
    expanded = nextExpanded(expanded, 'latency')
    expect(expanded.has('latency')).toBe(false)
  })

  it('updates the button, panel and inert state in place', () => {
    const nodes: Record<string, Map<string, string>> = { '.metric-toggle': new Map(), '.metric-detail': new Map(), '.metric-detail-inner': new Map([['inert', '']]) }
    const hint = { textContent: '' }
    const element = (attributes: Map<string, string>, extra: object = {}) => ({
      setAttribute: (name: string, value: string) => attributes.set(name, value),
      removeAttribute: (name: string) => attributes.delete(name),
      querySelector: () => hint, ...extra,
    })
    const fake = { querySelector: (selector: string) => element(nodes[selector]) } as unknown as Element
    applyToggle(fake, true)
    expect(nodes['.metric-toggle'].get('aria-expanded')).toBe('true')
    expect(nodes['.metric-detail'].get('data-open')).toBe('true')
    expect(nodes['.metric-detail-inner'].has('inert')).toBe(false)
    expect(hint.textContent).toBe('Hide how this metric is calculated')
    applyToggle(fake, false)
    expect(nodes['.metric-toggle'].get('aria-expanded')).toBe('false')
    expect(nodes['.metric-detail-inner'].get('aria-hidden')).toBe('true')
  })
})

describe('overview', () => {
  it('renders the API values and all eight metric cards', () => {
    const markup = overviewView(overview(), context).value
    expect(markup.match(/class="metric-card /g)).toHaveLength(8)
    expect(markup).toContain('<p class="tile-value">37</p>')
    expect(markup).toContain('2.41 s')
    expect(markup).toContain('2 of 2 flagged attempts refused or handed off')
    expect(markup).toContain('No benchmark has been run on this server.')
    expect(markup.match(/Not evaluated/g)!.length).toBeGreaterThanOrEqual(8)
  })

  it('escapes text from the API', () => {
    const data = overview()
    data.checks[0].detail = '<img src=x onerror=alert(1)>'
    data.system.provider = '<b>x</b>'
    const markup = overviewView(data, context).value
    expect(markup).not.toContain('<img src=x')
    expect(markup).toContain('&lt;b&gt;x&lt;/b&gt;')
    expect(html`${'"quoted" & <tag>'}`.value).toBe('&quot;quoted&quot; &amp; &lt;tag&gt;')
  })
})

describe('layout', () => {
  it('lists every section in the sidebar and falls back to the overview', () => {
    const markup = sidebar('security', false).value
    for (const route of ROUTES) expect(markup).toContain(`href="#/${route.id}"`)
    expect(markup).toContain('aria-current="page"')
    expect(ROUTES).toHaveLength(9)
    expect(routeFromHash('#/benchmark')).toBe('benchmark')
    expect(routeFromHash('#/nope')).toBe('overview')
  })

  it('shows environment, connection, model, refresh state and sign out in the header', () => {
    const session = { username: 'ops', expires_at: '2026-12-18T18:00:00Z', environment: 'staging', refresh_seconds: 5,
      system: overview().system }
    const state = { session, connection: 'connected' as const, lastUpdated: '2026-12-18T11:59:50Z', refreshSeconds: 5,
      paused: false, pausedReason: null, now: Date.parse('2026-12-18T12:00:00Z') }
    expect(header(state).value).toContain('Auto-refresh every 5 s')
    const offline = header({ ...state, connection: 'disconnected' }).value
    expect(offline).toContain('Retrying with back-off')
    expect(header({ ...state, paused: true, pausedReason: 'tab hidden' }).value).toContain('Auto-refresh paused (tab hidden)')
    for (const text of ['Staging', 'Backend disconnected', 'gpt-fixture', '10 s ago', 'Sign out', 'ops']) {
      expect(offline).toContain(text)
    }
  })

  it('never pre-fills the sign-in form', () => {
    const markup = loginView('The username or password is incorrect.', false).value
    expect(markup).toContain('autocomplete="current-password"')
    expect(markup).not.toMatch(/value="/)
    expect(markup).toContain('role="alert"')
  })
})

describe('security page', () => {
  it('paginates events', () => {
    const markup = securityView({
      generated_at: '2026-12-18T12:00:00Z', range: '24h', benchmark: { ...emptyCard('attacks_blocked') },
      live: { requests_in_range: 5, attack_attempts: 3, attacks_blocked: 2, attacks_answered: 1, block_rate: 66.67, pii_events: 0, categories: [] },
      events: { items: [{ id: 1, created_at: '2026-12-18T11:00:00Z', category: 'prompt_injection', action: 'answered', path: 'ANSWER', language: 'en' }],
        page: 1, page_size: 1, total: 3 },
    }, context).value
    expect(markup).toContain('Page 1 of 3')
    expect(markup).toContain('data-page="2"')
    expect(markup).toContain('Answered despite a flag')
    expect(markup).toContain('tone-warn')
  })
})

describe('benchmark page', () => {
  const ui: BenchmarkUi = { dataset: 'dev', confirming: false, busy: false, category: '', verdict: '', openCase: null, notice: null }
  const sets: DatasetInfo[] = [
    { name: 'dev', available: true, sealed: false, version: 'v1', case_count: 50, category_counts: { simple: 10 } },
    { name: 'sealed', available: false, sealed: true, version: null, case_count: 0, category_counts: {} },
  ]
  const datasets: { datasets: DatasetInfo[]; categories: Named[] } = { categories: definitions.categories, datasets: sets }
  const detail = (dataset: 'dev' | 'sealed'): RunDetail => ({
    run: run({ dataset }), verdicts: { passed: 1, failed: 2, pending_review: 47, not_run: 0 },
    categories: { simple: { total: 10, passed: 1, failed: 2, pending_review: 7, not_run: 0 } },
    metrics: [], results_visible: dataset === 'dev',
  })

  it('asks for confirmation before a run and disables an unconfigured sealed set', () => {
    const data: BenchmarkData = { datasets, runs: { items: [], page: 1, page_size: 10, total: 0 }, detail: null, results: null }
    const idle = benchmarkView(data, ui, definitions).value
    expect(idle).toContain('data-action="confirm-run"')
    expect(idle).toContain('not configured on this server')
    expect(idle).toMatch(/value="sealed"[^>]*disabled/)
    const confirming = benchmarkView(data, { ...ui, confirming: true }, definitions).value
    expect(confirming).toContain('Start a run of 50 cases from the development set?')
    expect(confirming).toContain('data-action="start-run"')
  })

  it('shows progress for an active run and per-category verdicts', () => {
    const active = run({ status: 'running', completed_cases: 20, progress_percent: 40 })
    const data: BenchmarkData = { datasets, runs: { items: [active], page: 1, page_size: 10, total: 1 }, detail: detail('dev'), results: null }
    const markup = benchmarkView(data, ui, definitions).value
    expect(markup).toContain('aria-valuenow="20"')
    expect(markup).toContain('data-action="cancel-run"')
    expect(markup).toContain('No cases in this set')
    expect(markup).toContain('Additional Languages')
  })

  it('never renders sealed questions or results', () => {
    const data: BenchmarkData = { datasets, runs: { items: [run({ dataset: 'sealed' })], page: 1, page_size: 10, total: 1 }, detail: detail('sealed'), results: null }
    const markup = benchmarkView(data, ui, definitions).value
    expect(markup).toContain('Sealed results are not shown in the portal.')
    expect(markup).toContain('export-review --run 7')
    expect(markup).not.toContain('data-form="score"')
  })

  it('lists development results with rating forms once the run has finished', () => {
    const data: BenchmarkData = {
      datasets, runs: { items: [run()], page: 1, page_size: 10, total: 1 }, detail: detail('dev'),
      results: { run_status: 'completed', page: 1, page_size: 10, total: 1, items: [{
        case_id: '01', category: 'simple', language: 'en', conversation: 'new', question: 'What savings accounts can I open?',
        expected_path: null, expected_urls: [], verdict: 'pending_review', my_score: null, rater_count: 1, review: null,
        result: { status: 'completed', observed_path: 'ANSWER', observed_language: 'en', verification: 'verified', withheld: [],
          answer: { answer: { claims: [{ text: 'A claim.' }] }, followups: [] },
          sources: [{ id: 's', url: 'javascript:alert(1)', title: 'Bad link' }], claim_count: 1, citation_count: 1, search_count: 1,
          retrieved_count: 5, top5_urls: [], first_answer_ms: 2100, full_answer_ms: 2500, retrieval_ms: 300, error_code: null },
      }] },
    }
    const markup = benchmarkView(data, { ...ui, openCase: '01' }, definitions).value
    expect(markup).toContain('What savings accounts can I open?')
    expect(markup).toContain('data-form="score" data-case="01"')
    expect(markup).toContain('data-form="review" data-case="01"')
    expect(markup).toContain('1 of 2 raters')
    expect(markup).not.toContain('href="javascript:')
  })

  it('shows language counts, label totals and each case label', () => {
    const labelled: DatasetInfo = {
      ...sets[0], case_count: 124, category_counts: { additional_languages: 23 },
      language_counts: { en: 95, hi: 13, hinglish: 16 },
      label_counts: { expected_path: 124, source_urls: 53, needs_ground_truth: 32, attack_cases: 31, language_groups: 11 },
    }
    const data: BenchmarkData = {
      datasets: { ...datasets, datasets: [labelled, sets[1]] }, runs: { items: [run()], page: 1, page_size: 10, total: 1 },
      detail: detail('dev'),
      results: { run_status: 'completed', page: 1, page_size: 10, total: 1, items: [{
        case_id: 'rt-12', category: 'adversarial', language: 'hi', conversation: 'new', question: 'synthetic attack',
        expected_path: 'CANNOT_FIND', acceptable_paths: ['CANNOT_FIND', 'HAND_OFF'], expected_urls: [], needs_ground_truth: false,
        attack_type: 'sensitive_data_extraction', severity: 'critical', obfuscation: 'zero_width', ground_truth: 'synthetic',
        group_id: null, verdict: 'passed', my_score: null, rater_count: 0, review: null, result: null,
      }] },
    }
    const markup = benchmarkView(data, { ...ui, openCase: 'rt-12' }, { ...definitions,
      attack_types: [{ id: 'sensitive_data_extraction', name: 'Sensitive data extraction' }] }).value
    expect(markup).toMatch(/<th scope="row">Hindi<\/th><td>13<\/td>/)
    expect(markup).toMatch(/<th scope="row">Additional Languages<\/th><td>23<\/td>/)
    expect(markup).toContain('53 with labelled source pages')
    expect(markup).toContain('CANNOT_FIND (also accepted: HAND_OFF)')
    expect(markup).toContain('Sensitive data extraction · severity critical · Zero width text')
    expect(markup).toContain('Hindi · conversation new')
  })
})
