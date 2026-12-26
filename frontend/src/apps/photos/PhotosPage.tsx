// The Photos app: top bar (search, filters, select, tile label, thumbnail size), the routes, and uploading files
// dragged onto it (UploadDrop). The sidebar
// (PhotosSidebar), the timeline (Timeline) and the other screens are their own files; the rarely opened ones
// load on demand.
import { lazy, Suspense } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router'
import { usePref } from '@nilaya/sdk'
import { AppPage, Icon, useHotkey } from '@nilaya/sdk/ui'
import { useHiddenMode, useToggleHidden } from './actions'
import { AlbumPage } from './AlbumPage'
import { AlbumsPage } from './AlbumsPage'
import { DayPage } from './DayPage'
import { FiltersButton } from './Filters'
import type { Zoom } from './PhotoStream'
import { SearchBox } from './Search'
import { SuperlativesPage } from './Superlatives'
import { PEOPLE } from './people'
import { tileLabel } from './tileLabel'
import { LabelMenu, SelectToggle, ZoomSwitch } from './ToolbarControls'
import { Sidebar } from './PhotosSidebar'
import { TimelinePage } from './Timeline'
import { trashSelection } from './trash'
import { UploadDrop } from './UploadDrop'

// Rarely opened screens load on demand, so the timeline doesn't pull in Leaflet (map, games) or the stats pages.
const PhotoMapPage = lazy(() => import('./PhotoMap').then((m) => ({ default: m.PhotoMapPage })))
const GeoguessrPage = lazy(() => import('./Geoguessr').then((m) => ({ default: m.GeoguessrPage })))
const LocatePage = lazy(() => import('./LocatePage').then((m) => ({ default: m.LocatePage })))
const BrowsePage = lazy(() => import('./BrowsePage').then((m) => ({ default: m.BrowsePage })))
const StatsPage = lazy(() => import('./StatsPage').then((m) => ({ default: m.StatsPage })))
const StoragePage = lazy(() => import('./StoragePage').then((m) => ({ default: m.StoragePage })))
const LibrariesPage = lazy(() => import('./LibrariesPage').then((m) => ({ default: m.LibrariesPage })))
const TrashPage = lazy(() => import('./TrashPage').then((m) => ({ default: m.TrashPage })))
const ScreenshotsPage = lazy(() => import('./screenshots/ScreenshotsPage').then((m) => ({ default: m.ScreenshotsPage })))
const ReviewPage = lazy(() => import('./screenshots/ReviewPage').then((m) => ({ default: m.ReviewPage })))
const ShotsTopbar = lazy(() => import('./screenshots/ShotsToolbar').then((m) => ({ default: m.ShotsTopbar })))
const PersonPage = lazy(() => import('./PersonPage').then((m) => ({ default: m.PersonPage })))

/** Screens without a photo grid (no zoom, filters, select or label controls). */
const NO_GRID = /\/(map|stats|storage|browse|superlatives|geoguessr|locate|libraries)\/?$/
/** The Screenshots page: the same controls in the same places, acting on screenshots (search, filters, select). */
const SCREENSHOTS = /^\/photos\/screenshots\/?$/
/** Its review list: a grid of cards with its own buttons, so no controls. */
const SHOTS_REVIEW = /^\/photos\/screenshots\/review\/?$/

/** Trash: a grid with its own selection; no filters or labels (its tiles say how long they stay). */
const TRASH = /^\/photos\/trash\/?$/

export default function PhotosPage() {
  const [storedZoom, setZoom] = usePref<string>('app.photos.zoom', 'm')
  const zoom: Zoom = storedZoom === 's' || storedZoom === 'l' ? storedZoom : 'm'
  const location = useLocation()
  const albumPage = /\/albums\/[^/]+/.test(location.pathname)
  const showZoom = (!/\/albums\/?$/.test(location.pathname) || albumPage) && !NO_GRID.test(location.pathname)
  const hidden = useHiddenMode().data?.show ?? false
  const toggleHidden = useToggleHidden()
  // Shift+H: show/hide hidden photos (as on the classic pages).
  useHotkey(
    (e) => e.key === 'H' && e.shiftKey && !e.ctrlKey && !e.metaKey && !e.altKey && !e.repeat,
    (e) => {
      e.preventDefault()
      if (!toggleHidden.isPending) toggleHidden.mutate(!hidden)
    },
  )
  return (
    <AppPage
      pageTitle="Photos"
      toolbar={
        SCREENSHOTS.test(location.pathname) ? (
          <Suspense fallback={null}>
            <ShotsTopbar zoom={zoom} setZoom={setZoom} />
          </Suspense>
        ) : SHOTS_REVIEW.test(location.pathname) ? null : TRASH.test(location.pathname) ? (
          <>
            <SearchBox />
            <SelectToggle selection={trashSelection} noun="items" />
            <ZoomSwitch zoom={zoom} setZoom={setZoom} />
          </>
        ) : (
          <>
            <SearchBox />
            {showZoom && (
              <>
                <FiltersButton />
                <SelectToggle />
                <LabelMenu pref={tileLabel} />
                <ZoomSwitch zoom={zoom} setZoom={setZoom} />
              </>
            )}
          </>
        )
      }
      sidebar={<Sidebar />}
    >
      {hidden && (
        <div
          className="fixed bottom-18 left-1/2 z-30 inline-flex -translate-x-1/2 items-center gap-2 rounded-full bg-fg py-1.25 pr-1.5 pl-3 text-xs font-medium text-bg shadow-pop"
          role="status"
        >
          <Icon name="ban" size={14} />
          <span>Showing hidden photos</span>
          <button
            type="button"
            className="rounded-full border-0 bg-[color-mix(in_srgb,var(--app-bg)_18%,transparent)] px-2.5 py-0.75 text-xs font-semibold hover:bg-[color-mix(in_srgb,var(--app-bg)_30%,transparent)]"
            onClick={() => toggleHidden.mutate(false)}
            disabled={toggleHidden.isPending}
          >
            Turn off
          </button>
        </div>
      )}
      <UploadDrop />
      <Suspense fallback={<div aria-busy="true" />}>
        <Routes>
          <Route index element={<TimelinePage zoom={zoom} />} />
          <Route path="albums" element={<AlbumsPage />} />
          <Route path="albums/:id" element={<AlbumPage zoom={zoom} />} />
          <Route path="day/:date" element={<DayPage zoom={zoom} />} />
          <Route path="superlatives" element={<SuperlativesPage />} />
          <Route path="stats" element={<StatsPage />} />
          <Route path="storage" element={<StoragePage />} />
          <Route path="libraries" element={<LibrariesPage />} />
          <Route path="trash" element={<TrashPage zoom={zoom} />} />
          <Route path="browse" element={<BrowsePage />} />
          <Route path="map" element={<PhotoMapPage />} />
          <Route path="geoguessr" element={<GeoguessrPage />} />
          <Route path="locate" element={<LocatePage />} />
          <Route path="screenshots" element={<ScreenshotsPage zoom={zoom} />} />
          <Route path="screenshots/review" element={<ReviewPage />} />
          <Route path="people" element={<Navigate to={PEOPLE} replace />} />
          <Route path="people/:id" element={<PersonPage zoom={zoom} />} />
          <Route path="*" element={<TimelinePage zoom={zoom} />} />
        </Routes>
      </Suspense>
    </AppPage>
  )
}
