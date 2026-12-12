// Lines over an even x (days, weeks): 2px round lines, a ~10% wash under a lone series, gaps where a value is missing
// (a break, not a jump), the last value labelled at the line's end on a ringed dot, and a crosshair that snaps to the
// nearest x with one readout for every series. One point is drawn as a dot. The arrow keys step the crosshair.
// biome-ignore-all lint/suspicious/noArrayIndexKey: ticks and labels are positions on a fixed axis
import { type PointerEvent, useMemo } from 'react'
import type { Series } from './Columns'
import { ChartFrame, leave, useStepper } from './Frame'
import { areaPath, linePath } from './paths'
import { clamp, fitLabels, labelEvery, labelShown, nearest, niceTicks, textWidth, tickText } from './scale'
import { ACCENT, AXIS, GRID, SIZE, SURFACE, series as slot } from './tokens'

const plain = (v: number) => v.toLocaleString(undefined, { maximumFractionDigits: 1 })

export function LineChart({
  title,
  labels,
  series,
  format = plain,
  tipTitle,
  domain,
  zero = false,
  height = 160,
  labelSteps,
  labelFrom = 'start',
  loading,
  empty = 'Nothing here yet.',
}: {
  title: string
  /** One per x; thinned to fit. */
  labels: string[]
  series: Series[]
  format?: (v: number) => string
  tipTitle?: (i: number) => string
  /** Fixed value range ([0, 100] for a score). */
  domain?: [number, number]
  /** Start the scale at 0 (counts); off for readings that never get near it. */
  zero?: boolean
  height?: number
  labelSteps?: number[]
  labelFrom?: 'start' | 'end'
  loading?: boolean
  empty?: string
}) {
  const n = labels.length
  const color = (s: number) => series[s].color ?? (series.length === 1 ? ACCENT : slot(s))
  const nums = useMemo(() => series.flatMap((s) => s.values.filter((v): v is number => v != null && Number.isFinite(v))), [series])
  const ticks = useMemo(() => {
    if (domain) return niceTicks(domain[0], domain[1], height < 130 ? 2 : 3)
    const lo = zero ? 0 : Math.min(...nums)
    const hi = Math.max(...nums)
    const padding = (hi - lo) * 0.1 || Math.abs(hi) * 0.1 || 1
    return niceTicks(zero ? 0 : lo - padding, hi + (zero ? 0 : padding), height < 130 ? 2 : 3)
  }, [domain, zero, nums, height])
  const { at, kbd, point, onKeyDown } = useStepper(n)
  const lo = ticks[0]
  const hi = ticks[ticks.length - 1]
  const tickLabels = ticks.map((t) => tickText(t, hi))
  const ends = series.map((s) => {
    const i = s.values.findLastIndex((v) => v != null)
    return i < 0 ? null : { i, v: s.values[i] as number }
  })
  const endText = ends.map((e) => (e ? format(e.v) : ''))
  const pad = {
    l: Math.max(...tickLabels.map(textWidth)) + SIZE.pad,
    r: Math.max(6, ...endText.map((t) => textWidth(t) + 12)),
    t: 8,
    b: SIZE.xAxis,
  }
  const plotH = Math.max(1, height - pad.t - pad.b)
  const y = (v: number) => pad.t + plotH * (1 - (v - lo) / (hi - lo || 1))
  const xAt = (w: number) => {
    const plotW = Math.max(1, w - pad.l - pad.r)
    return (i: number) => pad.l + (n < 2 ? plotW / 2 : (i / (n - 1)) * plotW)
  }
  const table = {
    head: ['', ...series.map((s) => s.name)],
    rows: labels.map((l, i) => [tipTitle?.(i) ?? l, ...series.map((s) => (s.values[i] == null ? '–' : format(s.values[i] as number)))]),
  }
  return (
    <ChartFrame
      title={title}
      height={height}
      loading={loading}
      empty={nums.length ? undefined : empty}
      table={table}
      announce={kbd}
      onKeyDown={onKeyDown}
      onBlur={() => point(null)}
      onPointerLeave={leave(() => point(null))}
      onPointerMove={(e: PointerEvent<HTMLElement>) => {
        const r = e.currentTarget.getBoundingClientRect()
        point(nearest(e.clientX - r.left - pad.l, n, r.width - pad.l - pad.r))
      }}
      tip={
        at == null
          ? null
          : (w) => ({
              side: true,
              x: xAt(w)(at),
              y: Math.min(...series.map((s) => (s.values[at] == null ? height : y(s.values[at] as number)))),
              title: tipTitle?.(at) ?? labels[at],
              rows: series.map((s, si) => ({
                value: s.values[at] == null ? 'no data' : format(s.values[at] as number),
                label: series.length > 1 ? s.name : undefined,
                color: color(si),
                key: 'line' as const,
              })),
            })
      }
    >
      {(w) => {
        const x = xAt(w)
        const every = labelEvery(labels, n > 1 ? (w - pad.l - pad.r) / (n - 1) : w, labelSteps)
        const labelAt = (i: number) => clamp(x(i), textWidth(labels[i]) / 2, w - textWidth(labels[i]) / 2)
        const thinned = labels.map((_, i) => i).filter((i) => labels[i] && labelShown(i, n, every, labelFrom))
        const shown = fitLabels(labelFrom === 'end' ? thinned.reverse() : thinned, (i) => [
          labelAt(i) - textWidth(labels[i]) / 2,
          labelAt(i) + textWidth(labels[i]) / 2,
        ])
        const dot = (cx: number, cy: number, fill: string, key: string) => (
          <circle key={key} cx={cx} cy={cy} r={SIZE.dot} fill={fill} stroke={SURFACE} strokeWidth={SIZE.ring} />
        )
        return (
          <svg width={w} height={height} className="block overflow-visible" aria-hidden="true">
            {ticks.map((t, i) => (
              <g key={t}>
                <line
                  x1={pad.l}
                  x2={w - pad.r}
                  y1={Math.round(y(t)) + 0.5}
                  y2={Math.round(y(t)) + 0.5}
                  stroke={i === 0 && lo === 0 ? AXIS : GRID}
                />
                <text x={pad.l - SIZE.pad} y={y(t) + 3.5} textAnchor="end" className="fill-muted text-2xs tabular-nums">
                  {tickLabels[i]}
                </text>
              </g>
            ))}
            {labels.map((l, i) => {
              if (!shown.has(i)) return null
              return (
                <text key={i} x={labelAt(i)} y={height - 5} textAnchor="middle" className="fill-muted text-2xs">
                  {l}
                </text>
              )
            })}
            {series.map((s, si) => (
              <g key={s.name}>
                {series.length === 1 && <path d={areaPath(s.values, x, y, y(Math.max(lo, 0)))} fill={color(si)} opacity={0.1} />}
                <path
                  d={linePath(s.values, x, y)}
                  fill="none"
                  stroke={color(si)}
                  strokeWidth={SIZE.line}
                  strokeLinejoin="round"
                  strokeLinecap="round"
                />
              </g>
            ))}
            {at != null && <line x1={x(at)} x2={x(at)} y1={pad.t} y2={pad.t + plotH} stroke={AXIS} />}
            {series.map((s, si) => {
              const e = ends[si]
              return e && at !== e.i ? (
                <g key={s.name}>
                  {dot(x(e.i), y(e.v), color(si), 'end')}
                  <text
                    x={x(e.i) + SIZE.dot + 5}
                    y={y(e.v) + 3.5}
                    className="fill-fg text-2xs font-semibold tabular-nums"
                    stroke={SURFACE}
                    strokeWidth={3}
                    strokeLinejoin="round"
                    paintOrder="stroke"
                  >
                    {endText[si]}
                  </text>
                </g>
              ) : null
            })}
            {at != null &&
              series.map((s, si) => (s.values[at] == null ? null : dot(x(at), y(s.values[at] as number), color(si), `hover${si}`)))}
          </svg>
        )
      }}
    </ChartFrame>
  )
}
