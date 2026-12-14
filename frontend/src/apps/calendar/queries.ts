// The Calendar app's base queries: calendars, categories, the agenda and insights (Home's cards and the page share
// them, and the route prefetch hits the same keys). api.ts builds its key factory on these keys.
import { keepPreviousData, queryOptions, useQuery } from '@tanstack/react-query'
import { type AgendaItem, type Calendar, type Category, get, type Insights } from '@nilaya/sdk'

/** Home's agenda card: the next week (also prefetched with Home). */
export const DASH_AGENDA_DAYS = 7

export const keys = {
  calendars: ['calendar', 'calendars'] as const,
  categories: ['calendar', 'categories'] as const,
  events: (start: string, end: string) => ['calendar', 'events', start, end] as const,
  agenda: (days: number) => ['calendar', 'agenda', days] as const,
  insights: (period: string, date: string) => ['calendar', 'insights', period, date] as const,
}

export const calendarsQuery = (includeInactive = false) =>
  queryOptions({
    queryKey: includeInactive ? [...keys.calendars, 'all'] : keys.calendars,
    queryFn: ({ signal }) => get<Calendar[]>('calendar/calendars', { include_inactive: includeInactive || undefined }, signal),
    staleTime: 5 * 60_000,
  })
export const useCalendars = (includeInactive = false) => useQuery(calendarsQuery(includeInactive))
export const useCategories = () =>
  useQuery({
    queryKey: keys.categories,
    queryFn: ({ signal }) => get<Category[]>('calendar/categories', undefined, signal),
    staleTime: Infinity,
  })
export const agendaQuery = (days: number, includeOverdue = false) =>
  queryOptions({
    queryKey: [...keys.agenda(days), includeOverdue],
    queryFn: ({ signal }) => get<AgendaItem[]>('calendar/agenda', { days, include_overdue: includeOverdue || undefined }, signal),
    staleTime: 60_000, // today's agenda: fresher than the 2 min default
  })
export const useAgenda = (days: number, includeOverdue = false, enabled = true) =>
  useQuery({ ...agendaQuery(days, includeOverdue), enabled })
export const insightsQuery = (period: 'week' | 'month', date: string) =>
  queryOptions({
    queryKey: keys.insights(period, date),
    queryFn: ({ signal }) => get<Insights>('calendar/insights', { period, date: date || undefined }, signal),
  })
export const useInsights = (period: 'week' | 'month', date: string) =>
  useQuery({ ...insightsQuery(period, date), placeholderData: keepPreviousData })
