// The Calendar app's calendar-level mutations: visibility, settings, sync, subscribe, leave, delete, create, the
// people on a calendar (subscribers and invites) and categories. Keys and queries are api.ts's; failures toast
// from main.tsx's MutationCache, so these add success messages, rollbacks and refreshes.
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from '../../components/toast'
import { ApiError, del, get, patch, post } from '../../lib/api'
import { cancelRefetches } from '../../lib/queries'
import type { Calendar, Category, Schemas } from '../../lib/types'
import { ck, patchEventCaches, refreshEvents, rollback } from './api'
import { type CalendarDetail, type CalendarPatchBody, type Invite, personName } from './types'

// ---------------------------------------------------------------- calendars

/** Show or hide a calendar in my view; its events go away at once instead of after the refetch. */
export function useSetVisible() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, visible }: { id: number; visible: boolean }) => patch<Calendar>(`calendar/calendars/${id}`, { visible }),
    onMutate: async ({ id, visible }) => {
      await cancelRefetches(qc, ck.calendars)
      // The calendar list, or the generated calendars' (a separate list under the same key).
      const lists = [ck.calendars, ck.generated].map((key) => [key, qc.getQueryData<Calendar[]>(key)] as const)
      for (const [key] of lists) qc.setQueryData<Calendar[]>(key, (old) => old?.map((c) => (c.id === id ? { ...c, visible } : c)))
      const restore = visible ? () => {} : patchEventCaches(qc, (l) => l.filter((e) => e.calendar_id !== id))
      return {
        rollback: () => {
          for (const [key, prev] of lists) qc.setQueryData(key, prev)
          restore()
        },
      }
    },
    onError: rollback,
    onSettled: (_r, _e, { id }) => {
      qc.invalidateQueries({ queryKey: ck.calendars })
      qc.invalidateQueries({ queryKey: ck.detail(id) })
      refreshEvents(qc)
    },
  })
}

/** PATCH a calendar's settings; the reply is the new detail. Names, colours and visibility show in the list
 *  and on events, so those refresh too. */
export function useSaveCalendar(id: number) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: CalendarPatchBody) => patch<CalendarDetail>(`calendar/calendars/${id}`, body),
    onSuccess: (d) => {
      qc.setQueryData(ck.detail(id), d)
      qc.invalidateQueries({ queryKey: ck.calendars })
      qc.invalidateQueries({ queryKey: ck.eventLists })
    },
  })
}

export type SyncResult = { ok: boolean; not_modified?: boolean; last_synced_at?: string | null; last_sync_error?: string }

/** Readable text for a failed preview or sync (503 = offline mode). */
export const syncError = (e: unknown) =>
  e instanceof ApiError && e.status === 503
    ? 'Syncing is off on this server (offline mode).'
    : (e as Error).message || 'Something went wrong.'

/** Sync a calendar now (its own window) or a month range [start, end); toasts the result. */
export function useSyncCalendar(id: number, name: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body?: { start: string; end: string; token?: string }) => post<SyncResult>(`calendar/calendars/${id}/sync`, body),
    onSuccess: (r) =>
      r.ok ? toast.show(r.not_modified ? `"${name}" is up to date` : `Synced "${name}"`) : toast.error(r.last_sync_error || 'Sync failed'),
    meta: { errorMessage: syncError },
    onSettled: () => {
      qc.invalidateQueries({ queryKey: ck.detail(id) })
      refreshEvents(qc)
    },
  })
}

/** Leave someone else's calendar (my subscription goes; its events disappear everywhere). */
export function useLeaveCalendar() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (cal: Pick<Calendar, 'id' | 'name'>) => del(`calendar/calendars/${cal.id}/subscription`),
    onSuccess: (_r, cal) => toast.show(`Left "${cal.name}"`),
    onSettled: () => qc.invalidateQueries({ queryKey: ck.all }),
  })
}

/** Delete my calendar and its events for everyone; the server wants its name typed back as confirmation. */
export function useDeleteCalendar() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ cal, typed }: { cal: Pick<Calendar, 'id' | 'name'>; typed: string }) =>
      del(`calendar/calendars/${cal.id}`, { confirm: typed }),
    onSuccess: (_r, { cal }) => toast.show(`Deleted "${cal.name}"`),
    onSettled: () => qc.invalidateQueries({ queryKey: ck.all }),
  })
}

export type NewCalendar = Pick<Schemas['CalendarIn'], 'name' | 'colour' | 'icon' | 'kind' | 'generator' | 'time_zone'> & {
  sync?: Pick<Schemas['CalendarIn'], 'calendar_type' | 'calendar_url' | 'auto_sync' | 'sync_past_months' | 'sync_future_months'>
}
/** Create a calendar (own, subscribed or generated); one with a link syncs right away and that result is the toast. */
export function useCreateCalendar() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ sync, ...body }: NewCalendar) => post<Calendar>('calendar/calendars', { ...body, ...sync }),
    onSuccess: async (c, { sync }) => {
      qc.invalidateQueries({ queryKey: ck.calendars })
      if (!sync) return void toast.show(`Created "${c.name}"`)
      try {
        const r = await post<SyncResult>(`calendar/calendars/${c.id}/sync`)
        if (r.ok) toast.show(`Created and synced "${c.name}"`)
        else toast.error(`Created "${c.name}", but the first sync failed: ${r.last_sync_error || 'unknown error'}`)
      } catch (e) {
        toast.error(`Created "${c.name}", but it didn't sync: ${syncError(e)}`)
      } finally {
        qc.invalidateQueries({ queryKey: ck.all })
      }
    },
  })
}

export interface Preview {
  name: string | null
  /** The feed's own colour (#rrggbb), when it has one. */
  colour: string | null
  events: number | null
  series: number | null
  upcoming: { name: string; start: string; all_day: boolean; repeats: boolean }[]
}
/** What a source holds, before connecting it. Errors show inline, not as a toast. */
export const usePreviewSource = () =>
  useMutation({
    mutationFn: (src: { calendar_type: number; url: string }) => post<Preview>('calendar/preview-source', src),
    meta: { errorMessage: () => null },
  })

/** Join a calendar with an invite code; also fetches its owner's name for the confirmation. Errors show inline. */
export function useSubscribe() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: async (code: string) => {
      const cal = await post<Calendar>('calendar/subscribe', undefined, { code })
      let owner = ''
      try {
        const d = await qc.fetchQuery({
          queryKey: ck.detail(cal.id),
          queryFn: ({ signal }) => get<CalendarDetail>(`calendar/calendars/${cal.id}`, undefined, signal),
        })
        if (d.owner) owner = personName(d.owner)
      } catch {
        /* the calendar's name is enough */
      }
      return { cal, owner }
    },
    meta: { errorMessage: () => null },
    onSuccess: () => qc.invalidateQueries({ queryKey: ck.all }),
  })
}

// ---------------------------------------------------------------- people and invites

export function useSubscriberMutations(calId: number) {
  const qc = useQueryClient()
  const onSettled = () => qc.invalidateQueries({ queryKey: ck.subscribers(calId) })
  return {
    setRole: useMutation({
      mutationFn: ({ id, role }: { id: number; role: string }) => patch(`calendar/calendars/${calId}/subscribers/${id}`, { role }),
      onSettled,
    }),
    remove: useMutation({ mutationFn: (id: number) => del(`calendar/calendars/${calId}/subscribers/${id}`), onSettled }),
  }
}

export type InviteIn = Schemas['InviteIn']
export function useInviteMutations(calId: number) {
  const qc = useQueryClient()
  const onSettled = () => qc.invalidateQueries({ queryKey: ck.invites(calId) })
  return {
    create: useMutation({
      mutationFn: (body: InviteIn) => post<Invite>(`calendar/calendars/${calId}/invites`, body),
      onSuccess: (inv) => toast.copy(inv.code, 'Invite code copied'),
      onSettled,
    }),
    setActive: useMutation({
      mutationFn: ({ id, active }: { id: number; active: boolean }) => patch(`calendar/calendars/${calId}/invites/${id}`, { active }),
      onSettled,
    }),
    remove: useMutation({ mutationFn: (id: number) => del(`calendar/calendars/${calId}/invites/${id}`), onSettled }),
  }
}

// ---------------------------------------------------------------- categories

export type CategoryPatch = Partial<Pick<Category, 'name' | 'colour' | 'icon' | 'position'>>

export function useCategoryMutations() {
  const qc = useQueryClient()
  // Categories show on events too: refresh both after a change.
  const onSettled = () => {
    qc.invalidateQueries({ queryKey: ck.categories })
    qc.invalidateQueries({ queryKey: ck.eventLists })
  }
  return {
    save: useMutation({
      mutationFn: ({ id, body }: { id?: number; body: CategoryPatch }) =>
        id ? patch<Category>(`calendar/categories/${id}`, body) : post<Category>('calendar/categories', body),
      onSettled,
    }),
    remove: useMutation({
      mutationFn: (c: Category) => del(`calendar/categories/${c.id}`),
      onSuccess: (_r, c) => toast.show(`Deleted "${c.name}": its events are now Uncategorized`),
      onSettled,
    }),
    /** Swap two neighbours' positions (positions may have gaps or ties, so both are renumbered). */
    swap: useMutation({
      mutationFn: ({ a, b, pa }: { a: Category; b: Category; pa: number }) =>
        Promise.all([
          patch(`calendar/categories/${a.id}`, { position: pa }),
          patch(`calendar/categories/${b.id}`, { position: a.position }),
        ]),
      onMutate: ({ a, b, pa }) => {
        const prev = qc.getQueryData<Category[]>(ck.categories)
        qc.setQueryData<Category[]>(ck.categories, (old) =>
          old?.map((c) => (c.id === a.id ? { ...c, position: pa } : c.id === b.id ? { ...c, position: a.position } : c)),
        )
        return { rollback: () => qc.setQueryData(ck.categories, prev) }
      },
      onError: rollback,
      onSettled,
    }),
  }
}
