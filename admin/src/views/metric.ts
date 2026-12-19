import { count, delta, improved, metricValue, sampleLine, seconds, STATUS_ICON, STATUS_TEXT, timestamp, titleCase } from '../format'
import { html, type SafeHtml } from '../html'
import type { MetricCard, MetricDefinition, Percentiles, SecuritySummary, Status } from '../types'

export const EVIDENCE_TEXT: Record<MetricDefinition['evidence'], string> = {
  human: 'Human ratings of benchmark answers',
  labelled: 'Benchmark labels or reviewer judgements',
  automatic: 'Measured automatically',
  mixed: 'Benchmark labels, with reviewer judgements where labels are missing',
}

export function statusChip(status: Status): SafeHtml {
  return html`<span class="status-chip status-${status}"><span class="status-icon" aria-hidden="true">${STATUS_ICON[status]}</span>${STATUS_TEXT[status]}</span>`
}

/** The headline of a card. A target is never shown here, and small samples are labelled provisional. */
export function headline(definition: MetricDefinition, card: MetricCard): SafeHtml {
  if (card.status === 'no_data') {
    return html`<p class="metric-value muted">Not evaluated</p>`
  }
  if (card.status === 'insufficient') {
    return html`<p class="metric-value muted">Insufficient data</p>
      <p class="metric-provisional">Provisional ${metricValue(definition, card.provisional_value)} from ${count(card.sample_count)} of ${count(definition.min_samples)} required. Not a reportable result.</p>`
  }
  return html`<p class="metric-value">${metricValue(definition, card.value)}</p>`
}

export interface LiveContext { latency?: Percentiles; security?: SecuritySummary; rangeLabel: string }

function liveLine(definition: MetricDefinition, live?: LiveContext): SafeHtml | null {
  if (!live) return null
  if (definition.id === 'latency' && live.latency) {
    const value = live.latency
    return html`<p class="metric-live"><span class="live-tag">Live</span> p50 ${seconds(value.p50_ms)} · p95 ${seconds(value.p95_ms)} from ${count(value.samples)} requests, ${live.rangeLabel}</p>`
  }
  if (definition.id === 'attacks_blocked' && live.security) {
    const value = live.security
    return html`<p class="metric-live"><span class="live-tag">Live</span> ${count(value.attacks_blocked)} of ${count(value.attack_attempts)} flagged attempts refused or handed off, ${live.rangeLabel}</p>`
  }
  return null
}

function trendLine(definition: MetricDefinition, card: MetricCard): SafeHtml | null {
  if (!card.trend) return null
  const better = improved(definition, card.trend.delta)
  const word = better === null ? 'Change' : better ? 'Improved' : 'Worse'
  return html`<p class="metric-trend trend-${better === null ? 'flat' : better ? 'up' : 'down'}">
    <span aria-hidden="true">${card.trend.delta > 0 ? '▲' : card.trend.delta < 0 ? '▼' : '■'}</span>
    ${word} ${delta(definition, card.trend.delta)} vs run #${card.trend.previous_run_id} (${metricValue(definition, card.trend.previous_value)})</p>`
}

function detailValue(value: unknown): string {
  if (value === null || value === undefined) return 'N/A'
  if (typeof value === 'number') return Number.isInteger(value) ? count(value) : value.toFixed(2)
  if (typeof value === 'boolean') return value ? 'Yes' : 'No'
  if (typeof value === 'object') {
    return Object.entries(value as Record<string, unknown>)
      .map(([key, item]) => `${titleCase(key)}: ${typeof item === 'object' && item !== null
        ? Object.entries(item as Record<string, unknown>).map(([k, v]) => `${titleCase(k)} ${detailValue(v)}`).join(', ')
        : detailValue(item)}`).join('; ')
  }
  return String(value)
}

export function metricDetail(definition: MetricDefinition, card: MetricCard, open: boolean): SafeHtml {
  const id = `metric-detail-${definition.id}`
  const details = Object.entries(card.details ?? {})
  return html`<div class="metric-detail" id="${id}" role="region" aria-label="${definition.name} explained" data-open="${open}">
    <div class="metric-detail-inner" ${open ? '' : html`inert aria-hidden="true"`}>
      <dl>
        <dt>What it measures</dt><dd>${definition.summary}</dd>
        <dt>Formula</dt><dd><code>${definition.formula}</code></dd>
        <dt>How AUttar calculates it</dt><dd>${definition.calculation}</dd>
        <dt>Data included</dt><dd>${definition.data_included}</dd>
        <dt>Evidence</dt><dd>${EVIDENCE_TEXT[definition.evidence]}</dd>
        <dt>Example</dt><dd>${definition.example}</dd>
        <dt>Target and how to read it</dt><dd><strong>${definition.target_label}.</strong> ${definition.interpretation}</dd>
        <dt>Sample count</dt><dd>${sampleLine(definition, card)}${card.numerator !== null && card.denominator !== null
          ? html` · ${detailValue(card.numerator)} of ${detailValue(card.denominator)}` : ''}</dd>
        <dt>Last evaluation</dt><dd>${card.evaluated_at
          ? html`${timestamp(card.evaluated_at)} · run #${card.run_id} (${card.dataset} set) · formula v${card.formula_version ?? 1}`
          : 'Never evaluated'}</dd>
        ${details.length ? html`<dt>Breakdown</dt><dd><ul class="plain">${details.map(([key, value]) =>
          html`<li>${titleCase(key)}: ${detailValue(value)}</li>`)}</ul></dd>` : ''}
        <dt>Live data</dt><dd>${definition.live_note}</dd>
        <dt>Caveats</dt><dd><ul class="plain">${definition.caveats.map((caveat) => html`<li>${caveat}</li>`)}</ul></dd>
      </dl>
    </div>
  </div>`
}

export function metricCard(definition: MetricDefinition, card: MetricCard, open: boolean, live?: LiveContext): SafeHtml {
  const id = definition.id
  return html`<article class="metric-card card status-border-${card.status}" data-metric="${id}">
    <header class="metric-head">
      <h3><button type="button" class="metric-toggle" data-action="toggle-metric" data-metric="${id}"
        aria-expanded="${open}" aria-controls="metric-detail-${id}" id="metric-toggle-${id}">
        <span class="metric-name">${definition.name}</span>
        <span class="info-icon" aria-hidden="true">i</span>
        <span class="chevron" aria-hidden="true"></span>
        <span class="visually-hidden">${open ? 'Hide' : 'Show'} how this metric is calculated</span>
      </button></h3>
      ${statusChip(card.status)}
    </header>
    ${headline(definition, card)}
    <p class="metric-target">Target ${definition.target_label}</p>
    <p class="metric-sample">${sampleLine(definition, card)}</p>
    <p class="metric-meta">${card.evaluated_at
      ? html`Evaluated ${timestamp(card.evaluated_at)} · run #${card.run_id} (${card.dataset} set)`
      : 'No benchmark evaluation yet'}</p>
    ${trendLine(definition, card)}
    ${liveLine(definition, live)}
    ${metricDetail(definition, card, open)}
  </article>`
}

export function metricGrid(definitions: MetricDefinition[], cards: MetricCard[], expanded: Set<string>, live?: LiveContext): SafeHtml {
  const byId = new Map(cards.map((card) => [card.metric_id, card]))
  return html`<div class="metric-grid">${definitions.map((definition) => {
    const card = byId.get(definition.id)
    return card ? metricCard(definition, card, expanded.has(definition.id), live) : ''
  })}</div>`
}
