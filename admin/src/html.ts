/** Escaped HTML templates. Every interpolated value is escaped unless it is already SafeHtml. */

export class SafeHtml {
  constructor(readonly value: string) {}
  toString(): string { return this.value }
}

const ESCAPES: Record<string, string> = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }

export function escapeHtml(value: unknown): string {
  return String(value).replace(/[&<>"']/g, (char) => ESCAPES[char])
}

function piece(value: unknown): string {
  // Booleans print as "true"/"false" so ARIA and data attributes stay correct; use a ternary for optional markup.
  if (value === null || value === undefined) return ''
  if (value instanceof SafeHtml) return value.value
  if (Array.isArray(value)) return value.map(piece).join('')
  return escapeHtml(value)
}

export function html(strings: TemplateStringsArray, ...values: unknown[]): SafeHtml {
  let out = strings[0]
  values.forEach((value, index) => { out += piece(value) + strings[index + 1] })
  return new SafeHtml(out)
}

/** Only for markup this code builds itself, such as SVG paths from numbers. */
export function trusted(markup: string): SafeHtml {
  return new SafeHtml(markup)
}
