import { dayDiff, fmtDate } from '../../lib/dates'
import { wrapLngs } from '../../lib/map/geo'

/** Video length in seconds -> "1:05". */
export function fmtDuration(sec: number | null): string {
  if (!sec || sec < 0) return ''
  const t = Math.round(sec)
  const h = Math.floor(t / 3600),
    m = Math.floor((t % 3600) / 60),
    s = t % 60
  const pad = (x: number) => String(x).padStart(2, '0')
  return h ? `${h}:${pad(m)}:${pad(s)}` : `${m}:${pad(s)}` // 12:04:29, not 724:29
}

/** Day header: "Today", "Yesterday", "Fri, Jul 31" (year added when not this year). */
export function dayLabel(d: Date, now = new Date()): string {
  const diff = dayDiff(d, now)
  if (diff === 0) return 'Today'
  if (diff === 1) return 'Yesterday'
  return fmtDate(
    d,
    d.getFullYear() === now.getFullYear()
      ? { weekday: 'short', month: 'short', day: 'numeric' }
      : { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' },
  )
}

/** Total duration in seconds -> always h:mm:ss ("0:04:05", "123:04:05"), like the classic Storage page. */
export function fmtHms(sec: number): string {
  const t = Math.max(0, Math.round(sec || 0))
  const pad = (x: number) => String(x).padStart(2, '0')
  return `${Math.floor(t / 3600)}:${pad(Math.floor((t % 3600) / 60))}:${pad(t % 60)}`
}

/** The timeline filtered to a map area (GET /photos/timeline?north=&south=&east=&west=), longitudes wrapped (wrapLngs). */
export function photosInArea(north: number, south: number, east: number, west: number): string {
  const [w, e] = wrapLngs(west, east)
  const r = (v: number) => v.toFixed(5)
  return `/photos?north=${r(Math.min(90, north))}&south=${r(Math.max(-90, south))}&east=${r(e)}&west=${r(w)}`
}
