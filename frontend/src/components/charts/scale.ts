// The chart kit's arithmetic, kept pure so it's tested on its own: round axis ticks and their labels, column layout,
// which x labels fit, magnitude levels, binning, gaps in a line, and the day grid of a calendar heat map.
import { SIZE } from './tokens'

export const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
export const sum = (xs: readonly number[]) => xs.reduce((a, b) => a + b, 0)

/** Round ticks from lo to at least hi, about `count` steps of 1, 2, 2.5 or 5 × 10ⁿ (0 / 5,000 / 10,000). The top tick
 *  always covers hi, so no mark leaves the plot. */
export function niceTicks(lo: number, hi: number, count = 4): number[] {
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0, 1]
  if (hi <= lo) hi = lo === 0 ? 1 : lo + Math.abs(lo) * 0.1
  const raw = (hi - lo) / Math.max(1, count)
  const mag = 10 ** Math.floor(Math.log10(raw))
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw - 1e-12) ?? 10 * mag
  const out: number[] = []
  for (let v = Math.floor(lo / step + 1e-9) * step; out.length < 60; v += step) {
    out.push(Number(v.toPrecision(12)))
    if (v >= hi - step * 1e-9) break
  }
  return out
}

const compactFmt = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 1 })
const fullFmt = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 })

/** A value as charts print it by default: in full, at most one decimal (12,345.6). */
export const plain = (v: number) => fullFmt.format(v)

/** A tick label: in full under 10,000 and compact past it (12K, 1.2M), one style per axis, so pass the axis's top. */
export function tickText(v: number, axisMax: number): string {
  return (Math.abs(axisMax) < 10_000 ? fullFmt : compactFmt).format(v)
}

/** Columns across a plot `width` wide: each gets an equal slot; the mark is ~60% of it, at most SIZE.bar, and always
 *  leaves the surface gap to its neighbour. */
export function columnLayout(n: number, width: number) {
  const slot = n > 0 ? width / n : 0
  const bar = slot <= SIZE.gap + 1 ? Math.max(0.5, slot * 0.7) : clamp(slot * 0.6, 1.5, Math.min(SIZE.bar, slot - SIZE.gap))
  return { slot, bar, x: (i: number) => i * slot + (slot - bar) / 2, mid: (i: number) => i * slot + slot / 2 }
}

/** Estimated width of a label in axis text. */
export const textWidth = (s: string) => s.length * SIZE.glyph

/** Label every k-th x: the smallest k from `steps` that keeps labels a few pixels apart in slots `slot` wide. */
export function labelEvery(
  labels: readonly string[],
  slot: number,
  steps: readonly number[] = [1, 2, 3, 4, 5, 6, 7, 10, 12, 15, 20, 25, 30, 50],
): number {
  if (!labels.length || slot <= 0) return 1
  const need = Math.max(...labels.map(textWidth)) + 8
  return steps.find((k) => k * slot >= need) ?? Math.ceil(need / slot)
}

/** Whether x label i shows when every k-th is labelled, counted from the first or (for "up to now" series) the last. */
export const labelShown = (i: number, n: number, k: number, from: 'start' | 'end' = 'start') => (from === 'start' ? i : n - 1 - i) % k === 0

/** Which x labels to draw: candidates in priority order (a marker first, then from the end that matters), each kept only
 *  if its span [left, right] stays `gap` px clear of every label already kept. Catches what even thinning misses:
 *  an edge label pulled inward to fit, or a forced marker label between two thinned ones. */
export function fitLabels(order: readonly number[], span: (i: number) => readonly [number, number], gap = 6): Set<number> {
  const kept: (readonly [number, number])[] = []
  const out = new Set<number>()
  for (const i of order) {
    const [a, b] = span(i)
    if (out.has(i) || kept.some(([c, d]) => a < d + gap && b > c - gap)) continue
    kept.push([a, b])
    out.add(i)
  }
  return out
}

/** The x labels to draw: every k-th (counted from `from`, see labelShown), a marker first, none of them overlapping.
 *  `at` is a label's centre in px. */
export function shownLabels(
  labels: readonly string[],
  k: number,
  from: 'start' | 'end',
  at: (i: number) => number,
  marker?: number,
): Set<number> {
  const n = labels.length
  const thinned = labels.map((_, i) => i).filter((i) => labels[i] && labelShown(i, n, k, from))
  const half = (i: number) => textWidth(labels[i]) / 2
  return fitLabels([...(marker != null && labels[marker] ? [marker] : []), ...(from === 'end' ? thinned.reverse() : thinned)], (i) => [
    at(i) - half(i),
    at(i) + half(i),
  ])
}

/** The magnitude level of v on a scale of `steps` (1…steps), 0 only for nothing at all, so a tiny value still shows. */
export function level(v: number, max: number, steps: number): number {
  if (!(v > 0) || !(max > 0)) return 0
  return clamp(Math.ceil((v / max) * steps - 1e-9), 1, steps)
}

/** Sums of consecutive groups of `size`, aligned to the end by default (the last group ends with the last value, so
 *  "per week" ends today); the leftover group at the other end is shorter. */
export function binSums(
  values: readonly number[],
  size: number,
  align: 'start' | 'end' = 'end',
): { start: number; end: number; sum: number }[] {
  const out: { start: number; end: number; sum: number }[] = []
  if (size < 1) return out
  if (align === 'start') {
    for (let s = 0; s < values.length; s += size) {
      const e = Math.min(values.length, s + size)
      out.push({ start: s, end: e - 1, sum: sum(values.slice(s, e)) })
    }
  } else {
    for (let e = values.length; e > 0; e -= size) {
      const s = Math.max(0, e - size)
      out.unshift({ start: s, end: e - 1, sum: sum(values.slice(s, e)) })
    }
  }
  return out
}

/** Runs of consecutive indexes with a value; a line is drawn per run so a missing value is a gap, not a jump. */
export function runs(values: readonly (number | null)[]): number[][] {
  const out: number[][] = []
  let cur: number[] = []
  values.forEach((v, i) => {
    if (v == null || !Number.isFinite(v)) {
      if (cur.length) out.push(cur)
      cur = []
    } else cur.push(i)
  })
  if (cur.length) out.push(cur)
  return out
}

/** The index nearest to offset px along n evenly spaced points across width (the crosshair's snap). */
export function nearest(px: number, n: number, width: number): number {
  if (n <= 1 || width <= 0) return 0
  return clamp(Math.round((px / width) * (n - 1)), 0, n - 1)
}

/** A calendar heat map's grid: day i of `count` from `start` sits in week column `col` and weekday row `row` (row 0 is
 *  the week's first day), and each month gets a label over the first column it fills from the top. */
export function calendarGrid(start: Date, count: number, firstDay: number) {
  const lead = (start.getDay() - firstDay + 7) % 7
  const at = (i: number) => ({ col: Math.floor((lead + i) / 7), row: (lead + i) % 7 })
  const months: { col: number; date: Date }[] = []
  for (let i = 0; i < count; i++) {
    const d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i)
    const { col, row } = at(i)
    // A month is labelled at its first whole column (its 1st falls on the column's top row or earlier in it).
    if (d.getDate() <= 7 && row === 0) months.push({ col, date: d })
  }
  return { weeks: Math.ceil((lead + count) / 7), lead, at, months }
}
