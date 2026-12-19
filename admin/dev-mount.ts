import { fileURLToPath } from 'node:url'
import type { Plugin, ViteDevServer } from 'vite'
import adminConfig from './vite.config.ts'
import { adminDevRoute } from './src/dev-route.ts'

// Runs the admin portal inside another Vite dev server (the chat frontend's), so one command serves
// the chat app at / and the portal at /admin/ on the same port. Development only: production serves
// admin/dist from nginx. Both apps send /v1 to the API through the host server's proxy.

const root = fileURLToPath(new URL('.', import.meta.url))
// admin/ has no node_modules, so load the widget's Vite: the same copy the dev script runs.
const vite = new URL('../widget/node_modules/vite/dist/node/index.js', import.meta.url).href

export function mountAdmin(): Plugin {
  let admin: ViteDevServer | undefined
  return {
    name: 'auttar-admin-mount',
    apply: 'serve',
    async configureServer(server) {
      const { createServer } = (await import(vite)) as typeof import('vite')
      const config = adminConfig({ command: 'serve', mode: 'development', isPreview: false, isSsrBuild: false })
      const current = await createServer({
        ...config,
        configFile: false,
        root,
        clearScreen: false,
        server: {
          ...config.server,
          middlewareMode: true,
          port: server.config.server.port,
          // Live reload for the portal over the host's port; its socket path is /admin/.
          ws: server.httpServer ? { server: server.httpServer } : false,
        },
      })
      admin = current
      server.middlewares.use((req, res, next) => {
        const route = adminDevRoute(req.url ?? '/')
        if (route === 'admin') return current.middlewares(req, res, next)
        if (!route) return next()
        res.statusCode = 302
        res.setHeader('Location', route.redirect)
        res.end()
      })
    },
    async closeServer() {
      await admin?.close()
      admin = undefined
    },
  }
}
