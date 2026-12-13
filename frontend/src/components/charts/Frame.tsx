// What every kit chart stands in: the measured, focusable frame (loading and empty states at the chart's own height, so
// nothing jumps), the one hover/focus readout, the arrow-key stepping, and the table twin. The table is always there
// for screen readers; inside a ChartScope (ChartCard has one) a switch shows it instead of the plot, so no value is only
// reachable by hovering.
// biome-ignore-all lint/a11y/noNoninteractiveTabindex: the chart is focusable so the arrow keys can read its values
// biome-ignore-all lint/a11y/noStaticElementInteractions: pointer readouts are a mouse extra; the keyboard reads the same values
// biome-ignore-all lint/suspicious/noArrayIndexKey: table rows and cells are positions in the chart's data
import {
  createContext,
  type Dispatch,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
  type SetStateAction,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { cn } from '../../lib/cn'
import { SIZE } from './tokens'

/** Width and height of an element in whole CSS pixels, kept current with a ResizeObserver. A callback ref, so it follows
 *  the element when it's swapped (table view and back). */
export function useSize<T extends HTMLElement>() {
  const [el, ref] = useState<T | null>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  useLayoutEffect(() => {
    if (!el) return
    const set = (w: number, h: number) =>
      setSize((s) => (s.w === Math.floor(w) && s.h === Math.floor(h) ? s : { w: Math.floor(w), h: Math.floor(h) }))
    const r = el.getBoundingClientRect()
    set(r.width, r.height)
    const ro = new ResizeObserver(([e]) => set(e.contentRect.width, e.contentRect.height))
    ro.observe(el)
    return () => ro.disconnect()
  }, [el])
  return [ref, size] as const
}

/** Height of a chart that sizes to its content while it loads or has nothing to show. */
const PLACEHOLDER_H = 96

export interface TableData {
  head: string[]
  rows: string[][]
}

interface Scope {
  table: boolean
  setTable: Dispatch<SetStateAction<boolean>>
  charts: number
  register: () => () => void
}
const ScopeContext = createContext<Scope | null>(null)

/** A group of charts that share one Chart/Table switch (TableSwitch, anywhere inside). */
export function ChartScope({ children }: { children: ReactNode }) {
  const [table, setTable] = useState(false)
  const [charts, setCharts] = useState(0)
  // Stable, so a chart registers once on mount, not again each time the count changes.
  const register = useCallback(() => {
    setCharts((c) => c + 1)
    return () => setCharts((c) => c - 1)
  }, [])
  const value = useMemo(() => ({ table, setTable, charts, register }), [table, charts, register])
  return <ScopeContext value={value}>{children}</ScopeContext>
}

export const useChartScope = () => useContext(ScopeContext)

export interface TipRow {
  value: string
  label?: string
  color?: string
  /** The key mirrors the mark: a stroke for lines, a box for bars, cells and areas. */
  key?: 'line' | 'box'
}
export interface Tip {
  /** Anchor in the frame's pixels: the top of the mark under the pointer. */
  x: number
  y: number
  /** Beside the anchor instead of above it, so a column or crosshair being read is never covered. */
  side?: boolean
  /** Half the width of what's being read (a column's slot), kept clear on that side. */
  half?: number
  title?: string
  rows: TipRow[]
}

/** The readout: a heading, then a row per series with the value leading. Sits above its anchor (below when there's no
 *  room) or beside it, and is kept inside the frame's width. */
export function Tooltip({ tip, width }: { tip: Tip | null; width: number }) {
  const ref = useRef<HTMLDivElement>(null)
  useLayoutEffect(() => {
    const el = ref.current
    if (!el || !tip) return
    const w = el.offsetWidth
    const h = el.offsetHeight
    const g = SIZE.tipGap + (tip.half ?? 0)
    const left = tip.side ? (tip.x + g + w <= width ? tip.x + g : tip.x - g - w) : Math.min(tip.x - w / 2, width - w)
    const top = tip.side ? tip.y - h / 2 : tip.y - h - SIZE.tipGap >= -4 ? tip.y - h - SIZE.tipGap : tip.y + SIZE.tipGap * 1.6
    el.style.left = `${Math.round(Math.max(0, left))}px`
    el.style.top = `${Math.round(Math.max(0, top))}px`
  })
  if (!tip) return null
  return (
    <div
      ref={ref}
      aria-hidden="true"
      className="pointer-events-none absolute top-0 left-0 z-10 grid max-w-72 min-w-24 gap-0.5 rounded-sm bg-surface px-2.5 py-1.5 text-xs shadow-pop"
    >
      {tip.title && <span className="text-2xs font-medium text-muted">{tip.title}</span>}
      {tip.rows.map((r, i) => (
        <span key={i} className="flex items-center gap-1.5 whitespace-nowrap">
          {r.color && (
            <i
              aria-hidden="true"
              className={cn('inline-block flex-none', r.key === 'line' ? 'h-0.5 w-3 rounded-full' : 'size-2 rounded-[2px]')}
              style={{ background: r.color }}
            />
          )}
          <strong className="font-semibold text-fg tabular-nums">{r.value}</strong>
          {r.label && <span className="truncate text-muted">{r.label}</span>}
        </span>
      ))}
    </div>
  )
}

export function DataTable({ data, caption, hidden }: { data: TableData; caption: string; hidden?: boolean }) {
  return (
    <div className={hidden ? 'sr-only' : 'max-h-80 overflow-auto rounded-sm'}>
      <table className="w-full border-collapse text-xs">
        <caption className="sr-only">{caption}</caption>
        <thead className="sticky top-0 bg-surface text-muted">
          <tr>
            {data.head.map((h, i) => (
              <th
                key={i}
                scope="col"
                className={cn('border-b border-border px-2 py-1.5 font-medium first:pl-0 last:pr-0', i ? 'text-right' : 'text-left')}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {data.rows.map((r, ri) => (
            <tr key={ri} className="border-b border-border last:border-0">
              {r.map((c, ci) =>
                ci ? (
                  <td key={ci} className="px-2 py-1.25 text-right whitespace-nowrap tabular-nums last:pr-0">
                    {c}
                  </td>
                ) : (
                  <th key={ci} scope="row" className="py-1.25 pr-2 text-left font-normal">
                    {c}
                  </th>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** Hover/focus index for charts read left to right: arrows step, Home/End jump, Escape clears. `kbd` is true while the
 *  keyboard drives it, so the readout is also announced. */
export function useStepper(n: number) {
  const [at, setAt] = useState<number | null>(null)
  const [kbd, setKbd] = useState(false)
  const onKeyDown = (e: KeyboardEvent) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1, Home: -n, End: n }[e.key]
    if (step != null && n > 0) {
      e.preventDefault()
      setKbd(true)
      setAt((h) => Math.min(n - 1, Math.max(0, (h ?? (step > 0 ? -1 : n)) + step)))
    } else if (e.key === 'Escape') setAt(null)
  }
  const point = (i: number | null) => {
    setKbd(false)
    setAt(i)
  }
  return { at, kbd, point, onKeyDown }
}

/** A mouse leaving clears the readout; a finger lifting keeps it until the next tap elsewhere (the frame's blur). */
export const leave = (clear: () => void) => (e: PointerEvent) => {
  if (e.pointerType === 'mouse') clear()
}

const readoutText = (t: Tip | null) =>
  t ? [t.title, ...t.rows.map((r) => [r.value, r.label].filter(Boolean).join(' '))].filter(Boolean).join(', ') : ''

export function ChartFrame({
  title,
  height,
  loading,
  empty,
  table,
  tip,
  announce,
  onKeyDown,
  onPointerMove,
  onPointerLeave,
  onBlur,
  className,
  children,
}: {
  /** What the chart shows: its accessible name and the table's caption. */
  title: string
  /** The whole chart's height, axis labels included; leave out for charts that size to their content. */
  height?: number
  loading?: boolean
  /** Shown in place of the plot (same height) when there's nothing to draw. */
  empty?: ReactNode
  table: TableData
  /** The readout for the current hover/focus, from the frame's measured width; null for none. */
  tip: ((width: number) => Tip | null) | null
  /** Read the readout aloud (keyboard stepping). */
  announce?: boolean
  onKeyDown?: (e: KeyboardEvent<HTMLElement>) => void
  onPointerMove?: (e: PointerEvent<HTMLElement>) => void
  onPointerLeave?: (e: PointerEvent<HTMLElement>) => void
  onBlur?: () => void
  className?: string
  children: (width: number) => ReactNode
}) {
  const scope = useChartScope()
  const register = scope?.register
  useEffect(() => register?.(), [register])
  const [ref, { w }] = useSize<HTMLElement>()
  const shown = tip && w > 0 ? tip(w) : null
  if (scope?.table) return <DataTable data={table} caption={title} />
  if (loading) return <span className="sk" style={{ height: height ?? PLACEHOLDER_H }} role="status" aria-label={`${title}: loading`} />
  if (empty)
    return (
      <div
        className="grid place-items-center rounded-sm bg-surface-2 px-4 text-center text-xs text-muted"
        style={{ height: height ?? PLACEHOLDER_H }}
      >
        {empty}
      </div>
    )
  return (
    <figure
      ref={ref}
      aria-label={`${title}. Arrow keys read the values.`}
      tabIndex={0}
      className={cn('relative m-0 min-w-0 touch-pan-y select-none', className)}
      style={height ? { height } : undefined}
      onKeyDown={onKeyDown}
      onPointerMove={onPointerMove}
      onPointerDown={onPointerMove}
      onPointerLeave={onPointerLeave}
      onBlur={onBlur}
    >
      {(w > 0 || !height) && children(w)}
      <Tooltip tip={shown} width={w} />
      <DataTable data={table} caption={title} hidden />
      <span className="sr-only" aria-live="polite">
        {announce ? readoutText(shown) : ''}
      </span>
    </figure>
  )
}
