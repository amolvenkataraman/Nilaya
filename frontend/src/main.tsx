import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import { MutationCache, QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { ApiError } from './lib/api'
import { initTheme } from './lib/theme'
import { reloadOnStaleChunks } from './lib/newBuild'
import { Toaster, toast } from './components/toast'
import { persistCache, restoreCache } from './components/resilience'
import { checkOwnerAtBoot, claimOwner } from './lib/owner'
import { signedIn } from './lib/session'
import { followDisplayPrefs } from './lib/preferences'
import type { Me } from './lib/types'
import { loadInstalled } from './shell/installed'
import { RouteError } from './shell/RouteError'
import { buildRoutes } from './shell/routes'
import './styles/tailwind.css'
import './styles/base.css'

initTheme()
reloadOnStaleChunks()

// Every failed mutation shows its error once, here. A mutation with its own wording sets
// meta.errorMessage (return null to stay quiet); its onError is for rollback and refetching only.
const mutationCache = new MutationCache({
  onError: (error, variables, _ctx, mutation) => {
    const own = mutation.meta?.errorMessage
    const text = own ? own(error, variables) : (error as Error)?.message || 'Something went wrong.'
    if (text) toast.error(text)
  },
})

const queryClient = new QueryClient({
  mutationCache,
  defaultOptions: {
    queries: {
      // 2 min: coming back to the tab refetches only what is older than that (was 30 s: ~6 requests on Home
      // per refocus). Things that must be fresher set their own staleTime (unread count, today's agenda).
      staleTime: 2 * 60_000,
      refetchOnWindowFocus: true,
      refetchOnReconnect: true,
      // Network and 5xx errors retry with exponential backoff (1 s, 2 s, 4 s); data on screen is kept meanwhile.
      // Don't retry what won't change (auth, permission, not found, validation).
      retry: (count, err) =>
        !(err instanceof ApiError && err.status >= 400 && err.status < 500 && err.status !== 408 && err.status !== 429) && count < 3,
      retryDelay: (n) => Math.min(1000 * 2 ** n, 15_000),
    },
  },
})

// Data persisted under another login (shared browser) is wiped before anything renders from it.
checkOwnerAtBoot()
// A reload during a server restart still paints the last data (sessionStorage, this tab only).
restoreCache(queryClient)
persistCache(queryClient)
// Times, dates and distances follow the account's formats (Settings › Preferences) from here on.
followDisplayPrefs(queryClient)
// Once /me answers: if the persisted data was someone else's, drop it and what was loaded from it.
queryClient.getQueryCache().subscribe((e) => {
  if (e.type !== 'updated' || e.action.type !== 'success' || e.query.queryKey[0] !== 'me' || e.query.queryKey.length !== 1) return
  const id = (e.query.state.data as Me | undefined)?.id
  if (id && claimOwner(id)) queryClient.resetQueries({ predicate: (q) => q.queryKey[0] !== 'me' })
})

// The routes come from the apps that are on (shell/routes.tsx). Signed in, installed apps' modules load first
// (shell/installed.ts; with none, nothing waits): their routes, menu entries and the rest are then the registry's like
// a built-in app's. A promise, not a top-level await: their modules import this entry's chunks.
const authed = signedIn()

;(authed ? loadInstalled() : Promise.resolve()).then(() => {
  const router = createBrowserRouter([
    {
      errorElement: <RouteError />,
      hydrateFallbackElement: <div className="app-loading" aria-busy="true" />,
      children: buildRoutes(queryClient, authed),
    },
  ])

  createRoot(document.getElementById('root')!).render(
    <StrictMode>
      <QueryClientProvider client={queryClient}>
        <RouterProvider router={router} />
        <Toaster />
      </QueryClientProvider>
    </StrictMode>,
  )
})
