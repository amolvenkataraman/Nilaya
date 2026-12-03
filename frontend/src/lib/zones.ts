// Time zones other than the browser's own: wall-clock parts of an instant in any IANA zone and back, and the list
// of zones. The calendar shows a picked display zone, and the account's zone decides which day a photo or habit
// check-in belongs to, as the server reckons it (users/preferences.py). `tz` undefined means the browser's own
// zone (the fast path through Date's local methods).

export type Zone = string | undefined

/** The browser's zone. */
export const HOME_ZONE: string = (() => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC'
  } catch {
    return 'UTC'
  }
})()

// ---------------------------------------------------------------- conversions
const partsCache = new Map<string, Intl.DateTimeFormat>()
function partsFmt(tz: string): Intl.DateTimeFormat {
  let f = partsCache.get(tz)
  if (!f) {
    f = new Intl.DateTimeFormat('en-US', {
      timeZone: tz,
      hourCycle: 'h23',
      year: 'numeric',
      month: 'numeric',
      day: 'numeric',
      hour: 'numeric',
      minute: 'numeric',
      second: 'numeric',
    })
    partsCache.set(tz, f)
  }
  return f
}

export interface Wall {
  y: number
  mo: number
  d: number
  h: number
  mi: number
  s: number
}

/** Wall-clock parts of instant `t` in `tz` (month 0-based). */
export function wallParts(t: number, tz: Zone): Wall {
  if (!tz) {
    const x = new Date(t)
    return { y: x.getFullYear(), mo: x.getMonth(), d: x.getDate(), h: x.getHours(), mi: x.getMinutes(), s: x.getSeconds() }
  }
  const w: Wall = { y: 0, mo: 0, d: 0, h: 0, mi: 0, s: 0 }
  for (const p of partsFmt(tz).formatToParts(t)) {
    if (p.type === 'year') w.y = +p.value
    else if (p.type === 'month') w.mo = +p.value - 1
    else if (p.type === 'day') w.d = +p.value
    else if (p.type === 'hour') w.h = +p.value % 24
    else if (p.type === 'minute') w.mi = +p.value
    else if (p.type === 'second') w.s = +p.value
  }
  return w
}

/** `tz`'s offset from UTC at instant `t`, in ms (Tokyo +32400000). */
export function offsetMs(t: number, tz: Zone): number {
  if (!tz) return -new Date(t).getTimezoneOffset() * 60_000
  const w = wallParts(t, tz)
  return Date.UTC(w.y, w.mo, w.d, w.h, w.mi, w.s) - Math.floor(t / 1000) * 1000
}

/** The instant at wall clock (y, mo, d) + `min` minutes in `tz`. Overflowing days/minutes roll over.
 *  A time skipped by a DST change moves forward by the gap and a repeated one takes its first
 *  occurrence, as `new Date(y, mo, d, 0, min)` does for the browser's zone. */
export function zonedTime(y: number, mo: number, d: number, min: number, tz: Zone): number {
  if (!tz) return new Date(y, mo, d, 0, min).getTime()
  const guess = Date.UTC(y, mo, d, 0, min)
  // Offsets a day either side: DST changes are months apart, so these are the two candidates.
  const before = offsetMs(guess - 86_400_000, tz)
  const after = offsetMs(guess + 86_400_000, tz)
  const t1 = guess - before
  const t2 = guess - after
  const ok1 = offsetMs(t1, tz) === before
  const ok2 = offsetMs(t2, tz) === after
  if (ok1 && ok2) return Math.min(t1, t2)
  if (ok1) return t1
  if (ok2) return t2
  return t1 // in the gap: the old offset puts it after the change
}

/** The calendar date of instant `t` in `tz`, as a local-midnight Date. */
export function zoneDay(t: number, tz: Zone): Date {
  const w = wallParts(t, tz)
  return new Date(w.y, w.mo, w.d)
}

const pad = (n: number) => String(n).padStart(2, '0')
/** YYYY-MM-DD of instant `t` in `tz`. */
export function zoneDayKey(t: number, tz: Zone): string {
  const w = wallParts(t, tz)
  return `${w.y}-${pad(w.mo + 1)}-${pad(w.d)}`
}

/** Wall-clock minutes past midnight of instant `t` in `tz`. */
export function zoneMinutes(t: number, tz: Zone): number {
  const w = wallParts(t, tz)
  return w.h * 60 + w.mi + w.s / 60
}

/** Midnight in `tz` that starts calendar day `day` (a local-midnight Date), as an instant. */
export const dayStartIn = (day: Date, tz: Zone) => zonedTime(day.getFullYear(), day.getMonth(), day.getDate(), 0, tz)

/** The instant `min` wall-clock minutes into `day` in `tz` (1440 = the next midnight). */
export const atZoneMin = (day: Date, min: number, tz: Zone) =>
  new Date(zonedTime(day.getFullYear(), day.getMonth(), day.getDate(), min, tz))

/** Move an instant by whole days and minutes on `tz`'s wall clock (a drag in the week grid). */
export function shiftWall(t: number, days: number, mins: number, tz: Zone): Date {
  const w = wallParts(t, tz)
  return new Date(zonedTime(w.y, w.mo, w.d + days, w.h * 60 + w.mi + mins, tz) + w.s * 1000)
}

// ---------------------------------------------------------------- zone list
const FALLBACK_ZONES = [
  'Pacific/Honolulu',
  'America/Anchorage',
  'America/Los_Angeles',
  'America/Vancouver',
  'America/Denver',
  'America/Phoenix',
  'America/Chicago',
  'America/Mexico_City',
  'America/Toronto',
  'America/New_York',
  'America/Halifax',
  'America/St_Johns',
  'America/Bogota',
  'America/Lima',
  'America/Santiago',
  'America/Sao_Paulo',
  'America/Argentina/Buenos_Aires',
  'Atlantic/Azores',
  'Atlantic/Reykjavik',
  'Europe/London',
  'Europe/Dublin',
  'Europe/Lisbon',
  'Europe/Paris',
  'Europe/Berlin',
  'Europe/Madrid',
  'Europe/Rome',
  'Europe/Amsterdam',
  'Europe/Stockholm',
  'Europe/Warsaw',
  'Europe/Athens',
  'Europe/Helsinki',
  'Europe/Istanbul',
  'Europe/Moscow',
  'Africa/Lagos',
  'Africa/Cairo',
  'Africa/Johannesburg',
  'Africa/Nairobi',
  'Asia/Jerusalem',
  'Asia/Riyadh',
  'Asia/Tehran',
  'Asia/Dubai',
  'Asia/Karachi',
  'Asia/Kolkata',
  'Asia/Kathmandu',
  'Asia/Dhaka',
  'Asia/Bangkok',
  'Asia/Jakarta',
  'Asia/Singapore',
  'Asia/Shanghai',
  'Asia/Hong_Kong',
  'Asia/Taipei',
  'Asia/Manila',
  'Asia/Seoul',
  'Asia/Tokyo',
  'Australia/Perth',
  'Australia/Adelaide',
  'Australia/Brisbane',
  'Australia/Sydney',
  'Pacific/Auckland',
  'Pacific/Fiji',
  'UTC',
]

/** Every IANA zone this browser knows (a short list where Intl can't enumerate them), the browser's own and UTC
 *  always among them, and `keep` (a zone already chosen) first if the list lacks it. */
export function allZones(keep?: string | null): string[] {
  known ??= knownZones()
  return keep && !known.includes(keep) ? [keep, ...known] : known
}
let known: string[] | undefined
function knownZones(): string[] {
  let zones: string[] = []
  try {
    zones = Intl.supportedValuesOf('timeZone')
  } catch {
    /* old browser */
  }
  return [...new Set([...(zones.length ? zones : FALLBACK_ZONES), HOME_ZONE, 'UTC'])]
}

/** Whether this browser can display `tz`. */
export function validZone(tz: string | null | undefined): tz is string {
  if (!tz) return false
  try {
    partsFmt(tz)
    return true
  } catch {
    return false
  }
}
