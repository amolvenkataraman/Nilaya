// The week (7 days, 3 on phones) and day views: all-day items on top, timed events placed by wall clock in the
// display zone, tasks at their due time, the now line, and mouse drag to create, move and resize events. Time outside
// the working hours and days (Settings › Preferences) is shaded, by wall clock in the display zone.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useIsPhone } from '../../components/ui'
import { cn } from '../../lib/cn'
import { dayKey, fmtHour, fmtTime, isSameDay } from '../../lib/dates'
import { usePreferences } from '../../lib/preferences'
import type { CalEvent } from '../../lib/types'
import { BirthdayChip, EventChip, PhotoBadge, TaskChip } from './chips'
import { isAllDayTask } from './layers'
import { atWallMin, clampDay, DAY_MIN, layoutDay } from './layout'
import { DayHeader, TimeGrid } from './TimeGrid'
import type { Layers } from './types'
import { offSpans, openingMinute, workSpans } from './workHours'
import { gmtLabel, useCalPrefs } from './zone'
import { HOME_ZONE, dayStartIn, shiftWall, wallParts, zoneDay, zoneMinutes, type Zone } from '../../lib/zones'
import { DayColumn } from './DayColumn'

interface Props {
  days: Date[]
  byDay: Map<string, CalEvent[]>
  colour: (e: CalEvent) => string
  now: Date
  layers: Layers
  onCreate: (start: Date, end?: Date, allDay?: boolean) => void
  onEvent: (e: CalEvent) => void
  onOpenDay: (d: Date) => void
  /** Events the user may drag (move / resize). */
  canEdit?: (e: CalEvent) => boolean
  /** Drag-moved or resized: the new start and end. */
  onMove?: (e: CalEvent, start: Date, end: Date | null) => void
  /** The time zone label in the corner was clicked (pick a display zone). */
  onZone?: () => void
}

// Mouse/pen drag on the time grid: drag empty space to create a range, drag an event to move it
// (also to another day), drag its bottom edge to resize. Touch keeps tap-to-create (scrolling wins).
type Drag = {
  mode: 'create' | 'move' | 'resize'
  ev?: CalEvent
  day: number
  origDay: number
  a: number
  b: number
  anchor: number
  origStart: number
  moved: boolean
  x0: number
  y0: number
}
/** Drag steps, in minutes. */
const Q = 15
const snapQ = (m: number) => clampDay(Math.round(m / Q) * Q)
/** Pixels a press must travel before it counts as a drag (a click below that). */
const DRAG_SLOP = 6

/** The home zone's time at each display-zone hour of `day` ("9 PM", "8:30 PM"), for the second gutter. */
function homeHours(day: Date, tz: Zone): string[] {
  return Array.from({ length: 24 }, (_, h) => {
    const t = atWallMin(day, h * 60, tz).getTime()
    return wallParts(t, undefined).mi ? fmtTime(new Date(t)) : fmtHour(t)
  })
}

export function WeekView({ days, byDay, colour, now, layers, onCreate, onEvent, onOpenDay, canEdit, onMove, onZone }: Props) {
  const { tz } = useCalPrefs()
  const prefs = usePreferences()
  // A second gutter with the home zone's hours while another zone is shown (not on phones: too narrow).
  const phone = useIsPhone()
  const dual = !!tz && !phone
  const scroller = useRef<HTMLDivElement>(null)
  const body = useRef<HTMLDivElement>(null)
  const [drag, setDrag] = useState<Drag | null>(null)
  const dragRef = useRef<Drag | null>(null)
  const suppress = useRef(false)
  const cb = useRef({ days, onCreate, onMove, tz })
  cb.current = { days, onCreate, onMove, tz }
  const stop = useRef<() => void>(() => {})
  useEffect(() => () => stop.current(), [])

  const allDay = useMemo(() => days.map((d) => (byDay.get(dayKey(d)) ?? []).filter((e) => e.kind === 'all_day')), [days, byDay])
  const placed = useMemo(() => days.map((d) => layoutDay(byDay.get(dayKey(d)) ?? [], d, tz)), [days, byDay, tz])
  const dayTasks = useMemo(() => days.map((d) => layers.tasks.get(dayKey(d)) ?? []), [days, layers.tasks])
  const dayBdays = useMemo(() => days.map((d) => layers.birthdays.get(dayKey(d)) ?? []), [days, layers.birthdays])
  const offHours = useMemo(() => days.map((d) => offSpans(workSpans(d, prefs))), [days, prefs])

  function locate(e: { clientX: number; clientY: number }) {
    const cols = Array.from(body.current?.querySelectorAll<HTMLElement>('[data-day-col]') ?? [])
    if (!cols.length) return { day: 0, min: 0 }
    let day = cols.findIndex((c) => {
      const r = c.getBoundingClientRect()
      return e.clientX >= r.left && e.clientX < r.right
    })
    if (day < 0) day = e.clientX < cols[0].getBoundingClientRect().left ? 0 : cols.length - 1
    const r = cols[0].getBoundingClientRect()
    return { day, min: clampDay(((e.clientY - r.top) / r.height) * DAY_MIN) }
  }

  function onPointerDown(pe: React.PointerEvent) {
    if (pe.button !== 0 || pe.pointerType === 'touch' || dragRef.current) return
    const t = pe.target as HTMLElement
    if (t.closest('[data-task-chip]')) return
    const { day, min } = locate(pe)
    const evEl = t.closest<HTMLElement>('[data-ev]')
    let d: Drag
    if (evEl) {
      const ev = placed[day]?.find((p) => p.event.id === evEl.dataset.ev)
      if (!ev || !canEdit?.(ev.event) || !onMove) return
      d = {
        mode: t.closest('[data-resize]') ? 'resize' : 'move',
        ev: ev.event,
        day,
        origDay: day,
        a: ev.startMin,
        b: ev.endMin,
        anchor: min - ev.startMin,
        origStart: ev.startMin,
        moved: false,
        x0: pe.clientX,
        y0: pe.clientY,
      }
    } else {
      if (!t.closest('[data-day-col]')) return
      const m0 = Math.floor(min / Q) * Q
      d = { mode: 'create', day, origDay: day, a: m0, b: m0 + Q, anchor: m0, origStart: m0, moved: false, x0: pe.clientX, y0: pe.clientY }
    }
    dragRef.current = d
    const move = (e: PointerEvent) => {
      const c = dragRef.current
      if (!c) return
      if (!c.moved && Math.hypot(e.clientX - c.x0, e.clientY - c.y0) < DRAG_SLOP) return
      e.preventDefault()
      const { day: dy, min: m } = locate(e)
      let next: Drag
      if (c.mode === 'create') {
        const s = snapQ(m)
        next = { ...c, moved: true, a: Math.min(c.anchor, s), b: Math.max(c.anchor + Q, s) }
      } else if (c.mode === 'move') {
        const dur = c.b - c.a
        const a = Math.max(0, Math.min(DAY_MIN - Math.min(dur, DAY_MIN), snapQ(m - c.anchor)))
        next = { ...c, moved: true, day: dy, a, b: a + dur }
      } else {
        next = { ...c, moved: true, b: Math.max(c.a + Q, snapQ(m)) }
      }
      dragRef.current = next
      setDrag(next)
    }
    const up = () => {
      const c = dragRef.current
      stop.current()
      if (!c?.moved) return
      suppress.current = true
      setTimeout(() => {
        suppress.current = false
      }, 0)
      const { days: ds, onCreate: create, onMove: moved, tz: zone } = cb.current
      // Wall-clock minutes in the display zone → instants (right on DST change days too).
      const day = ds[c.day]
      if (c.mode === 'create') return create(atWallMin(day, c.a, zone), atWallMin(day, c.b, zone))
      const ev = c.ev!
      const s = new Date(ev.start_at)
      if (c.mode === 'resize') return moved?.(ev, s, atWallMin(day, c.b, zone))
      const ns = shiftWall(s.getTime(), c.day - c.origDay, c.a - c.origStart, zone)
      if (ns.getTime() === s.getTime()) return
      moved?.(ev, ns, ev.end_at ? new Date(ns.getTime() + (new Date(ev.end_at).getTime() - s.getTime())) : null)
    }
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation()
        dragRef.current = null
        stop.current()
      }
    }
    stop.current = () => {
      window.removeEventListener('pointermove', move)
      window.removeEventListener('pointerup', up)
      window.removeEventListener('keydown', key, true)
      dragRef.current = null
      setDrag(null)
    }
    window.addEventListener('pointermove', move)
    window.addEventListener('pointerup', up)
    window.addEventListener('keydown', key, true)
  }
  const rangeKey = dayKey(days[0]) + days.length
  const nowDay = zoneDay(now.getTime(), tz) // today in the display zone
  const showsToday = days.some((d) => isSameDay(d, nowDay))
  const nowMin = zoneMinutes(now.getTime(), tz)

  // Scroll to the working day (or to just before now, during it) when the range, zone or working hours change, not
  // as time passes.
  // biome-ignore lint/correctness/useExhaustiveDependencies: those are the triggers; now moves every minute
  useLayoutEffect(() => {
    const el = scroller.current
    if (el) el.scrollTop = (el.scrollHeight / DAY_MIN) * openingMinute(showsToday ? nowMin : null, prefs) - 4
  }, [rangeKey, tz, prefs.work_start, prefs.work_end])

  const home = useMemo(() => (dual ? homeHours(days[0], tz) : null), [dual, days, tz])
  // The zone label: its offset now (or midday of the first day shown, if today isn't in view).
  const at = showsToday ? now.getTime() : dayStartIn(days[0], tz) + 12 * 3600_000
  const zoneLabel = gmtLabel(at, tz ?? HOME_ZONE)
  const zoneTitle = `${tz ? `Showing ${tz} (${zoneLabel}) for this window; yours is ${HOME_ZONE}` : `Time zone: ${HOME_ZONE} (${zoneLabel})`}. Click to show another zone.`

  return (
    <TimeGrid
      days={days}
      wide={dual}
      scrollRef={scroller}
      bodyRef={body}
      bodyClassName={drag ? 'cursor-grabbing! select-none [&_*]:cursor-grabbing! [&_*]:select-none' : undefined}
      bodyProps={{
        onPointerDown,
        onClickCapture: (e) => {
          if (suppress.current) {
            suppress.current = false
            e.stopPropagation()
            e.preventDefault()
          }
        },
      }}
      homeHours={home}
      corner={
        onZone ? (
          <button
            type="button"
            className={cn(
              'flex cursor-pointer items-end justify-end gap-1.5 border-0 bg-transparent pt-0 pr-2 pb-1.5 pl-0 text-3xs whitespace-nowrap tabular-nums',
              'hover:bg-hover hover:text-fg max-md:pr-1 max-md:text-right max-md:leading-[1.15] max-md:whitespace-normal',
              tz ? 'font-semibold text-accent' : 'text-muted',
            )}
            onClick={onZone}
            title={zoneTitle}
            aria-label={zoneTitle}
          >
            {dual && <span className="font-normal text-muted opacity-80">{gmtLabel(at, undefined)}</span>}
            <span>{zoneLabel.replace('GMT', 'GMT​') /* may wrap after "GMT" in a phone's narrow gutter */}</span>
          </button>
        ) : undefined
      }
      head={(d) => (
        <>
          <DayHeader day={d} today={isSameDay(d, nowDay)} onClick={() => onOpenDay(d)} />
          <PhotoBadge day={d} count={layers.photos?.[dayKey(d)]} className="absolute top-1 right-1" />
        </>
      )}
      allDay={(d, i) => (
        // biome-ignore lint/a11y/noStaticElementInteractions lint/a11y/useKeyWithClickEvents: a mouse shortcut; N creates events from the keyboard
        <div
          key={d.getTime()}
          className="grid min-w-0 cursor-default content-start gap-0.5 border-l border-border p-0.5"
          onClick={() => onCreate(d, undefined, true)}
        >
          {dayBdays[i].map((b) => (
            <BirthdayChip key={b.id} b={b} />
          ))}
          {allDay[i].map((e) => (
            <EventChip key={e.id} e={e} day={d} colour={colour(e)} onClick={() => onEvent(e)} />
          ))}
          {dayTasks[i].filter(isAllDayTask).map((t) => (
            <TaskChip key={t.id} task={t} onOpen={layers.onTask} />
          ))}
        </div>
      )}
    >
      {days.map((d, i) => (
        <DayColumn
          key={d.getTime()}
          day={d}
          tz={tz}
          items={placed[i]}
          off={offHours[i]}
          colour={colour}
          onEvent={onEvent}
          onCreate={onCreate}
          nowMin={isSameDay(d, nowDay) ? nowMin : null}
          tasks={dayTasks[i].filter((t) => !isAllDayTask(t))}
          onTask={layers.onTask}
          canEdit={onMove ? canEdit : undefined}
          ghost={
            drag?.moved && drag.day === i
              ? { a: drag.a, b: drag.b, colour: drag.ev ? colour(drag.ev) : 'var(--app-accent)', name: drag.ev?.name ?? '' }
              : null
          }
          draggingId={drag?.moved && drag.mode === 'move' ? drag.ev?.id : undefined}
        />
      ))}
    </TimeGrid>
  )
}
