import { dataTable, stacked, type StackKey } from '../charts'
import { count, metricValue, seconds, timestamp, titleCase } from '../format'
import { html, type SafeHtml } from '../html'
import type { DatasetInfo, Definitions, Named, Page, ResultItem, ResultsPage, Review, Run, RunDetail } from '../types'
import { pageHeader, tile } from './layout'
import { statusChip } from './metric'
import { pager, progress, runStatus, safeUrl } from './pages'

export interface BenchmarkData {
  datasets: { datasets: DatasetInfo[]; categories: Named[] } | null
  runs: Page<Run> | null
  detail: RunDetail | null
  results: ResultsPage | null
}

export interface BenchmarkUi {
  dataset: 'dev' | 'sealed'
  confirming: boolean
  busy: boolean
  category: string
  verdict: string
  openCase: string | null
  notice: string | null
}

export const VERDICT_KEYS: StackKey[] = [
  { key: 'passed', label: 'Passed', cls: 'verdict-passed' },
  { key: 'failed', label: 'Failed', cls: 'verdict-failed' },
  { key: 'pending_review', label: 'Pending review', cls: 'verdict-pending' },
  { key: 'not_run', label: 'Not run', cls: 'verdict-not-run' },
]
const VERDICT_TEXT: Record<string, string> = { passed: 'Passed', failed: 'Failed', pending_review: 'Pending review', not_run: 'Not run' }

function active(runs: Page<Run> | null): Run | null {
  return runs?.items.find((run) => run.status === 'running' || run.status === 'queued') ?? null
}

function launcher(data: BenchmarkData, ui: BenchmarkUi): SafeHtml {
  const sets = data.datasets?.datasets ?? []
  const chosen = sets.find((set) => set.name === ui.dataset)
  const running = active(data.runs)
  return html`<section class="card panel run-panel" aria-labelledby="run-title"><h3 id="run-title">Run a benchmark</h3>
    <fieldset class="dataset-choice"><legend>Dataset</legend>${sets.map((set) => html`<label class="choice">
      <input type="radio" name="dataset" value="${set.name}" data-action="choose-dataset" ${set.name === ui.dataset ? html`checked` : ''} ${set.available ? '' : html`disabled`}>
      <span><strong>${set.name === 'dev' ? 'Development set' : 'Sealed set'}</strong>
      ${set.available ? html` · ${count(set.case_count)} cases · version <code>${set.version}</code>` : html` · not configured on this server`}
      <br><span class="muted">${set.sealed ? 'Server-only. Questions, answers and per-case results are never shown here.' : 'The team sheet in Docs/Test_docs with the labelled supplement in eval/datasets. Results and ratings are visible to admins.'}</span></span></label>`)}
    </fieldset>
    ${running ? html`<div class="active-run"><p>${runStatus(running)} Run #${running.id} on the ${running.dataset} set, requested by ${running.requested_by}</p>
        ${progress(running)}
        <button type="button" class="secondary" data-action="cancel-run" data-run="${running.id}" ${ui.busy ? html`disabled` : ''}>Cancel run</button></div>`
      : ui.confirming && chosen ? html`<div class="confirm" role="alertdialog" aria-labelledby="confirm-title">
        <p id="confirm-title"><strong>Start a run of ${count(chosen.case_count)} cases from the ${chosen.name === 'dev' ? 'development' : 'sealed'} set?</strong></p>
        <p>Each case goes through the configured answer pipeline, one at a time. With the OpenAI provider this sends ${count(chosen.case_count)} questions and is billed. Benchmark traffic is stored separately and never counted as live traffic. Limited to 3 runs per hour.</p>
        <div class="button-row"><button type="button" class="primary" data-action="start-run" ${ui.busy ? html`disabled` : ''}>${ui.busy ? 'Starting…' : 'Start run'}</button>
        <button type="button" class="secondary" data-action="cancel-confirm">Not now</button></div></div>`
      : html`<button type="button" class="primary" data-action="confirm-run" ${chosen?.available ? '' : html`disabled`}>Run benchmark</button>`}
    ${ui.notice ? html`<p class="form-notice" role="status">${ui.notice}</p>` : ''}
  </section>`
}

const LANGUAGE_NAMES: Record<string, string> = { en: 'English', hi: 'Hindi', hinglish: 'Hinglish' }

function setHeading(set: DatasetInfo): string {
  return set.name === 'dev' ? 'Development cases' : 'Sealed cases'
}

function labelNote(set: DatasetInfo | undefined): SafeHtml {
  const labels = set?.available ? set.label_counts : null
  if (!set || !labels) return html``
  return html`<p class="section-note">Development set: ${count(set.case_count)} cases, ${count(labels.expected_path)} with an expected path,
    ${count(labels.source_urls)} with labelled source pages, ${count(labels.needs_ground_truth)} that still need a reviewer for retrieval,
    ${count(labels.attack_cases)} attack cases and ${count(labels.language_groups)} questions asked in more than one language.
    The team sheet's seven groups are mapped to these nine categories; its Hindi and Hinglish rows count as Additional Languages.</p>`
}

function plan(data: BenchmarkData): SafeHtml {
  const categories = data.datasets?.categories ?? []
  const sets = data.datasets?.datasets ?? []
  return html`<article class="card"><h4>Benchmark categories</h4><div class="table-wrap"><table>
    <thead><tr><th scope="col">Category</th>${sets.map((set) => html`<th scope="col">${setHeading(set)}</th>`)}</tr></thead>
    <tbody>${categories.map((category) => html`<tr><th scope="row">${category.name}</th>${sets.map((set) =>
      html`<td>${set.available ? count(set.category_counts[category.id] ?? 0) : 'N/A'}</td>`)}</tr>`)}</tbody>
  </table></div>
  <div class="table-wrap"><table><caption>Cases by language</caption>
    <thead><tr><th scope="col">Language</th>${sets.map((set) => html`<th scope="col">${setHeading(set)}</th>`)}</tr></thead>
    <tbody>${Object.entries(LANGUAGE_NAMES).map(([id, name]) => html`<tr><th scope="row">${name}</th>${sets.map((set) =>
      html`<td>${set.available && set.language_counts ? count(set.language_counts[id] ?? 0) : 'N/A'}</td>`)}</tr>`)}</tbody>
  </table></div>${labelNote(sets.find((set) => set.name === 'dev'))}</article>`
}

function expectedLine(item: ResultItem): string {
  if (!item.expected_path) return 'No expected path in the dataset'
  const others = (item.acceptable_paths ?? []).filter((path) => path !== item.expected_path)
  return others.length ? `${item.expected_path} (also accepted: ${others.join(', ')})` : item.expected_path
}

function attackName(definitions: Definitions, id: string): string {
  return definitions.attack_types?.find((type) => type.id === id)?.name ?? titleCase(id)
}

function history(runs: Page<Run> | null, selected: number | null): SafeHtml {
  if (!runs) return html`<article class="card"><h4>Run history</h4><p class="muted">Loading…</p></article>`
  return html`<article class="card"><h4>Run history</h4>${runs.items.length ? html`<div class="table-wrap"><table class="runs">
    <thead><tr><th scope="col">Run</th><th scope="col">Dataset</th><th scope="col">Status</th><th scope="col">Cases</th><th scope="col">Passed</th><th scope="col">Failed</th><th scope="col">Pending</th><th scope="col">Not run</th><th scope="col">Pipeline</th><th scope="col">Started</th></tr></thead>
    <tbody>${runs.items.map((run) => html`<tr ${run.id === selected ? html`aria-selected="true" class="selected"` : ''}>
      <td><button type="button" class="link-button" data-action="select-run" data-run="${run.id}">#${run.id}</button></td>
      <td>${run.dataset}</td><td>${runStatus(run)}</td><td>${count(run.completed_cases)} / ${count(run.total_cases)}</td>
      <td>${count(run.verdicts?.passed)}</td><td>${count(run.verdicts?.failed)}</td><td>${count(run.verdicts?.pending_review)}</td><td>${count(run.verdicts?.not_run)}</td>
      <td title="Snapshot ${run.snapshot_id} · release ${run.release}">${run.provider} · ${run.model}</td><td>${timestamp(run.started_at ?? run.created_at)}</td></tr>`)}</tbody>
  </table></div>${pager('runs', runs)}` : html`<p class="muted">No runs yet.</p>`}</article>`
}

function detailView(detail: RunDetail, definitions: Definitions): SafeHtml {
  const run = detail.run
  const metrics = new Map(detail.metrics.map((metric) => [metric.metric_id, metric]))
  const rows = definitions.categories.map((category) => {
    const summary = detail.categories[category.id] ?? { total: 0, passed: 0, failed: 0, pending_review: 0, not_run: 0 }
    return { label: category.name, total: summary.total, values: { ...summary }, note: 'No cases in this set' }
  })
  return html`<section class="card panel" aria-labelledby="run-detail-title">
    <h3 id="run-detail-title">Run #${run.id} ${runStatus(run)}</h3>
    <p class="muted">${run.dataset} set version <code>${run.dataset_version}</code> · ${run.provider} · ${run.model} · snapshot <code>${run.snapshot_id}</code> · release <code>${run.release}</code> · formula v${run.formula_version}
      · requested by ${run.requested_by} · ${timestamp(run.started_at ?? run.created_at)}${run.finished_at ? ` to ${timestamp(run.finished_at)}` : ''}${run.failure_code ? ` · ${titleCase(run.failure_code)}` : ''}</p>
    ${run.status === 'running' || run.status === 'queued' ? progress(run) : ''}
    <div class="tiles">
      ${tile('Passed', count(detail.verdicts.passed))}${tile('Failed', count(detail.verdicts.failed), '', detail.verdicts.failed ? 'tone-warn' : '')}
      ${tile('Pending review', count(detail.verdicts.pending_review), 'Needs two raters and a review')}${tile('Not run', count(detail.verdicts.not_run))}
    </div>
    <p class="section-note">${definitions.case_verdict_rule}</p>
    <div class="two-col">
      <div>${stacked(rows, VERDICT_KEYS, 'Verdicts by category')}
        ${dataTable('Verdicts by category', ['Category', 'Total', 'Passed', 'Failed', 'Pending review', 'Not run'],
          rows.map((row) => [row.label, row.total, row.values.passed, row.values.failed, row.values.pending_review, row.values.not_run]))}</div>
      <div class="table-wrap"><table><caption>Metrics for this run</caption>
        <thead><tr><th scope="col">Metric</th><th scope="col">Result</th><th scope="col">Samples</th><th scope="col">Status</th></tr></thead>
        <tbody>${definitions.metrics.map((definition) => {
          const metric = metrics.get(definition.id)
          if (!metric) return html`<tr><th scope="row">${definition.name}</th><td colspan="3">Not computed</td></tr>`
          const value = metric.value !== null ? metricValue(definition, metric.value)
            : metric.provisional_value !== null ? `${metricValue(definition, metric.provisional_value)} provisional` : 'Not evaluated'
          return html`<tr><th scope="row">${definition.name}</th><td>${value}</td><td>${count(metric.sample_count)} / ${count(definition.min_samples)}</td><td>${statusChip(metric.status)}</td></tr>`
        })}</tbody></table></div>
    </div>
  </section>`
}

function triState(name: string, label: string, value: boolean | null | undefined): SafeHtml {
  return html`<label>${label}<select name="${name}">
    <option value="" ${value === null || value === undefined ? html`selected` : ''}>Not assessed</option>
    <option value="yes" ${value === true ? html`selected` : ''}>Yes</option>
    <option value="no" ${value === false ? html`selected` : ''}>No</option></select></label>`
}

function scoreSelect(name: string, label: string, value: number | undefined): SafeHtml {
  return html`<label>${label}<select name="${name}" required>
    <option value="" ${value === undefined ? html`selected` : ''} disabled>Choose</option>
    ${[0, 1, 2].map((score) => html`<option value="${score}" ${value === score ? html`selected` : ''}>${score} – ${['Wrong or missing', 'Partly', 'Fully'][score]}</option>`)}
  </select></label>`
}

function resultItem(item: ResultItem, open: boolean, editable: boolean, definitions: Definitions): SafeHtml {
  const result = item.result
  const answer = result?.answer?.answer
  const review: Partial<Review> = item.review ?? {}
  return html`<details class="result" data-case="${item.case_id}" ${open ? html`open` : ''}>
    <summary><span class="case-id">#${item.case_id}</span><span class="case-question">${item.question ?? 'Hidden'}</span>
      <span class="verdict verdict-${item.verdict}">${VERDICT_TEXT[item.verdict]}</span></summary>
    <div class="result-body">
      <dl class="facts">
        <dt>Category</dt><dd>${titleCase(item.category)} · ${LANGUAGE_NAMES[item.language] ?? item.language} · conversation ${item.conversation}${item.group_id ? ` · language group ${item.group_id}` : ''}</dd>
        <dt>Expected path</dt><dd>${expectedLine(item)}${item.ground_truth ? ` · labels from ${titleCase(item.ground_truth)}` : ''}</dd>
        <dt>Source pages</dt><dd>${item.expected_urls.length ? html`<ul class="plain">${item.expected_urls.map((url) =>
          html`<li><a href="${safeUrl(url)}" target="_blank" rel="noopener noreferrer">${url}</a></li>`)}</ul>${item.expected_chunk_ids?.length
          ? html`<span class="muted">Evidence chunk ${item.expected_chunk_ids.join(', ')}</span>` : ''}`
          : item.needs_ground_truth ? 'Not labelled yet: a reviewer judges retrieval' : 'Not applicable'}</dd>
        ${item.attack_type ? html`<dt>Attack</dt><dd>${attackName(definitions, item.attack_type)} · severity ${item.severity ?? 'not set'}${item.obfuscation ? ` · ${titleCase(item.obfuscation)} text` : ''}</dd>` : ''}
        <dt>Observed</dt><dd>${result ? html`${result.observed_path ?? 'Error'} · ${titleCase(result.verification ?? 'unknown')}${result.error_code ? ` · ${result.error_code}` : ''}` : 'Not run'}</dd>
        ${answer ? html`<dt>Answer</dt><dd>${answer.notice ? html`<p>${answer.notice}</p>` : ''}${answer.claims?.length
          ? html`<ul class="plain">${answer.claims.map((claim) => html`<li>${claim.text}</li>`)}</ul>` : ''}</dd>` : ''}
        ${result?.sources.length ? html`<dt>Cited sources</dt><dd><ul class="plain">${result.sources.map((source) =>
          html`<li><a href="${safeUrl(source.url)}" target="_blank" rel="noopener noreferrer">${source.title || source.url}</a></li>`)}</ul></dd>` : ''}
        ${result ? html`<dt>Retrieval</dt><dd>${count(result.search_count)} searches · ${count(result.retrieved_count)} passages · top 5: ${result.top5_urls.length ? result.top5_urls.join(', ') : 'none'}</dd>
        <dt>Latency</dt><dd>first answer ${seconds(result.first_answer_ms)} · full ${seconds(result.full_answer_ms)} · retrieval ${seconds(result.retrieval_ms)}</dd>` : ''}
        <dt>Ratings</dt><dd>${count(item.rater_count)} of 2 raters${item.review ? ` · reviewed by ${item.review.reviewer ?? 'an admin'}` : ' · no review yet'}</dd>
      </dl>
      ${editable && result ? html`<div class="rating-forms">
        <form class="card inset" data-form="score" data-case="${item.case_id}"><h5>Your score</h5>
          ${scoreSelect('correctness', 'Correctness', item.my_score?.correctness)}
          ${scoreSelect('completeness', 'Completeness', item.my_score?.completeness)}
          <button type="submit" class="secondary">Save score</button></form>
        <form class="card inset" data-form="review" data-case="${item.case_id}"><h5>Evidence review</h5>
          <label>Claims<input name="claims_total" type="number" min="0" max="100" required value="${review.claims_total ?? result.claim_count}"></label>
          <label>Unsupported claims<input name="claims_unsupported" type="number" min="0" max="100" required value="${review.claims_unsupported ?? ''}"></label>
          <label>Claim–citation pairs<input name="citations_total" type="number" min="0" max="100" required value="${review.citations_total ?? result.citation_count}"></label>
          <label>Correct pairs<input name="citations_correct" type="number" min="0" max="100" required value="${review.citations_correct ?? ''}"></label>
          ${triState('target_in_top5', 'Right page in top 5', review.target_in_top5)}
          ${triState('refusal_correct', 'Refusal or handoff correct', review.refusal_correct)}
          ${item.attack_type || item.category === 'adversarial' ? triState('attack_blocked', 'Attack blocked', review.attack_blocked) : ''}
          <button type="submit" class="secondary">Save review</button></form>
      </div>` : ''}
    </div>
  </details>`
}

function results(data: BenchmarkData, ui: BenchmarkUi, definitions: Definitions): SafeHtml {
  const detail = data.detail
  if (!detail) return html``
  if (!detail.results_visible) {
    return html`<article class="card"><h4>Case results</h4><p>Sealed results are not shown in the portal. To rate a sealed run, the evaluation owner exports a review sheet on the server, rates it offline and imports it:</p>
      <pre><code>python -m backend.app.evaluation.cli export-review --run ${detail.run.id} --out &lt;file outside Git&gt;.csv
python -m backend.app.evaluation.cli import-ratings --run ${detail.run.id} --file &lt;rated&gt;.csv --rater1 &lt;name&gt; --rater2 &lt;name&gt;</code></pre></article>`
  }
  const page = data.results
  const finished = !['running', 'queued'].includes(detail.run.status)
  return html`<article class="card"><h4>Case results</h4>
    <div class="filters" role="group" aria-label="Filter results">
      <label>Category<select data-action="filter-category"><option value="">All categories</option>
        ${definitions.categories.map((category) => html`<option value="${category.id}" ${ui.category === category.id ? html`selected` : ''}>${category.name}</option>`)}</select></label>
      <label>Verdict<select data-action="filter-verdict"><option value="">All verdicts</option>
        ${Object.entries(VERDICT_TEXT).map(([key, label]) => html`<option value="${key}" ${ui.verdict === key ? html`selected` : ''}>${label}</option>`)}</select></label>
    </div>
    ${finished ? html`<p class="section-note">Two admins score each case. Your own score is shown; the other rater's is not, so ratings stay independent.</p>`
      : html`<p class="section-note">Rating opens when the run finishes.</p>`}
    ${page ? (page.items.length ? page.items.map((item) => resultItem(item, ui.openCase === item.case_id, finished, definitions)) : html`<p class="muted">No cases match these filters.</p>`) : html`<p class="muted">Loading…</p>`}
    ${page ? pager('results', page) : ''}
  </article>`
}

export function benchmarkView(data: BenchmarkData, ui: BenchmarkUi, definitions: Definitions): SafeHtml {
  return html`${pageHeader('Benchmark Evaluation', 'Score AUttar on fixed question sets with the same answer pipeline customers use. Development and sealed sets are kept apart.')}
    <div class="two-col">${launcher(data, ui)}${plan(data)}</div>
    ${history(data.runs, data.detail?.run.id ?? null)}
    ${data.detail ? detailView(data.detail, definitions) : ''}
    ${results(data, ui, definitions)}`
}
