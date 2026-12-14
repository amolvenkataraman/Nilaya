// Home's view of the 7-day agenda: what's on today (events covering today, all-day items, ongoing multi-day
// events), how many timed items are left, the next start within two hours, and what comes after today.
// Tasks (kind 'task') are left out: the Tasks card shows them.
import { useMemo } from 'react'
import { addDays, coversDay, isSameDay, placedStart, startOfDay } from '../../lib/dates'
import { DASH_AGENDA_DAYS, useAgenda } from '../../lib/queries'
import type { AgendaItem } from '../../lib/types'

export function splitAgenda(items: AgendaItem[], now: Date) {
  const notTask = items.filter((i) => i.kind !== 'task')
  const today = notTask.filter((i) =>
    i.kind === 'all_day' && i.start_on
      ? coversDay(i, now)
      : !i.start_at || isSameDay(new Date(i.start_at), now) || (!!i.end_at && new Date(i.end_at) > now && new Date(i.start_at) < now),
  )
  const tomorrow = startOfDay(addDays(now, 1))
  return {
    today,
    /** Timed items today that haven't ended. */
    left: today.filter((i) => i.kind !== 'all_day' && i.start_at && new Date(i.end_at ?? i.start_at) > now).length,
    /** The next timed start within two hours. */
    soon: notTask.find(
      (i) =>
        i.kind !== 'all_day' && i.start_at && new Date(i.start_at) > now && new Date(i.start_at).getTime() - now.getTime() < 2 * 3600_000,
    ),
    later: notTask.filter((i) => i.start_at && new Date(placedStart(i) as string) >= tomorrow),
  }
}

export function useTodayAgenda(now: Date, enabled = true) {
  const agenda = useAgenda(DASH_AGENDA_DAYS, false, enabled)
  const split = useMemo(() => (agenda.data ? splitAgenda(agenda.data, now) : null), [agenda.data, now])
  return { agenda, split }
}
