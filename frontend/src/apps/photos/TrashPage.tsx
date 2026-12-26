// Photos › Trash (/photos/trash): deleted photos and screenshots, in the photo grid by the day they were deleted,
// each saying how long it stays. Select some to restore them or delete them for good, or empty it all. The viewer
// (?photo=<id>) has the same two actions.
import { type UseInfiniteQueryResult, useInfiniteQuery, useQueryClient } from '@tanstack/react-query'
import { memo, useCallback, useEffect, useMemo, useState } from 'react'
import {
  cn,
  dayLabel,
  fmtBytes,
  fmtDate,
  fmtTime,
  groupByDay,
  layerOpen,
  type Photo,
  plural,
  useDayRule,
  useLatest,
  useLongPress,
  useNextPage,
  usePref,
  userDay,
} from '@nilaya/sdk'
import { Button, EmptyState, ErrorBox, Icon, pageClass, PageHead, usePageHotkey } from '@nilaya/sdk/ui'
import { DeleteForGoodDialog } from './DeleteDialog'
import { InfoPanel } from './InfoPanel'
import type { Box } from './justify'
import { JustifiedDays, useStableSections } from './JustifiedDays'
import { ROW_REM, StreamSkeleton, useStreamLayout, type Zoom } from './PhotoStream'
import { PhotoTile, tileText } from './PhotoTile'
import { photoDetailsQuery } from './queries'
import { label, SelectBar } from './SelectionBar'
import { takenDate } from './taken'
import { PickAll, TileCheck } from './TilePick'
import { daysLeft, deleteForGood, restoreFromTrash, type TrashItem, trashQuery, trashSelection, useTrash } from './trash'
import { usePhotoParam } from './usePhotoParam'
import { roundBtn } from './ViewerActions'
import { useViewerList, ViewerFrame, viewerDate } from './ViewerFrame'
import { dim } from './ViewerMedia'

/** A tall scrolling screenshot shows a part, as on the Screenshots page. */
const shown = (p: { aspect: number }) => Math.max(p.aspect, 1 / 3)
const what = (p: TrashItem) => (p.kind === 'screenshot' ? 'Screenshot' : p.video ? 'Video' : 'Photo')

/** What's asked about, waiting for DELETE to be typed: some, or everything (null). */
type Asked = { ids: string[] | null; count: number; after?: () => void }

const Tile = memo(function Tile({
  photo,
  box,
  left,
  onOpen,
  order,
}: {
  photo: TrashItem
  box: Box
  left: string
  onOpen: (id: string) => void
  order: () => TrashItem[]
}) {
  const mode = trashSelection.useSelect((s) => s.mode)
  const picked = trashSelection.useSelect((s) => s.picked.has(photo.id))
  const press = useLongPress(() => trashSelection.toggle(photo, order()))
  const taken = photo.date_taken ? ` from ${fmtDate(takenDate(photo.date_taken), { dateStyle: 'medium' })}` : ''
  return (
    <PhotoTile
      photo={photo}
      width={box.width}
      height={box.height}
      picked={picked}
      aria-label={`${what(photo)}${taken}${photo.caption ? `: ${photo.caption}` : ''}, ${left}`}
      title={[photo.caption, `${what(photo)}${taken}`].filter(Boolean).join('\n')}
      aria-pressed={mode ? picked : undefined}
      onClick={(e) => {
        if (press.consumed()) return
        if (mode || e.shiftKey || e.metaKey || e.ctrlKey) {
          e.preventDefault()
          trashSelection.toggle(photo, order(), e.shiftKey)
        } else onOpen(photo.id)
      }}
      {...press.handlers}
    >
      <TileCheck picked={picked} mode={mode} onPick={(e) => trashSelection.toggle(photo, order(), e.shiftKey)} />
      {box.width > 48 && <span className={tileText}>{box.width < 88 ? left.replace(' left', '') : left}</span>}
    </PhotoTile>
  )
})

type Day = ReturnType<typeof groupByDay<TrashItem>>[number]

/** "Deleted yesterday    12 photos · 1 video · 56.6 MB", with select-all-of-the-day. */
function DayHeader({ day }: { day: Day }) {
  const { items, date } = day
  const all = trashSelection.useSelect((s) => s.picked.size > 0 && items.every((p) => s.picked.has(p.id)))
  const rule = useDayRule()
  const title = `Deleted ${date ? dayLabel(date, userDay(new Date(), rule)).replace(/^(To|Yester)day$/, (d) => d.toLowerCase()) : ''}`
  const n = (kind: string) => items.filter((p) => what(p) === kind).length
  return (
    <h2 className="mb-2 flex items-center gap-2 pt-1 text-sm font-semibold tracking-[-0.005em]">
      <PickAll all={all} label={`Select everything ${title.toLowerCase()}`} onClick={() => trashSelection.setMany(items, !all)} />
      <span>{title}</span>
      <span className="ml-auto text-xs font-normal text-muted tabular-nums">
        {[
          ...['Photo', 'Video', 'Screenshot'].filter(n).map((k) => plural(n(k), k.toLowerCase())),
          fmtBytes(items.reduce((t, p) => t + (p.size_total_kb ?? 0), 0)),
        ].join(' · ')}
      </span>
    </h2>
  )
}
const renderHeader = (d: Day) => <DayHeader day={d} />

export function TrashPage({ zoom }: { zoom: Zoom }) {
  const qc = useQueryClient()
  const trash = useTrash()
  const keep = trash?.keep_days ?? 30
  const list = useInfiniteQuery(trashQuery)
  const items = useMemo(() => list.data?.pages.flatMap((p) => p.items) ?? [], [list.data])
  const viewer = usePhotoParam()
  const [asked, setAsked] = useState<Asked | null>(null)
  const [going, setGoing] = useState<{ gone: number; of: number } | null>(null) // while deleting for good

  const run = async ({ ids, count, after }: Asked) => {
    setGoing({ gone: 0, of: count })
    if (await deleteForGood(qc, ids, (gone) => setGoing({ gone, of: count }))) after?.()
    setGoing(null)
  }

  usePageHotkey(
    (e) => e.key === 'Escape' && trashSelection.get().mode && !layerOpen(['dialog', 'viewer', 'menu', 'drawer']),
    () => trashSelection.setMode(false),
  )
  useEffect(() => () => trashSelection.setMode(false), [])

  return (
    <div className={pageClass(true)}>
      <PageHead
        title="Trash"
        sub={
          trash &&
          `${trash.count ? `${plural(trash.count, 'item')} · ${fmtBytes(trash.size_kb)} · ` : ''}Deleted for good after ${plural(keep, 'day')}`
        }
      >
        {going ? (
          <span className="text-sm text-muted tabular-nums" role="status">
            Deleting… {going.gone.toLocaleString()} of {going.of.toLocaleString()}
          </span>
        ) : (
          !!trash?.count && (
            <Button size="sm" variant="danger" onClick={() => setAsked({ ids: null, count: trash.count })}>
              <Icon name="trash" size={14} />
              Empty trash
            </Button>
          )
        )}
      </PageHead>
      <TrashBar busy={!!going} onDelete={(ids) => setAsked({ ids, count: ids.length, after: () => trashSelection.setMode(false) })} />
      {list.isError && !list.data ? (
        <ErrorBox error={list.error} retry={() => list.refetch()} />
      ) : list.data && !items.length ? (
        <EmptyState icon="trash" className="mt-12">
          <p className="mb-1 text-md text-fg">Trash is empty</p>
          What you delete stays here for {plural(keep, 'day')}, so you can restore it.
        </EmptyState>
      ) : (
        <TrashGrid list={list} items={items} zoom={zoom} keep={keep} onOpen={viewer.open} />
      )}
      {viewer.current && (
        <TrashViewer
          id={viewer.current}
          items={items}
          keep={keep}
          onGo={viewer.go}
          onClose={viewer.close}
          onNeedMore={list.hasNextPage ? () => !list.isFetchingNextPage && list.fetchNextPage() : undefined}
          onDelete={(id, after) => setAsked({ ids: [id], count: 1, after })}
        />
      )}
      {asked && (
        <DeleteForGoodDialog
          title={
            asked.ids ? `Delete ${plural(asked.count, 'item')} for good?` : `Empty Trash? All ${plural(asked.count, 'item')} go for good`
          }
          onClose={() => setAsked(null)}
          onConfirm={() => run(asked)}
        />
      )}
    </div>
  )
}

function TrashBar({ busy, onDelete }: { busy: boolean; onDelete: (ids: string[]) => void }) {
  const qc = useQueryClient()
  const s = trashSelection.use()
  if (!s.mode) return null
  const picked = [...s.picked.values()]
  const ids = picked.map((p) => p.id)
  const sizes = picked.map((p) => ({ size_kb: p.size_total_kb })) // originals, RAW files and Live clips go too
  return (
    <SelectBar noun="items" picked={sizes} onCancel={() => trashSelection.setMode(false)} onDelete={() => !busy && onDelete(ids)}>
      <Button size="sm" onClick={() => restoreFromTrash(qc, ids).then((ok) => ok && trashSelection.setMode(false))}>
        <Icon name="refresh" size={14} />
        Restore
      </Button>
      <Button
        size="sm"
        variant="danger"
        disabled={busy}
        onClick={() => onDelete(ids)}
        aria-label="Delete for good"
        title="Delete for good (Del)"
      >
        <Icon name="trash" size={14} />
        <span className={label}>Delete for good</span>
      </Button>
      <Button variant="ghost" size="sm" onClick={trashSelection.clear}>
        Clear
      </Button>
    </SelectBar>
  )
}

function TrashGrid({
  list,
  items,
  zoom,
  keep,
  onOpen,
}: {
  list: UseInfiniteQueryResult<unknown>
  items: TrashItem[]
  zoom: Zoom
  keep: number
  onOpen: (id: string) => void
}) {
  const { ref, width, target, gap, sectionGap, headerGuess } = useStreamLayout(ROW_REM, zoom)
  const rule = useDayRule()
  const days = useStableSections(useMemo(() => groupByDay(items, (p) => userDay(p.trashed_at, rule).toISOString()), [items, rule]))
  const itemsRef = useLatest(items)
  const order = useCallback(() => itemsRef.current, [itemsRef])
  const openRef = useLatest(onOpen)
  const open = useCallback((id: string) => openRef.current(id), [openRef])
  const renderTile = useCallback(
    (p: TrashItem, b: Box) => <Tile key={p.id} photo={p} box={b} left={daysLeft(p.trashed_at, keep, rule)} onOpen={open} order={order} />,
    [open, order, keep, rule],
  )
  const end = useNextPage(list, items.length)
  return (
    <div ref={ref} className="min-h-[50vh]">
      {list.isPending ? (
        <StreamSkeleton width={width} target={target} gap={gap} label="Loading Trash" />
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
      {list.isFetchingNextPage && <StreamSkeleton width={width} target={target} gap={gap} rows={1} label="Loading Trash" />}
    </div>
  )
}

function TrashViewer({
  id,
  items,
  keep,
  onGo,
  onClose,
  onNeedMore,
  onDelete,
}: {
  id: string
  items: TrashItem[]
  keep: number
  onGo: (id: string) => void
  onClose: () => void
  onNeedMore?: () => void
  onDelete: (id: string, after: () => void) => void
}) {
  const qc = useQueryClient()
  const rule = useDayRule()
  // One opened by its link, past the loaded ones, comes without when it was deleted.
  const list: (Photo & { trashed_at?: string })[] = items
  const { item, prev, next, missing, position, leave } = useViewerList(id, list, photoDetailsQuery(id, true), { onGo, onClose, onNeedMore })
  const [info, setInfo] = usePref<boolean>('app.photos.info', false)
  const when = item?.date_taken ? takenDate(item.date_taken) : null
  return (
    <ViewerFrame
      item={item}
      prevId={prev?.id ?? null}
      nextItem={next}
      onGo={onGo}
      onClose={onClose}
      missing={missing}
      label="Trash viewer"
      title={
        <>
          {when && <span>{viewerDate(when)}</span>}
          <span className={cn('text-xs font-normal', dim)}>
            {[when && fmtTime(when), item?.trashed_at && `In Trash, ${daysLeft(item.trashed_at, keep, rule).toLowerCase()}`]
              .filter(Boolean)
              .join(' · ')}
          </span>
        </>
      }
      position={position}
      caption={item?.caption}
      actions={
        item && (
          <>
            <button
              type="button"
              className={roundBtn}
              onClick={() => restoreFromTrash(qc, [item.id]).then((ok) => ok && leave())}
              aria-label="Restore"
              title="Restore"
            >
              <Icon name="refresh" size={18} />
            </button>
            <button
              type="button"
              className={roundBtn}
              onClick={() => onDelete(item.id, leave)}
              aria-label="Delete for good"
              title="Delete for good"
            >
              <Icon name="trash" size={18} />
            </button>
          </>
        )
      }
      info={item && <InfoPanel photo={item} trashed onClose={() => setInfo(false)} />}
      infoOpen={info}
      onToggleInfo={() => setInfo((v) => !v)}
    />
  )
}
