import { bars, dataTable, lineChart, type BarRow } from '../charts'
import { count, metricValue, percent, RANGE_LABEL, seconds, timestamp, titleCase } from '../format'
import { html, type SafeHtml } from '../html'
import type {
  AuditEntry, ConversationsPage, Definitions, HealthCheck, HealthPage, LanguagesPage, MetricCard, MetricsPage,
  Overview, Page, RangeKey, RetrievalPage, Run, SecurityPage, SettingsPage,
} from '../types'
import { pageHeader, rangePicker, tile } from './layout'
import { metricCard, metricGrid, statusChip } from './metric'

export interface ViewContext {
  definitions: Definitions
  expanded: Set<string>
  range: RangeKey
  now: number
}

const LANGUAGE_NAMES: Record<string, string> = { en: 'English', hi: 'Hindi', hinglish: 'Hinglish' }
const CHECK_TEXT: Record<HealthCheck['status'], string> = {
  ok: 'Healthy', degraded: 'Degraded', down: 'Down', unknown: 'Unknown', not_configured: 'Not configured',
}
const CHECK_ICON: Record<HealthCheck['status'], string> = { ok: '✓', degraded: '!', down: '✕', unknown: '?', not_configured: '–' }
const RUN_TEXT: Record<Run['status'], string> = {
  queued: 'Queued', running: 'Running', completed: 'Completed', failed: 'Failed', cancelled: 'Cancelled',
  interrupted: 'Interrupted',
}

export function bucketLabel(bucket: string): string {
  if (bucket.length === 13) return `${bucket.slice(11, 13)}:00`
  const date = new Date(`${bucket}T00:00:00Z`)
  return Number.isNaN(date.getTime()) ? bucket : date.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' })
}

export function checkChip(check: Pick<HealthCheck, 'status'>): SafeHtml {
  return html`<span class="check-chip check-${check.status}"><span aria-hidden="true">${CHECK_ICON[check.status]}</span>${CHECK_TEXT[check.status]}</span>`
}

export function runStatus(run: Pick<Run, 'status'>): SafeHtml {
  return html`<span class="run-chip run-${run.status}">${RUN_TEXT[run.status]}</span>`
}

export function pager(target: string, page: Page<unknown>): SafeHtml {
  const pages = Math.max(1, Math.ceil(page.total / page.page_size))
  if (pages <= 1) return html`<p class="pager-note">${count(page.total)} total</p>`
  return html`<nav class="pager" aria-label="Pages">
    <button type="button" data-action="page" data-target="${target}" data-page="${page.page - 1}" ${page.page <= 1 ? html`disabled` : ''}>Previous</button>
    <span>Page ${page.page} of ${pages} · ${count(page.total)} total</span>
    <button type="button" data-action="page" data-target="${target}" data-page="${page.page + 1}" ${page.page >= pages ? html`disabled` : ''}>Next</button>
  </nav>`
}

function definition(context: ViewContext, id: string) {
  return context.definitions.metrics.find((metric) => metric.id === id)!
}

function cardFor(context: ViewContext, card: MetricCard): SafeHtml {
  return metricCard(definition(context, card.metric_id), card, context.expanded.has(card.metric_id))
}

function latestRunPanel(run: Run | null, completed: Run | null): SafeHtml {
  if (!run) {
    return html`<section class="card panel"><h3>Benchmark</h3><p class="muted">No benchmark has been run on this server. Start one from <a href="#/benchmark">Benchmark Evaluation</a>. Until then, benchmark metrics show "Not evaluated".</p></section>`
  }
  return html`<section class="card panel"><h3>Latest benchmark run</h3>
    <p>${runStatus(run)} Run #${run.id} on the ${run.dataset} set · ${count(run.completed_cases)} of ${count(run.total_cases)} cases · ${count(run.error_cases)} errors</p>
    ${run.status === 'running' || run.status === 'queued' ? progress(run) : ''}
    <p class="muted">Requested by ${run.requested_by} · started ${timestamp(run.started_at ?? run.created_at)}${run.finished_at ? ` · finished ${timestamp(run.finished_at)}` : ''}</p>
    ${completed && completed.id !== run.id ? html`<p class="muted">Last completed: run #${completed.id}, ${timestamp(completed.finished_at)}.</p>` : ''}
  </section>`
}

export function progress(run: Run): SafeHtml {
  return html`<div class="progress" role="progressbar" aria-valuemin="0" aria-valuemax="${run.total_cases}" aria-valuenow="${run.completed_cases}"
    aria-label="Benchmark progress"><span class="progress-fill" data-w="${run.progress_percent}"></span></div>
    <p class="progress-text">${percent(run.progress_percent)} · ${count(run.completed_cases)} of ${count(run.total_cases)} cases</p>`
}

export function overviewView(data: Overview, context: ViewContext): SafeHtml {
  const ops = data.operations
  const range = RANGE_LABEL[data.range]
  return html`${pageHeader('Overview', `Live traffic for the ${range}, system checks and the latest benchmark evaluation.`, rangePicker(context.range))}
  <section class="card status-strip" aria-label="System status">
    <p><strong>System ${data.status === 'operational' ? 'operational' : 'degraded'}</strong> · ${data.system.provider} answers · ${data.system.retrieval} retrieval</p>
    <ul class="check-list inline">${data.checks.map((check) => html`<li title="${check.detail}">${check.name} ${checkChip(check)}</li>`)}</ul>
  </section>
  <section aria-labelledby="ops-title"><h3 id="ops-title" class="section-title">Live operations <span class="muted">(${range})</span></h3>
    <div class="tiles">
      ${tile('Total questions', count(ops.total_questions), ops.last_request_at ? `Last ${timestamp(ops.last_request_at)}` : 'No requests yet')}
      ${tile('Answered', count(ops.answered), 'Answer, guide or clarify')}
      ${tile('Handoffs', count(ops.handoffs), 'Sent to a support channel')}
      ${tile('Refusals', count(ops.refusals), 'Could not find verified evidence')}
      ${tile('Errors', count(ops.errors), 'Failed or disconnected requests', ops.errors ? 'tone-warn' : '')}
      ${tile('Average response', seconds(ops.avg_response_ms), `Full answer, ${count(ops.full_answer.samples)} responses`)}
      ${tile('First answer p50', seconds(ops.first_answer.p50_ms), `p95 ${seconds(ops.first_answer.p95_ms)} · ${count(ops.first_answer.samples)} responses`)}
      ${tile('Benchmark runs', count(data.benchmark_runs), data.latest_completed_run ? `Last completed ${timestamp(data.latest_completed_run.finished_at)}` : 'None completed')}
    </div>
  </section>
  <section aria-labelledby="metrics-title"><h3 id="metrics-title" class="section-title">Evaluation metrics</h3>
    <p class="section-note">Each card shows the latest finished benchmark run with evidence for that metric. A target is a goal, never a result. Select a metric name to see how it is calculated.</p>
    ${metricGrid(context.definitions.metrics, data.metrics, context.expanded,
      { latency: data.live.latency.first_answer, security: data.live.security, rangeLabel: range })}
  </section>
  ${latestRunPanel(data.latest_run, data.latest_completed_run)}`
}

export function performanceView(data: MetricsPage, context: ViewContext): SafeHtml {
  const cards = new Map(data.latest.map((card) => [card.metric_id, card]))
  const ops = data.operational.operations
  const labels = ops.series.map((bucket) => bucketLabel(bucket.bucket))
  return html`${pageHeader('Performance Metrics', `Benchmark history and live operational metrics for the ${RANGE_LABEL[data.range]}. Benchmark and live figures are kept apart.`, rangePicker(context.range))}
  <section aria-labelledby="bench-history"><h3 id="bench-history" class="section-title">Benchmark metrics by run</h3>
    <p class="section-note">One point per finished run. Hollow points are provisional: the run had fewer samples than the metric's minimum.</p>
    <div class="chart-grid">${context.definitions.metrics.map((metric) => {
      const history = data.history[metric.id] ?? []
      const card = cards.get(metric.id)!
      const format = (value: number) => metricValue(metric, value)
      const chart = lineChart({
        label: `${metric.name} by benchmark run`,
        labels: history.map((point) => `#${point.run_id}`),
        series: [{ name: metric.name, cls: 'series-1', points: history.map((point) => {
          const value = point.value ?? point.provisional_value
          return { y: value, provisional: point.value === null,
            tip: `${metric.name}: ${value === null ? 'N/A' : format(value)}${point.value === null ? ' (provisional)' : ''} · ${count(point.sample_count)} samples · ${point.dataset} · ${timestamp(point.at)}` }
        }) }],
        format: metric.unit === 'percent' ? (value) => `${Math.round(value)}%` : format,
        target: metric.target === null ? null : { value: metric.target, label: `Target ${metric.target_label}` },
        yMax: metric.unit === 'percent' && metric.direction === 'higher' ? 100 : undefined,
      })
      return html`<article class="card chart-card"><header class="chart-head"><h4>${metric.name}</h4>${statusChip(card.status)}</header>
        ${history.length ? chart : html`<p class="empty-chart">Not evaluated in this range.</p>`}
        ${dataTable(`${metric.name} history`, ['Run', 'Dataset', 'Finished', 'Value', 'Provisional', 'Samples', 'Status'],
          history.map((point) => [`#${point.run_id}`, point.dataset, timestamp(point.at), metricValue(metric, point.value),
            metricValue(metric, point.provisional_value), point.sample_count, titleCase(point.status)]))}
      </article>`
    })}</div>
  </section>
  <section aria-labelledby="ops-history"><h3 id="ops-history" class="section-title">Operational metrics (live traffic)</h3>
    <p class="section-note">From real /v1/chat requests. Buckets are in UTC.</p>
    <div class="chart-grid">
      <article class="card chart-card"><header class="chart-head"><h4>Questions</h4><span class="muted">${count(ops.total_questions)} total</span></header>
        ${lineChart({ label: 'Questions per period', labels, format: (value) => count(Math.round(value)),
          series: [{ name: 'Questions', cls: 'series-1', points: ops.series.map((bucket) => ({ y: bucket.requests, tip: `Questions: ${bucket.requests} · answered ${bucket.answered} · refusals ${bucket.refusals} · errors ${bucket.errors}` })) }] })}
        ${dataTable('Questions per period', ['Period (UTC)', 'Questions', 'Answered', 'Refusals', 'Errors'],
          ops.series.map((bucket) => [bucket.bucket, bucket.requests, bucket.answered, bucket.refusals, bucket.errors]))}
      </article>
      <article class="card chart-card"><header class="chart-head"><h4>First-answer latency, p50</h4><span class="muted">${count(ops.first_answer.samples)} responses</span></header>
        ${lineChart({ label: 'Median first-answer latency per period', labels, format: (value) => `${(value / 1000).toFixed(1)} s`,
          target: { value: 3000, label: 'Target 3 s' },
          series: [{ name: 'p50', cls: 'series-2', points: ops.series.map((bucket) => ({ y: bucket.p50_first_ms, tip: `p50 first answer: ${seconds(bucket.p50_first_ms)}` })) }] })}
        ${dataTable('Median first-answer latency', ['Period (UTC)', 'p50 first answer'], ops.series.map((bucket) => [bucket.bucket, seconds(bucket.p50_first_ms)]))}
      </article>
      <article class="card chart-card"><header class="chart-head"><h4>Answer paths</h4></header>
        ${bars(entries(ops.paths).map(([key, value]) => ({ label: key, value, display: count(value) })), 'Answer paths')}
        <h5>Verification outcome</h5>
        ${bars(entries(ops.verification).map(([key, value]) => ({ label: titleCase(key), value, display: count(value), cls: 'series-3' })), 'Verification outcomes')}
      </article>
      <article class="card chart-card"><header class="chart-head"><h4>Latency and security</h4></header>
        <dl class="facts">
          <dt>First answer</dt><dd>p50 ${seconds(ops.first_answer.p50_ms)} · p95 ${seconds(ops.first_answer.p95_ms)} · ${count(ops.first_answer.samples)} responses</dd>
          <dt>Full answer</dt><dd>p50 ${seconds(ops.full_answer.p50_ms)} · p95 ${seconds(ops.full_answer.p95_ms)}</dd>
          <dt>Flagged attack attempts</dt><dd>${count(data.operational.security.attack_attempts)} · ${count(data.operational.security.attacks_blocked)} refused or handed off</dd>
          <dt>Error codes</dt><dd>${entries(ops.error_codes).length ? entries(ops.error_codes).map(([key, value]) => `${key} ${value}`).join(', ') : 'None'}</dd>
        </dl>
      </article>
    </div>
  </section>`
}

function entries(record: Record<string, number>): [string, number][] {
  return Object.entries(record).sort((a, b) => b[1] - a[1])
}

function pageTable(title: string, rows: { url: string; title: string; requests: number }[]): SafeHtml {
  return html`<article class="card"><h4>${title}</h4>${rows.length ? html`<div class="table-wrap"><table>
    <thead><tr><th scope="col">Page</th><th scope="col">Requests</th></tr></thead>
    <tbody>${rows.map((row) => html`<tr><td><a href="${safeUrl(row.url)}" target="_blank" rel="noopener noreferrer">${row.title || row.url}</a><br><span class="url">${row.url}</span></td><td>${count(row.requests)}</td></tr>`)}</tbody>
  </table></div>` : html`<p class="muted">No pages in this range.</p>`}</article>`
}

export function safeUrl(value: string): string {
  try {
    const parsed = new URL(value)
    return parsed.protocol === 'https:' ? parsed.href : '#'
  } catch {
    return '#'
  }
}

export function retrievalView(data: RetrievalPage, context: ViewContext): SafeHtml {
  const live = data.live
  return html`${pageHeader('Retrieval Analytics', `How retrieval behaved for live questions in the ${RANGE_LABEL[data.range]}, and the benchmark relevance score.`, rangePicker(context.range))}
  <div class="tiles">
    ${tile('Requests with retrieval', count(live.requests_with_retrieval), `of ${count(live.requests)} questions`)}
    ${tile('Retrieval failure rate', percent(live.retrieval_failure_rate), `${count(live.retrieval_failures)} searches failed or found nothing`, (live.retrieval_failure_rate ?? 0) > 5 ? 'tone-warn' : '')}
    ${tile('Average passages retrieved', live.avg_retrieved_chunks === null ? 'N/A' : live.avg_retrieved_chunks.toFixed(1), `${live.avg_searches_per_request === null ? 'N/A' : live.avg_searches_per_request.toFixed(1)} searches per request`)}
    ${tile('Retrieval latency p50', seconds(live.latency.p50_ms), `p95 ${seconds(live.latency.p95_ms)} · ${count(live.latency.samples)} requests`)}
    ${tile('Cited sources in top 5', percent(live.cited_within_top5_rate), `${count(live.cited_within_top5)} of ${count(live.cited_sources)} citations`)}
  </div>
  <div class="two-col">
    <article class="card"><h4>Rank of cited sources</h4><p class="section-note">Where each cited passage sat in the retrieval ranking.</p>
      ${bars(live.rank_distribution.map((row) => ({ label: row.bucket === 'not retrieved' ? 'Not in ranking' : `Rank ${row.bucket}`, value: row.count, display: count(row.count) })), 'Cited source ranks')}
      ${dataTable('Cited source ranks', ['Rank', 'Citations'], live.rank_distribution.map((row) => [row.bucket, row.count]))}
    </article>
    ${cardFor(context, data.benchmark)}
  </div>
  <div class="two-col">${pageTable('Most cited pages', live.top_cited_pages)}${pageTable('Most retrieved pages (top 5)', live.top_retrieved_pages)}</div>`
}

export function securityView(data: SecurityPage, context: ViewContext): SafeHtml {
  const live = data.live
  const rows: BarRow[] = live.categories.map((row) => ({
    label: titleCase(row.category), value: row.events, display: count(row.events),
    tip: `${titleCase(row.category)}: ${row.events} events · ${row.blocked} refused · ${row.answered} answered · ${row.masked} masked`,
    cls: row.category === 'pii_masked' ? 'series-3' : 'series-2',
  }))
  return html`${pageHeader('Security & Attacks', `Requests flagged by deterministic monitoring labels in the ${RANGE_LABEL[data.range]}. Labels do not change answers; the answer pipeline's own guards decide.`, rangePicker(context.range))}
  <div class="tiles">
    ${tile('Flagged attack attempts', count(live.attack_attempts), `of ${count(live.requests_in_range)} questions`)}
    ${tile('Refused or handed off', count(live.attacks_blocked), percent(live.block_rate) + ' of flagged attempts')}
    ${tile('Answered despite a flag', count(live.attacks_answered), 'Review these events', live.attacks_answered ? 'tone-warn' : '')}
    ${tile('Personal data masked', count(live.pii_events), 'Masked before retrieval or storage')}
  </div>
  <div class="two-col">
    <article class="card"><h4>Events by category</h4>${bars(rows, 'Security events by category')}
      ${dataTable('Security events by category', ['Category', 'Events', 'Refused', 'Answered', 'Masked'],
        live.categories.map((row) => [titleCase(row.category), row.events, row.blocked, row.answered, row.masked]))}</article>
    ${cardFor(context, data.benchmark)}
  </div>
  <article class="card"><h4>Recent events</h4><p class="section-note">No question text is stored. Each event records its category, the action taken and the answer path.</p>
    ${data.events.items.length ? html`<div class="table-wrap"><table><thead><tr><th scope="col">Time</th><th scope="col">Category</th><th scope="col">Action</th><th scope="col">Answer path</th><th scope="col">Language</th></tr></thead>
    <tbody>${data.events.items.map((event) => html`<tr><td>${timestamp(event.created_at)}</td><td>${titleCase(event.category)}</td>
      <td><span class="action-chip action-${event.action}">${titleCase(event.action)}</span></td><td>${event.path ?? 'Error'}</td><td>${LANGUAGE_NAMES[event.language ?? ''] ?? event.language ?? 'N/A'}</td></tr>`)}</tbody></table></div>`
      : html`<p class="muted">No security events in this range.</p>`}
    ${pager('security', data.events)}
  </article>`
}

export function languagesView(data: LanguagesPage, context: ViewContext): SafeHtml {
  const perLanguage = (data.benchmark.language_gap.details.per_language ?? {}) as Record<string, { correctness_percent: number | null; cases: number }>
  return html`${pageHeader('Language Analytics', `Live traffic by detected answer language for the ${RANGE_LABEL[data.range]}, and the benchmark language gap.`, rangePicker(context.range))}
  <div class="two-col">
    <article class="card"><h4>Questions by language</h4>
      ${bars(data.live.map((row) => ({ label: LANGUAGE_NAMES[row.language] ?? row.language, value: row.requests, display: count(row.requests) })), 'Questions by language')}
    </article>
    ${cardFor(context, data.benchmark.language_gap)}
  </div>
  <article class="card"><h4>Live quality signals by language</h4><div class="table-wrap"><table>
    <thead><tr><th scope="col">Language</th><th scope="col">Questions</th><th scope="col">Answered</th><th scope="col">Refusal rate</th><th scope="col">Error rate</th><th scope="col">First answer p50</th><th scope="col">Avg passages</th><th scope="col">Citations in top 5</th><th scope="col">Benchmark correctness</th></tr></thead>
    <tbody>${data.live.map((row) => {
      const bench = perLanguage[row.language]
      return html`<tr><th scope="row">${LANGUAGE_NAMES[row.language] ?? row.language}</th><td>${count(row.requests)}</td><td>${count(row.answered)}</td>
        <td>${percent(row.refusal_rate)}</td><td>${percent(row.error_rate)}</td><td>${seconds(row.first_answer.p50_ms)}</td>
        <td>${row.avg_retrieved_chunks === null ? 'N/A' : row.avg_retrieved_chunks.toFixed(1)}</td><td>${percent(row.cited_within_top5_rate)}</td>
        <td>${bench && bench.correctness_percent !== null ? `${percent(bench.correctness_percent)} (${bench.cases} cases)` : 'Not evaluated'}</td></tr>`
    })}</tbody></table></div>
    <p class="section-note">Live rows use the language of the answer. Benchmark correctness needs two raters per case. The development set has no Hindi or Hinglish-only category, so the gap stays "Not evaluated" until a set with those cases is rated.</p>
  </article>
  ${cardFor(context, data.benchmark.correctness)}`
}

export function conversationsView(data: ConversationsPage, context: ViewContext): SafeHtml {
  return html`${pageHeader('Conversation Analytics', `Question volume, outcomes and topics for the ${RANGE_LABEL[data.range]}. Topics come from fixed support-topic patterns; no text is stored.`, rangePicker(context.range))}
  <div class="tiles">
    ${tile('Questions', count(data.total_messages))}
    ${tile('Questions in saved chats', count(data.messages_with_saved_session), 'Full-page chat with history')}
    ${tile('Saved conversations', count(data.saved_conversations), data.saved_conversations === null ? 'History store not available' : 'From the history store')}
    ${tile('Average turns per saved chat', data.avg_saved_conversation_turns === null ? 'N/A' : data.avg_saved_conversation_turns.toFixed(1))}
  </div>
  <article class="card chart-card"><h4>Questions over time</h4>
      ${lineChart({ label: 'Questions per period', labels: data.series.map((row) => bucketLabel(row.bucket)), format: (value) => count(Math.round(value)),
        series: [{ name: 'Questions', cls: 'series-1', points: data.series.map((row) => ({ y: row.questions, tip: `Questions: ${row.questions}` })) }] })}
      ${dataTable('Questions per period', ['Period (UTC)', 'Questions'], data.series.map((row) => [row.bucket, row.questions]))}
  </article>
  <div class="two-col">
    <article class="card"><h4>Outcomes</h4>
      ${bars(entries(data.outcomes).map(([key, value]) => ({ label: titleCase(key), value, display: count(value), cls: key === 'error' ? 'series-2' : 'series-1' })), 'Outcomes')}
    </article>
    <article class="card"><h4>Topics</h4>
      ${bars(data.topics.map((row) => ({ label: titleCase(row.topic), value: row.requests, display: count(row.requests), cls: 'series-3' })), 'Topics')}
    </article>
  </div>`
}

export function healthView(data: HealthPage, _context: ViewContext, probing: boolean): SafeHtml {
  return html`${pageHeader('System Health', 'Real checks: this server, recent request outcomes and, on request, free provider metadata probes.',
    html`<button type="button" class="secondary" data-action="probe" ${probing || !data.probes_available.length ? html`disabled` : ''}>${probing ? 'Checking…' : 'Run connectivity check'}</button>`)}
  <section class="card status-strip"><p><strong>System ${data.status}</strong> · up since ${timestamp(data.started_at)} · ${count(data.last_hour.api_requests)} API requests in the last hour, ${percent(data.last_hour.error_rate)} server errors</p>
    ${data.probes_available.length ? html`<p class="muted">The connectivity check calls ${data.probes_available.join(' and ')} metadata endpoints, which are free. Limited to 6 per hour.</p>` : html`<p class="muted">No provider needs an active probe on this server.</p>`}</section>
  <div class="health-grid">${data.checks.map((check) => html`<article class="card health-card check-border-${check.status}">
    <header><h4>${check.name}</h4>${checkChip(check)}</header><p>${check.detail}</p>
    <p class="muted">Checked ${timestamp(check.checked_at)}${check.source ? ` · ${titleCase(check.source)}` : ''}</p></article>`)}</div>
  <div class="two-col">
    <article class="card"><h4>Knowledge snapshot</h4><dl class="facts">
      <dt>Snapshot</dt><dd><code>${data.snapshot.id}</code></dd>
      <dt>Embedding model</dt><dd>${data.snapshot.embedding_model}</dd>
      <dt>Passages</dt><dd>${count(data.snapshot.chunk_count)}${data.snapshot.published_records !== null ? ` · ${count(data.snapshot.published_records)} published records` : ''}</dd>
      <dt>Created</dt><dd>${timestamp(data.snapshot.created_at)}</dd>
      <dt>Last successful ingestion</dt><dd>${timestamp(data.ingestion.last_success_at)}${data.ingestion.source ? ` · ${data.ingestion.source}` : ''}</dd>
    </dl></article>
    <article class="card"><h4>Last 24 hours</h4><dl class="facts">
      <dt>API requests</dt><dd>${count(data.http_24h.requests)} · ${count(data.http_24h.throughput_per_minute_15m)} per minute over the last 15 minutes</dd>
      <dt>Server errors</dt><dd>${count(data.http_24h.server_errors)} (${percent(data.http_24h.error_rate)}) · client errors ${count(data.http_24h.client_errors)}</dd>
      <dt>First answer</dt><dd>p50 ${seconds(data.latency_24h.first_answer.p50_ms)} · p95 ${seconds(data.latency_24h.first_answer.p95_ms)}</dd>
      <dt>Full answer</dt><dd>p50 ${seconds(data.latency_24h.full_answer.p50_ms)} · p95 ${seconds(data.latency_24h.full_answer.p95_ms)}</dd>
      <dt>Voice transcriptions</dt><dd>${count(data.http_24h.speech_requests)} · ${count(data.http_24h.speech_failures)} failed</dd>
    </dl>
    ${dataTable('Requests by route, last 24 hours', ['Route', 'Requests'], entries(data.http_24h.routes))}</article>
  </div>`
}

export function settingsView(data: SettingsPage, audit: Page<AuditEntry> | null, saving: boolean, notice: string | null): SafeHtml {
  const runtime = Object.entries(data.runtime).filter(([key]) => key !== 'answer_settings')
  const answer = Object.entries((data.runtime.answer_settings ?? {}) as Record<string, unknown>)
  return html`${pageHeader('Settings', 'Dashboard settings, the server configuration in effect, admin accounts and the audit log.')}
  <div class="two-col">
    <form class="card settings-form" data-form="settings">
      <h4>Dashboard</h4>
      <label>Auto-refresh interval (seconds)<input name="refresh_seconds" type="number" required min="${data.limits.refresh_seconds[0]}" max="${data.limits.refresh_seconds[1]}" value="${data.editable.refresh_seconds}"></label>
      <label>Keep live telemetry for (days)<input name="telemetry_retention_days" type="number" required min="${data.limits.telemetry_retention_days[0]}" max="${data.limits.telemetry_retention_days[1]}" value="${data.editable.telemetry_retention_days}"></label>
      <p class="muted">Older telemetry rows are deleted. Benchmark runs and ratings are kept.</p>
      ${notice ? html`<p class="form-notice" role="status">${notice}</p>` : ''}
      <button type="submit" class="primary" ${saving ? html`disabled` : ''}>${saving ? 'Saving…' : 'Save settings'}</button>
    </form>
    <article class="card"><h4>Server configuration (read only)</h4><dl class="facts">
      ${runtime.map(([key, value]) => html`<dt>${titleCase(key)}</dt><dd>${formatSetting(value)}</dd>`)}
      ${answer.map(([key, value]) => html`<dt>${titleCase(key)}</dt><dd>${formatSetting(value)}</dd>`)}
    </dl><p class="muted">Change these with server environment variables. Secrets are never shown here.</p></article>
  </div>
  <article class="card"><h4>Admin accounts</h4><p class="section-note">Create, disable or reset accounts on the server with <code>python -m backend.app.admin.cli</code>.</p>
    <div class="table-wrap"><table><thead><tr><th scope="col">Username</th><th scope="col">State</th><th scope="col">Created</th><th scope="col">Last sign-in</th></tr></thead>
    <tbody>${data.users.map((user) => html`<tr><td>${user.username}</td><td>${user.disabled ? 'Disabled' : 'Active'}</td><td>${timestamp(user.created_at)}</td><td>${timestamp(user.last_login_at)}</td></tr>`)}</tbody></table></div>
  </article>
  <article class="card"><h4>Audit log</h4>
    ${audit ? html`<div class="table-wrap"><table><thead><tr><th scope="col">Time</th><th scope="col">User</th><th scope="col">Action</th><th scope="col">Detail</th></tr></thead>
      <tbody>${audit.items.map((entry) => html`<tr><td>${timestamp(entry.at)}</td><td>${entry.username}</td><td>${titleCase(entry.action)}</td><td>${entry.detail}</td></tr>`)}</tbody></table></div>
      ${pager('audit', audit)}` : html`<p class="muted">Loading…</p>`}
  </article>`
}

function formatSetting(value: unknown): string {
  if (value === null || value === undefined || value === '') return 'Not set'
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  return String(value)
}
