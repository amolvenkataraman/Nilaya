// The Photos sidebar: views, explore, albums, places, libraries (with their visibility), hidden mode and the
// tools section.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { useLocation, useSearchParams } from 'react-router'
import { cn, placeText, usePref } from '@nilaya/sdk'
import { Icon, SIDE_SECTION, SIDE_TITLE, SideItem, SideSection } from '@nilaya/sdk/ui'
import { startIngest, useAlbums, useHiddenMode, useLibraries, useLibraryVisibility, useToggleHidden } from './actions'
import { usePhotoSummary } from './queries'
import { shotSummaryQuery } from './screenshots/api'
import { isPlainTimeline } from './timelineState'
import { useTrash } from './trash'

// ---------------------------------------------------------------- sidebar
/** A sidebar row that isn't a link (the libraries, the hidden-mode switch): SideItem's look. */
const sideRow = 'flex h-8 w-full min-w-0 items-center rounded-sm px-2 text-sm text-fg'
const check = 'm-0 size-3.5 flex-none accent-accent'

export function Sidebar() {
  const location = useLocation()
  const [params] = useSearchParams()
  const s = usePhotoSummary().data
  const shots = useQuery(shotSummaryQuery).data
  const qc = useQueryClient()
  const albums = useAlbums().data
  const libs = useLibraries().data
  const hidden = useHiddenMode().data
  const trash = useTrash()
  const toggleHidden = useToggleHidden()
  const { toggle, only } = useLibraryVisibility()
  // Local echo so the controlled checkbox flips in the same event (the query cache notifies a tick later).
  const [echo, setEcho] = useState<Record<number, boolean>>({})
  // biome-ignore lint/correctness/useExhaustiveDependencies: a new list from the server replaces the echo
  useEffect(() => setEcho({}), [libs])
  const [hiddenEcho, setHiddenEcho] = useState<boolean | null>(null)
  // biome-ignore lint/correctness/useExhaustiveDependencies: the server's answer replaces the echo
  useEffect(() => setHiddenEcho(null), [hidden?.show])
  const onTimeline = location.pathname === '/photos' || location.pathname === '/photos/'
  const kind = params.get('kind')
  const city = params.get('city')
  const country = params.get('country')
  const plain = onTimeline && isPlainTimeline(params)
  // One Ingest for every library the user owns or edits, screenshot libraries included (they aren't in libs).
  const canIngest = !!libs?.some((l) => l.role === 'owner' || l.role === 'editor') || (shots?.libraries.length ?? 0) > 0
  const at = (p: string) => location.pathname === `/photos/${p}`
  return (
    <>
      <SideSection>
        <SideItem
          icon="photo"
          label="Timeline"
          to="/photos"
          active={plain}
          count={s ? (s.photos + s.videos).toLocaleString() : undefined}
        />
        <SideItem
          icon="video"
          label="Videos"
          to="/photos?kind=videos"
          active={onTimeline && kind === 'videos'}
          count={s?.videos.toLocaleString()}
        />
        <SideItem icon="heart" label="Favourites" to="/photos?favourites=1" active={onTimeline && !!params.get('favourites')} />
        <SideItem
          icon="album"
          label="Albums"
          to="/photos/albums"
          active={location.pathname.startsWith('/photos/albums')}
          count={albums?.length}
        />
        {/* Screenshots: their own pages and counts (never in the timeline's), shown once there's a library or a review. */}
        {shots && (shots.libraries.length > 0 || shots.review > 0) && (
          <SideItem
            icon="smartphone"
            label="Screenshots"
            to="/photos/screenshots"
            active={location.pathname === '/photos/screenshots' || location.pathname === '/photos/screenshots/'}
            count={shots.count.toLocaleString()}
          />
        )}
        {/* Photos that may be screenshots: a to-do, listed only while there are some (or while it's open). */}
        {shots && (shots.review > 0 || at('screenshots/review')) && (
          <SideItem
            icon="eye"
            label="Might be screenshots"
            to="/photos/screenshots/review"
            active={at('screenshots/review')}
            count={shots.review}
          />
        )}
      </SideSection>
      <SideSection title="Explore">
        <SideItem
          icon="search"
          label="Browse"
          to="/photos/browse"
          active={at('browse') || location.pathname.startsWith('/photos/people')}
        />
        <SideItem icon="map" label="Map" to="/photos/map" active={at('map')} />
        <SideItem icon="trophy" label="Superlatives" to="/photos/superlatives" active={at('superlatives')} />
        <SideItem icon="chart" label="Stats" to="/photos/stats" active={at('stats')} />
        <SideItem icon="layers" label="Storage" to="/photos/storage" active={at('storage')} />
      </SideSection>
      {albums && albums.length > 0 && (
        <SideSection title="Albums">
          {albums.slice(0, 8).map((a) => (
            <SideItem
              key={a.id}
              icon="layers"
              label={a.name}
              to={`/photos/albums/${a.id}`}
              active={location.pathname === `/photos/albums/${a.id}`}
              count={a.count}
            />
          ))}
        </SideSection>
      )}
      {s && (s.countries.length > 0 || s.cities.length > 0) && (
        <SideSection title="Places">
          {s.countries.map((c) => (
            <SideItem
              key={`n${c.name}`}
              icon="map"
              label={c.name}
              to={`/photos?country=${encodeURIComponent(c.name)}`}
              active={onTimeline && country === c.name}
              count={c.count.toLocaleString()}
            />
          ))}
          {s.cities.slice(0, 6).map((c) => (
            <SideItem
              key={`c${c.name}`}
              icon="pin"
              label={placeText(c.name)}
              to={`/photos?city=${encodeURIComponent(c.name)}`}
              active={onTimeline && city === c.name}
              count={c.count.toLocaleString()}
            />
          ))}
        </SideSection>
      )}
      {libs && libs.length > 0 && (
        <SideSection title="Libraries">
          {libs.map((l) => (
            <div
              key={l.id}
              className={cn(sideRow, 'group/lib gap-1.5')}
              title={`${l.name} (${l.role})${l.visible ? '' : ': hidden from the timeline and stats'}`}
            >
              <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2">
                <input
                  type="checkbox"
                  className={check}
                  checked={echo[l.id] ?? l.visible}
                  onChange={(e) => {
                    setEcho((x) => ({ ...x, [l.id]: e.target.checked }))
                    toggle(l.id, e.target.checked)
                  }}
                  aria-label={`Show ${l.name} in the timeline`}
                />
                <span
                  className={cn(
                    'min-w-0 flex-1 truncate',
                    !l.visible && 'text-muted line-through decoration-[color-mix(in_srgb,var(--app-muted)_50%,transparent)]',
                  )}
                >
                  {l.name}
                </span>
              </label>
              {libs.length > 1 && (
                <button
                  type="button"
                  className="hidden rounded-xs border-0 bg-transparent px-1 text-xs text-accent group-focus-within/lib:inline-block group-hover/lib:inline-block hover:bg-accent-soft touch:inline-block"
                  onClick={() => only.mutate(l.id)}
                  disabled={only.isPending}
                  aria-label={`Show only ${l.name}`}
                  title="Show only this library"
                >
                  Only
                </button>
              )}
              <span className="text-xs text-muted tabular-nums group-focus-within/lib:hidden group-hover/lib:hidden touch:hidden">
                {l.count.toLocaleString()}
              </span>
            </div>
          ))}
        </SideSection>
      )}
      <SideSection title="More">
        {canIngest && <SideItem icon="refresh" label="Ingest new photos" onClick={() => startIngest(qc)} />}
        <SideItem icon="folder" label="Manage libraries" to="/photos/libraries" active={at('libraries')} />
        {/* Only while there's something in it (or while it's open). */}
        {trash && (trash.count > 0 || at('trash')) && (
          <SideItem icon="trash" label="Trash" to="/photos/trash" active={at('trash')} count={trash.count.toLocaleString()} />
        )}
        <label
          className={cn(sideRow, 'cursor-pointer gap-2.5 hover:bg-hover [&>svg]:flex-none [&>svg]:text-muted')}
          title="Shift+H. Only your own hidden photos; turns itself off after 30 minutes."
        >
          <Icon name="ban" size={16} />
          <span className="min-w-0 flex-1 truncate">Show hidden photos</span>
          <input
            type="checkbox"
            role="switch"
            className={check}
            checked={hiddenEcho ?? !!hidden?.show}
            aria-checked={hiddenEcho ?? !!hidden?.show}
            disabled={!hidden || toggleHidden.isPending}
            onChange={(e) => {
              setHiddenEcho(e.target.checked)
              toggleHidden.mutate(e.target.checked, { onError: () => setHiddenEcho(null) })
            }}
          />
        </label>
      </SideSection>
      <Tools open={at('geoguessr') || at('locate')} />
    </>
  )
}

/** Rarely used tools, folded away at the bottom of the sidebar (open state remembered). */
function Tools({ open }: { open: boolean }) {
  const location = useLocation()
  const [shown, setShown] = usePref<boolean>('app.photos.tools', false)
  const at = (p: string) => location.pathname === `/photos/${p}`
  return (
    <details className={cn(SIDE_SECTION, 'group/tools')} open={shown || open} onToggle={(e) => setShown(e.currentTarget.open)}>
      <summary className={cn(SIDE_TITLE, 'cursor-pointer list-none rounded-sm hover:text-fg [&::-webkit-details-marker]:hidden')}>
        <span className="flex-1">Tools</span>
        <Icon name="chevronDown" size={12} className="-rotate-90 transition-transform duration-150 ease-out group-open/tools:rotate-0" />
      </summary>
      <SideItem icon="globe" label="Geoguessr" to="/photos/geoguessr" active={at('geoguessr')} />
      <SideItem icon="pin" label="Add missing locations" to="/photos/locate" active={at('locate')} />
    </details>
  )
}
