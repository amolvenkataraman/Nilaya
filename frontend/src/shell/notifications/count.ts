// The unread count (the bell's badge): its own module because every signed-in page starts it at boot
// (shell/routes.tsx), and the rest of the notifications API needn't come with it into the first download.
import { queryOptions } from '@tanstack/react-query'
import { get } from '../../lib/api'
import type { Count } from '../../lib/types'

export const notifCountQuery = queryOptions({
  queryKey: ['notifications', 'count'] as const,
  queryFn: ({ signal }) => get<Count>('notifications/unread-count', undefined, signal),
  staleTime: 30_000,
})
