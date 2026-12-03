// The task calendar's date range and requests: the weeks a month grid shows, the list params for a range, and
// which parts of a range still need fetching. Pure, unit-tested.
import { addDays, type FirstDay, startOfWeek } from '../../lib/dates'
import type { TaskQuery } from '../../lib/queries'

/** Tasks per range request. */
const PAGE = 500

/** The 6-week window shown for `month`, in weeks that start on `weekStart` (the account's preference). */
export function calendarRange(month: Date, weekStart: FirstDay): { start: Date; end: Date } {
  const start = startOfWeek(new Date(month.getFullYear(), month.getMonth(), 1), weekStart)
  return { start, end: addDays(start, 42) }
}

/** A range query for a list: its filters without the date-window views, and done tasks included. */
export function calendarParams(base: TaskQuery, start: Date, end: Date): TaskQuery {
  const p: TaskQuery = { ...base, due_after: start.toISOString(), due_before: end.toISOString(), limit: PAGE, sort: 'due' }
  delete p.top_level
  if (p.done === false && p.project) delete p.done
  if (['today', 'upcoming', 'overdue', 'nodate'].includes(String(p.view))) delete p.view
  return p
}

/** Parts of [a, b) not covered by `have` (ranges as ms). */
export function rangeGaps(have: [number, number][], a: number, b: number): [number, number][] {
  const out: [number, number][] = []
  let at = a
  for (const [s, e] of [...have].sort((x, y) => x[0] - y[0])) {
    if (e <= at || s >= b) continue
    if (s > at) out.push([at, s])
    at = Math.max(at, e)
    if (at >= b) break
  }
  if (at < b) out.push([at, b])
  return out
}
