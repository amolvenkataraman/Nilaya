/// <reference types="vitest/config" />
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { fileURLToPath } from 'node:url'
import type { Plugin, ProxyOptions } from 'vite'

const DJANGO = process.env.DJANGO_URL || 'http://127.0.0.1:8000'
const PORT = Number(process.env.VITE_PORT || 5173)
const outDir = fileURLToPath(new URL('../static_files/static/app/', import.meta.url))

// Django owns the API, admin, feeds, media and signed photo files; every other path is the app
// (Comptech/spa.py does the same in production). The dev server rewrites Origin/Referer so Django's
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

// The overlays (Dialog, Drawer, Menu, Popover: everything on Base UI) have no side effects of their own. Telling
// Rollup so lets a page that imports only plain primitives from the components/ui barrel, like the public ones
// (sign-in, shared album, public calendar), skip them and vendor-ui under them.
const OVERLAYS = /\/src\/components\/ui\/(dialog|menu)\.tsx$/

export default defineConfig({
  base: '/static/app/',
  plugins: [react(), tailwindcss(), spaFallback()],
  build: {
    outDir,
    emptyOutDir: true,
    assetsDir: 'assets',
    sourcemap: false,
    chunkSizeWarningLimit: 600,
    rollupOptions: {
      treeshake: { moduleSideEffects: (id) => !OVERLAYS.test(id) },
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
      '/photo_view': toDjango, // HEIF as JPEG, JPEG XL screenshots as PNG
    },
  },
  test: {
    include: ['src/**/*.test.ts'],
    environment: 'node',
  },
})
