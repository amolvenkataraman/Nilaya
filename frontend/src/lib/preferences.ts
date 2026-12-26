// Per-account preferences: GET /me carries them with every default filled in (users/preferences.py), PATCH
// /me/preferences changes some. Every app reads one object from the cached /me, so a change shows everywhere at
// once; DEFAULT_PREFS covers the moment before /me arrives (and signed-out pages).
import { useMemo } from 'react'
import { type QueryClient, useMutation, useQueryClient } from '@tanstack/react-query'
import { patch } from './api'
import { addDays, dayKey } from './dates'
import { DEFAULT_DISPLAY, setDisplayPrefs, setDisplayZone } from './display'
import { meKey, useMe } from './account'
import { cancelRefetches } from './optimistic'
import type { Me, Schemas } from './types'
import { atZoneMin, HOME_ZONE, validZone, wallParts, type Zone } from './zones'

export type Preferences = Schemas['Preferences']
export type PreferencesPatch = Schemas['PreferencesPatch']
export type WeekStart = Preferences['week_start']

// Mirrors the server's defaults: Sunday weeks, days that begin at 5 am (late nights count as the day before).
export const DEFAULT_PREFS: Preferences = {
  week_start: 0,
  day_starts_at: '05:00:00',
  ...DEFAULT_DISPLAY,
  work_days: [1, 2, 3, 4, 5],
  work_start: '09:00:00',
  work_end: '17:00:00',
  quiet_hours: { enabled: false, start: '22:00:00', end: '07:00:00' },
}

export function usePreferences(): Preferences {
  return useMe().data?.preferences ?? DEFAULT_PREFS
}

/** Keeps the formatters' copy of time, date and distance formats and the account's time zone (lib/display) in step with /me: from the cache a
 *  reload restored, then on every change to /me's data (a fetch, or useSavePreferences' optimistic write), before
 *  React re-renders with it. Signed out, /me never loads and the browser's formats stay. */
export function followDisplayPrefs(qc: QueryClient): void {
  const apply = () => {
    const me = qc.getQueryData<Me>(meKey)
    if (!me) return
    if (me.preferences) setDisplayPrefs(me.preferences)
    setDisplayZone(otherZone(me.time_zone))
  }
  apply()
  qc.getQueryCache().subscribe((e) => {
    if (e.type === 'updated' && e.query.queryKey.length === 1 && e.query.queryKey[0] === meKey[0]) apply()
  })
}

const SAVE_KEY = ['me', 'preferences'] as const
// Saves can overlap (two settings changed quickly). Each shows its change at once; while another is still out, an
// answer (or a refusal) can't tell which values are current, so it leaves them, and the last save to finish settles
// them from the server if any overlapped.
let overlapped = false

/** Saves at once and shows the change before the server answers; a refusal puts the old values back. */
export function useSavePreferences() {
  const qc = useQueryClient()
  const setPrefs = (fn: (p: Preferences) => Preferences) =>
    qc.setQueryData<Me>(meKey, (me) => (me ? { ...me, preferences: fn(me.preferences) } : me))
  // This save is the only one out (a mutation counts itself until its callbacks have run).
  const alone = () => qc.isMutating({ mutationKey: SAVE_KEY }) === 1
  return useMutation({
    mutationKey: SAVE_KEY,
    mutationFn: (body: PreferencesPatch) => patch<Preferences>('me/preferences', body),
    onMutate: async (body) => {
      if (!alone()) overlapped = true
      await cancelRefetches(qc, meKey)
      const before = qc.getQueryData<Me>(meKey)?.preferences
      setPrefs((p) => ({ ...p, ...stripNulls(body) }))
      return { before }
    },
    onError: (_e, _body, ctx) => {
      const before = ctx?.before
      if (before && alone()) setPrefs(() => before)
    },
    onSuccess: (prefs, body) => {
      if (alone()) setPrefs(() => prefs)
      // The server groups photo days and habit check-ins by the day start: load them again on the new boundary.
      if (body.day_starts_at !== undefined) for (const queryKey of [['photos'], ['habits']]) qc.invalidateQueries({ queryKey })
    },
    onSettled: () => {
      if (!alone() || !overlapped) return
      overlapped = false
      qc.invalidateQueries({ queryKey: meKey })
    },
  })
}

// A null in a patch means "back to the default", which only the server's answer knows for sure; meanwhile keep the
// old value rather than show a blank.
function stripNulls(body: PreferencesPatch): Partial<Preferences> {
  return Object.fromEntries(Object.entries(body).filter(([, v]) => v != null)) as Partial<Preferences>
}

/** "05:00:00" → minutes after midnight (300). */
export const clockMinutes = (t: string) => {
  const [h, m] = t.split(':').map(Number)
  return h * 60 + (m || 0)
}

const otherZone = (tz?: string): Zone => (validZone(tz) && tz !== HOME_ZONE ? tz : undefined)

/** The account's time zone (Settings › Profile); undefined, meaning the browser's own (lib/zones' fast path), when
 *  it's the same, unset or unknown to this browser. */
export const useAccountZone = (): Zone => otherZone(useMe().data?.time_zone)

// ---------------------------------------------------------------- the user's day (photos and habits)
// A day begins at day_starts_at (5 am by default), so a 1:30 am photo or check-in belongs to the evening before.
// Same rule as the server (users/preferences.py local_day): the clock time in the account's zone, less the day
// start. Calendar, tasks and event times keep midnight days.

/** When the user's days begin: `startMin` minutes after midnight (300 for 5 am) in zone `tz`. */
export interface DayRule {
  startMin: number
  tz: Zone
}

export function useDayRule(): DayRule {
  const startMin = clockMinutes(usePreferences().day_starts_at)
  const tz = useAccountZone()
  return useMemo(() => ({ startMin, tz }), [startMin, tz])
}

/** The day `at` belongs to, as a local-midnight Date carrying that calendar date. */
export function userDay(at: Date | string, rule: DayRule): Date {
  const w = wallParts(new Date(at).getTime(), rule.tz)
  const day = new Date(w.y, w.mo, w.d)
  return w.h * 60 + w.mi < rule.startMin ? addDays(day, -1) : day
}

/** userDay as YYYY-MM-DD: the key photo day sections, /photos/days and habit entries use. */
export const userDayKey = (at: Date | string, rule: DayRule) => dayKey(userDay(at, rule))

/** When `day` begins: midnight in the account's zone plus the day start (a day page's photos run to the next one's). */
export const userDayStart = (day: Date, rule: DayRule) => atZoneMin(day, rule.startMin, rule.tz)
