// Insights' charts, drawn as plain SVG and grids: horizontal bars (by calendar, category, weekday, hour) and
// the weekday-by-hour heat map.
import { useState } from 'react'
import { ChartTooltip, useSize, type ChartTip } from '../../components/charts'
import { fmtHour } from '../../lib/dates'

/** Hours as people say them: "0 h", "45 min", "9.8 h". */
export function hours(h: number): string {
  if (h === 0) return '0 h'
  if (h < 1) return `${Math.round(h * 60)} min`
  return `${Math.round(h * 10) / 10} h`
}

const WEEK = [0, 1, 2, 3, 4, 5, 6]
const DAY_HOURS = Array.from({ length: 24 }, (_, h) => h)

/** Horizontal bar with the right (data) end rounded. */
function barPath(x: number, y: number, w: number, h: number, r = 3): string {
  if (w <= 0) return ''
  const rr = Math.min(r, h / 2, w)
  return `M${x},${y}H${x + w - rr}Q${x + w},${y} ${x + w},${y + rr}V${y + h - rr}Q${x + w},${y + h} ${x + w - rr},${y + h}H${x}Z`
}

export function Bars({ rows }: { rows: { label: string; value: number; colour?: string; tip: string }[] }) {
  const [ref, { w }] = useSize<HTMLDivElement>()
  const max = Math.max(0.0001, ...rows.map((r) => r.value))
  return (
    <div className="grid gap-2" ref={ref}>
      {rows.map((r) => (
        <div key={r.label} className="grid grid-cols-[minmax(0,1fr)_auto] gap-y-1 text-sm" title={r.tip}>
          <span className="flex min-w-0 items-center gap-1.5 pr-2">
            {r.colour && <span className="size-2 flex-none rounded-full" style={{ background: r.colour }} />}
            <span className="min-w-0 truncate">{r.label}</span>
          </span>
          <span className="text-xs text-muted tabular-nums">{hours(r.value)}</span>
          {w > 0 && (
            <svg width={w} height={6} className="col-span-full block" aria-hidden="true">
              <rect x={0} y={0} width={w} height={6} rx={3} className="fill-surface-2" />
              <path
                d={barPath(0, 0, Math.max(3, (r.value / max) * w), 6)}
                className="fill-accent"
                style={r.colour ? { fill: r.colour } : undefined}
              />
            </svg>
          )}
        </div>
      ))}
    </div>
  )
}

export function Heat({ heat, labels }: { heat: number[][]; labels: string[] }) {
  const [ref, { w }] = useSize<HTMLDivElement>()
  const [tip, setTip] = useState<ChartTip | null>(null)
  const max = Math.max(0.0001, ...heat.flat())
  const gap = 2
  const cw = w ? (w - gap * 23) / 24 : 0
  const ch = Math.min(Math.max(cw, 8), 16)
  const step = (v: number) => (v <= 0 ? 0 : [0.18, 0.34, 0.52, 0.74, 1][Math.min(4, Math.floor((v / max) * 5 - 1e-9))])
  return (
    <div className="grid grid-cols-[auto_minmax(0,1fr)] gap-1.5">
      <div
        className="grid items-center text-3xs text-muted"
        aria-hidden="true"
        style={{ gridTemplateRows: `repeat(7, ${ch}px)`, rowGap: gap }}
      >
        {labels.map((d) => (
          <span key={d}>{d}</span>
        ))}
      </div>
      <div className="grid min-w-0 gap-1">
        {/* biome-ignore lint/a11y/noStaticElementInteractions: the hover tooltip only repeats each cell's <title> */}
        <div ref={ref} className="relative" onMouseLeave={() => setTip(null)}>
          {w > 0 && (
            <svg width={w} height={7 * ch + 6 * gap} role="img" aria-label="Busy hours by weekday" className="block overflow-visible">
              {WEEK.map((d) =>
                DAY_HOURS.map((hr) => {
                  const v = heat[d]?.[hr] ?? 0
                  const text = `${labels[d]} ${fmtHour(new Date(2000, 0, 1, hr))}: ${hours(v)}`
                  const x = hr * (cw + gap)
                  const y = d * (ch + gap)
                  return (
                    // biome-ignore lint/a11y/noStaticElementInteractions: hover shows the cell's <title> as a tooltip
                    <rect
                      key={`${d}-${hr}`}
                      x={x}
                      y={y}
                      width={cw}
                      height={ch}
                      rx={2}
                      className={v > 0 ? 'fill-accent' : 'fill-surface-2'}
                      style={v > 0 ? { fillOpacity: step(v) } : undefined}
                      onMouseEnter={() => setTip({ x: x + cw / 2, y, text })}
                    >
                      <title>{text}</title>
                    </rect>
                  )
                }),
              )}
            </svg>
          )}
          <ChartTooltip tip={tip} width={w} />
        </div>
        <div className="relative h-3.5 text-3xs text-muted" aria-hidden="true">
          {[0, 6, 12, 18].map((h) => (
            <span key={h} className="absolute top-0" style={{ left: `${(h / 24) * 100}%` }}>
              {fmtHour(new Date(2000, 0, 1, h))}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}
