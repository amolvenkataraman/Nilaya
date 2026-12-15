// SPDX-License-Identifier: MIT
// Bookmarks' web half: what it hands Nilaya's shell, defineApp({ ... }) as the default export (docs/APPS.md › The web
// side of an app). Its menu entry (label, icon, colour, launcher group, g-key) is ../../app.toml's [web] nav. Built
// into ../index.js (vite.config.ts); the shell loads that module when you sign in and registers this definition like
// a built-in app's. Pages are `import()`s, as in a built-in app, though the build puts them in the one file.
import { defineApp } from '@nilaya/sdk'
import { bookmarksQuery } from './api'
import './bookmarks.css'

export default defineApp({
  id: 'bookmarks',
  routes: [{ path: '/bookmarks', page: () => import('./BookmarksPage'), prefetch: (qc) => qc.prefetchQuery(bookmarksQuery) }],
  palette: {
    actions: [{ id: 'bookmark-new', label: 'New bookmark', icon: 'plus', to: '/bookmarks?add=1' }],
    search: () => import('./paletteSearch'),
  },
  home: [{ id: 'bookmarks', label: 'bookmarks', card: () => import('./HomeCard'), prefetch: (qc) => qc.prefetchQuery(bookmarksQuery) }],
  settings: [{ id: 'set-bookmarks', title: 'Bookmarks', icon: 'link', section: () => import('./Settings') }],
})
