// The Calendar app's server calls: one key factory (`ck`), the queries more than one place reads (as
// queryOptions), and the event and attendee mutations (calendars, people and categories: calendarsApi.ts). Event edits are applied optimistically and roll back on failure; each
// mutation refreshes only what it changes. Failures toast once from main.tsx's MutationCache (meta.errorMessage
// words the sync ones), so the hooks here only add success messages, rollbacks and refreshes.
import { keepPreviousData, queryOptions, useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { toast } from '../../components/toast'
import { ApiError, del, get, patch, post } from '../../lib/api'
import { plural } from '../../lib/format'
import { cancelRefetches, keys } from '../../lib/queries'
import type {
  Attendee,
  CalEvent,
  Calendar,
  Category,
  EventDetail,
  EventIn,
  EventOrDetail,
  EventPatch,
  Schemas,
  Task,
} from '../../lib/types'
import type { CalendarDetail, Invite, Subscriber } from './types'

/** Query keys. Everything sits under ['calendar'] except what other apps own (contacts, places, users). */
export const ck = {
  all: ['calendar'] as const,
  calendars: keys.calendars,
  allCalendars: [...keys.calendars, 'all'] as const,
  /** Generated calendars (not in the calendar list; under it, so its refreshes reach them). */
  generated: [...keys.calendars, 'generated'] as const,
  kinds: ['calendar', 'kinds'] as const,
  categories: keys.categories,
  /** Another owner's categories (someone else's calendar uses theirs). */
  ownerCategories: (calendarId: number) => [...keys.categories, calendarId] as const,
  eventLists: ['calendar', 'events'] as const,
  events: keys.events,
  /** Some calendars' events by id: a disabled one shown on request, or generated ones. */
  calendarEvents: (start: string, end: string, ids: number[]) => [...keys.events(start, end), { calendar: ids }] as const,
  event: (id: string) => ['calendar', 'event', id] as const,
  agenda: ['calendar', 'agenda'] as const,
  insights: ['calendar', 'insights'] as const,
  details: ['calendar', 'detail'] as const,
  detail: (id: number) => ['calendar', 'detail', id] as const,
  subscribers: (id: number) => ['calendar', 'subscribers', id] as const,
  allSubscribers: ['calendar', 'subscribers'] as const,
  invites: (id: number) => ['calendar', 'invites', id] as const,
  searches: ['calendar', 'search'] as const,
  search: (q: string) => ['calendar', 'search', q] as const,
  availability: (username: string, day: string) => ['calendar', 'availability', username, day] as const,
  icons: ['calendar', 'icons'] as const,
  user: (username: string) => ['users', username] as const,
  contactSearch: (q: string) => ['contacts', 'search', q] as const,
  /** The Places app's "every place" list (pages/places/api.ts useAllPlaces): one cached copy for both. */
  places: ['places', 'list', 'all'] as const,
}

// ---------------------------------------------------------------- queries

/** Events in [start, end): the visible range, and the next one warmed while idle. */
export const eventsQuery = (start: string, end: string) =>
  queryOptions({
    queryKey: ck.events(start, end),
    queryFn: ({ signal }) => get<CalEvent[]>('calendar/events', { start, end }, signal),
    placeholderData: keepPreviousData,
    staleTime: 2 * 60_000,
  })

/** Events of the calendars `ids` for the range: a disabled calendar ("Show events"), or generated calendars, which
 *  the main list leaves out so a slow one never holds it up. */
export const calendarEventsQuery = (start: string, end: string, ids: number[]) =>
  queryOptions({
    queryKey: ck.calendarEvents(start, end, ids),
    queryFn: ({ signal }) => get<CalEvent[]>('calendar/events', { start, end, calendar: ids }, signal),
    staleTime: 2 * 60_000,
  })

/** My generated calendars (computed events: a school-day rotation, …), each saying whether it's slow to make. */
export const generatedCalendarsQuery = queryOptions({
  queryKey: ck.generated,
  queryFn: ({ signal }) => get<Calendar[]>('calendar/calendars', { generated: true }, signal),
  staleTime: 5 * 60_000,
})

export type Kinds = Schemas['KindsOut']
export type Provider = Schemas['ProviderOut']
/** What a synced event accepts, and the providers of generated calendars (fixed while the server runs). */
export const useKinds = (enabled = true) =>
  useQuery({
    queryKey: ck.kinds,
    queryFn: ({ signal }) => get<Kinds>('calendar/kinds', undefined, signal),
    staleTime: Number.POSITIVE_INFINITY,
    enabled,
  })

/** One event with its reminders and attendees: the peek, the edit dialog and deep links share this cache entry. */
export const eventDetailQuery = (id: string) =>
  queryOptions({
    queryKey: ck.event(id),
    queryFn: ({ signal }) => get<EventDetail>(`calendar/events/${encodeURIComponent(id)}`, undefined, signal),
    staleTime: 30_000,
  })

/** Icon keys for calendars, categories and events. One query for every picker (they never change at runtime). */
export const useCalendarIcons = (enabled = true) =>
  useQuery({
    queryKey: ck.icons,
    queryFn: ({ signal }) => get<string[]>('calendar/icons', undefined, signal),
    staleTime: Number.POSITIVE_INFINITY,
    enabled,
  })

export const useCalendarDetail = (id: number) =>
  useQuery({ queryKey: ck.detail(id), queryFn: ({ signal }) => get<CalendarDetail>(`calendar/calendars/${id}`, undefined, signal) })

export const useSubscribers = (id: number) =>
  useQuery({
    queryKey: ck.subscribers(id),
    queryFn: ({ signal }) => get<Subscriber[]>(`calendar/calendars/${id}/subscribers`, undefined, signal),
  })

export const useInvites = (id: number) =>
  useQuery({ queryKey: ck.invites(id), queryFn: ({ signal }) => get<Invite[]>(`calendar/calendars/${id}/invites`, undefined, signal) })

/** Categories of the owner of calendar `calendarId` (null: my own, from lib's useCategories). */
export const useOwnerCategories = (calendarId: number | null) =>
  useQuery({
    queryKey: ck.ownerCategories(calendarId ?? 0),
    queryFn: ({ signal }) => get<Category[]>('calendar/categories', { calendar: calendarId! }, signal),
    enabled: calendarId != null,
    staleTime: 60 * 60_000,
  })

/** Events matching `q` (name, location, description) within ±200 days of today. */
export const useEventSearch = (q: string, start: string, end: string, enabled: boolean) =>
  useQuery({
    queryKey: ck.search(q),
    queryFn: ({ signal }) => get<CalEvent[]>('calendar/events', { q, start, end }, signal),
    enabled,
    staleTime: 60_000,
  })

export type Busy = Schemas['Span']
/** Busy times and working hours (none on a day off; null when they share no calendar as busy) on one day. */
export type Availability = Schemas['AvailabilityOut']
/** Someone's busy times on one day (cut in their time zone). A 404 (no such user) isn't retried. */
export const availabilityQuery = (username: string, day: string, enabled: boolean) =>
  queryOptions({
    queryKey: ck.availability(username, day),
    queryFn: ({ signal }) => get<Availability>(`calendar/availability/${encodeURIComponent(username)}`, { date: day }, signal),
    staleTime: 2 * 60_000,
    enabled,
    retry: (n: number, e: unknown) => !(e instanceof ApiError && e.status === 404) && n < 2,
  })

export type Profile = Schemas['UsersPersonOut']
/** Someone's public profile (shared with the Users app's page under the same key). Not retried: 404 is an answer. */
export const userQuery = (username: string) =>
  queryOptions({
    queryKey: ck.user(username),
    queryFn: ({ signal }) => get<Profile>(`users/${encodeURIComponent(username)}`, undefined, signal),
    staleTime: 10 * 60_000,
    retry: false,
  })

export type PlaceOption = Pick<Schemas['MapPlaceOut'], 'id' | 'name' | 'address'>
export const usePlaces = (enabled: boolean) =>
  useQuery({
    queryKey: ck.places,
    queryFn: ({ signal }) => get<PlaceOption[]>('places/', undefined, signal),
    staleTime: 5 * 60_000,
    enabled,
  })

export type ContactHit = Pick<Schemas['PersonBrief'], 'id' | 'name' | 'email'>
export const useContactSearch = (q: string) =>
  useQuery({
    queryKey: ck.contactSearch(q),
    queryFn: ({ signal }) => get<{ items: ContactHit[] }>('contacts/', { q, sort: 'name', limit: 8 }, signal),
    enabled: q.length >= 2,
    staleTime: 60_000,
  })

// ---------------------------------------------------------------- events

/** After an event changes: lists, agenda and insights (not calendars, categories or settings). */
export function refreshEvents(qc: QueryClient, id?: string) {
  qc.invalidateQueries({ queryKey: ck.eventLists })
  qc.invalidateQueries({ queryKey: ck.agenda })
  qc.invalidateQueries({ queryKey: ck.insights })
  qc.invalidateQueries({ queryKey: ck.searches })
  if (id) qc.invalidateQueries({ queryKey: ck.event(id) })
}

export function patchEventCaches(qc: QueryClient, fn: (list: CalEvent[]) => CalEvent[]) {
  const snaps = qc.getQueriesData<CalEvent[]>({ queryKey: ck.eventLists })
  qc.setQueriesData<CalEvent[]>({ queryKey: ck.eventLists }, (old) => (old ? fn(old) : old))
  return () => {
    for (const [k, d] of snaps) qc.setQueryData(k, d)
  }
}

export const rollback = (_e: unknown, _v: unknown, ctx?: { rollback?: () => void }) => ctx?.rollback?.()

/** The fields that recreate an event as it was (undo after a delete). A deleted occurrence of a repeating
 *  event comes back as a single event: copying the rule would start a new series. */
export function eventToInput(e: EventOrDetail): EventIn {
  const allDay = e.kind === 'all_day' && !!e.start_date
  return {
    calendar_id: e.calendar_id,
    name: e.name,
    kind: e.kind,
    ...(allDay ? { start_date: e.start_date, end_date: e.end_date ?? null } : { start: e.start, end: e.end }),
    all_day: e.all_day,
    category_id: e.category_id ?? null,
    location: e.location,
    description: e.description,
    priority: e.priority,
    colour: e.colour ?? null,
    icon: e.icon ?? null,
    tags: e.tags ?? [],
    rrule: e.recurring || e.series_id ? '' : (e.rrule ?? ''),
    reminders: e.reminders ?? null,
    meeting_url: e.meeting_url ?? '',
    place_id: e.place?.id ?? null,
    status: e.status,
    transparency: e.transparency,
    visibility: e.visibility,
  }
}

export function useCreateEvent() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (body: EventIn) => post<CalEvent>('calendar/events', body),
    onSettled: () => refreshEvents(qc),
  })
}

export type Scope = 'this' | 'following' | 'all'
const eventPath = (id: string) => `calendar/events/${encodeURIComponent(id)}`

export function useUpdateEvent() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, body, scope }: { id: string; body: EventPatch; scope?: Scope }) =>
      patch<CalEvent>(eventPath(id), body, scope ? { scope } : undefined),
    onMutate: async ({ id, body }) => {
      await cancelRefetches(qc, ck.eventLists)
      return { rollback: patchEventCaches(qc, (l) => l.map((e) => (e.id === id ? ({ ...e, ...body } as CalEvent) : e))) }
    },
    onError: rollback,
    onSettled: (_r, _e, { id }) => refreshEvents(qc, id),
  })
}

/** Deletes an event; `restore` (its detail) offers Undo in the toast, which recreates it. The toast is shown
 *  here rather than by the caller: the peek and the dialog close before the request returns. */
export function useDeleteEvent() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, scope }: { id: string; scope?: Scope; done: string; restore?: EventOrDetail }) =>
      del(eventPath(id), scope ? { scope } : undefined),
    onMutate: async ({ id, scope }) => {
      await cancelRefetches(qc, ck.eventLists)
      // Whole series: drop every occurrence of it; otherwise just this one.
      const series = id.split(':')[0]
      return {
        rollback: patchEventCaches(qc, (l) =>
          l.filter((e) => (scope === 'all' ? (e.series_id ?? e.id.split(':')[0]) !== series : e.id !== id)),
        ),
      }
    },
    onError: rollback,
    onSuccess: (_r, { done, restore }) => {
      const run = () =>
        post('calendar/events', eventToInput(restore!)).then(
          () => refreshEvents(qc),
          (err: unknown) => toast.fail(err),
        )
      toast.show(done, restore ? { action: { label: 'Undo', run } } : {})
    },
    onSettled: () => refreshEvents(qc),
  })
}

export function useDuplicateEvent() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ id, days }: { id: string; days: number }) => post<CalEvent>(`${eventPath(id)}/duplicate`, undefined, { days }),
    onSuccess: (_c, { days }) =>
      toast.show(days ? `Duplicated ${plural(Math.abs(days), 'day')} ${days > 0 ? 'later' : 'earlier'}` : 'Duplicated'),
    onSettled: () => refreshEvents(qc),
  })
}

export function useTaskFromEvent() {
  const qc = useQueryClient()
  return useMutation({
    // The whole id: an occurrence (<series>:<start>) makes a task due on its own date, not the series' first.
    mutationFn: (id: string) => post<Task>(`tasks/from-event/${encodeURIComponent(id)}`),
    onSuccess: (t) => toast.show(`Task "${t.title}" is in your Inbox`),
    onSettled: (_t, _e, id) => {
      qc.invalidateQueries({ queryKey: ['tasks'] })
      qc.invalidateQueries({ queryKey: ck.event(id) })
      qc.invalidateQueries({ queryKey: ck.agenda })
    },
  })
}

// ---------------------------------------------------------------- attendees
const attendeesPath = (eventId: string) => `${eventPath(eventId)}/attendees`

export function useAttendeeMutations() {
  const qc = useQueryClient()
  const onSettled = (_r: unknown, _e: unknown, v: { eventId: string }) => qc.invalidateQueries({ queryKey: ck.event(v.eventId) })
  return {
    add: useMutation({
      mutationFn: ({ eventId, attendee }: { eventId: string; attendee: Partial<Attendee> & { contact_id?: string } }) =>
        post(attendeesPath(eventId), attendee),
      onSettled,
    }),
    rsvp: useMutation({
      mutationFn: ({ eventId, id, rsvp }: { eventId: string; id: number; rsvp: string }) =>
        patch(`${attendeesPath(eventId)}/${id}`, { rsvp }),
      onSettled,
    }),
    remove: useMutation({
      mutationFn: ({ eventId, id }: { eventId: string; id: number }) => del(`${attendeesPath(eventId)}/${id}`),
      onSettled,
    }),
  }
}
