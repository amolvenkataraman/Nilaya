/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { createRequire } from 'node:module'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import type { Plugin, ProxyOptions, Rollup } from 'vite'

const DJANGO = process.env.DJANGO_URL || 'http://127.0.0.1:8000'
const PORT = Number(process.env.VITE_PORT || 5173)
const outDir = fileURLToPath(new URL('./dist/', import.meta.url))
// The apps' SDK (src/sdk/): '@nilaya/sdk' and its entry points '@nilaya/sdk/ui', '/charts', '/map' (tsconfig.json paths too).
const sdk = fileURLToPath(new URL('./src/sdk/', import.meta.url))

// Django owns the API, admin, feeds, media and signed photo files; every other path is the app
// (nilaya/spa.py does the same in production). The dev server rewrites Origin/Referer so Django's
// CSRF origin check accepts unsafe requests made through the proxy; cookies pass through.
const toDjango: ProxyOptions = {
  target: DJANGO,
  changeOrigin: true,
  configure(proxy) {
    proxy.on('proxyReq', (req) => {
      if (req.getHeader('origin')) req.setHeader('origin', DJANGO)
      const ref = req.getHeader('referer')
      if (typeof ref === 'string') req.setHeader('referer', ref.replace(/^https?:\/\/[^/]+/, DJANGO))
    })
  },
}

// Page URLs (anything not proxied and not a Vite or /static/app/ file) get the app's index.html.
function spaFallback(): Plugin {
  const own = /^\/(?:static\/app\/|@|src\/|node_modules\/|__)/
  return {
    name: 'nilaya-spa-fallback',
    configureServer(server) {
      server.middlewares.use((req, _res, next) => {
        if (req.method === 'GET' && !own.test(req.url ?? '') && req.headers.accept?.includes('text/html'))
          req.url = '/static/app/index.html'
        next()
      })
    },
  }
}

// What installed apps share with the app (docs/APPS.md › The web side of an app). An installed app's module (served from
// /static/apps/<id>/) imports these by bare name; the page's import map (nilaya/spa.py) points each name at a chunk of
// this build that only re-exports the module the app's own code uses, so there is one React, one router, one query
// cache and one SDK. The build lists the chunks in importmap.json, next to index.html. Not in the dev server: there
// installed apps aren't loaded (the dev server's page doesn't list them).
//
// Each name with what it offers: '*' everything (the SDK's entry points), 'commonjs' every name of a CommonJS package
// (React and React DOM are whole in the bundle anyway; their internals left out), or a list: React Router's and React
// Query's page-level API, what the app's own pages use, since anything more would put code that nothing runs into
// the first download of every page.
const SHARED: Record<string, '*' | 'commonjs' | readonly string[]> = {
  react: 'commonjs',
  'react/jsx-runtime': 'commonjs',
  'react-dom': 'commonjs',
  'react-router': ['Link', 'Navigate', 'Outlet', 'Route', 'Routes', 'useLocation', 'useNavigate', 'useParams', 'useSearchParams'],
  '@tanstack/react-query': [
    'infiniteQueryOptions',
    'keepPreviousData',
    'queryOptions',
    'useInfiniteQuery',
    'useMutation',
    'useQueries',
    'useQuery',
    'useQueryClient',
  ],
  '@nilaya/sdk': '*',
  '@nilaya/sdk/ui': '*',
  '@nilaya/sdk/charts': '*',
  '@nilaya/sdk/map': '*',
}

/** Every name a module exports, following `export *` (as Rollup sees it: TypeScript's types are gone). */
async function exportNames(ctx: Rollup.PluginContext, id: string): Promise<string[]> {
  const info = await ctx.load({ id })
  const names = (info.exports ?? []).filter((n) => n !== '*' && n !== 'default')
  for (const [source, bound] of Object.entries(info.exportedBindings ?? {}))
    if (bound.includes('*')) names.push(...(await exportNames(ctx, (await ctx.resolve(source, id))!.id)))
  return [...new Set(names)].sort()
}

function sharedModules(): Plugin {
  const PREFIX = '\0nilaya-shared:'
  const require = createRequire(import.meta.url)
  const chunks = new Map<string, string>()
  let base = '/'
  let main = ''
  return {
    name: 'nilaya-shared-modules',
    apply: 'build',
    configResolved(config) {
      base = config.base
      main = path.resolve(config.root, 'index.html')
    },
    // One chunk per name, keeping every export it offers ('strict'). Installed apps load only after the app's own
    // entry has run (shell/installed.ts), so the modules that entry has stay in its chunks: the first download of a
    // page is what it was without these chunks.
    buildStart() {
      for (const name of Object.keys(SHARED))
        chunks.set(
          name,
          this.emitFile({
            type: 'chunk',
            id: PREFIX + name,
            name: `shared-${name.replace(/^@/, '').replace(/\W+/g, '-')}`,
            preserveSignature: 'strict',
            implicitlyLoadedAfterOneOf: [main],
          }),
        )
    },
    resolveId: (id) => (id.startsWith(PREFIX) ? id : null),
    async load(id) {
      if (!id.startsWith(PREFIX)) return null
      const name = id.slice(PREFIX.length)
      const offers = SHARED[name]
      if (offers === 'commonjs') {
        const names = Object.keys(require(name)).filter((n) => !n.startsWith('__'))
        return `export { ${names.join(', ')} } from '${name}'\nexport { default } from '${name}'\n`
      }
      if (offers !== '*') return `export { ${offers.join(', ')} } from '${name}'\n`
      // The SDK's names are bound once from its namespace rather than re-exported (`export *`), which Rollup 4 fails
      // to render for a chunk loaded after the entry. The SDK has no `export let`, so nothing goes stale.
      const names = await exportNames(this, (await this.resolve(name))!.id)
      return `import * as m from '${name}'\nexport const { ${names.join(', ')} } = m\n`
    },
    generateBundle() {
      const imports = Object.fromEntries([...chunks].map(([name, ref]) => [name, base + this.getFileName(ref)]))
      this.emitFile({ type: 'asset', fileName: 'importmap.json', source: `${JSON.stringify({ imports }, null, 2)}\n` })
    },
  }
}

// The overlays (Dialog, Drawer, Menu, Popover: everything on Base UI) have no side effects of their own. Telling
// Rollup so lets a page that imports only plain primitives from the components/ui barrel, like the public ones
// (sign-in, shared album, public calendar), skip them and vendor-ui under them.
const OVERLAYS = /\/src\/components\/ui\/(dialog|menu)\.tsx$/
// The SDK's entry points only re-export (src/sdk/): side-effect-free, so a module that imports one piece from
// '@nilaya/sdk' depends on that piece's own module, not on everything the SDK offers (the app definitions are in the
// entry chunk, and would otherwise pull every lib module into it).
const SDK_BARRELS = /\/src\/sdk\/(index|ui|charts|map)\.ts$/

export default defineConfig({
  base: '/static/app/',
  plugins: [react(), tailwindcss(), spaFallback(), sharedModules()],
  resolve: {
    alias: [
      { find: /^@nilaya\/sdk$/, replacement: `${sdk}index.ts` },
      { find: /^@nilaya\/sdk\/(ui|charts|map)$/, replacement: `${sdk}$1.ts` },
    ],
  },
  build: {
    outDir,
    emptyOutDir: true,
    assetsDir: 'assets',
    sourcemap: false,
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      treeshake: { moduleSideEffects: (id) => !OVERLAYS.test(id) && !SDK_BARRELS.test(id) },
      output: {
        // Libraries in their own chunks: they change far less often than the app, so a deploy doesn't make
        // browsers download them again (hashed names, cached for a year).
        manualChunks(id) {
          if (!id.includes('/node_modules/')) return
          if (/\/node_modules\/(react|react-dom|scheduler)\//.test(id)) return 'vendor-react'
          if (id.includes('/node_modules/react-router/')) return 'vendor-router'
          if (id.includes('/node_modules/@tanstack/')) return 'vendor-query'
          if (id.includes('/node_modules/@base-ui/')) return 'vendor-ui'
          // Only the map pages (Places, photo map and tools) load it, so it shouldn't ride in a shared chunk.
          if (/\/node_modules\/leaflet(\.heat)?\//.test(id)) return 'vendor-leaflet'
        },
      },
    },
  },
  server: {
    port: PORT,
    strictPort: true,
    fs: { allow: ['..'] },
    proxy: {
      '/api': toDjango,
      '/admin': toDjango,
      '/feeds': toDjango,
      '/media': toDjango,
      '/private': toDjango,
      '/photo_cdn': toDjango,
      '/photo_view': toDjango, // HEIF as JPEG
      '/photo_clip': toDjango, // a motion photo's clip
    },
  },
  test: {
    include: ['src/**/*.test.ts'],
    environment: 'node',
  },
})
