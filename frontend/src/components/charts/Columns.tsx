// Columns over categories or time: one series, or several stacked (2px surface gap between segments). At most 24px wide
// with a 4px rounded data end, square on the baseline; hairline grid and baseline; x labels thinned so they never
// collide. The tallest column carries its value on its cap; a marker (today) bolds its label. Each column's whole slot
// is its hover target, with a soft band behind it, and the arrow keys step through them.
// biome-ignore-all lint/suspicious/noArrayIndexKey: columns, ticks and segments are positions on a fixed axis
import { type PointerEvent, useMemo } from 'react'
import { ChartFrame, leave, type TipRow, useStepper } from './Frame'
import { columnPath } from './paths'
import { clamp, columnLayout, labelEvery, fitLabels, labelShown, niceTicks, sum, textWidth, tickText } from './scale'
import { ACCENT, AXIS, GRID, HOVER, SIZE, series as slot } from './tokens'

export interface Series {
  name: string
  values: (number | null)[]
  /** Defaults to the categorical slot in order. */
  color?: string
}

const plain = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 1 })

export function Columns({
  title,
  labels,
  series,
  format = plain,
  tipTitle,
  tipRows,
  marker,
  capLabel = 'max',
  axis = true,
  height = 160,
  max,
  labelSteps,
  labelFrom = 'start',
  loading,
  empty = 'Nothing here yet.',
}: {
  title: string
  /** One per column (short: "Mon", "3p", "Aug"); thinned to fit. */
  labels: string[]
  /** One series, or several stacked bottom-up in this order. */
  series: Series[]
  format?: (v: number) => string
  /** The readout's heading for column i (a full date); defaults to its label. */
  tipTitle?: (i: number) => string
  /** More lines for the readout of column i (a breakdown, a count). */
  tipRows?: (i: number) => TipRow[]
  /** A column to point out (today): its label is bold and always shown. */
  marker?: number
  /** Which column prints its value on its cap: the tallest, a given one, or none. */
  capLabel?: 'max' | number | false
  /** Value axis with gridlines; off for small charts (the cap label and readout carry the values). */
  axis?: boolean
  height?: number
  /** Fixed top of the scale (100 for percentages). */
  max?: number
  /** Label every k-th column for k from this list (hours: [1, 3, 6]). */
  labelSteps?: number[]
  /** Count thinned labels from the first column, or from the last for series that end now. */
  labelFrom?: 'start' | 'end'
  loading?: boolean
  /** Shown instead when every value is zero or missing. */
  empty?: string
}) {
  const n = labels.length
  const color = (s: number) => series[s].color ?? (series.length === 1 ? ACCENT : slot(s))
  const totals = useMemo(() => labels.map((_, i) => sum(series.map((s) => Math.max(0, s.values[i] ?? 0)))), [labels, series])
  const top = useMemo(() => {
    const hi = Math.max(max ?? 0, ...totals)
    return axis ? niceTicks(0, hi, height < 130 ? 2 : 3) : [0, hi || 1]
  }, [max, totals, axis, height])
  const { at, kbd, point, onKeyDown } = useStepper(n)
  const peak = capLabel === 'max' ? totals.indexOf(Math.max(...totals)) : capLabel === false ? -1 : capLabel
  const hi = top[top.length - 1]
  const ticks = top.map((t) => tickText(t, hi))
  const pad = {
    l: axis ? Math.max(...ticks.map(textWidth)) + SIZE.pad : 0,
    r: 2,
    t: peak >= 0 ? SIZE.text + 6 : 6,
    b: SIZE.xAxis,
  }
  const plotH = Math.max(1, height - pad.t - pad.b)
  const y = (v: number) => pad.t + plotH * (1 - v / hi)

  const table = {
    head: ['', ...(series.length > 1 ? [...series.map((s) => s.name), 'Total'] : [series[0]?.name ?? 'Value'])],
    rows: labels.map((l, i) => [
      tipTitle?.(i) ?? l,
      ...series.map((s) => format(s.values[i] ?? 0)),
      ...(series.length > 1 ? [format(totals[i])] : []),
    ]),
  }

  return (
    <ChartFrame
      title={title}
      height={height}
      loading={loading}
      empty={totals.every((t) => t === 0) ? empty : undefined}
      table={table}
      announce={kbd}
      onKeyDown={onKeyDown}
      onBlur={() => point(null)}
      onPointerLeave={leave(() => point(null))}
      onPointerMove={(e: PointerEvent<HTMLElement>) => {
        const r = e.currentTarget.getBoundingClientRect()
        point(clamp(Math.floor(((e.clientX - r.left - pad.l) / Math.max(1, r.width - pad.l - pad.r)) * n), 0, n - 1))
      }}
      tip={
        at == null
          ? null
          : (w) => ({
              side: true,
              half: columnLayout(n, w - pad.l - pad.r).slot / 2,
              x: pad.l + columnLayout(n, w - pad.l - pad.r).mid(at),
              y: y(totals[at]),
              title: tipTitle?.(at) ?? labels[at],
              rows: [
                ...(series.length > 1
                  ? [
                      ...series
                        .map((s, si) => ({ value: format(s.values[at] ?? 0), label: s.name, color: color(si), key: 'box' as const }))
                        .reverse(),
                      { value: format(totals[at]), label: 'total' },
                    ]
                  : [{ value: format(totals[at]), color: color(0), key: 'box' as const }]),
                ...(tipRows?.(at) ?? []),
              ],
            })
      }
    >
      {(w) => {
        const plotW = Math.max(1, w - pad.l - pad.r)
        const col = columnLayout(n, plotW)
        const x0 = pad.l
        const every = labelEvery(labels, col.slot, labelSteps)
        const labelAt = (i: number) => {
          const tw = textWidth(labels[i])
          return clamp(x0 + col.mid(i), x0 + tw / 2, w - tw / 2)
        }
        const thinned = labels.map((_, i) => i).filter((i) => labels[i] && labelShown(i, n, every, labelFrom))
        const shown = fitLabels(
          [...(marker != null && labels[marker] ? [marker] : []), ...(labelFrom === 'end' ? thinned.reverse() : thinned)],
          (i) => [labelAt(i) - textWidth(labels[i]) / 2, labelAt(i) + textWidth(labels[i]) / 2],
        )
        return (
          <svg width={w} height={height} className="block overflow-visible" aria-hidden="true">
            {(axis ? top : [0]).map((t, i) => (
              <g key={t}>
                <line x1={x0} x2={w - pad.r} y1={Math.round(y(t)) + 0.5} y2={Math.round(y(t)) + 0.5} stroke={i === 0 ? AXIS : GRID} />
                {axis && (
                  <text x={x0 - SIZE.pad} y={y(t) + 3.5} textAnchor="end" className="fill-muted text-2xs tabular-nums">
                    {ticks[i]}
                  </text>
                )}
              </g>
            ))}
            {at != null && <rect x={x0 + at * col.slot} y={pad.t - 4} width={col.slot} height={plotH + 4} rx={SIZE.radius} fill={HOVER} />}
            {labels.map((_, i) => {
              let acc = 0
              const vals = series.map((s) => Math.max(0, s.values[i] ?? 0))
              const last = vals.findLastIndex((v) => v > 0)
              return (
                <g key={i}>
                  {vals.map((v, si) => {
                    if (!(v > 0)) return null
                    const y1 = y(acc)
                    acc += v
                    const gap = si < last ? SIZE.gap : 0
                    // A value too small to see still gets 2px, so "a little" never reads as nothing.
                    const y2 = Math.min(y(acc), y1 - (si === last ? 2 : 0))
                    return (
                      <path
                        key={si}
                        d={columnPath(x0 + col.x(i), y2 + gap, col.bar, y1 - y2 - gap, si === last ? SIZE.radius : 0)}
                        fill={color(si)}
                        className="transition-[d] duration-300 ease-out"
                      />
                    )
                  })}
                </g>
              )
            })}
            {peak >= 0 && totals[peak] > 0 && (
              <text
                x={clamp(x0 + col.mid(peak), x0 + textWidth(format(totals[peak])) / 2, w - textWidth(format(totals[peak])) / 2)}
                y={y(totals[peak]) - 5}
                textAnchor="middle"
                className="fill-fg text-2xs font-semibold tabular-nums"
              >
                {format(totals[peak])}
              </text>
            )}
            {labels.map((l, i) => {
              const forced = i === marker
              if (!shown.has(i)) return null
              return (
                <text
                  key={i}
                  x={labelAt(i)}
                  y={height - 5}
                  textAnchor="middle"
                  className={forced ? 'fill-fg text-2xs font-semibold' : 'fill-muted text-2xs'}
                >
                  {l}
                </text>
              )
            })}
          </svg>
        )
      }}
    </ChartFrame>
  )
}
