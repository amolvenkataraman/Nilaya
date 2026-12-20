// Figures for one ratio or one whole: a thin segmented bar (a whole split into parts, read beside the figures that
// name them, so it prints no text), a meter (one ratio, on a track that is a light step of its own hue) and the same as
// a ring. Each carries its numbers in its accessible name.
// biome-ignore-all lint/a11y/noStaticElementInteractions: the per-part readout is a mouse extra; the bar's name lists every part
import { type ReactNode, useState } from 'react'
import { cn } from '../../lib/cn'
import { useSize } from '../../lib/useSize'
import { Tooltip } from './Frame'
import { clamp } from './scale'
import { ACCENT, track } from './tokens'

export interface Part {
  name: string
  value: number
  color: string
  /** The value as shown ("1.2 GB"); defaults to its share. */
  display?: string
}

/** value / max within 0…1 (0 when there's no max). */
const ratio = (value: number, max: number) => (max > 0 ? clamp(value / max, 0, 1) : 0)

const share = (v: number, total: number) => `${total > 0 ? Math.round((v / total) * 100) : 0}%`

/** One whole split into parts: 8px, fully rounded ends, a 2px surface gap between parts, zero parts left out. Hover
 *  names a part; the accessible name lists them all. */
export function SegmentedBar({ parts, label, className }: { parts: Part[]; label: string; className?: string }) {
  const [ref, { w }] = useSize<HTMLDivElement>()
  const [at, setAt] = useState<number | null>(null)
  const total = parts.reduce((a, p) => a + Math.max(0, p.value), 0)
  const shown = parts.filter((p) => p.value > 0)
  const text = (p: Part) => (p.display ? `${p.display} (${share(p.value, total)})` : share(p.value, total))
  let left = 0
  const mids = shown.map((p) => {
    const m = left + (p.value / total) * w * 0.5
    left += (p.value / total) * w
    return m
  })
  return (
    <div
      ref={ref}
      className={cn('relative', className)}
      role="img"
      aria-label={`${label}: ${parts.map((p) => `${p.name} ${text(p)}`).join(', ')}`}
      onPointerLeave={() => setAt(null)}
    >
      <div className={cn('flex h-2 gap-0.5 overflow-hidden rounded-full', !shown.length && 'bg-surface-2')}>
        {shown.map((p, i) => (
          <span
            key={p.name}
            className="block h-full min-w-0.5 transition-[flex-grow] duration-300 ease-out"
            style={{ flexGrow: p.value, flexBasis: 0, background: p.color }}
            onPointerEnter={() => setAt(i)}
          />
        ))}
      </div>
      <Tooltip
        width={w}
        tip={
          at == null
            ? null
            : { x: mids[at], y: 0, rows: [{ value: text(shown[at]), label: shown[at].name, color: shown[at].color, key: 'box' }] }
        }
      />
    </div>
  )
}

/** One ratio against its limit: a 4px fill on a track of its own hue. */
export function Meter({ value, max = 1, label, color = ACCENT }: { value: number; max?: number; label: string; color?: string }) {
  const p = ratio(value, max)
  return (
    // biome-ignore lint/a11y/useSemanticElements: a native <meter> can't take the track and fill colours in every browser
    <span
      className="block h-1 overflow-hidden rounded-full"
      style={{ background: track(color) }}
      role="meter"
      aria-label={label}
      aria-valuenow={value}
      aria-valuemin={0}
      aria-valuemax={max}
    >
      <span
        className="block h-full rounded-full transition-[width] duration-300 ease-out"
        style={{ width: `${p * 100}%`, background: color }}
      />
    </span>
  )
}

/** The meter as a ring, with a figure in the middle (done of total). */
export function Ring({
  value,
  max,
  label,
  size = 52,
  stroke = 5,
  color = ACCENT,
  children,
}: {
  value: number
  max: number
  label: string
  size?: number
  stroke?: number
  color?: string
  children?: ReactNode
}) {
  const p = ratio(value, max)
  const r = (size - stroke) / 2
  const c = 2 * Math.PI * r
  return (
    <span className="relative grid flex-none place-items-center" style={{ width: size, height: size }} role="img" aria-label={label}>
      <svg width={size} height={size} className="absolute inset-0 -rotate-90" aria-hidden="true">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={track(color)} strokeWidth={stroke} />
        {p > 0 && (
          <circle
            cx={size / 2}
            cy={size / 2}
            r={r}
            fill="none"
            stroke={color}
            strokeWidth={stroke}
            strokeLinecap="round"
            strokeDasharray={`${p * c} ${c}`}
            className="transition-[stroke-dasharray] duration-500 ease-out"
          />
        )}
      </svg>
      <span className="relative text-sm font-semibold tabular-nums">{children}</span>
    </span>
  )
}
