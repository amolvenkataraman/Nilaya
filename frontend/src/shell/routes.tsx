// The router's routes, from the apps that are on (shell/registry.ts) and the shell's own pages. An app that's off
// has no routes, so its paths are the not-found page (the server answers 404 for them too, nilaya/spa.py) and its
// code is never downloaded. Part of the entry chunk: only definitions and loaders here, no page code.
//
// Signed out, only the public pages exist (and nothing may call the signed-in API: a 401 means "go sign in"); any
// other path goes to the sign-in page. Signed in, the shell (shell/Shell.tsx) wraps every app page.
import type { QueryClient } from '@tanstack/react-query'
import type { ComponentType } from 'react'
import { Navigate, type RouteObject, useLocation } from 'react-router'
import { meQuery } from '../lib/account'
import type { AppRoute, Load } from '../sdk/app'
import { AppIdContext } from './appId'
import { notifCountQuery } from './notifications/count'
import { loadShell, ROUTES } from './registry'
import { RouteError } from './RouteError'

/** Every page: the shell's own data (account, unread badge), started before any page chunk arrives. */
export function prefetchShell(qc: QueryClient) {
  qc.prefetchQuery(meQuery)
  qc.prefetchQuery(notifCountQuery)
}

// Pages are route-level `lazy` (not React.lazy under Suspense): React 19 holds a Suspense fallback for ~300 ms
// before revealing, while the router renders as soon as the chunk arrives. The page knows its app (AppPage's logo,
// title and sidebar state) from the route.
const page = (app: string, load: Load<ComponentType>) => async () => {
  const Page = (await load()).default
  return {
    element: (
      <AppIdContext.Provider value={app}>
        <Page />
      </AppIdContext.Provider>
    ),
  }
}

/** React Router's form of an app route: relative to the root, '/' as the index route. A loader starts the page's
 *  first requests while its code downloads (it returns at once; the page's hooks pick them up), only on entering the
 *  page: the queries keep themselves fresh. */
function route(r: AppRoute & { app: string }, qc: QueryClient): RouteObject {
  const where = r.path === '/' ? { index: true as const } : { path: r.path.slice(1) }
  const prefetch = r.prefetch
  return {
    ...where,
    lazy: page(r.app, r.page),
    ...(prefetch && {
      loader: () => {
        prefetch(qc)
        return null
      },
      shouldRevalidate: () => false,
    }),
  }
}

function ToLogin() {
  const loc = useLocation()
  return <Navigate to={'/login?next=' + encodeURIComponent(loc.pathname + loc.search)} replace />
}

export function buildRoutes(qc: QueryClient, authed: boolean): RouteObject[] {
  const of = (access: AppRoute['access']) => ROUTES.filter((r) => (r.access ?? 'app') === access).map((r) => route(r, qc))
  // Standalone pages anyone may open (nilaya/spa.py lets signed-out visitors load exactly these).
  const PUBLIC: RouteObject[] = [
    { path: 'login', lazy: page('home', () => import('./auth/Login')) },
    { path: 'register', lazy: page('home', () => import('./auth/Register')) },
    ...of('public'),
  ]
  if (!authed) return [...PUBLIC, ...of('signed-out'), { path: '*', element: <ToLogin /> }]
  // The signed-in chrome (and with it the overlay library, vendor-ui) is its own chunk, so the public pages don't
  // download it; it starts loading here, with the apps' exports and palette searches, before the router asks.
  const shell = Promise.all([import('./Shell'), loadShell()])
  prefetchShell(qc)
  const app: RouteObject = {
    lazy: async () => ({ Component: (await shell)[0].Shell }),
    errorElement: <RouteError />,
    hydrateFallbackElement: <div className="app-loading" aria-busy="true" />,
    children: [
      ...of('app'),
      { path: 'settings/*', lazy: page('settings', () => import('./settings/SettingsPage')) },
      { path: 'users/:username', lazy: page('home', () => import('./users/UserPage')) },
      { path: '*', lazy: page('home', () => import('./NotFound')) },
    ],
  }
  return [...PUBLIC, app]
}
