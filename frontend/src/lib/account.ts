// The signed-in account (GET/PATCH /me): who you are, your preferences and formats. Every app and the shell read it.
import { queryOptions, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { get, patch } from './api'
import type { Me, MePatch } from './types'

export const meKey = ['me'] as const
export const meQuery = queryOptions({
  queryKey: meKey,
  queryFn: ({ signal }) => get<Me>('me', undefined, signal),
  staleTime: 60 * 60_000,
})
export const useMe = () => useQuery(meQuery)
export function useUpdateMe() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: MePatch) => patch<Me>('me', body),
    onSuccess: (me) => qc.setQueryData(meKey, me),
    meta: { errorMessage: () => null }, // Settings shows it (under the username field, or as a toast)
  })
}
