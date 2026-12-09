// Start the dashboard's requests while its code chunk is still downloading, so data and code
// arrive together. The same query factories as the hooks (lib/queries.ts), so they hit the same cache entries.
import type { QueryClient } from '@tanstack/react-query'
import { enabled } from './apps'
import { dayKey } from './dates'
import { photoAlbumsQuery, photoHiddenModeQuery, photoLibrariesQuery, photoSummaryQuery } from './photoQueries'
import {
  agendaQuery,
  calendarsQuery,
  DASH_AGENDA_DAYS,
  DASH_TODAY_PARAMS,
  insightsQuery,
  meQuery,
  notifCountQuery,
  overviewQuery,
  taskListQuery,
} from './queries'

export function prefetchDashboard(qc: QueryClient) {
  if (enabled('home.tasks')) {
    qc.prefetchQuery(overviewQuery(qc)) // also seeds projects, labels and views
    qc.prefetchQuery(taskListQuery(DASH_TODAY_PARAMS))
  }
  if (enabled('home.calendar')) {
    qc.prefetchQuery(agendaQuery(DASH_AGENDA_DAYS))
    qc.prefetchQuery(insightsQuery('week', dayKey(new Date())))
  }
}

/** Every page: the shell's own data (account, unread badge), started before any page chunk arrives. */
export function prefetchShell(qc: QueryClient) {
  qc.prefetchQuery(meQuery)
  if (enabled('notifications')) qc.prefetchQuery(notifCountQuery)
}

/** Route loaders: a page's first requests start in parallel with its code chunk (same keys as its hooks). */
export function prefetchTasks(qc: QueryClient) {
  qc.prefetchQuery(overviewQuery(qc))
}
export function prefetchCalendar(qc: QueryClient) {
  qc.prefetchQuery(calendarsQuery())
}
export function prefetchPhotos(qc: QueryClient) {
  // Same tick: one GET /photos/sidebar serves all four.
  for (const q of [photoSummaryQuery(), photoAlbumsQuery(), photoLibrariesQuery(), photoHiddenModeQuery()]) qc.prefetchQuery(q)
}
