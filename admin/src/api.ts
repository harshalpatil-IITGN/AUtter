/**
 * Admin API client. The session lives in an HttpOnly cookie the browser sends for /v1/admin only;
 * this code never sees or stores it, and holds no keys. State-changing calls send the CSRF header.
 */

export const API_BASE = '/v1/admin'
export const CSRF_HEADER = 'X-AUttar-Admin'

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string) {
    super(code)
    this.name = 'ApiError'
  }

  get unauthorized(): boolean { return this.status === 401 }
  get offline(): boolean { return this.status === 0 }
}

type Fetch = typeof fetch

export interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT'
  body?: unknown
  query?: Record<string, string | number | undefined>
  signal?: AbortSignal
}

export function url(path: string, query?: RequestOptions['query']): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== undefined && value !== '') params.set(key, String(value))
  }
  const search = params.toString()
  return API_BASE + path + (search ? '?' + search : '')
}

export function createClient(fetcher: Fetch = (...args) => fetch(...args)) {
  async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
    const method = options.method ?? 'GET'
    const headers: Record<string, string> = { Accept: 'application/json' }
    if (method !== 'GET') headers[CSRF_HEADER] = '1'
    if (options.body !== undefined) headers['Content-Type'] = 'application/json'
    let response: Response
    try {
      response = await fetcher(url(path, options.query), {
        method, headers, credentials: 'same-origin', cache: 'no-store', redirect: 'error',
        body: options.body === undefined ? undefined : JSON.stringify(options.body), signal: options.signal,
      })
    } catch (error) {
      if (error instanceof DOMException && error.name === 'AbortError') throw error
      throw new ApiError(0, 'network_unavailable')
    }
    if (response.status === 204) return undefined as T
    let payload: unknown = null
    try {
      payload = await response.json()
    } catch {
      payload = null
    }
    if (!response.ok) {
      const record = payload as { detail?: unknown; code?: unknown } | null
      const code = typeof record?.detail === 'string' ? record.detail
        : typeof record?.code === 'string' ? record.code : `http_${response.status}`
      throw new ApiError(response.status, code)
    }
    return payload as T
  }

  return {
    request,
    get: <T>(path: string, query?: RequestOptions['query'], signal?: AbortSignal) => request<T>(path, { query, signal }),
    login: (username: string, password: string) =>
      request<void>('/auth/login', { method: 'POST', body: { username, password } }),
    logout: () => request<void>('/auth/logout', { method: 'POST' }),
    post: <T>(path: string, body?: unknown) => request<T>(path, { method: 'POST', body }),
    put: <T>(path: string, body: unknown) => request<T>(path, { method: 'PUT', body }),
  }
}

export type Client = ReturnType<typeof createClient>

const MESSAGES: Record<string, string> = {
  invalid_credentials: 'The username or password is incorrect.',
  too_many_attempts: 'Too many sign-in attempts. Wait 15 minutes and try again.',
  csrf_header_required: 'The request was refused by the security check. Reload the page.',
  same_origin_required: 'Open the portal from its own address, not from another site.',
  authentication_required: 'Sign in to continue.',
  session_expired: 'Your session expired. Sign in again.',
  network_unavailable: 'The backend could not be reached.',
  http_502: 'The backend could not be reached (bad gateway).',
  http_503: 'The backend is unavailable right now.',
  http_504: 'The backend did not answer in time.',
  benchmark_running: 'A benchmark is already running.',
  benchmark_rate_limited: 'Benchmark runs are limited to 3 per hour.',
  dataset_unavailable: 'That dataset is not available on this server.',
  probe_rate_limited: 'Connectivity checks are limited to 6 per hour.',
  sealed_results_hidden: 'Sealed results are never shown in the portal.',
  run_in_progress: 'Wait for the run to finish before rating it.',
  run_not_active: 'That run is no longer active.',
  invalid_request: 'Some values are missing or out of range.',
}

export function message(error: unknown): string {
  if (error instanceof ApiError) return MESSAGES[error.code] ?? `The request failed (${error.code}).`
  return 'Something went wrong. Try again.'
}
