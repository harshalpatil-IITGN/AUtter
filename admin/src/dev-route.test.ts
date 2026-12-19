import { describe, expect, it } from 'vitest'
import { adminDevRoute } from './dev-route'

describe('adminDevRoute', () => {
  it('redirects the bare /admin to /admin/ and keeps the query', () => {
    expect(adminDevRoute('/admin')).toEqual({ redirect: '/admin/' })
    expect(adminDevRoute('/admin?range=7d')).toEqual({ redirect: '/admin/?range=7d' })
  })

  it('hands the portal and its modules to the admin server', () => {
    for (const url of ['/admin/', '/admin/index.html', '/admin/src/main.ts?t=1', '/admin/@vite/client', '/admin/brand/favicon.svg']) {
      expect(adminDevRoute(url)).toBe('admin')
    }
  })

  it('leaves the chat app and the API to the chat server', () => {
    for (const url of ['/', '/index.html', '/src/main.ts', '/brand/favicon.svg', '/administrator', '/Admin/', '/v1/health', '/v1/admin/auth/session']) {
      expect(adminDevRoute(url)).toBeNull()
    }
  })
})
