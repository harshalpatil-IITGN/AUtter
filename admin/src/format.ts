import type { MetricCard, MetricDefinition, Status } from './types'

export const STATUS_TEXT: Record<Status, string> = {
  met: 'Target met', missed: 'Target missed', attention: 'Needs attention',
  insufficient: 'Insufficient data', no_data: 'Not evaluated', reported: 'Reported',
}
export const STATUS_ICON: Record<Status, string> = {
  met: '✓', missed: '✕', attention: '!', insufficient: '…', no_data: '–', reported: 'i',
}

const numberFormat = new Intl.NumberFormat('en-IN')

export function count(value: number | null | undefined): string {
  return value === null || value === undefined ? 'N/A' : numberFormat.format(value)
}

export function percent(value: number | null | undefined, digits = 1): string {
  return value === null || value === undefined ? 'N/A' : `${value.toFixed(digits)}%`
}

export function seconds(ms: number | null | undefined): string {
  if (ms === null || ms === undefined) return 'N/A'
  return ms < 1000 ? `${Math.round(ms)} ms` : `${(ms / 1000).toFixed(2)} s`
}

/** A metric value in its own unit. Never called with a target. */
export function metricValue(definition: Pick<MetricDefinition, 'unit'>, value: number | null | undefined): string {
  if (value === null || value === undefined) return 'N/A'
  if (definition.unit === 'percent') return `${value.toFixed(1)}%`
  if (definition.unit === 'seconds') return value < 0.995 ? `${Math.round(value * 1000)} ms` : `${value.toFixed(2)} s`
  return `${value.toFixed(1)} pts`
}

export function delta(definition: Pick<MetricDefinition, 'unit'>, change: number): string {
  const sign = change > 0 ? '+' : change < 0 ? '−' : '±'
  const size = Math.abs(change)
  const unit = definition.unit === 'seconds' ? ' s' : ' pts'
  return `${sign}${definition.unit === 'seconds' ? size.toFixed(2) : size.toFixed(1)}${unit}`
}

/** Whether a change is an improvement for this metric, or null when direction does not apply. */
export function improved(definition: Pick<MetricDefinition, 'direction'>, change: number): boolean | null {
  if (change === 0 || definition.direction === 'report') return null
  return definition.direction === 'higher' ? change > 0 : change < 0
}

export function timestamp(value: string | null | undefined): string {
  if (!value) return 'Never'
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return 'Unknown'
  return date.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })
}

export function relative(value: string | null | undefined, now = Date.now()): string {
  if (!value) return 'never'
  const seconds_ = Math.round((now - new Date(value).getTime()) / 1000)
  if (!Number.isFinite(seconds_)) return 'unknown'
  if (seconds_ < 5) return 'just now'
  if (seconds_ < 60) return `${seconds_} s ago`
  if (seconds_ < 3600) return `${Math.floor(seconds_ / 60)} min ago`
  if (seconds_ < 86400) return `${Math.floor(seconds_ / 3600)} h ago`
  return `${Math.floor(seconds_ / 86400)} d ago`
}

/** The single line a card shows for its sample: never a value without its count. */
export function sampleLine(definition: MetricDefinition, card: MetricCard): string {
  if (card.status === 'no_data') return `0 ${definition.sample_unit}; needs at least ${definition.min_samples}`
  return `${count(card.sample_count)} ${definition.sample_unit} (minimum ${definition.min_samples})`
}

export const RANGE_LABEL: Record<string, string> = { '24h': 'last 24 hours', '7d': 'last 7 days', '30d': 'last 30 days', all: 'all time' }

const ACRONYMS: Record<string, string> = { pii: 'PII', api: 'API', url: 'URL', urls: 'URLs', id: 'ID', http: 'HTTP', sse: 'SSE' }

export function titleCase(value: string): string {
  return value.replace(/[_-]+/g, ' ').replace(/\b[a-z]+\b/g, (word) => ACRONYMS[word] ?? word).replace(/^\w/, (char) => char.toUpperCase())
}
