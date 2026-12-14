// SPDX-License-Identifier: MIT
// Builds Bookmarks' web half from src/ into one ES module, index.js, and its stylesheet, index.css, next to this file:
// what app.toml names as `[web] module` and `[web] style`. Library mode, unminified (the committed build stays
// readable), with React, React DOM, React Router, React Query and @nilaya/sdk left as bare imports: the page's import
// map hands the app Nilaya's own copies (docs/APPS.md › The web side of an app). Its pages' `import()`s are inlined,
// so the app is that one file. Only Node's own modules here, so the config loads without a node_modules of its own.
import { fileURLToPath } from 'node:url'
import type { UserConfig } from 'vite'

export default {
  root: fileURLToPath(new URL('src/', import.meta.url)),
  publicDir: false,
  // Always React's production JSX runtime, the one the import map offers (whatever NODE_ENV says).
  esbuild: { jsxDev: false },
  build: {
    outDir: '..',
    emptyOutDir: false,
    minify: false,
    lib: { entry: 'index.ts', formats: ['es'], fileName: () => 'index.js', cssFileName: 'index' },
    rollupOptions: {
      external: [/^react(-dom)?(\/.*)?$/, 'react-router', '@tanstack/react-query', /^@nilaya\/sdk(\/.*)?$/],
      output: { inlineDynamicImports: true },
    },
  },
} satisfies UserConfig
