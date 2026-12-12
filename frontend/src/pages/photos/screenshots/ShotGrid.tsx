// The screenshots grid, the photo stream's counterpart (same select mode, loading, paging and windowing):
// month sections (days would mostly hold one or two screenshots) of justified rows, tuned for screenshots'
// shapes. Rows are taller than the photo stream's, so a phone screenshot's thumbnail is wide enough to recognise;
// a tall scrolling capture is shown as its top (cropped to 1:3, like a phone screen) and a very wide desktop
// capture is cropped to 2.4:1, so neither takes over a row. Click opens the viewer; in select mode (or with
// Ctrl/Shift, or a long press) clicks pick screenshots for the bar's bulk actions.
import type { UseInfiniteQueryResult } from '@tanstack/react-query'
import { memo, type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'
import { Icon } from '../../../components/Icon'
import { ErrorBox, useIsPhone } from '../../../components/ui'
import { safeHref } from '../../../lib/api'
import { cn } from '../../../lib/cn'
import { fmtDate } from '../../../lib/dates'
import { fmtBytes, plural } from '../../../lib/format'
import type { Box } from '../../../lib/justify'
import { useDayRule, userDay } from '../../../lib/preferences'
import { useLatest } from '../../../lib/useLatest'
import { useLongPress } from '../../../lib/useLongPress'
import { JustifiedDays, useStableSections } from '../JustifiedDays'
import { remPx, StreamSkeleton, useNextPage, useWidth, videoBadge, type Zoom } from '../PhotoStream'
import { PickAll, pickedImg, TileCheck, tileBg, tileShade } from '../TilePick'
import { fmtDuration } from '../util'
import { type Shot, useManyLibraries } from './api'
import { ShotsBar, shotSelection } from './ShotsBar'

/** Target row height in rem: [phone, desktop]. */
const ROW_REM: Record<Zoom, [number, number]> = { s: [8, 12], m: [11, 18], l: [16, 26] }
/** Shown aspect range: a tall capture shows its top, a panorama-wide one its middle. */
const MIN_ASPECT = 1 / 3
const MAX_ASPECT = 2.4

const shown = (a: number) => (Number.isFinite(a) && a > 0 ? Math.min(Math.max(a, MIN_ASPECT), MAX_ASPECT) : 0.5)

const Tile = memo(function Tile({
  shot,
  width,
  height,
  onOpen,
  order,
}: {
  shot: Shot
  width: number
  height: number
  onOpen: (id: string) => void
  order: () => Shot[]
}) {
  // Each tile watches only its own pick, so selecting one re-renders one tile.
  const mode = shotSelection.useSelect((s) => s.mode)
  const picked = shotSelection.useSelect((s) => s.picked.has(shot.id))
  const press = useLongPress(() => shotSelection.toggle(shot, order()))
  const src = safeHref(shot.thumb_url)
  const [loaded, setLoaded] = useState(false)
  const tall = shot.aspect < MIN_ASPECT
  const when = shot.date_taken ? new Date(shot.date_taken) : null
  return (
    <button
      type="button"
      className={cn(
        'group/tile relative flex-none cursor-zoom-in overflow-hidden rounded-none border-0 p-0',
        'focus-visible:z-1 focus-visible:outline-3 focus-visible:-outline-offset-3 focus-visible:outline-accent',
        tileShade,
        tileBg(picked),
      )}
      style={{ width, height }}
      aria-label={`${shot.video ? 'Screen recording' : 'Screenshot'}${when ? ` from ${fmtDate(when, { dateStyle: 'medium', timeStyle: 'short' })}` : ''}${shot.app ? `, ${shot.app}` : ''}`}
      aria-pressed={mode ? picked : undefined}
      title={shot.app || undefined}
      onClick={(e) => {
        if (press.consumed()) return
        if (mode || e.shiftKey || e.metaKey || e.ctrlKey) {
          e.preventDefault()
          shotSelection.toggle(shot, order(), e.shiftKey)
        } else onOpen(shot.id)
      }}
      {...press.handlers}
    >
      {src && (
        <img
          src={src}
          alt=""
          loading="lazy"
          decoding="async"
          draggable={false}
          onLoad={() => setLoaded(true)}
          className={cn(
            'size-full object-cover [transition:opacity_0.25s_ease,transform_0.25s_var(--ease)]',
            tall ? 'object-top' : 'object-center',
            loaded ? 'opacity-100' : 'opacity-0',
            picked && pickedImg,
          )}
        />
      )}
      <TileCheck picked={picked} mode={mode} onPick={(e) => shotSelection.toggle(shot, order(), e.shiftKey)} />
      {tall && (
        // A scrolling capture: the tile shows its top; the badge says there's more below.
        <span className="absolute right-1.5 bottom-1.5 z-1 inline-flex items-center rounded-full bg-[rgba(0,0,0,0.55)] px-1.5 text-3xs leading-normal text-white">
          <Icon name="arrowDown" size={10} />
          {Math.round(1 / shot.aspect / 2.2)}×
        </span>
      )}
      {shot.video && (
        <span className={videoBadge}>
          <Icon name="play" size={10} />
          {fmtDuration(shot.length)}
        </span>
      )}
    </button>
  )
})

type Month = { key: string; label: string; items: Shot[] }

const monthLabel = (d: Date, now = new Date()) =>
  fmtDate(d, d.getFullYear() === now.getFullYear() ? { month: 'long' } : { month: 'long', year: 'numeric' })

/** "April 2025  Phone · Laptop    12 screenshots · 1 recording · 8.1 MB" (the libraries, when there are several),
 *  with pick-all, like a photo day. */
function MonthHeader({ month }: { month: Month }) {
  const { items, label } = month
  const all = shotSelection.useSelect((s) => s.picked.size > 0 && items.every((x) => s.picked.has(x.id)))
  const many = useManyLibraries()
  const libraries = many ? [...new Set(items.map((x) => x.library))] : []
  const v = items.filter((x) => x.video).length
  return (
    <h2 className="mb-2 flex items-center gap-2 pt-1 text-sm font-semibold tracking-[-0.005em] max-md:flex-wrap max-md:gap-y-0">
      <PickAll all={all} label={`Select all from ${label}`} onClick={() => shotSelection.setMany(items, !all)} />
      <span>{label}</span>
      <span className="truncate text-xs font-normal text-muted max-md:min-w-0 max-md:flex-1">{libraries.join(' · ')}</span>
      <span className="ml-auto text-xs font-normal text-muted tabular-nums max-md:ml-0 max-md:basis-full max-md:pl-6.5">
        {[
          items.length - v ? plural(items.length - v, 'screenshot') : '',
          v ? plural(v, 'recording') : '',
          fmtBytes(items.reduce((t, x) => t + (x.size_kb ?? 0), 0)),
        ]
          .filter(Boolean)
          .join(' · ')}
      </span>
    </h2>
  )
}
const renderHeader = (m: Month) => <MonthHeader month={m} />

export function ShotGrid({
  list,
  items,
  zoom,
  onOpen,
  empty,
}: {
  list: UseInfiniteQueryResult<unknown>
  items: Shot[]
  zoom: Zoom
  onOpen: (id: string) => void
  empty: ReactNode
}) {
  const [ref, width] = useWidth<HTMLDivElement>()
  const rule = useDayRule()
  const phone = useIsPhone()
  const rem = remPx()
  const target = Math.round(rem * ROW_REM[zoom][phone ? 0 : 1])
  const gap = Math.max(2, Math.round(rem * (phone ? 0.125 : 0.25)))

  // By the user's day (a 1:30 am screenshot belongs to the evening before), then its month.
  const months = useStableSections(
    useMemo(() => {
      const out: Month[] = []
      for (const s of items) {
        const day = s.date_taken ? userDay(s.date_taken, rule) : null
        const key = day ? `${day.getFullYear()}-${day.getMonth()}` : 'undated'
        const last = out[out.length - 1]
        if (last?.key === key) last.items.push(s)
        else out.push({ key, label: day ? monthLabel(day) : 'Undated', items: [s] })
      }
      return out
    }, [items, rule]),
  )

  const itemsRef = useLatest(items)
  const order = useCallback(() => itemsRef.current, [itemsRef])
  const openRef = useLatest(onOpen)
  const open = useCallback((id: string) => openRef.current(id), [openRef])
  const renderTile = useCallback(
    (s: Shot, b: Box) => <Tile key={s.id} shot={s} width={b.width} height={b.height} onOpen={open} order={order} />,
    [open, order],
  )

  // Leaving the page leaves select mode, as on the photo pages.
  useEffect(() => () => shotSelection.setMode(false), [])

  const end = useNextPage(list, items.length)

  const skeleton = (rows?: number) => <StreamSkeleton width={width} target={target} gap={gap} rows={rows} label="Loading screenshots" />
  // Windowed like the photo stream (JustifiedDays): thousands of screenshots keep only the rows near the viewport.
  return (
    <div ref={ref} className="min-h-[50vh]">
      <ShotsBar />
      {list.isPending ? (
        skeleton()
      ) : list.isError && !list.data ? (
        <ErrorBox error={list.error} retry={() => list.refetch()} />
      ) : !items.length ? (
        <div className="p-4 text-sm text-muted">{empty}</div>
      ) : (
        width > 0 && (
          <JustifiedDays
            sections={months}
            width={width}
            target={target}
            gap={gap}
            sectionGap={Math.round(rem * 1.25)}
            headerGuess={Math.round(rem * (phone ? 3 : 1.93))}
            renderHeader={renderHeader}
            renderTile={renderTile}
            shownAspect={shown}
            sectionClassName="group/day"
          />
        )
      )}
      <div ref={end} className="h-px" aria-hidden="true" />
      {list.isFetchingNextPage && skeleton(1)}
    </div>
  )
}
