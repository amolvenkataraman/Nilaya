// Justified rows in sections (days on the timeline, one block on a shared album, months of screenshots),
// windowed: every row's height is known from the justify layout, so only the rows within ~1.5 screens of the
// viewport are in the DOM and the rest is empty space of the right height. A 10,000-photo scroll keeps a few
// hundred tiles mounted. Sections and rows are absolutely placed inside a box of the total height (no spacers to
// keep in sync); a section's header is measured once, since every header has the same height at a given width.
// With `share`, quiet sections (a day with a photo or two) sit side by side instead of each taking a line.
import { memo, type ReactNode, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { type Box, justify, type Row, shelve } from './justify'

/** Anything laid out by its aspect (width / height): photos, screenshots. */
export interface PhotoSection {
  key: string
  items: { aspect: number }[]
}
type Item<S extends PhotoSection> = S['items'][number]

/** Freshly grouped sections, with last time's object kept for each one whose items are unchanged, so
 *  JustifiedDays's layout cache keeps it and a new page re-lays out only the sections it touched. */
export function useStableSections<S extends PhotoSection>(fresh: S[]): S[] {
  const prev = useRef(new Map<string, S>())
  return useMemo(() => {
    const out = fresh.map((s) => {
      const old = prev.current.get(s.key)
      return old && old.items.length === s.items.length && old.items.every((p, i) => p === s.items[i]) ? old : s
    })
    prev.current = new Map(out.map((s) => [s.key, s]))
    return out
  }, [fresh])
}

interface Placed {
  top: number
  /** Its place across: all of the width, unless it shares its line (`share`). */
  left: number
  width: number
  rows: Row[]
  rowTops: number[]
  rowsH: number
  height: number
}

/** Scroll positions are rounded to this, so scrolling re-renders only every few rows. */
const STEP = 160
/** The least width a section keeps on a shared line, so its header can be read, in rem. */
const MIN_SHARED_REM = 9

export function JustifiedDays<S extends PhotoSection>({
  sections,
  width,
  target,
  gap,
  sectionGap = 0,
  headerGuess = 0,
  renderHeader,
  renderTile,
  sectionClassName,
  shownAspect,
  share,
}: {
  /** Keep each section object stable while its photos don't change (useStableSections): its layout is cached on it. */
  sections: readonly S[]
  width: number
  target: number
  gap: number
  /** Space between sections, px. */
  sectionGap?: number
  /** Header height before one has been measured, px. */
  headerGuess?: number
  /** `narrow`: it shares its line, so there's little room. */
  renderHeader?: (s: S, narrow: boolean) => ReactNode
  renderTile: (p: Item<S>, box: Box) => ReactNode
  sectionClassName?: string
  /** The aspect a tile is shown at, when not the item's own (screenshots: tall captures clamped, one monitor of
   *  several). Read once per section and width: pass a stable function. */
  shownAspect?: (p: Item<S>) => number
  /** Put sections that leave their only row partly empty side by side, this many px apart. */
  share?: number
}) {
  const box = useRef<HTMLDivElement>(null)
  const [headH, setHeadH] = useState(renderHeader ? headerGuess : 0)
  // Justify each section once per width/size; a new page only lays out the sections it added or changed.
  const cache = useRef(new WeakMap<S, { sig: string; rows: Row[] }>())
  const placed = useMemo(() => {
    const sig = `${width}:${target}:${gap}`
    const laid = sections.map((s) => {
      let c = cache.current.get(s)
      if (!c || c.sig !== sig) {
        c = {
          sig,
          rows: justify(
            s.items.map((p) => (shownAspect ? shownAspect(p) : p.aspect)),
            width,
            target,
            gap,
          ),
        }
        cache.current.set(s, c)
      }
      return c.rows
    })
    const minWidth = MIN_SHARED_REM * Number.parseFloat(getComputedStyle(document.documentElement).fontSize || '16')
    const slots = share === undefined ? null : shelve(laid, width, gap, share, minWidth)
    let top = 0
    let bottom = 0 // of the line being filled: its tallest section
    return laid.map((rows, i): Placed => {
      const rowTops: number[] = []
      let y = 0
      for (const r of rows) {
        rowTops.push(y)
        y += r.height + gap
      }
      const rowsH = Math.max(0, y - gap)
      const slot = slots?.[i] ?? { left: 0, width, first: true }
      if (slot.first && i) top = bottom + sectionGap
      const height = headH + rowsH
      bottom = slot.first ? top + height : Math.max(bottom, top + height)
      return { top, left: slot.left, width: slot.width, rows, rowTops, rowsH, height }
    })
  }, [sections, width, target, gap, headH, sectionGap, shownAspect, share])
  const total = placed.reduce((h, p) => Math.max(h, p.top + p.height), 0)

  // The window, in px from the top of the box.
  const [win, setWin] = useState({ y0: 0, y1: 0 })
  useLayoutEffect(() => {
    let frame = 0
    const update = () => {
      frame = 0
      const el = box.current
      if (!el) return
      const top = el.getBoundingClientRect().top
      const vh = window.innerHeight
      const y0 = Math.max(0, Math.floor((-top - vh * 1.5) / STEP) * STEP)
      const y1 = Math.ceil((-top + vh * 2.5) / STEP) * STEP
      setWin((w) => (w.y0 === y0 && w.y1 === y1 ? w : { y0, y1 }))
    }
    const schedule = () => {
      if (!frame) frame = requestAnimationFrame(update)
    }
    update()
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    // Content above the box (a loading banner, the selection bar) moves it without a scroll.
    const ro = new ResizeObserver(schedule)
    if (box.current?.parentElement) ro.observe(box.current.parentElement)
    return () => {
      cancelAnimationFrame(frame)
      window.removeEventListener('scroll', schedule)
      window.removeEventListener('resize', schedule)
      ro.disconnect()
    }
  }, [])

  // Measure the real header height once one is on screen (and again when the width changes).
  useLayoutEffect(() => {
    if (!renderHeader) return
    const h = box.current?.querySelector<HTMLElement>('[data-section-head]')?.offsetHeight
    if (h && Math.abs(h - headH) > 0.5) setHeadH(h)
  })

  const shown: ReactNode[] = []
  placed.forEach((p, i) => {
    if (p.top > win.y1 || p.top + p.height < win.y0) return
    const s = sections[i]
    // Rows of this section inside the window.
    const from = win.y0 - p.top - headH
    const to = win.y1 - p.top - headH
    let a = 0
    while (a < p.rows.length && p.rowTops[a] + p.rows[a].height < from) a++
    let b = a
    while (b < p.rows.length && p.rowTops[b] <= to) b++
    shown.push(
      <Section
        key={s.key}
        section={s}
        placed={p}
        narrow={p.width < width}
        from={a}
        to={b}
        gap={gap}
        header={renderHeader}
        tile={renderTile}
        className={sectionClassName}
      />,
    )
  })

  return (
    <div ref={box} className="relative" style={{ height: total }}>
      {shown}
    </div>
  )
}

function SectionInner<S extends PhotoSection>({
  section,
  placed,
  narrow,
  from,
  to,
  gap,
  header,
  tile,
  className,
}: {
  section: S
  placed: Placed
  narrow: boolean
  from: number
  to: number
  gap: number
  header?: (s: S, narrow: boolean) => ReactNode
  tile: (p: Item<S>, box: Box) => ReactNode
  className?: string
}) {
  const rows = []
  for (let i = from; i < to; i++) {
    const r = placed.rows[i]
    rows.push(
      <div key={i} className="absolute inset-x-0 flex" style={{ top: placed.rowTops[i], height: r.height, gap }}>
        {r.boxes.map((b) => tile(section.items[b.index], b))}
      </div>,
    )
  }
  return (
    <section
      className={className ? `absolute ${className}` : 'absolute'}
      style={{ top: placed.top, left: placed.left, width: placed.width }}
    >
      {header && (
        <div data-section-head className="flow-root">
          {header(section, narrow)}
        </div>
      )}
      <div className="relative" style={{ height: placed.rowsH }}>
        {rows}
      </div>
    </section>
  )
}
const Section = memo(SectionInner) as typeof SectionInner
