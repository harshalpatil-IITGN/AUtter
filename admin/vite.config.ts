import { fileURLToPath } from 'node:url'
import config from '../widget/vite.config.ts'

// Reuse the widget's proxy (/v1 -> 127.0.0.1:AUTTAR_WIDGET_API_PORT, default 8010) and its installed tools.
const vitest = fileURLToPath(new URL('../widget/node_modules/vitest/dist/index.js', import.meta.url))

export default (env: Parameters<typeof config>[0]) => {
  const base = config({ ...env, mode: 'local-api' })
  return {
    ...base,
    // The portal always lives at /admin/: in production on the API's origin (deploy/nginx-https.conf), and
    // in development inside the chat frontend's dev server (dev-mount.ts).
    base: '/admin/',
    // Keep Vite's cache with the widget's tools so no admin/node_modules folder appears.
    cacheDir: fileURLToPath(new URL('../widget/node_modules/.vite-admin', import.meta.url)),
    build: { outDir: 'dist', emptyOutDir: true },
    resolve: { alias: { vitest } },
    test: { include: ['src/**/*.test.ts'], environment: 'node' },
  }
}
