/**
 * Small chart builders. Line charts are SVG with a hover column per x position; bars are HTML rows
 * whose widths are applied from data-w by applyWidths(), so no inline style attribute is emitted.
 * Every chart comes with a table view, and a series is never identified by colour alone.
 */

import { html, trusted, type SafeHtml } from './html'

export interface LinePoint { y: number | null; provisional?: boolean; tip: string }
export interface LineSeries { name: string; cls: string; points: LinePoint[] }

export interface LineOptions {
  label: string
  labels: string[]
  series: LineSeries[]
  format: (value: number) => string
  target?: { value: number; label: string } | null
  yMax?: number
  width?: number
  height?: number
}

const PAD = { top: 14, right: 74, bottom: 26, left: 44 }

export function niceTicks(max: number, count = 4): number[] {
  if (!(max > 0)) return [0, 1]
  const raw = max / count
  const magnitude = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((factor) => factor * magnitude).find((value) => value >= raw) ?? raw
  const ticks: number[] = []
  for (let value = 0; value <= max + step * 0.001; value += step) ticks.push(Number(value.toFixed(6)))
  if (ticks[ticks.length - 1] < max) ticks.push(Number((ticks[ticks.length - 1] + step).toFixed(6)))
  return ticks
}

function round(value: number): string {
  return value.toFixed(1)
}

export function lineChart(options: LineOptions): SafeHtml {
  const width = options.width ?? 480
  const height = options.height ?? 200
  const values = options.series.flatMap((series) => series.points.map((point) => point.y))
    .filter((value): value is number => value !== null)
  if (!values.length) {
    return html`<p class="empty-chart">No data points in this range.</p>`
  }
  const ceiling = options.yMax ?? Math.max(...values, options.target?.value ?? 0) * 1.1
  const ticks = niceTicks(ceiling)
  const top = ticks[ticks.length - 1]
  const plotW = width - PAD.left - PAD.right
  const plotH = height - PAD.top - PAD.bottom
  const count = options.labels.length
  const x = (index: number) => PAD.left + (count <= 1 ? plotW / 2 : (plotW * index) / (count - 1))
  const y = (value: number) => PAD.top + plotH - (plotH * value) / top
  const parts: string[] = []
  for (const tick of ticks) {
    parts.push(`<line class="grid" x1="${PAD.left}" x2="${width - PAD.right}" y1="${round(y(tick))}" y2="${round(y(tick))}"/>`)
    parts.push(`<text class="axis" x="${PAD.left - 6}" y="${round(y(tick) + 4)}" text-anchor="end">${escapeSvg(options.format(tick))}</text>`)
  }
  const every = Math.max(1, Math.ceil(count / 6))
  options.labels.forEach((label, index) => {
    if (index % every === 0 || index === count - 1) {
      parts.push(`<text class="axis" x="${round(x(index))}" y="${height - 8}" text-anchor="middle">${escapeSvg(label)}</text>`)
    }
  })
  if (options.target) {
    const ty = round(y(Math.min(options.target.value, top)))
    parts.push(`<line class="target" x1="${PAD.left}" x2="${width - PAD.right}" y1="${ty}" y2="${ty}"/>`)
    parts.push(`<text class="target-label" x="${width - PAD.right + 4}" y="${Number(ty) + 4}">${escapeSvg(options.target.label)}</text>`)
  }
  for (const series of options.series) {
    let path = ''
    series.points.forEach((point, index) => {
      if (point.y === null) return
      path += `${path && series.points[index - 1]?.y !== null ? 'L' : 'M'}${round(x(index))},${round(y(point.y))}`
    })
    if (path) parts.push(`<path class="line ${series.cls}" d="${path}"/>`)
    series.points.forEach((point, index) => {
      if (point.y === null) return
      if (count <= 40 || index === count - 1) {
        parts.push(`<circle class="dot ${series.cls}${point.provisional ? ' provisional' : ''}" cx="${round(x(index))}" cy="${round(y(point.y))}" r="4"/>`)
      }
    })
    const last = [...series.points].reverse().find((point) => point.y !== null)
    const lastIndex = series.points.lastIndexOf(last as LinePoint)
    if (last && last.y !== null && options.series.length <= 2) {
      parts.push(`<text class="end-label" x="${round(x(lastIndex) + 8)}" y="${round(y(last.y) + 4)}">${escapeSvg(options.format(last.y))}</text>`)
    }
  }
  const column = count <= 1 ? plotW : plotW / (count - 1)
  options.labels.forEach((label, index) => {
    const tip = [label, ...options.series.map((series) => series.points[index]?.tip).filter(Boolean)].join('\n')
    const left = Math.max(PAD.left, x(index) - column / 2)
    const right = Math.min(width - PAD.right, x(index) + column / 2)
    parts.push(`<g class="hover-col" data-tip="${escapeSvg(tip)}"><rect class="hit" x="${round(left)}" y="${PAD.top}" width="${round(Math.max(right - left, 6))}" height="${plotH}"/><line class="crosshair" x1="${round(x(index))}" x2="${round(x(index))}" y1="${PAD.top}" y2="${PAD.top + plotH}"/></g>`)
  })
  return html`<svg class="chart" viewBox="0 0 ${width} ${height}" role="img" aria-label="${options.label}">${trusted(parts.join(''))}</svg>`
}

function escapeSvg(value: string): string {
  return value.replace(/[&<>"']/g, (char) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char] as string)
}

export interface BarRow { label: string; value: number; display: string; tip?: string; cls?: string }

/** Horizontal bars from one baseline. The value prints at the bar's end in the text colour. */
export function bars(rows: BarRow[], label: string, max?: number): SafeHtml {
  if (!rows.length) return html`<p class="empty-chart">No data in this range.</p>`
  const top = max ?? Math.max(...rows.map((row) => row.value), 0)
  return html`<div class="bars" role="list" aria-label="${label}">${rows.map((row) => html`
    <div class="bar-row" role="listitem" data-tip="${row.tip ?? `${row.label}: ${row.display}`}">
      <span class="bar-label" title="${row.label}">${row.label}</span>
      <span class="bar-track"><span class="bar ${row.cls ?? 'series-1'}" data-w="${top > 0 ? ((row.value / top) * 100).toFixed(2) : '0'}"></span></span>
      <span class="bar-value">${row.display}</span>
    </div>`)}</div>`
}

export interface StackKey { key: string; label: string; cls: string }
export interface StackRow { label: string; total: number; values: Record<string, number>; note?: string }

/** One bar per row, split into parts with a surface gap; a legend names every part. */
export function stacked(rows: StackRow[], keys: StackKey[], label: string): SafeHtml {
  return html`<div class="stacked" aria-label="${label}">
    <ul class="legend">${keys.map((key) => html`<li><span class="swatch ${key.cls}" aria-hidden="true"></span>${key.label}</li>`)}</ul>
    ${rows.map((row) => html`<div class="stack-row" data-tip="${[row.label, ...keys.map((key) => `${key.label}: ${row.values[key.key] ?? 0}`)].join('\n')}">
      <span class="bar-label">${row.label}</span>
      <span class="stack-track">${row.total > 0
        ? keys.filter((key) => (row.values[key.key] ?? 0) > 0).map((key) => html`<span class="segment ${key.cls}" data-w="${(((row.values[key.key] ?? 0) / row.total) * 100).toFixed(2)}"></span>`)
        : html`<span class="stack-empty">${row.note ?? 'No cases'}</span>`}</span>
      <span class="bar-value">${row.total}</span>
    </div>`)}
  </div>`
}

export function dataTable(caption: string, headers: string[], rows: (string | number)[][]): SafeHtml {
  return html`<details class="table-view"><summary>Show data table</summary>
    <div class="table-wrap"><table><caption>${caption}</caption>
      <thead><tr>${headers.map((header) => html`<th scope="col">${header}</th>`)}</tr></thead>
      <tbody>${rows.length ? rows.map((row) => html`<tr>${row.map((cell) => html`<td>${cell}</td>`)}</tr>`)
        : html`<tr><td colspan="${headers.length}">No rows.</td></tr>`}</tbody>
    </table></div></details>`
}

/** Apply bar widths after render. Runs in the browser only. */
export function applyWidths(root: ParentNode): void {
  root.querySelectorAll<HTMLElement>('[data-w]').forEach((element) => {
    element.style.width = `${Math.max(0, Math.min(100, Number(element.dataset.w) || 0))}%`
  })
}
