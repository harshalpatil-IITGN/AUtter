// Decides which requests the chat frontend's dev server hands to the admin portal (admin/dev-mount.ts).
// Production does not use this: nginx serves admin/dist at /admin/ (deploy/nginx-https.conf).

export const ADMIN_BASE = '/admin/'

export type DevRoute = 'admin' | { redirect: string } | null

/** 'admin' for the portal's own paths, a redirect for the bare /admin, and null for everything else. */
export function adminDevRoute(url: string): DevRoute {
  const cut = url.search(/[?#]/)
  const path = cut < 0 ? url : url.slice(0, cut)
  if (path === ADMIN_BASE.slice(0, -1)) return { redirect: ADMIN_BASE + (cut < 0 ? '' : url.slice(cut)) }
  return path.startsWith(ADMIN_BASE) ? 'admin' : null
}
