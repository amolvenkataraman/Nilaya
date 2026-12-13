// The calendar's keyboard: T today, J/K (or arrows, . and ,) move, M W D A views, N/C new event, S subscribe,
// Q quick task (with calendar.tasks on), I insights; Ctrl+←/→ move, Ctrl+Shift+←/→ a year (as in the classic
// calendar). Quiet while a dialog, menu or the palette is open, or the event form is. Q is also the app-wide quick
// add, and the letter after a "g" an app jump, so these take the key from Shell (usePageHotkey).
import { useHotkey, usePageHotkey } from '../../components/ui'
import { layerOpen } from '../../components/layers'
import { addMonths } from '../../lib/dates'
import { WITH } from './layers'
import type { CalState } from './range'
import type { CalChange } from './useCalendarUrl'

export interface CalendarKeys {
  state: CalState
  /** The event form is open. */
  editing: boolean
  update: (c: CalChange) => void
  today: () => void
  go: (dir: number) => void
  newEvent: () => void
  quickEvent: () => void
  subscribe: () => void
  quickTask: () => void
  toggleInsights: () => void
}

/** What each plain key does (null: the key is the calendar's but does nothing in this view). */
function action(key: string, k: CalendarKeys): (() => void) | null | undefined {
  const movable = k.state.view !== 'agenda'
  switch (key) {
    case 't':
      return k.today
    case 'j':
    case 'ArrowRight':
    case '.':
      return movable ? () => k.go(1) : null
    case 'k':
    case 'ArrowLeft':
    case ',':
    case 'p':
      return movable ? () => k.go(-1) : null
    case 'm':
      return () => k.update({ view: 'month' })
    case 'w':
      return () => k.update({ view: 'week' })
    case 'd':
      return () => k.update({ view: 'day' })
    case 'a':
      return () => k.update({ view: 'agenda' })
    case 'n':
      return k.newEvent
    case 'c':
      return k.quickEvent
    case 's':
      return k.subscribe
    case 'q':
      return WITH.tasks ? k.quickTask : undefined
    case 'i':
      return k.toggleInsights
  }
}

export function useCalendarHotkeys(k: CalendarKeys) {
  usePageHotkey(
    (e) =>
      !e.metaKey && !e.ctrlKey && !e.altKey && !k.editing && !layerOpen(['dialog', 'palette', 'menu']) && action(e.key, k) !== undefined,
    (e) => action(e.key, k)?.(),
  )
  useHotkey(
    (e) =>
      (e.ctrlKey || e.metaKey) && !e.altKey && (e.key === 'ArrowLeft' || e.key === 'ArrowRight') && !k.editing && !layerOpen(['dialog']),
    (e) => {
      e.preventDefault()
      const dir = e.key === 'ArrowRight' ? 1 : -1
      if (e.shiftKey) k.update({ date: addMonths(k.state.date, 12 * dir) })
      else if (k.state.view !== 'agenda') k.go(dir)
    },
  )
}
