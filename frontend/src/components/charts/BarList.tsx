// Ranked horizontal bars, one row per named thing (cameras, countries, categories), all on one baseline so lengths
// compare exactly: one hue, or each row in its own entity's colour with a swatch by its name (a calendar). The value
// sits at the end of the row. HTML, not SVG, so names never clip: in a narrow container the bar drops under the name.
// Hover or the arrow keys light a row and show its detail.
// biome-ignore-all lint/suspicious/noArrayIndexKey: rows are positions in a ranked list
// biome-ignore-all lint/a11y/noStaticElementInteractions: hovering a row is a mouse extra; the arrow keys read the same rows
import { useRef } from 'react'
import { cn } from '../../lib/cn'
import { Swatch } from './ChartCard'
import { ChartFrame, leave, useStepper } from './Frame'
import { ACCENT } from './tokens'

export interface BarRow {
  label: string
  value: number
  /** The entity's own colour (a calendar's); otherwise the list's one hue. */
  color?: string
  /** The value as shown; defaults to format(value). */
  display?: string
  /** More about the row, for the readout and the table ("12 events"). */
  detail?: string
}

export function BarList({
  title,
  rows,
  format = (v) => v.toLocaleString(),
  color = ACCENT,
  max,
  loading,
  empty = 'Nothing here yet.',
}: {
  title: string
  rows: BarRow[]
  format?: (v: number) => string
  color?: string
  /** Scale end, when the bars share one with another list. */
  max?: number
  loading?: boolean
  empty?: string
}) {
  const items = useRef<(HTMLLIElement | null)[]>([])
  const { at, kbd, point, onKeyDown } = useStepper(rows.length)
  const top = Math.max(1e-9, max ?? 0, ...rows.map((r) => r.value))
  const shown = (r: BarRow) => r.display ?? format(r.value)
  const details = rows.some((r) => r.detail)
  const table = {
    head: ['', 'Value', ...(details ? [''] : [])],
    rows: rows.map((r) => [r.label, shown(r), ...(details ? [r.detail ?? ''] : [])]),
  }
  return (
    <ChartFrame
      title={title}
      loading={loading}
      empty={rows.length ? undefined : empty}
      table={table}
      announce={kbd}
      onKeyDown={onKeyDown}
      onBlur={() => point(null)}
      onPointerLeave={leave(() => point(null))}
      tip={
        at == null || !rows[at]?.detail
          ? null
          : (w) => {
              const li = items.current[at]
              return {
                x: w / 2,
                y: li?.offsetTop ?? 0,
                title: rows[at].label,
                rows: [{ value: shown(rows[at]) }, { value: rows[at].detail ?? '' }],
              }
            }
      }
    >
      {() => (
        <ul className="@container grid gap-px">
          {rows.map((r, i) => (
            <li
              key={i}
              ref={(el) => {
                items.current[i] = el
              }}
              onPointerEnter={() => point(i)}
              className={cn(
                'grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 gap-y-1 rounded-xs px-1 py-1 text-sm @sm:grid-cols-[minmax(6rem,32%)_minmax(0,1fr)_auto]',
                at === i && 'bg-hover',
              )}
            >
              <span className="flex min-w-0 items-center gap-1.5">
                {r.color && <Swatch color={r.color} />}
                <span className="truncate" title={r.label}>
                  {r.label}
                </span>
              </span>
              <span className="col-span-full row-start-2 h-2 @sm:col-span-1 @sm:col-start-2 @sm:row-start-1" aria-hidden="true">
                <span
                  className={cn('block h-full rounded-r-[4px] transition-[width] duration-300 ease-out', r.value > 0 && 'min-w-0.5')}
                  style={{ width: `${(Math.max(0, r.value) / top) * 100}%`, background: r.color ?? color }}
                />
              </span>
              <span className="text-xs text-muted tabular-nums @sm:col-start-3 @sm:row-start-1">{shown(r)}</span>
            </li>
          ))}
        </ul>
      )}
    </ChartFrame>
  )
}
