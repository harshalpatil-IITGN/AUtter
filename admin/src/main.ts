import './style.css'
import { ApiError, createClient, message } from './api'
import { applyWidths } from './charts'
import { relative, timestamp } from './format'
import { html, type SafeHtml } from './html'
import type {
  AuditEntry, ConversationsPage, Definitions, DatasetInfo, HealthPage, LanguagesPage, MetricsPage, Named, Overview,
  Page, RangeKey, ResultsPage, RetrievalPage, Run, RunDetail, SecurityPage, Session, SettingsPage,
} from './types'
import { benchmarkView, type BenchmarkData, type BenchmarkUi } from './views/benchmark'
import { banner, header, loginView, routeFromHash, sidebar, type Connection, type RouteId } from './views/layout'
import {
  conversationsView, healthView, languagesView, overviewView, performanceView, retrievalView, securityView, settingsView,
} from './views/pages'
import { applyToggle, nextExpanded } from './toggle'

const api = createClient()
const app = document.querySelector<HTMLElement>('#app')!
const tooltip = document.querySelector<HTMLElement>('#tooltip')!
const INACTIVE_MS = 25 * 60 * 1000
const DEFAULT_RANGE: Partial<Record<RouteId, RangeKey>> = { performance: '30d' }

interface State {
  session: Session | null
  definitions: Definitions | null
  route: RouteId
  ranges: Partial<Record<RouteId, RangeKey>>
  pages: Partial<Record<string, number>>
  expanded: Set<string>
  connection: Connection
  failures: number
  lastUpdated: string | null
  userPaused: boolean
  lastActivity: number
  data: Partial<Record<RouteId, unknown>>
  error: string | null
  sidebarCollapsed: boolean
  bench: BenchmarkUi & { selectedRun: number | null }
  benchData: BenchmarkData
  audit: Page<AuditEntry> | null
  probing: boolean
  saving: boolean
  settingsNotice: string | null
  pendingRender: boolean
}

const state: State = {
  session: null, definitions: null, route: routeFromHash(location.hash), ranges: {}, pages: {}, expanded: new Set(),
  connection: 'connected', failures: 0, lastUpdated: null, userPaused: false, lastActivity: Date.now(), data: {},
  error: null, sidebarCollapsed: window.matchMedia('(max-width: 900px)').matches,
  bench: { dataset: 'dev', confirming: false, busy: false, category: '', verdict: '', openCase: null, notice: null, selectedRun: null },
  benchData: { datasets: null, runs: null, detail: null, results: null },
  audit: null, probing: false, saving: false, settingsNotice: null, pendingRender: false,
}
let timer: number | undefined
let inFlight: AbortController | undefined
let lastRendered = ''

function range(route: RouteId = state.route): RangeKey {
  return state.ranges[route] ?? DEFAULT_RANGE[route] ?? '24h'
}

function pausedReason(): string | null {
  if (state.userPaused) return 'by you'
  if (document.hidden) return 'tab hidden'
  if (Date.now() - state.lastActivity > INACTIVE_MS) return 'inactive'
  return null
}

// Rendering -------------------------------------------------------------------
function renderLogin(error: string | null = null, busy = false): void {
  stopPolling()
  state.session = null
  lastRendered = ''
  app.innerHTML = loginView(error, busy).value
  app.querySelector<HTMLInputElement>('input[name="username"]')?.focus()
}

function renderShell(): void {
  app.innerHTML = html`<div class="layout${state.sidebarCollapsed ? ' nav-collapsed' : ''}">
    ${sidebar(state.route, state.sidebarCollapsed)}
    <div class="main-column"><div id="header-slot"></div><div id="banner-slot"></div><main id="content" tabindex="-1"><p class="muted">Loading…</p></main></div>
  </div>`.value
  lastRendered = ''
  renderHeader()
}

/** Replace a slot's markup only when it changed, keeping keyboard focus on the same control. */
const slotMarkup = new WeakMap<Element, string>()

/** Replace a slot only when its markup changed; `compare` lets callers ignore parts that are updated in place. */
function patch(slot: Element | null, markup: string, compare = markup): void {
  if (!slot || slotMarkup.get(slot) === compare) return
  const key = slot.contains(document.activeElement) ? focusKey(document.activeElement) : null
  slot.innerHTML = markup
  slotMarkup.set(slot, compare)
  if (key) slot.querySelector<HTMLElement>(key)?.focus({ preventScroll: true })
}

function renderHeader(): void {
  if (!state.session) return
  const reason = pausedReason()
  const markup = header({
    session: state.session, connection: state.connection, lastUpdated: state.lastUpdated,
    refreshSeconds: state.session.refresh_seconds, paused: reason !== null, pausedReason: reason, now: Date.now(),
  }).value
  // The "Updated ... ago" text changes every second; update it in place so the header buttons are not rebuilt.
  patch(document.querySelector('#header-slot'), markup, markup.replace(/<strong id="updated-ago">[^<]*<\/strong>/, ''))
  const ago = document.querySelector('#updated-ago')
  const text = relative(state.lastUpdated, Date.now())
  if (ago && ago.textContent !== text) ago.textContent = text
  document.querySelector('#updated-item')?.setAttribute('title', state.lastUpdated ? timestamp(state.lastUpdated) : 'No successful update yet')
  patch(document.querySelector('#banner-slot'), banner(state.connection, state.error).value)
}

function view(): SafeHtml | null {
  const definitions = state.definitions
  if (!definitions) return null
  const context = { definitions, expanded: state.expanded, range: range(), now: Date.now() }
  const data = state.data[state.route]
  switch (state.route) {
    case 'overview': return data ? overviewView(data as Overview, context) : null
    case 'performance': return data ? performanceView(data as MetricsPage, context) : null
    case 'benchmark': return benchmarkView(state.benchData, state.bench, definitions)
    case 'retrieval': return data ? retrievalView(data as RetrievalPage, context) : null
    case 'security': return data ? securityView(data as SecurityPage, context) : null
    case 'languages': return data ? languagesView(data as LanguagesPage, context) : null
    case 'conversations': return data ? conversationsView(data as ConversationsPage, context) : null
    case 'health': return data ? healthView(data as HealthPage, context, state.probing) : null
    case 'settings': return data ? settingsView(data as SettingsPage, state.audit, state.saving, state.settingsNotice) : null
  }
}

function editing(content: HTMLElement): boolean {
  const active = document.activeElement
  return !!active && content.contains(active) && !!active.closest('form') && active.matches('input, select, textarea')
}

function focusKey(element: Element | null): string | null {
  if (!(element instanceof HTMLElement)) return null
  if (element.id) return `#${CSS.escape(element.id)}`
  const action = element.dataset.action
  if (!action) return null
  const extra = ['range', 'metric', 'run', 'page', 'target'].map((key) => element.dataset[key] !== undefined
    ? `[data-${key}="${CSS.escape(element.dataset[key]!)}"]` : '').join('')
  return `[data-action="${CSS.escape(action)}"]${extra}`
}

function renderContent(force = false): void {
  renderHeader()
  const content = document.querySelector<HTMLElement>('#content')
  if (!content) return
  const markup = view()
  if (!markup) return
  if (!force && markup.value === lastRendered) return
  if (!force && editing(content)) {
    state.pendingRender = true
    return
  }
  const key = focusKey(document.activeElement)
  content.innerHTML = markup.value
  lastRendered = markup.value
  state.pendingRender = false
  applyWidths(content)
  if (key) content.querySelector<HTMLElement>(key)?.focus({ preventScroll: true })
}

// Data loading ----------------------------------------------------------------
async function loadBenchmark(signal: AbortSignal): Promise<void> {
  const bench = state.bench
  const [datasets, runs] = await Promise.all([
    api.get<{ datasets: DatasetInfo[]; categories: Named[] }>('/benchmark/datasets', undefined, signal),
    api.get<Page<Run>>('/benchmark/runs', { page: state.pages.runs ?? 1, page_size: 10 }, signal),
  ])
  state.benchData.datasets = datasets
  state.benchData.runs = runs
  if (!datasets.datasets.find((set) => set.name === bench.dataset)?.available) {
    bench.dataset = datasets.datasets.find((set) => set.available)?.name ?? 'dev'
  }
  const selected = bench.selectedRun ?? runs.items[0]?.id ?? null
  if (selected === null) {
    state.benchData.detail = null
    state.benchData.results = null
    return
  }
  const detail = await api.get<RunDetail>(`/benchmark/runs/${selected}`, undefined, signal)
  state.benchData.detail = detail
  if (detail.results_visible) {
    state.benchData.results = await api.get<ResultsPage>(`/benchmark/runs/${selected}/results`, {
      page: state.pages.results ?? 1, page_size: 10, category: bench.category || undefined, verdict: bench.verdict || undefined,
    }, signal)
  } else {
    state.benchData.results = null
  }
}

async function load(signal: AbortSignal): Promise<void> {
  const route = state.route
  const query = { range: range(route) }
  switch (route) {
    case 'overview': state.data.overview = await api.get<Overview>('/dashboard/overview', query, signal); break
    case 'performance': state.data.performance = await api.get<MetricsPage>('/dashboard/metrics', query, signal); break
    case 'benchmark': await loadBenchmark(signal); break
    case 'retrieval': state.data.retrieval = await api.get<RetrievalPage>('/dashboard/retrieval', query, signal); break
    case 'security': state.data.security = await api.get<SecurityPage>('/dashboard/security',
      { ...query, page: state.pages.security ?? 1, page_size: 20 }, signal); break
    case 'languages': state.data.languages = await api.get<LanguagesPage>('/dashboard/languages', query, signal); break
    case 'conversations': state.data.conversations = await api.get<ConversationsPage>('/dashboard/conversations', query, signal); break
    case 'health': state.data.health = await api.get<HealthPage>('/dashboard/health', undefined, signal); break
    case 'settings': {
      const [settings, audit] = await Promise.all([
        api.get<SettingsPage>('/dashboard/settings', undefined, signal),
        api.get<Page<AuditEntry>>('/dashboard/audit', { page: state.pages.audit ?? 1, page_size: 20 }, signal),
      ])
      state.data.settings = settings
      state.audit = audit
    }
  }
  const session = await api.get<Session>('/auth/session', undefined, signal)
  state.session = session
}

async function refresh(): Promise<void> {
  inFlight?.abort()
  const controller = new AbortController()
  inFlight = controller
  try {
    await load(controller.signal)
    if (controller.signal.aborted) return
    state.failures = 0
    state.connection = 'connected'
    state.lastUpdated = new Date().toISOString()
    renderContent()
  } catch (error) {
    if (controller.signal.aborted || (error instanceof DOMException && error.name === 'AbortError')) return
    if (error instanceof ApiError && error.unauthorized) {
      renderLogin(message(error))
      return
    }
    state.failures += 1
    state.connection = state.failures >= 2 ? 'disconnected' : 'reconnecting'
    renderHeader()
    const content = document.querySelector<HTMLElement>('#content')
    if (content && !view()) {
      content.innerHTML = html`<p class="muted">This page could not be loaded: ${message(error)} It retries automatically.</p>`.value
      lastRendered = ''
    }
  } finally {
    if (inFlight === controller) inFlight = undefined
  }
}

function schedule(): void {
  window.clearTimeout(timer)
  if (!state.session) return
  const seconds = Math.max(5, state.session.refresh_seconds || 5)
  // Back off while the backend is unreachable, up to one minute.
  const delay = state.failures ? Math.min(60, seconds * 2 ** Math.min(state.failures, 4)) : seconds
  timer = window.setTimeout(async () => {
    if (pausedReason() === null) await refresh()
    else renderHeader()
    schedule()
  }, delay * 1000)
}

function stopPolling(): void {
  window.clearTimeout(timer)
  inFlight?.abort()
}

async function refreshNow(): Promise<void> {
  await refresh()
  schedule()
}

async function boot(): Promise<void> {
  try {
    state.session = await api.get<Session>('/auth/session')
    state.definitions = await api.get<Definitions>('/dashboard/definitions')
  } catch (error) {
    if (error instanceof ApiError && error.unauthorized) {
      renderLogin()
    } else {
      app.innerHTML = html`<main class="login-shell"><div class="card login-card"><h1>Backend unavailable</h1>
        <p>${message(error)} Check that the AUttar API is running, then retry.</p>
        <button type="button" class="primary" data-action="boot">Retry</button></div></main>`.value
    }
    return
  }
  renderShell()
  await refreshNow()
}

// Actions ---------------------------------------------------------------------
async function act(task: () => Promise<void>): Promise<void> {
  try {
    await task()
  } catch (error) {
    if (error instanceof ApiError && error.unauthorized) {
      renderLogin(message(error))
      return
    }
    state.error = message(error)
    renderHeader()
    window.setTimeout(() => { state.error = null; renderHeader() }, 8000)
  }
}

function navigate(): void {
  const route = routeFromHash(location.hash)
  if (route === state.route && lastRendered) return
  state.route = route
  state.error = null
  lastRendered = ''
  if (!state.session) return
  document.querySelectorAll('#sidebar a').forEach((link) => {
    const current = link.getAttribute('href') === `#/${route}`
    if (current) link.setAttribute('aria-current', 'page')
    else link.removeAttribute('aria-current')
  })
  const content = document.querySelector<HTMLElement>('#content')
  if (content) {
    // Show the last data for this section straight away; the refresh below replaces it.
    if (view()) renderContent(true)
    else content.innerHTML = '<p class="muted">Loading…</p>'
    content.focus({ preventScroll: true })
  }
  void refreshNow()
}

function setPage(target: string, page: number): void {
  state.pages[target] = Math.max(1, page)
  if (target === 'results') state.bench.openCase = null
  void refreshNow()
}

function setSidebar(collapsed: boolean): void {
  state.sidebarCollapsed = collapsed
  document.querySelector('.layout')?.classList.toggle('nav-collapsed', collapsed)
  document.querySelector('#sidebar')?.classList.toggle('collapsed', collapsed)
}

// Narrow screens start with the icon rail; widening the window does not reopen a rail the user closed.
window.matchMedia('(max-width: 900px)').addEventListener('change', (event) => { if (event.matches) setSidebar(true) })

const handlers: Record<string, (element: HTMLElement) => void | Promise<void>> = {
  boot: () => boot(),
  retry: () => refreshNow(),
  logout: () => act(async () => {
    await api.logout()
    renderLogin('You signed out.')
  }),
  'toggle-sidebar': () => setSidebar(!state.sidebarCollapsed),
  'toggle-refresh': () => {
    state.userPaused = !state.userPaused
    renderHeader()
    if (!state.userPaused) void refreshNow()
  },
  'toggle-metric': (element) => {
    const id = element.dataset.metric!
    state.expanded = nextExpanded(state.expanded, id)
    const open = state.expanded.has(id)
    const card = element.closest('.metric-card')
    if (card) applyToggle(card, open)
    lastRendered = view()?.value ?? lastRendered
  },
  'set-range': (element) => {
    state.ranges[state.route] = element.dataset.range as RangeKey
    state.pages.security = 1
    void refreshNow()
  },
  page: (element) => setPage(element.dataset.target!, Number(element.dataset.page)),
  probe: () => act(async () => {
    state.probing = true
    renderContent(true)
    try {
      await api.post('/dashboard/health/probe')
    } finally {
      state.probing = false
    }
    await refreshNow()
  }),
  'select-run': (element) => {
    state.bench.selectedRun = Number(element.dataset.run)
    state.bench.openCase = null
    state.pages.results = 1
    void refreshNow()
  },
  'confirm-run': () => { state.bench.confirming = true; state.bench.notice = null; renderContent(true) },
  'cancel-confirm': () => { state.bench.confirming = false; renderContent(true) },
  'start-run': () => act(async () => {
    state.bench.busy = true
    renderContent(true)
    try {
      const run = await api.post<Run>('/benchmark/runs', { dataset: state.bench.dataset, confirm: true })
      state.bench.selectedRun = run.id
      state.bench.notice = `Run #${run.id} started.`
      state.pages.runs = 1
      state.pages.results = 1
    } finally {
      state.bench.busy = false
      state.bench.confirming = false
    }
    await refreshNow()
  }),
  'cancel-run': (element) => act(async () => {
    state.bench.busy = true
    try {
      await api.post(`/benchmark/runs/${element.dataset.run}/cancel`)
      state.bench.notice = 'Cancellation requested. The current case finishes first.'
    } finally {
      state.bench.busy = false
    }
    await refreshNow()
  }),
}

document.addEventListener('click', (event) => {
  const element = (event.target as Element).closest<HTMLElement>('[data-action]')
  if (!element || element.matches('input, select')) return
  const handler = handlers[element.dataset.action!]
  if (handler) {
    event.preventDefault()
    void handler(element)
  }
})

document.addEventListener('change', (event) => {
  const element = event.target as HTMLInputElement | HTMLSelectElement
  const action = element.dataset.action
  if (action === 'choose-dataset') {
    state.bench.dataset = element.value as 'dev' | 'sealed'
    state.bench.confirming = false
    renderContent(true)
  } else if (action === 'filter-category' || action === 'filter-verdict') {
    if (action === 'filter-category') state.bench.category = element.value
    else state.bench.verdict = element.value
    setPage('results', 1)
  }
})

document.addEventListener('toggle', (event) => {
  const details = event.target as HTMLDetailsElement
  if (!details.matches?.('details.result')) return
  const id = details.dataset.case ?? null
  if (details.open) state.bench.openCase = id
  else if (state.bench.openCase === id) state.bench.openCase = null
}, true)

function triState(value: FormDataEntryValue | null): boolean | null {
  return value === 'yes' ? true : value === 'no' ? false : null
}

document.addEventListener('submit', (event) => {
  const form = event.target as HTMLFormElement
  const kind = form.dataset.form
  if (!kind) return
  event.preventDefault()
  const data = new FormData(form)
  if (kind === 'login') {
    const username = String(data.get('username') ?? '').trim()
    const password = String(data.get('password') ?? '')
    if (!username || !password) {
      renderLogin('Enter your username and password.')
      return
    }
    renderLogin(null, true)
    void api.login(username, password).then(boot, (error) => renderLogin(message(error)))
    return
  }
  if (!form.reportValidity()) return
  const runId = state.benchData.detail?.run.id
  if (kind === 'settings') {
    void act(async () => {
      state.saving = true
      renderContent(true)
      try {
        const saved = await api.put<{ editable: SettingsPage['editable'] }>('/dashboard/settings', {
          refresh_seconds: Number(data.get('refresh_seconds')), telemetry_retention_days: Number(data.get('telemetry_retention_days')),
        })
        if (state.session) state.session.refresh_seconds = saved.editable.refresh_seconds
        state.settingsNotice = 'Settings saved.'
      } finally {
        state.saving = false
      }
      await refreshNow()
    })
  } else if ((kind === 'score' || kind === 'review') && runId !== undefined) {
    const caseId = form.dataset.case!
    const body = kind === 'score'
      ? { correctness: Number(data.get('correctness')), completeness: Number(data.get('completeness')) }
      : {
          claims_total: Number(data.get('claims_total')), claims_unsupported: Number(data.get('claims_unsupported')),
          citations_total: Number(data.get('citations_total')), citations_correct: Number(data.get('citations_correct')),
          target_in_top5: triState(data.get('target_in_top5')), refusal_correct: triState(data.get('refusal_correct')),
          attack_blocked: triState(data.get('attack_blocked')),
        }
    void act(async () => {
      await api.put(`/benchmark/runs/${runId}/results/${encodeURIComponent(caseId)}/${kind}`, body)
      state.bench.notice = `${kind === 'score' ? 'Score' : 'Review'} saved for case #${caseId}.`
      ;(document.activeElement as HTMLElement | null)?.blur()
      await refreshNow()
    })
  }
})

document.addEventListener('focusout', () => {
  window.setTimeout(() => {
    const content = document.querySelector<HTMLElement>('#content')
    if (state.pendingRender && content && !editing(content)) renderContent()
  }, 0)
})

// Tooltip: the hover layer for charts and bars.
document.addEventListener('mouseover', (event) => {
  const target = (event.target as Element).closest<HTMLElement | SVGElement>('[data-tip]')
  if (!target) {
    tooltip.hidden = true
    return
  }
  tooltip.textContent = target.getAttribute('data-tip')
  tooltip.hidden = false
})
document.addEventListener('mousemove', (event) => {
  if (tooltip.hidden) return
  const x = Math.min(event.clientX + 14, window.innerWidth - tooltip.offsetWidth - 8)
  const y = Math.min(event.clientY + 14, window.innerHeight - tooltip.offsetHeight - 8)
  tooltip.style.transform = `translate(${Math.max(8, x)}px, ${Math.max(8, y)}px)`
})
document.addEventListener('mouseleave', () => { tooltip.hidden = true })

for (const type of ['pointerdown', 'keydown', 'wheel', 'touchstart']) {
  document.addEventListener(type, () => {
    const wasInactive = Date.now() - state.lastActivity > INACTIVE_MS
    state.lastActivity = Date.now()
    if (wasInactive && state.session) void refreshNow()
  }, { passive: true })
}
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && state.session) void refreshNow()
})
window.addEventListener('hashchange', navigate)
window.setInterval(() => { if (state.session) renderHeader() }, 1000)

void boot()
