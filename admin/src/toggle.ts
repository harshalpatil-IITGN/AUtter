/** Metric explanation accordion: open and close in place so the CSS transition runs. */

export function nextExpanded(expanded: ReadonlySet<string>, id: string): Set<string> {
  const next = new Set(expanded)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  return next
}

/** Update one card's button and panel without re-rendering the page. */
export function applyToggle(card: Element, open: boolean): void {
  const button = card.querySelector('.metric-toggle')
  const panel = card.querySelector('.metric-detail')
  const inner = card.querySelector('.metric-detail-inner')
  button?.setAttribute('aria-expanded', String(open))
  const hint = button?.querySelector('.visually-hidden')
  if (hint) hint.textContent = `${open ? 'Hide' : 'Show'} how this metric is calculated`
  panel?.setAttribute('data-open', String(open))
  if (open) {
    inner?.removeAttribute('inert')
    inner?.removeAttribute('aria-hidden')
  } else {
    inner?.setAttribute('inert', '')
    inner?.setAttribute('aria-hidden', 'true')
  }
}
