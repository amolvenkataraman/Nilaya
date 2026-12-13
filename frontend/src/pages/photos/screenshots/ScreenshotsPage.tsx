// Photos › Screenshots (/photos/screenshots): every screenshot and screen recording from the user's screenshot
// libraries, newest first, in month sections, laid out like the timeline. Search, Filters (library, app, dates,
// recordings, order), Select and the thumbnail size are in the top bar (ShotsToolbar) and live in the URL, which
// this page reads; S toggles select mode, Esc leaves it. ?photo=<id> opens the viewer, as on the photo pages.
// New screenshots come in with the sidebar's "Ingest new photos", and photos that may be screenshots are reviewed
// from the sidebar too, so this page has no buttons of its own. Nothing here is ever a photo.
import { useInfiniteQuery, useQuery } from '@tanstack/react-query'
import { useMemo } from 'react'
import { Link, useSearchParams } from 'react-router'
import { Icon } from '../../../components/Icon'
import { layerOpen } from '../../../components/layers'
import { buttonClass, EmptyState, PageHead, pageClass, usePageHotkey } from '../../../components/ui'
import { useMe } from '../../../lib/queries'
import { fmtDate, parseDayKey } from '../../../lib/dates'
import { fmtBytes, plural } from '../../../lib/format'
import type { Zoom } from '../PhotoStream'
import { SearchBox } from '../Search'
import { usePhotoParam } from '../usePhotoParam'
import { readShotFilters, SHOT_FILTERS, type ShotFilters, type ShotSummary, shotSummaryQuery, shotsQuery } from './api'
import { ShotGrid } from './ShotGrid'
import { shotSelection } from './ShotsBar'
import { shotSearch } from './ShotsToolbar'
import { ShotViewer } from './ShotViewer'

const day = (key: string) => fmtDate(parseDayKey(key), { month: 'short', day: 'numeric', year: 'numeric' })

/** "Work laptop · Chrome · “login” · Mar 1, 2025 – Apr 9, 2025 · recordings only · oldest first". */
function describe(f: ShotFilters, s: ShotSummary | undefined): string {
  const range =
    f.start && f.end ? `${day(f.start)} – ${day(f.end)}` : f.start ? `since ${day(f.start)}` : f.end ? `until ${day(f.end)}` : ''
  const library = f.library && (s?.libraries.find((l) => String(l.id) === f.library)?.name ?? 'One library')
  return [library, f.app, f.q && `“${f.q}”`, range, f.video === 'true' && 'recordings only', f.order === 'oldest' && 'oldest first']
    .filter(Boolean)
    .join(' · ')
}

/** "312 screenshots · 4 recordings · Jan 2023 – Dec 2026 · 2 libraries · 210 MB", like the timeline's line. */
function summaryLine(s: ShotSummary): string {
  const month = (d: string) => fmtDate(new Date(d), { month: 'short', year: 'numeric' })
  return [
    plural(s.count - s.videos, 'screenshot'),
    s.videos ? plural(s.videos, 'recording') : '',
    s.first && s.last ? `${month(s.first)} – ${month(s.last)}` : '',
    s.libraries.length > 1 ? plural(s.libraries.length, 'library', 'libraries') : '',
    s.size_kb ? fmtBytes(s.size_kb) : '',
  ]
    .filter(Boolean)
    .join(' · ')
}

export function ScreenshotsPage({ zoom }: { zoom: Zoom }) {
  const [params] = useSearchParams()
  const key = params.toString()
  // biome-ignore lint/correctness/useExhaustiveDependencies: the params' text is the identity
  const f = useMemo(() => readShotFilters(params), [key])
  const s = useQuery(shotSummaryQuery).data
  const none = s?.libraries.length === 0
  const staff = !!useMe().data?.is_staff
  const list = useInfiniteQuery({ ...shotsQuery(f), enabled: !none })
  const items = useMemo(() => list.data?.pages.flatMap((p) => p.items) ?? [], [list.data])
  const viewer = usePhotoParam()

  const plain = (e: KeyboardEvent) => !e.ctrlKey && !e.metaKey && !e.altKey && !layerOpen(['dialog', 'viewer', 'menu', 'drawer'])
  usePageHotkey(
    (e) => e.key === 's' && plain(e),
    () => shotSelection.setMode(!shotSelection.get().mode),
  )
  usePageHotkey(
    (e) => e.key === 'Escape' && shotSelection.get().mode && plain(e),
    () => shotSelection.setMode(false),
  )

  const filtered = !!f.q || SHOT_FILTERS.some((k) => f[k])
  const loadMore = () => {
    if (list.hasNextPage && !list.isFetchingNextPage) list.fetchNextPage()
  }
  return (
    <div className={pageClass(true)}>
      <SearchBox inline scope={shotSearch} />
      <PageHead title="Screenshots" sub={filtered ? describe(f, s) : s && s.count > 0 && summaryLine(s)}>
        {filtered && (
          <Link to="/photos/screenshots" className={buttonClass({ size: 'sm' })}>
            <Icon name="x" size={14} />
            Clear filter
          </Link>
        )}
      </PageHead>
      {none ? (
        <EmptyState
          icon="smartphone"
          className="mt-12"
          action={
            <Link to="/photos/libraries" className={buttonClass({ size: 'sm' })}>
              <Icon name="folder" size={14} />
              {staff ? 'Add a screenshot library' : 'Libraries'}
            </Link>
          }
        >
          <p className="mb-1 text-md text-fg">No screenshot library yet</p>
          Screenshots get a library of their own, kept apart from your photos.{' '}
          {staff ? 'Add one in Libraries' : "The server's admin can add one in Libraries"}, then choose which photo libraries send their
          screenshots there.
        </EmptyState>
      ) : (
        <ShotGrid
          list={list}
          items={items}
          zoom={zoom}
          onOpen={viewer.open}
          empty={
            filtered
              ? 'No screenshots match these filters.'
              : 'No screenshots yet. Once some arrive in a library’s Ingest folder, use Ingest new photos in the sidebar to bring them in.'
          }
        />
      )}
      {viewer.current && (
        <ShotViewer
          id={viewer.current}
          items={items}
          onGo={viewer.go}
          onClose={viewer.close}
          onNeedMore={list.hasNextPage ? loadMore : undefined}
        />
      )}
    </div>
  )
}
