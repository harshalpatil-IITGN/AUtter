import config from '../widget/vite.config.ts'
import { mountAdmin } from '../admin/dev-mount.ts'

export default (env: Parameters<typeof config>[0]) => ({
  ...config({ ...env, mode: env.mode === 'mock' ? 'mock' : 'local-api' }),
  // Dev server only: also serve the admin portal at /admin/. Production serves it from nginx.
  plugins: [mountAdmin()],
})
