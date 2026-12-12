// Number ranges [from, to): what's left of a range once some spans cover it. The task calendar's weeks still to
// fetch (ms) and the time grid's minutes outside working hours. Pure, unit-tested.

/** Parts of [a, b) not covered by `have` (any order, may overlap or spill past [a, b)). */
export function rangeGaps(have: readonly (readonly [number, number])[], a: number, b: number): [number, number][] {
  const out: [number, number][] = []
  let at = a
  for (const [s, e] of [...have].sort((x, y) => x[0] - y[0])) {
    if (e <= at || s >= b) continue
    if (s > at) out.push([at, s])
    at = Math.max(at, e)
    if (at >= b) break
  }
  if (at < b) out.push([at, b])
  return out
}
