// The screenshots grid, laid out like the photo timeline (PhotoStream): day sections with the same headers, the
// same row heights per thumbnail size, the label in the bottom-left corner (time, resolution, size or app:
// shotLabel) and the same select mode, paging and windowing. Two differences: a tall scrolling capture is shown as
// its top (cropped to 1:3), so it doesn't become a sliver; and a capture of several monitors shows one of them
// (cut from its thumbnail, which has room for each), with a mini-map of the others in the corner: click one to show
// it, the shown one again for all of it (a tap on a phone goes to the next). A wide capture of one screen is shown
// whole, as the timeline shows a panorama (up to 5:1; wider still is fitted inside its tile, not cropped).
// Click opens the viewer; in select mode (or with Ctrl/Shift, or a long press) clicks pick screenshots for the
// bar's bulk actions.
import { type UseInfiniteQueryResult, useQueryClient } from '@tanstack/react-query'
import { memo, type ReactNode, useCallback, useEffect, useMemo, useState } from 'react'
import { Icon } from '../../../components/Icon'
import { ErrorBox, useMediaQuery } from '../../../components/ui'
import { safeHref } from '../../../lib/api'
import { cn } from '../../../lib/cn'
import { fmtDate, groupByDay } from '../../../lib/dates'
import { fmtBytes, plural } from '../../../lib/format'
import { type Box, WIDEST } from '../../../lib/justify'
import { useDayRule, userDay } from '../../../lib/preferences'
import { useLatest } from '../../../lib/useLatest'
import { useLongPress } from '../../../lib/useLongPress'
import { JustifiedDays, useStableSections } from '../JustifiedDays'
import { ROW_REM, StreamSkeleton, tileText, useStreamLayout, videoBadge, type Zoom } from '../PhotoStream'
import { PickAll, pickedImg, TileCheck, tileBg, tileShade } from '../TilePick'
import { dayLabel } from '../../../lib/dates'
import { useNextPage } from '../../../lib/scroll'
import { fmtDuration } from '../../../lib/format'
import { type Shot, shotAspect, showMonitor, useEditable, useManyLibraries } from './api'
import { ShotsBar, shotSelection } from './ShotsBar'
import { shotLabel, shotLabelText, shotTitle } from './shotLabel'

/** The narrowest tile: a taller capture shows its top. */
const MIN_ASPECT = 1 / 3
/** A phone screen's height / width: a tall capture's badge counts screens of it. */
const SCREEN = 2.2

const shown = (s: Shot) => {
  const a = shotAspect(s)
  return Number.isFinite(a) && a > 0 ? Math.max(a, MIN_ASPECT) : 0.5
}

/** The layout of a capture of several monitors, the one its tile shows filled (all of them: all of it). Click a
 *  monitor to show it, the shown one again for the whole capture; on a touch screen a tap goes to the next. Saved
 *  for the library when the user may change it. Beside the tile's button, not in it: buttons don't nest. */
function MonitorMap({ shot }: { shot: Shot }) {
  const qc = useQueryClient()
  const save = useEditable(shot.library_id)
  const coarse = useMediaQuery('(pointer: coarse)')
  const n = shot.monitors.length
  const all = shot.monitor >= n
  const show = (i: number) => showMonitor(qc, shot, i, save)
  const which = `${all ? 'All' : `Monitor ${shot.monitor + 1}`} of ${n}`
  const frame = (
    <span className="relative block" style={{ width: 44, height: Math.max(8, 44 / shot.aspect) }}>
      {shot.monitors.map(([x, y, w, h], i) => {
        const look = cn('absolute rounded-[1px] border border-white/80 p-0', all || i === shot.monitor ? 'bg-white' : 'bg-white/10')
        const style = { left: `${x / 100}%`, top: `${y / 100}%`, width: `calc(${w / 100}% - 1px)`, height: `calc(${h / 100}% - 1px)` }
        // Keyed by x: monitors sit side by side, so no two start at the same x.
        return coarse ? (
          <span key={x} className={look} style={style} />
        ) : (
          <button
            key={x}
            type="button"
            className={cn(look, 'cursor-pointer hover:bg-white/60')}
            style={style}
            aria-label={i === shot.monitor ? `Show all ${n} monitors` : `Show monitor ${i + 1} of ${n}`}
            onClick={() => show(i === shot.monitor ? n : i)}
          />
        )
      })}
    </span>
  )
  const box = cn('absolute right-1.5 bottom-1.5 z-2 rounded-sm bg-[rgba(0,0,0,0.55)]', coarse ? 'p-2' : 'p-1')
  return coarse ? (
    <button
      type="button"
      className={cn(box, 'border-0')}
      title={`${which}: tap for the next`}
      aria-label={`${which} shown: show the next`}
      onClick={() => show((shot.monitor + 1) % (n + 1))}
    >
      {frame}
    </button>
  ) : (
    <span className={box} title={`${which}: click one to show it, the shown one for all`}>
      {frame}
    </span>
  )
}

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
  const text = shotLabelText(shot, shotLabel.use())
  const many = useManyLibraries()
  const src = safeHref(shot.thumb_url)
  const [loaded, setLoaded] = useState(false)
  const tall = shot.aspect < MIN_ASPECT
  const several = shot.monitors.length > 1
  const m = shot.monitors[shot.monitor] // the monitor shown, of several
  const when = shot.date_taken ? new Date(shot.date_taken) : null
  // The label's room: the tile less its margins, and less the "↓ 4×" badge or the mini-map in the other corner.
  const room = width - (tall ? 64 : several ? 72 : 12)
  const tile = (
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
      onPointerEnter={(e) => {
        e.currentTarget.title = shotTitle(shot, many)
      }}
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
          // One monitor of several: the thumbnail scaled so that monitor fills the tile, the rest outside it.
          style={
            m && {
              width: `${1e6 / m[2]}%`,
              height: `${1e6 / m[3]}%`,
              left: `${(-m[0] / m[2]) * 100}%`,
              top: `${(-m[1] / m[3]) * 100}%`,
            }
          }
          className={cn(
            '[transition:opacity_0.25s_ease,transform_0.25s_var(--ease)]',
            m
              ? 'absolute max-w-none'
              : cn('size-full', shotAspect(shot) > WIDEST ? 'object-contain' : cn('object-cover', tall ? 'object-top' : 'object-center')),
            loaded ? 'opacity-100' : 'opacity-0',
            picked && pickedImg,
          )}
        />
      )}
      <TileCheck picked={picked} mode={mode} onPick={(e) => shotSelection.toggle(shot, order(), e.shiftKey)} />
      {text && room >= 40 && (
        <span className={tileText} style={{ maxWidth: room }}>
          {text}
        </span>
      )}
      {tall && (
        // A scrolling capture: the tile shows its top; the badge says there's more below.
        <span className="absolute right-1.5 bottom-1.5 z-1 inline-flex items-center rounded-full bg-[rgba(0,0,0,0.55)] px-1.5 text-3xs leading-normal text-white">
          <Icon name="arrowDown" size={10} />
          {Math.round(1 / shot.aspect / SCREEN)}×
        </span>
      )}
      {shot.video && (
        <span className={videoBadge}>
          <Icon name="play" size={10} />
          {fmtDuration(shot.duration_s)}
        </span>
      )}
    </button>
  )
  if (!several) return tile
  return (
    <div className="relative flex flex-none" style={{ width, height }}>
      {tile}
      <MonitorMap shot={shot} />
    </div>
  )
})

type Day = ReturnType<typeof groupByDay<Shot>>[number]

/** "Fri, Jul 31  Phone · Laptop    12 screenshots · 1 recording · 8.1 MB" (the libraries, when there are several),
 *  with select-all-of-the-day, like a photo day's header. */
function DayHeader({ day }: { day: Day }) {
  const { items, date } = day
  const label = date ? dayLabel(date) : 'Undated'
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
const renderHeader = (d: Day) => <DayHeader day={d} />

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
  const { ref, width, target, gap, sectionGap, headerGuess } = useStreamLayout(ROW_REM, zoom)
  const rule = useDayRule()

  // By the user's day, as the timeline groups photos (a 1:30 am screenshot belongs to the evening before).
  const days = useStableSections(
    useMemo(() => groupByDay(items, (s) => s.date_taken && userDay(s.date_taken, rule).toISOString()), [items, rule]),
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
            sections={days}
            width={width}
            target={target}
            gap={gap}
            sectionGap={sectionGap}
            headerGuess={headerGuess}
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
