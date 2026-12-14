// How the agenda (GET /calendar/agenda) is cut into an Overdue section and days in the display zone. Pure, so the
// rules are unit-tested: only deadlines and tasks can be overdue; an event or all-day item that began on an
// earlier day is still on (the server leaves out the ones already over), so it shows under today.
import { dayKey, groupByDay, isEndOfDay, placedStart } from '../../lib/dates'
import type { AgendaItem } from '../../lib/types'
import { dayStartIn, type Zone, zoneDay } from '../../lib/zones'
import { toZoneInput } from './zone'

/** Date-only items (all-day events, tasks due "on a day" at 23:59) stay on their own date in any zone. */
export const dateOnly = (i: AgendaItem) => i.kind === 'all_day' || (i.kind === 'task' && !!i.start_at && isEndOfDay(new Date(i.start_at)))

export function agendaSections(items: AgendaItem[], tz: Zone, now = Date.now()) {
  const today = zoneDay(now, tz) // today in the display zone
  const todayStart = dayStartIn(today, tz)
  const overdue = items.filter(
    (i) => (i.kind === 'deadline' || i.kind === 'task') && i.start_at && new Date(i.start_at).getTime() < todayStart,
  )
  const todayAt = `${dayKey(today)}T00:00:00`
  // Timed items by their wall clock in the display zone (a zone-less local string, like all-day ones); all-day
  // items by their own date (in another zone their instant falls on the neighbouring day).
  const placeOf = (i: AgendaItem) => {
    const at = placedStart(i)
    const local = at && !dateOnly(i) ? toZoneInput(at, tz) : at
    return (i.kind === 'all_day' || i.kind === 'event') && local && local < todayAt ? todayAt : local
  }
  const late = new Set(overdue)
  const rest = items
    .filter((i) => !late.has(i))
    .map((i, n) => {
      const at = placeOf(i)
      return { i, n, at, key: at ? dayKey(new Date(at)) : '~' }
    })
    .sort((a, b) => a.key.localeCompare(b.key) || a.n - b.n)
  const placed = new Map(rest.map((x) => [x.i, x.at]))
  return {
    today,
    overdue,
    groups: groupByDay(
      rest.map((x) => x.i),
      (i) => placed.get(i) ?? null,
    ),
  }
}
