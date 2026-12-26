// The Photos timeline: the summary line, the photo stream under the URL's filters (parseTimelineState), the
// scrubber and "On this day".
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router'
import { cn, fmtBytes, fmtDate, fmtTime, isSameDay, parseDayKey, type Photo, safeHref, useDayRule } from '@nilaya/sdk'
import { buttonClass, Icon, pageClass, PageHead } from '@nilaya/sdk/ui'
import { Scrubber } from './Filters'
import { PhotoStream, type Zoom } from './PhotoStream'
import { onThisDayQuery, usePhotoSummary } from './queries'
import { SearchBox, SearchResults } from './Search'
import { parseTimelineState } from './timelineState'
import { usePhotoParam } from './usePhotoParam'
import { Viewer } from './Viewer'
import { takenDate } from './taken'

// ---------------------------------------------------------------- timeline
function Summary() {
  const s = usePhotoSummary().data
  if (!s) return <span className="inline-block h-3 w-64 animate-[sk_1.3s_ease-in-out_infinite] rounded-xs bg-surface-2" />
  const n = (x: number) => x.toLocaleString()
  const range =
    s.first && s.last
      ? `${fmtDate(takenDate(s.first), { month: 'short', year: 'numeric' })} – ${fmtDate(takenDate(s.last), { month: 'short', year: 'numeric' })}`
      : ''
  return (
    <>
      {[
        `${n(s.photos)} photos`,
        s.videos ? `${n(s.videos)} videos` : '',
        range,
        s.countries.length ? `${s.countries.length} ${s.countries.length === 1 ? 'country' : 'countries'}` : '',
        s.cities.length ? `${s.cities.length}${s.cities.length >= 8 ? '+' : ''} cities` : '',
        s.size_kb ? fmtBytes(s.size_kb) : '',
      ]
        .filter(Boolean)
        .join(' · ')}
    </>
  )
}

/** "Mon, Nov 3, 2026, 10:00 AM – 12:30 PM" (or across days). */
function fmtRange(a: Date | null, b: Date | null): string {
  const day = (d: Date) => fmtDate(d, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })
  if (a && b) return isSameDay(a, b) ? `${day(a)}, ${fmtTime(a)} – ${fmtTime(b)}` : `${day(a)}, ${fmtTime(a)} – ${day(b)}, ${fmtTime(b)}`
  if (a) return `Since ${day(a)}, ${fmtTime(a)}`
  if (b) return `Before ${day(b)}, ${fmtTime(b)}`
  return ''
}

export function TimelinePage({ zoom }: { zoom: Zoom }) {
  const [params] = useSearchParams()
  if (params.get('q')?.trim()) return <SearchResults zoom={zoom} />
  return <Timeline zoom={zoom} params={params} />
}

export function Timeline({ zoom, params }: { zoom: Zoom; params: URLSearchParams }) {
  const t = parseTimelineState(params, useDayRule())
  const { videos, favourites, oldest, after, before, eventTitle, fromKey, day } = t
  const place = [favourites && 'Favourites', t.place].filter(Boolean).join(' · ')
  const ranged = !!(after || before)
  const fromLabel = fromKey ? `From ${fmtDate(parseDayKey(fromKey), { month: 'short', day: 'numeric', year: 'numeric' })}` : ''
  const title = ranged
    ? `Photos from ${eventTitle || fmtRange(after, before)}`
    : place ||
      (videos
        ? 'Videos'
        : oldest && !day && !fromKey
          ? 'Oldest first'
          : day
            ? fmtDate(day, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' })
            : fromLabel || 'Timeline')
  const sub = ranged ? (
    eventTitle ? (
      fmtRange(after, before)
    ) : (
      'Photos taken in this time range'
    )
  ) : place ? (
    <>
      {t.place || videos ? 'Filtered photos' : 'The photos and videos you gave a heart'}
      {fromLabel ? ` · ${fromLabel.toLowerCase()}` : ''}
      {oldest ? ' · oldest first' : ''}
    </>
  ) : videos ? (
    `All your videos, ${oldest ? 'oldest' : 'newest'} first`
  ) : oldest && !day && !fromKey ? (
    'Your whole library from the first photo on'
  ) : day ? (
    fromKey ? (
      `${fromLabel} to this day`
    ) : (
      'This day and earlier'
    )
  ) : fromKey ? (
    'This day and later'
  ) : (
    <Summary />
  )
  const filtered = !!(place || videos || day || ranged || fromKey || oldest)
  const scrubber = !place && !ranged && !fromKey && !oldest && !videos
  return (
    // The month scrubber sits over the right edge: leave it room (it hides on narrow screens).
    <div className={cn(pageClass(true), 'has-[[data-scrubber]]:pr-14 max-[1000px]:has-[[data-scrubber]]:pr-4')}>
      <SearchBox inline />
      <PageHead title={title} sub={sub}>
        {filtered && (
          <Link to="/photos" className={buttonClass({ size: 'sm' })}>
            <Icon name="x" size={14} />
            {ranged ? 'Clear' : day && !place ? 'Back to latest' : 'Clear filter'}
          </Link>
        )}
      </PageHead>
      {!filtered && <OnThisDay />}
      {scrubber && <ScrubberFromSummary />}
      <PhotoStream
        dayInfo={!place && !videos}
        startBefore={t.startBefore}
        queryKey={['photos', 'timeline']}
        path="photos/timeline"
        params={t.filter}
        zoom={zoom}
        empty={
          ranged
            ? 'No photos were taken in this time range.'
            : place === 'Favourites'
              ? 'No favourites here yet. Open a photo and press the heart, or F.'
              : place
                ? `No photos match ${place}.`
                : videos
                  ? 'No videos yet.'
                  : filtered
                    ? 'No photos in this range.'
                    : 'No photos yet. Drag some onto this page, or use Ingest new photos in the sidebar for files already on the server.'
        }
      />
    </div>
  )
}

function ScrubberFromSummary() {
  const s = usePhotoSummary().data
  return <Scrubber first={s?.first ?? null} last={s?.last ?? null} />
}

function OnThisDay() {
  const q = useQuery(onThisDayQuery)
  const viewer = usePhotoParam()
  const groups = q.data ?? []
  if (!groups.length) return null
  const all: Photo[] = groups.flatMap((g) => g.items)
  const thisYear = new Date().getFullYear()
  return (
    <section className="mb-5" aria-label="On this day">
      <h2 className="mb-2 flex items-center gap-1.5 text-sm [&>svg]:text-accent">
        <Icon name="sparkle" size={15} />
        On this day
      </h2>
      <div className="flex snap-x snap-mandatory gap-2 overflow-x-auto pb-1">
        {groups.map((g) => {
          const cover = g.items[0]
          const src = safeHref(cover.thumb_url)
          const ago = thisYear - g.year
          return (
            <button
              key={g.year}
              type="button"
              className="group/otd relative aspect-[4/5] w-40 flex-none cursor-pointer snap-start overflow-hidden rounded-md border-0 bg-surface-2 p-0 text-left max-md:w-32"
              onClick={() => viewer.open(cover.id, 'otd')}
            >
              {src && (
                <img
                  src={src}
                  alt=""
                  loading="lazy"
                  decoding="async"
                  className="size-full object-cover transition-transform duration-300 ease-out group-hover/otd:scale-[1.03]"
                />
              )}
              <span className="absolute inset-x-0 bottom-0 grid bg-[linear-gradient(transparent,rgba(0,0,0,0.65))] px-2.5 pt-6 pb-2 text-xs text-white">
                <strong className="text-sm">{ago === 1 ? '1 year ago' : `${ago} years ago`}</strong>
                <span>
                  {g.year} · {g.items.length} {g.items.length === 1 ? 'item' : 'items'}
                </span>
              </span>
            </button>
          )
        })}
      </div>
      {viewer.source === 'otd' && viewer.current && <Viewer id={viewer.current} items={all} onGo={viewer.go} onClose={viewer.close} />}
    </section>
  )
}
