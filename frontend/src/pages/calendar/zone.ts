// The calendar's display time zone and first day of the week, and formatting in that zone.
//
// Days in the calendar are plain local Date objects at local midnight: they carry a calendar date
// (year, month, day), never an instant. Instants (event starts, "now") become wall-clock parts in the
// display zone through lib/zones, and nothing else in the calendar converts between the two. `tz`
// undefined means the browser's own zone (the default, and the fast path through Date's local methods).
import { createContext, useContext, useEffect, useState } from 'react'
import { fmtDate, fmtTime } from '../../lib/dates'
import { userKey } from '../../lib/owner'
import { DEFAULT_PREFS, type WeekStart, usePreferences, useSavePreferences } from '../../lib/preferences'
import { readPref, writePref } from '../../lib/storage'
import { HOME_ZONE, offsetMs, validZone, wallParts, type Zone, zonedTime } from '../../lib/zones'

export type { WeekStart }

export interface CalPrefs {
  tz: Zone
  weekStart: WeekStart
}
export const CalPrefsContext = createContext<CalPrefs>({ tz: undefined, weekStart: DEFAULT_PREFS.week_start })
export const useCalPrefs = () => useContext(CalPrefsContext)

const pad = (n: number) => String(n).padStart(2, '0')

// ---------------------------------------------------------------- formatting
/** "3:30 PM" or "15:30" in `tz` (the account's clock). */
export const fmtTimeIn = (d: Date | number, tz: Zone) => fmtTime(d, tz)
/** Date#toLocaleDateString-like text in `tz` (the account's date format, cached formatters). */
export const fmtDateIn = (d: Date | number, opts: Intl.DateTimeFormatOptions, tz: Zone) => fmtDate(d, { ...opts, timeZone: tz })
/** Short chip time: "3pm", "3:30pm"; a 24-hour clock keeps its minutes ("15:00"), as a bare "15" isn't a time. */
export function chipTime(d: Date | number, tz: Zone): string {
  const t = fmtTimeIn(d, tz)
  return /\p{L}/u.test(t)
    ? t
        .replace(/:00(?=\s|$)/, '')
        .replace(/\s/g, '')
        .toLowerCase()
    : t
}

/** "GMT-5", "GMT+5:30", "GMT" for an offset in ms. */
export function gmtText(off: number): string {
  if (!off) return 'GMT'
  const m = Math.round(Math.abs(off) / 60_000)
  return `GMT${off < 0 ? '-' : '+'}${Math.floor(m / 60)}${m % 60 ? ':' + pad(m % 60) : ''}`
}
/** `tz`'s GMT offset label at instant `t`. */
export const gmtLabel = (t: number, tz: Zone) => gmtText(offsetMs(t, tz))

/** "Tokyo", "Buenos Aires", "UTC" from an IANA name. */
export const zoneCity = (tz: string) => (tz.split('/').pop() || tz).replace(/_/g, ' ')

// ---------------------------------------------------------------- <input type="datetime-local">
/** "YYYY-MM-DDTHH:mm" on `tz`'s wall clock. */
export function toZoneInput(iso: string | null | undefined, tz: Zone): string {
  if (!iso) return ''
  const w = wallParts(new Date(iso).getTime(), tz)
  return `${w.y}-${pad(w.mo + 1)}-${pad(w.d)}T${pad(w.h)}:${pad(w.mi)}`
}
/** A datetime-local value meant as wall-clock time in `tz`, as a UTC ISO string. */
export function fromZoneInput(value: string, tz: Zone): string | null {
  const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value)
  if (!m) return null
  const t = zonedTime(+m[1], +m[2] - 1, +m[3], +m[4] * 60 + +m[5], tz)
  return Number.isNaN(t) ? null : new Date(t).toISOString()
}

// ---------------------------------------------------------------- persisted choices
const TZ_KEY = 'app.calendar.tz' // sessionStorage: this window only
const WEEK_KEY = 'app.calendar.weekStart' // localStorage, per user

/** The temporary display zone (undefined = home), kept for this browser window only. */
export function useDisplayZone(): [Zone, (tz: Zone) => void] {
  const [tz, setTz] = useState<Zone>(() => {
    try {
      const v = sessionStorage.getItem(TZ_KEY)
      return validZone(v) && v !== HOME_ZONE ? v : undefined
    } catch {
      return undefined
    }
  })
  const set = (next: Zone) => {
    const v = next && next !== HOME_ZONE && validZone(next) ? next : undefined
    setTz(v)
    try {
      if (v) sessionStorage.setItem(TZ_KEY, v)
      else sessionStorage.removeItem(TZ_KEY)
    } catch {
      /* this page only */
    }
  }
  return [tz, set]
}

/** First day of the week: the account's preference (Settings › Preferences). A choice this browser saved before
 *  it moved to the account is sent up once and forgotten here. */
export function useWeekStart(userId: string | undefined): [WeekStart, (v: WeekStart) => void] {
  const { week_start } = usePreferences()
  const save = useSavePreferences()
  const { mutate } = save
  useEffect(() => {
    const key = userKey(WEEK_KEY, userId)
    if (!key) return
    const old = readPref(key, '')
    if (!old) return
    writePref(key, null)
    mutate({ week_start: old === '0' ? 0 : 1 })
  }, [userId, mutate])
  return [week_start, (v) => mutate({ week_start: v })]
}
