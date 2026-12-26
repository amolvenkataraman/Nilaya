// Justified rows (Google Photos / Flickr style): fill each row to the container width by
// scaling a run of photos to a common height near `target`. The last row keeps `target`
// height and is left-aligned instead of being stretched.

export interface Box {
  index: number
  width: number
  height: number
}
export interface Row {
  height: number
  boxes: Box[]
}

export function justify(aspects: number[], width: number, target: number, gap: number, maxScale = 1.6): Row[] {
  const rows: Row[] = []
  if (width <= 0) return rows
  let start = 0
  let sum = 0
  for (let i = 0; i < aspects.length; i++) {
    const a = clampAspect(aspects[i])
    sum += a
    const n = i - start + 1
    const h = (width - gap * (n - 1)) / sum
    if (h <= target) {
      rows.push(makeRow(aspects, start, i, h, gap, width))
      start = i + 1
      sum = 0
    }
  }
  if (start < aspects.length) {
    // Last, partial row: natural height, but cap the scale for a lone very wide image.
    const n = aspects.length - start
    let s = 0
    for (let i = start; i < aspects.length; i++) s += clampAspect(aspects[i])
    const fill = (width - gap * (n - 1)) / s
    const h = Math.min(target, fill, target * maxScale)
    const boxes: Box[] = []
    for (let i = start; i < aspects.length; i++) {
      boxes.push({ index: i, width: Math.round(clampAspect(aspects[i]) * h), height: Math.round(h) })
    }
    rows.push({ height: Math.round(h), boxes })
  }
  return rows
}

/** The widest a tile gets (width / height): a wider panorama is shown at this. */
export const WIDEST = 5

function clampAspect(a: number): number {
  if (!Number.isFinite(a) || a <= 0) return 1
  return Math.min(Math.max(a, 0.25), WIDEST)
}

function makeRow(aspects: number[], start: number, end: number, h: number, gap: number, width: number): Row {
  const boxes: Box[] = []
  let used = 0
  for (let i = start; i <= end; i++) {
    const w = i === end ? width - used - gap * (end - start) : Math.round(clampAspect(aspects[i]) * h)
    boxes.push({ index: i, width: Math.max(1, w), height: Math.round(h) })
    used += i === end ? 0 : w
  }
  return { height: Math.round(h), boxes }
}

/** Where a section goes on a shared shelf: its left edge and width in px, and whether it starts a new shelf. */
export interface Slot {
  left: number
  width: number
  first: boolean
}

/** Quiet sections side by side: consecutive sections whose photos leave part of their only row empty share one line,
 *  `space` px apart, for as long as they fit in `width`. `rows[i]` is section i's justified rows; `minWidth` leaves a
 *  narrow photo's header room. A section with more than one row, or one that fills the width, keeps its own line. */
export function shelve(rows: readonly Row[][], width: number, gap: number, space: number, minWidth: number): Slot[] {
  let x = 0 // the end of the current shelf; 0: none open
  return rows.map((r) => {
    const used = r.length === 1 ? r[0].boxes.reduce((s, b) => s + b.width, gap * (r[0].boxes.length - 1)) : width
    const w = Math.min(width, Math.max(used, minWidth))
    const joins = x > 0 && x + space + w <= width
    const left = joins ? x + space : 0
    // Nothing may follow a section of several rows: it would sit beside the first one only.
    x = r.length === 1 && left + w < width ? left + w : 0
    return { left, width: joins || x > 0 ? w : width, first: !joins }
  })
}
