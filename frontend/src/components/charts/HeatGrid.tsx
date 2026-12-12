// Magnitude on a grid, in one hue's ramp (tokens.ramp: lighter for less on a light page, flipped on a dark one):
// HeatGrid for rows × columns (hours by weekday) and CalendarHeat for one level per day, weeks as columns from the
// account's first day of the week, months named above. Empty cells take the empty step so "none" and "a little" never
// look alike; a skipped day is hatched (texture, not another hue) and a day off is an outline. Cells keep a 2px surface
// gap. Every cell is a hover target and the arrow keys walk the grid; ScaleLegend reads low → high under it.
// biome-ignore-all lint/suspicious/noArrayIndexKey: cells and labels are positions in a fixed grid
import {
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  type RefObject,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { fmtDate } from '../../lib/dates'
import { ChartFrame, leave, type TableData } from './Frame'
import { calendarGrid, clamp, labelEvery, level, textWidth } from './scale'
import { ACCENT, AXIS, EMPTY, SIZE, ramp } from './tokens'

interface Cell {
  col: number
  row: number
  /** 0 = nothing, 1…levels = the ramp, or a day that was skipped / not due. */
  level: number | 'skip' | 'off'
  title: string
  value: string
}

const key = (col: number, row: number) => col * 1000 + row

/** The shared grid: lays out cells of `size` px, draws the row and column labels, and owns hover and the arrow keys. */
function Grid({
  title,
  cells,
  cols,
  size,
  rowLabels,
  colLabels,
  levels,
  color,
  table,
  labelsAbove,
  scroll,
}: {
  title: string
  cells: Cell[]
  cols: number
  /** Cell pitch [width, height] for a measured width (cell plus gap). */
  size: (w: number) => [number, number]
  rowLabels: string[]
  /** Column labels for a cell pitch (thinned to fit). */
  colLabels: (cellWidth: number) => { col: number; text: string }[]
  levels: number
  color: string
  table: TableData
  labelsAbove?: boolean
  /** Wider than its frame: scroll sideways, starting at the end (the latest weeks). */
  scroll?: boolean
}) {
  const [at, setAt] = useState<number | null>(null)
  const [kbd, setKbd] = useState(false)
  const scroller = useRef<HTMLDivElement>(null)
  const pattern = useId()
  const byPos = useMemo(() => new Map(cells.map((c, i) => [key(c.col, c.row), i])), [cells])
  const labelW = Math.max(0, ...rowLabels.map(textWidth)) + (rowLabels.some(Boolean) ? SIZE.pad : 0)
  const top = labelsAbove ? 16 : 0
  const rows = rowLabels.length
  const fill = (c: Cell) =>
    c.level === 'skip' ? `url(#${pattern})` : c.level === 'off' ? 'transparent' : c.level > 0 ? ramp(c.level / levels, color) : EMPTY

  const onKeyDown = (e: KeyboardEvent) => {
    const d = { ArrowRight: [1, 0], ArrowLeft: [-1, 0], ArrowDown: [0, 1], ArrowUp: [0, -1] }[e.key]
    if (e.key === 'Escape') setAt(null)
    if (!d || !cells.length) return
    e.preventDefault()
    setKbd(true)
    setAt((i) => {
      if (i == null) return d[0] + d[1] > 0 ? 0 : cells.length - 1
      let { col, row } = cells[i]
      // Step until a cell exists there (days before the first or after the last have none).
      for (let n = 0; n < cols * rows; n++) {
        col += d[0]
        row += d[1]
        if (row < 0) [row, col] = [rows - 1, col - 1]
        if (row >= rows) [row, col] = [0, col + 1]
        if (col < 0 || col >= cols) return i
        const j = byPos.get(key(col, row))
        if (j != null) return j
      }
      return i
    })
  }

  return (
    <ChartFrame
      title={title}
      table={table}
      announce={kbd}
      onKeyDown={onKeyDown}
      onBlur={() => setAt(null)}
      onPointerLeave={leave(() => setAt(null))}
      tip={
        at == null
          ? null
          : (w) => {
              const [cw, ch] = size(w)
              const c = cells[at]
              const x = labelW + c.col * cw + cw / 2 - (scroller.current?.scrollLeft ?? 0)
              return {
                x,
                y: top + c.row * ch,
                title: c.title,
                rows: [{ value: c.value, color: fill(c).startsWith('url') ? AXIS : fill(c), key: 'box' }],
              }
            }
      }
    >
      {(w) => {
        const [cw, ch] = size(w)
        // Room past the last column for a month name that starts there.
        const width = labelW + cols * cw + (labelsAbove ? 24 : 0)
        const height = top + rows * ch + (labelsAbove ? 0 : 18)
        const onPointerMove = (e: PointerEvent<SVGSVGElement>) => {
          const r = e.currentTarget.getBoundingClientRect()
          const col = Math.floor((e.clientX - r.left - labelW) / cw)
          const row = Math.floor((e.clientY - r.top - top) / ch)
          setKbd(false)
          setAt(byPos.get(key(col, row)) ?? null)
        }
        const svg = (
          <svg width={width} height={height} className="block" aria-hidden="true" onPointerMove={onPointerMove}>
            <defs>
              <pattern id={pattern} width="4" height="4" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
                <rect width="4" height="4" fill={EMPTY} />
                <line x1="0" y1="0" x2="0" y2="4" stroke={AXIS} strokeWidth="1.5" />
              </pattern>
            </defs>
            {rowLabels.map((l, r) =>
              l ? (
                <text key={r} x={0} y={top + r * ch + (ch - SIZE.gap) / 2 + 3.5} className="fill-muted text-2xs">
                  {l}
                </text>
              ) : null,
            )}
            {colLabels(cw).map((l) => (
              <text key={l.col} x={labelW + l.col * cw} y={labelsAbove ? 10 : top + rows * ch + 12} className="fill-muted text-2xs">
                {l.text}
              </text>
            ))}
            {cells.map((c, i) => (
              <rect
                key={i}
                x={labelW + c.col * cw}
                y={top + c.row * ch}
                width={Math.max(1, cw - SIZE.gap)}
                height={Math.max(1, ch - SIZE.gap)}
                rx={Math.min(3, (cw - SIZE.gap) / 4)}
                fill={fill(c)}
                stroke={at === i ? 'var(--app-fg)' : c.level === 'off' ? AXIS : 'none'}
                strokeWidth={at === i ? 1.5 : 1}
              />
            ))}
          </svg>
        )
        return scroll && width > w ? (
          <Scroller ref={scroller} focus={at == null ? null : labelW + cells[at].col * cw} cell={cw}>
            {svg}
          </Scroller>
        ) : (
          svg
        )
      }}
    </ChartFrame>
  )
}

/** Sideways scroll that starts at the end and follows the focused cell. */
function Scroller({
  ref,
  focus,
  cell,
  children,
}: {
  ref: RefObject<HTMLDivElement | null>
  focus: number | null
  cell: number
  children: ReactNode
}) {
  useLayoutEffect(() => {
    const el = ref.current
    if (el) el.scrollLeft = el.scrollWidth
  }, [ref])
  useLayoutEffect(() => {
    const el = ref.current
    if (!el || focus == null) return
    if (focus < el.scrollLeft) el.scrollLeft = focus - cell
    else if (focus + cell > el.scrollLeft + el.clientWidth) el.scrollLeft = focus + 2 * cell - el.clientWidth
  }, [ref, focus, cell])
  return (
    <div ref={ref} className="overflow-x-auto overscroll-x-contain pb-1">
      {children}
    </div>
  )
}

export function HeatGrid({
  title,
  rows,
  cols,
  values,
  format,
  tipTitle,
  colSteps = [1, 2, 3, 4, 6, 12],
  levels = 5,
  color = ACCENT,
}: {
  title: string
  rows: string[]
  /** Column labels, thinned to fit ("12 AM", "6 AM"). */
  cols: string[]
  /** values[row][col] */
  values: number[][]
  format: (v: number) => string
  tipTitle?: (row: number, col: number) => string
  colSteps?: number[]
  levels?: number
  color?: string
}) {
  const max = Math.max(0, ...values.flat())
  const cells = useMemo(
    () =>
      rows.flatMap((r, ri) =>
        cols.map((c, ci) => {
          const v = values[ri]?.[ci] ?? 0
          return { col: ci, row: ri, level: level(v, max, levels), title: tipTitle?.(ri, ci) ?? `${r} ${c}`, value: format(v) }
        }),
      ),
    [rows, cols, values, max, levels, tipTitle, format],
  )
  const labelW = Math.max(...rows.map(textWidth)) + SIZE.pad
  const pitch = (w: number): [number, number] => {
    const cw = Math.max(4, (w - labelW) / cols.length)
    return [cw, clamp(cw, 12, 20)]
  }
  return (
    <Grid
      title={title}
      cells={cells}
      cols={cols.length}
      size={pitch}
      rowLabels={rows}
      colLabels={(cw) => {
        const k = labelEvery(cols, cw, colSteps)
        return cols.flatMap((text, col) => (col % k === 0 ? [{ col, text }] : []))
      }}
      levels={levels}
      color={color}
      table={{ head: ['', ...cols], rows: rows.map((r, ri) => [r, ...cols.map((_, ci) => format(values[ri]?.[ci] ?? 0))]) }}
    />
  )
}

export interface Day {
  date: Date
  level: number | 'skip' | 'off'
  /** The day's value as words ("3 km", "not done"). */
  text: string
}

export function CalendarHeat({
  title,
  days,
  levels,
  color = ACCENT,
  firstDay,
  rowLabels,
}: {
  title: string
  /** Consecutive days, oldest first. */
  days: Day[]
  levels: number
  color?: string
  /** Row 0's weekday (Date#getDay). */
  firstDay: number
  /** One per row from firstDay; '' leaves a row unlabelled. */
  rowLabels: string[]
}) {
  const grid = useMemo(() => calendarGrid(days[0]?.date ?? new Date(), days.length, firstDay), [days, firstDay])
  const cells = useMemo(
    () =>
      days.map((d, i) => ({
        ...grid.at(i),
        level: d.level,
        title: fmtDate(d.date, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' }),
        value: d.text,
      })),
    [days, grid],
  )
  const labelW = Math.max(...rowLabels.map(textWidth)) + SIZE.pad
  return (
    <Grid
      title={title}
      cells={cells}
      cols={grid.weeks}
      size={(w) => {
        const c = clamp(Math.floor((w - labelW) / grid.weeks), 11, 16)
        return [c, c]
      }}
      rowLabels={rowLabels}
      colLabels={() => grid.months.map((m) => ({ col: m.col, text: fmtDate(m.date, { month: 'short' }) }))}
      levels={levels}
      color={color}
      labelsAbove
      scroll
      table={{ head: ['Day', ''], rows: cells.map((c) => [c.title, c.value]) }}
    />
  )
}

/** Low → high key for a ramp, plus any extra keys (a hatched "Skipped"). */
export function ScaleLegend({
  levels,
  color = ACCENT,
  low = 'Less',
  high = 'More',
  children,
}: {
  levels: number
  color?: string
  low?: string
  high?: string
  children?: ReactNode
}) {
  return (
    <div className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1 text-xs text-muted" aria-hidden="true">
      <span className="inline-flex items-center gap-1">
        {low}
        {Array.from({ length: levels + 1 }, (_, k) => (
          <i key={k} className="inline-block size-2.75 rounded-[2px]" style={{ background: ramp(k / levels, color) }} />
        ))}
        {high}
      </span>
      {children}
    </div>
  )
}
