// SVG path strings for the kit's marks, pure so they're tested on their own: a column with only its data end rounded
// (square on the baseline), and lines and areas that break at missing values.
import { runs } from './scale'

const f = (v: number) => Number(v.toFixed(2))

/** A column from the baseline (y + h) up to y, its top corners rounded by r (less when the column is narrow or short). */
export function columnPath(x: number, y: number, w: number, h: number, r: number): string {
  if (!(w > 0) || !(h > 0)) return ''
  const k = Math.min(r, w / 2, h)
  if (k <= 0) return `M${f(x)},${f(y + h)}V${f(y)}H${f(x + w)}V${f(y + h)}Z`
  return (
    `M${f(x)},${f(y + h)}V${f(y + k)}Q${f(x)},${f(y)} ${f(x + k)},${f(y)}` +
    `H${f(x + w - k)}Q${f(x + w)},${f(y)} ${f(x + w)},${f(y + k)}V${f(y + h)}Z`
  )
}

type Pos = (i: number) => number

/** A line through the values, one subpath per run, so a gap stays a gap. */
export function linePath(values: readonly (number | null)[], x: Pos, y: (v: number) => number): string {
  return runs(values)
    .map((r) => r.map((i, k) => `${k ? 'L' : 'M'}${f(x(i))},${f(y(values[i] as number))}`).join(''))
    .join('')
}

/** The area under each run of two or more points, down to `base`. */
export function areaPath(values: readonly (number | null)[], x: Pos, y: (v: number) => number, base: number): string {
  return runs(values)
    .filter((r) => r.length > 1)
    .map(
      (r) =>
        `M${f(x(r[0]))},${f(base)}${r.map((i) => `L${f(x(i))},${f(y(values[i] as number))}`).join('')}L${f(x(r[r.length - 1]))},${f(base)}Z`,
    )
    .join('')
}
