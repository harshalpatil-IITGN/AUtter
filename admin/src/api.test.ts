import { describe, expect, it } from 'vitest'
import { ApiError, createClient, message, url } from './api'

type Call = { input: string; init: RequestInit }

function fakeFetch(responses: (Response | Error)[]) {
  const calls: Call[] = []
  const fetcher = (async (input: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ input: String(input), init: init ?? {} })
    const next = responses.shift()
    if (next instanceof Error) throw next
    return next ?? new Response(null, { status: 500 })
  }) as typeof fetch
  return { calls, client: createClient(fetcher) }
}

async function failure(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise
  } catch (error) {
    return error as ApiError
  }
  throw new Error('Expected the request to fail')
}

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

describe('admin API client', () => {
  it('reads dashboard data from the admin endpoints with the session cookie and no cache', async () => {
    const { calls, client } = fakeFetch([json({ total_questions: 4 })])
    const data = await client.get<{ total_questions: number }>('/dashboard/overview', { range: '7d', page: undefined })
    expect(data.total_questions).toBe(4)
    expect(calls[0].input).toBe('/v1/admin/dashboard/overview?range=7d')
    expect(calls[0].init.credentials).toBe('same-origin')
    expect(calls[0].init.cache).toBe('no-store')
    expect((calls[0].init.headers as Record<string, string>)['X-AUttar-Admin']).toBeUndefined()
  })

  it('sends the CSRF header and a JSON body on state-changing requests', async () => {
    const { calls, client } = fakeFetch([new Response(null, { status: 204 }), json({ id: 3 }, 202)])
    await expect(client.login('ops', 'secret value')).resolves.toBeUndefined()
    const headers = calls[0].init.headers as Record<string, string>
    expect(calls[0].input).toBe('/v1/admin/auth/login')
    expect(calls[0].init.method).toBe('POST')
    expect(headers['X-AUttar-Admin']).toBe('1')
    expect(headers['Content-Type']).toBe('application/json')
    expect(JSON.parse(String(calls[0].init.body))).toEqual({ username: 'ops', password: 'secret value' })
    await expect(client.post('/benchmark/runs', { dataset: 'dev', confirm: true })).resolves.toEqual({ id: 3 })
  })

  it('turns refusals into typed errors', async () => {
    const { client } = fakeFetch([json({ detail: 'authentication_required' }, 401), json({ fixture: false, code: 'invalid_request' }, 422),
      new Response('oops', { status: 502 }), new TypeError('Failed to fetch')])
    const unauthorized = await failure(client.get('/dashboard/overview'))
    expect(unauthorized).toBeInstanceOf(ApiError)
    expect(unauthorized.unauthorized).toBe(true)
    expect(message(unauthorized)).toBe('Sign in to continue.')
    expect((await failure(client.get('/x'))).code).toBe('invalid_request')
    const gateway = await failure(client.get('/x'))
    expect(gateway.code).toBe('http_502')
    expect(message(gateway)).toBe('The backend could not be reached (bad gateway).')
    const offline = await failure(client.get('/x'))
    expect(offline.offline).toBe(true)
    expect(message(offline)).toBe('The backend could not be reached.')
  })

  it('builds query strings without empty values', () => {
    expect(url('/benchmark/runs/2/results', { page: 2, category: '', verdict: undefined })).toBe('/v1/admin/benchmark/runs/2/results?page=2')
  })
})
