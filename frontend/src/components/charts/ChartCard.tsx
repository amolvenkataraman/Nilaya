// The card charts sit in (the app's card: title head with controls on the right, which wrap under the title when there's
// no room), with one Chart/Table switch for the charts inside it, an optional legend above them and a note below. The
// legend's keys mirror the marks: a box for bars and areas, a stroke for lines.
import type { ReactNode } from 'react'
import { Icon, type IconName } from '../Icon'
import { cardClass } from '../ui/card'
import { cn } from '../../lib/cn'
import { ChartScope, useChartScope } from './Frame'

/** Shows the charts in this ChartScope as tables and back. Renders nothing when the scope holds no chart. */
export function TableSwitch() {
  const scope = useChartScope()
  if (!scope?.charts) return null
  const label = scope.table ? 'Show as a chart' : 'Show as a table'
  return (
    <button
      type="button"
      onClick={() => scope.setTable((t) => !t)}
      aria-pressed={scope.table}
      aria-label={label}
      title={label}
      className="grid size-7 flex-none place-items-center rounded-sm border-0 bg-transparent text-muted transition-colors hover:bg-hover hover:text-fg aria-pressed:bg-accent-soft aria-pressed:text-accent"
    >
      <Icon name={scope.table ? 'chart' : 'list'} size={15} />
    </button>
  )
}

export interface LegendItem {
  label: string
  color: string
  key?: 'box' | 'line'
  /** A figure after the name, in strong ink. */
  value?: string
}

/** A colour key: the swatch beside a name (legends, tiles, table headings). */
export function Swatch({ color, line }: { color: string; line?: boolean }) {
  return (
    <i
      aria-hidden="true"
      className={cn('inline-block flex-none', line ? 'h-0.5 w-3.5 rounded-full' : 'size-2.5 rounded-[3px]')}
      style={{ background: color }}
    />
  )
}

export function Legend({ items, className }: { items: LegendItem[]; className?: string }) {
  return (
    <ul className={cn('flex flex-wrap items-center gap-x-3.5 gap-y-1 text-xs text-muted', className)}>
      {items.map((it) => (
        <li key={it.label} className="inline-flex items-center gap-1.5 whitespace-nowrap">
          <Swatch color={it.color} line={it.key === 'line'} />
          {it.label}
          {it.value && <span className="font-medium text-fg tabular-nums">{it.value}</span>}
        </li>
      ))}
    </ul>
  )
}

export function ChartCard({
  title,
  icon,
  actions,
  legend,
  note,
  className,
  children,
}: {
  title: ReactNode
  icon?: IconName
  /** Controls on the right of the head (selects, a range switch). */
  actions?: ReactNode
  /** Keys for two or more series, above the charts. */
  legend?: LegendItem[]
  /** A line under the charts: the takeaway, a caveat. */
  note?: ReactNode
  className?: string
  children: ReactNode
}) {
  return (
    <ChartScope>
      <section className={cn(cardClass, 'flex flex-col', className)}>
        <div className="flex min-h-11 flex-wrap items-center gap-2 gap-y-1.5 border-b border-border py-2 pr-2 pl-4">
          <h2 className="mr-auto flex min-w-0 items-center gap-2 text-sm font-semibold">
            {icon && <Icon name={icon} className="text-muted" />}
            {title}
          </h2>
          {/* The switch stays beside the title when the controls wrap to their own row (phones). */}
          <span className="md:order-last">
            <TableSwitch />
          </span>
          {actions && <div className="flex min-w-0 flex-wrap items-center gap-1.5">{actions}</div>}
        </div>
        <div className="grid flex-1 content-start gap-2.5 px-4 py-3">
          {legend && legend.length > 1 && <Legend items={legend} />}
          {children}
          {note && <p className="text-xs text-muted">{note}</p>}
        </div>
      </section>
    </ChartScope>
  )
}
