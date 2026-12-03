// One day's column in the week view: working-hours shading, its timed events (TimedEvent), task chips at their
// due time and the ghost of an event being dragged; a click creates an event there.
import { useRef, type CSSProperties } from 'react'
import { Icon } from '../../components/Icon'
import { cn } from '../../lib/cn'
import type { CalEvent, Task } from '../../lib/types'
import { GHOST, TaskChip } from './chips'
import { categoryName, eventIcon } from './format'
import { atWallMin, DAY_MIN, pct, snap, type Placed } from './layout'
import { dayColumn, NowLine, OffHours } from './TimeGrid'
import type { MinSpan } from './workHours'
import { fmtTimeIn } from './zone'
import { zoneDayKey, zoneMinutes, type Zone } from '../../lib/zones'
import { fmtTime } from '../../lib/dates'

const minLabel = (m: number) => fmtTime(new Date(2000, 0, 1, 0, m))

export function DayColumn({
  day,
  tz,
  items,
  off,
  colour,
  onEvent,
  onCreate,
  nowMin,
  tasks,
  onTask,
  canEdit,
  ghost,
  draggingId,
}: {
  day: Date
  tz: Zone
  items: Placed[]
  /** Outside working hours, shaded. */
  off: readonly MinSpan[]
  colour: (e: CalEvent) => string
  onEvent: (e: CalEvent) => void
  onCreate: (start: Date, end?: Date) => void
  nowMin: number | null
  tasks: Task[]
  onTask: (t: Task) => void
  canEdit?: (e: CalEvent) => boolean
  ghost: { a: number; b: number; colour: string; name: string } | null
  draggingId?: string
}) {
  const col = useRef<HTMLDivElement>(null)
  return (
    // biome-ignore lint/a11y/noStaticElementInteractions lint/a11y/useKeyWithClickEvents: a mouse shortcut; N creates events from the keyboard
    <div
      ref={col}
      data-day-col
      className={dayColumn()}
      onClick={(e) => {
        const r = col.current!.getBoundingClientRect()
        const min = snap(((e.clientY - r.top) / r.height) * DAY_MIN - 15)
        // Wall-clock time in the display zone; the end is an hour later on that clock too.
        onCreate(atWallMin(day, min, tz), atWallMin(day, min + 60, tz))
      }}
    >
      <OffHours spans={off} />
      {items.map((p) => (
        <TimedEvent
          key={p.event.id}
          p={p}
          tz={tz}
          colour={colour(p.event)}
          onEvent={onEvent}
          movable={!!canEdit?.(p.event)}
          dragging={draggingId === p.event.id}
        />
      ))}
      {tasks.map((t) => (
        <div
          key={t.id}
          data-task-chip
          className="absolute right-0.5 left-0.5 z-2"
          style={{ top: pct(Math.floor(zoneMinutes(new Date(t.due!).getTime(), tz))) }}
        >
          <TaskChip task={t} onOpen={onTask} floating />
        </div>
      ))}
      {ghost && (
        <div
          className={cn(
            'pointer-events-none absolute right-1 left-0.5 z-6 flex min-h-4.5 flex-col gap-px overflow-hidden rounded-[5px] px-1.5 py-0.75 text-xs leading-tight text-fg',
            'bg-[color-mix(in_srgb,var(--c)_28%,var(--app-surface))] shadow-[inset_3px_0_0_var(--c),0_4px_14px_rgba(0,0,0,0.18)]',
          )}
          style={{ '--c': ghost.colour, top: pct(ghost.a), height: pct(ghost.b - ghost.a) } as CSSProperties}
          aria-hidden="true"
        >
          {ghost.name && <strong className="min-w-0 truncate">{ghost.name}</strong>}
          <span className="text-muted tabular-nums">
            {minLabel(ghost.a)} – {minLabel(ghost.b)}
          </span>
        </div>
      )}
      {nowMin != null && <NowLine min={nowMin} />}
    </div>
  )
}

/** One timed event in its column. Short ones fit name and time on a line; tall ones add place and category. */
function TimedEvent({
  p: { event: e, startMin, endMin, col, cols },
  tz,
  colour,
  onEvent,
  movable,
  dragging,
}: {
  p: Placed
  tz: Zone
  colour: string
  onEvent: (e: CalEvent) => void
  movable: boolean
  dragging: boolean
}) {
  const dur = endMin - startMin
  const s = new Date(e.start)
  const deadline = e.kind === 'deadline'
  const short = dur < 45
  const label = `${e.name}, ${deadline ? 'due ' : ''}${fmtTimeIn(s, tz)}${e.end ? ` to ${fmtTimeIn(new Date(e.end), tz)}` : ''}${e.location ? `, ${e.location}` : ''}`
  const icon = eventIcon(e)
  const cat = categoryName(e)
  const done = e.completed && 'line-through'
  return (
    <button
      type="button"
      data-ev={e.id}
      className={cn(
        'group/ev absolute z-1 flex min-h-4.5 flex-col items-start gap-px overflow-hidden rounded-[5px] border-0 px-1.5 text-left text-xs leading-tight text-fg',
        'transition-[background-color] duration-100 hover:z-3 focus-visible:z-4 [&>*]:flex-none',
        deadline
          ? 'h-5 justify-center bg-surface py-0 font-medium shadow-[inset_0_0_0_1px_color-mix(in_srgb,var(--c)_55%,var(--app-border))]'
          : 'bg-[color-mix(in_srgb,var(--c)_16%,var(--app-surface))] shadow-[inset_3px_0_0_var(--c),0_0_0_1px_var(--app-surface)] hover:bg-[color-mix(in_srgb,var(--c)_26%,var(--app-surface))]',
        !deadline && (short ? 'justify-center pt-px pb-0' : 'py-0.75'),
        dragging ? 'opacity-35' : e.completed && 'opacity-60',
        movable && 'cursor-grab',
        e.ghost && GHOST,
      )}
      style={
        {
          '--c': colour,
          top: pct(startMin),
          height: deadline ? undefined : `calc(${pct(dur)} - 2px)`,
          left: `calc(${(col / cols) * 100}% + 1px)`,
          width: `calc(${(1 / cols) * 100}% - ${cols > 1 ? 3 : 6}px)`,
        } as CSSProperties
      }
      onClick={(ev) => {
        ev.stopPropagation()
        onEvent(e)
      }}
      title={label}
      aria-label={label}
    >
      {deadline ? (
        <span className="flex max-w-full min-w-0 items-center gap-1 whitespace-nowrap">
          <Icon name="flag" size={11} className="flex-none text-(--c)" /> <span className={cn('min-w-0 truncate', done)}>{e.name}</span>
        </span>
      ) : short ? (
        <span className="flex max-w-full min-w-0 items-center gap-1 whitespace-nowrap">
          <span className={cn('min-w-0 truncate', done)}>
            <strong>{e.name}</strong> <span className="text-muted">{fmtTimeIn(s, tz)}</span>
          </span>
        </span>
      ) : (
        <>
          <strong
            className={cn(
              'overflow-hidden font-semibold wrap-break-word [&_svg]:inline [&_svg]:align-[-1px]',
              dur < 80 ? 'line-clamp-1' : 'line-clamp-2',
              done,
            )}
          >
            {icon && <Icon name={icon} size={11} />} {e.name}
            {e.recurring && <Icon name="repeat" size={10} />}
          </strong>
          <span className="max-w-full truncate font-normal text-muted tabular-nums">
            {fmtTimeIn(s, tz)} – {e.end ? fmtTimeIn(new Date(e.end), tz) : ''}
          </span>
          {e.location && dur >= 75 && <span className="max-w-full truncate text-muted">{e.location}</span>}
          {cat && dur >= 100 && <span className="max-w-full truncate text-muted">{cat}</span>}
        </>
      )}
      {!deadline && e.end && movable && zoneDayKey(s.getTime(), tz) === zoneDayKey(new Date(e.end).getTime() - 1, tz) && (
        <span
          data-resize
          className="absolute inset-x-0 bottom-0 h-1.5 cursor-ns-resize after:absolute after:bottom-0.5 after:left-1/2 after:-ml-2.5 after:h-0.5 after:w-5 after:rounded-[1px] after:bg-(--c) after:opacity-0 group-hover/ev:after:opacity-70"
          aria-hidden="true"
        />
      )}
    </button>
  )
}
