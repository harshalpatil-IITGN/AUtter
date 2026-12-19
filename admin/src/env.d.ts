declare module '*.css' {}

// Vite replaces import.meta.env.BASE_URL with the portal's base, '/admin/'.
interface ImportMetaEnv { readonly BASE_URL: string }
interface ImportMeta { readonly env: ImportMetaEnv }
