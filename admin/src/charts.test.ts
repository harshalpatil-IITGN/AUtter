import { describe, expect, it } from 'vitest'
import { bars, dataTable, lineChart, niceTicks, stacked } from './charts'
import { delta, improved, metricValue, relative, seconds } from './format'

describe('charts', () => {
  it('chooses round axis ticks', () => {
    expect(niceTicks(100)).toEqual([0, 25, 50, 75, 100])
    expect(niceTicks(7)).toEqual([0, 2, 4, 6, 8])
    expect(niceTicks(0)).toEqual([0, 1])
  })

  it('says so instead of drawing an empty line chart', () => {
    const markup = lineChart({ label: 'Empty', labels: ['a', 'b'], format: String,
      series: [{ name: 'x', cls: 'series-1', points: [{ y: null, tip: '' }, { y: null, tip: '' }] }] }).value
    expect(markup).toContain('No data points in this range.')
  })

  it('draws a target reference line, provisional points and one hover column per position', () => {
    const markup = lineChart({ label: 'Correctness by run', labels: ['#1', '#2', '#3'], format: (v) => `${v}%`, yMax: 100,
      target: { value: 85, label: 'Target ≥85%' },
      series: [{ name: 'Correctness', cls: 'series-1', points: [
        { y: 70, provisional: true, tip: 'run 1' }, { y: null, tip: '' }, { y: 88, tip: 'run 3' }] }] }).value
    expect(markup).toContain('class="target"')
    expect(markup).toContain('Target ≥85%')
    expect(markup.match(/class="hover-col"/g)).toHaveLength(3)
    expect(markup.match(/class="dot series-1 provisional"/g)).toHaveLength(1)
    expect(markup).toContain('aria-label="Correctness by run"')
    expect(markup).toContain('88%')
  })

  it('sizes bars from the data and names every stacked part', () => {
    const markup = bars([{ label: 'A', value: 5, display: '5' }, { label: 'B', value: 10, display: '10' }], 'Bars').value
    expect(markup).toContain('data-w="50.00"')
    expect(markup).toContain('data-w="100.00"')
    const stack = stacked([{ label: 'Simple', total: 4, values: { passed: 1, failed: 3 } }, { label: 'Empty', total: 0, values: {}, note: 'No cases' }],
      [{ key: 'passed', label: 'Passed', cls: 'p' }, { key: 'failed', label: 'Failed', cls: 'f' }], 'Verdicts').value
    expect(stack).toContain('data-w="25.00"')
    expect(stack).toContain('No cases')
    expect(stack).toContain('<li><span class="swatch p" aria-hidden="true"></span>Passed</li>')
  })

  it('offers a table view', () => {
    expect(dataTable('T', ['A'], [[1]]).value).toContain('Show data table')
    expect(dataTable('T', ['A'], []).value).toContain('No rows.')
  })
})

describe('formatting', () => {
  it('formats values in their unit and N/A for missing ones', () => {
    expect(metricValue({ unit: 'percent' }, 87.456)).toBe('87.5%')
    expect(metricValue({ unit: 'seconds' }, 2.5)).toBe('2.50 s')
    expect(metricValue({ unit: 'points' }, 4)).toBe('4.0 pts')
    expect(metricValue({ unit: 'percent' }, null)).toBe('N/A')
    expect(seconds(950)).toBe('950 ms')
    expect(seconds(null)).toBe('N/A')
  })

  it('reads direction from the metric', () => {
    expect(improved({ direction: 'lower' }, -1)).toBe(true)
    expect(improved({ direction: 'higher' }, -1)).toBe(false)
    expect(improved({ direction: 'report' }, 3)).toBeNull()
    expect(delta({ unit: 'percent' }, -2.25)).toBe('−2.3 pts')
  })

  it('describes the last update relative to now', () => {
    const now = Date.parse('2026-12-18T12:00:00Z')
    expect(relative('2026-12-18T11:59:58Z', now)).toBe('just now')
    expect(relative('2026-12-18T11:58:00Z', now)).toBe('2 min ago')
    expect(relative(null, now)).toBe('never')
  })
})
