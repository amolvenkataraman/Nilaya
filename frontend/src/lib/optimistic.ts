// Optimistic changes with React Query: stop the refetches that would land on top of a change shown before the
// server answers. Every app's mutations use it.
import type { QueryClient, QueryKey } from '@tanstack/react-query'

/** Before an optimistic change: stop refetches under `queryKey` that would land on top of it. Only queries that
 *  already have data: a cancelled first load goes back to pending with nothing fetching (a spinner for good). */
export const cancelRefetches = (qc: QueryClient, queryKey: QueryKey) =>
  qc.cancelQueries({ queryKey, predicate: (q) => q.state.data !== undefined })
