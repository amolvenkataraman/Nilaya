// The Screenshots pages' types, queries and actions (/api/v3/photos/screenshots). Query keys start with
// ['photos', 'screenshots'], so the photo pages' "refresh everything in Photos" also refreshes these, but
// nothing here ever reads a photo endpoint: screenshots and photos never share a list.
import { type InfiniteData, infiniteQueryOptions, type QueryClient, queryOptions, useQuery } from '@tanstack/react-query'
import { get, plural, post, type Schemas, toast } from '@nilaya/sdk'
import { undoTrash } from '../trash'

export type Shot = Schemas['ScreenshotOut']
export type ShotDetail = Schemas['ScreenshotDetailOut']
export type ShotSummary = Schemas['ShotSummaryOut']
export type Candidate = Schemas['CandidateOut']
type ShotPage = Schemas['ShotPageOut']

/** The list's filters, by the endpoint's own names; the page's URL carries the same params ('' for off). */
export const SHOT_FILTERS = ['library', 'device', 'resolution', 'app', 'no_app', 'start', 'end', 'video', 'order'] as const
export type ShotFilters = Record<(typeof SHOT_FILTERS)[number] | 'q', string>

export const readShotFilters = (params: URLSearchParams) =>
  Object.fromEntries([...SHOT_FILTERS, 'q'].map((k) => [k, params.get(k) ?? ''])) as ShotFilters

const KEY = ['photos', 'screenshots'] as const
const PAGE = 120

/** Counts for the page and the Photos sidebar's entry. Fetched once per visit, not on every Photos page or tab
 *  focus: everything here that changes them (imports, moves, hiding, deleting, and photo ingest, which routes
 *  screenshots) invalidates ['photos', ...]. Not folded into a photo endpoint: those never mention screenshots. */
export const shotSummaryQuery = queryOptions({
  queryKey: [...KEY, 'summary'],
  queryFn: ({ signal }) => get<ShotSummary>('photos/screenshots/summary', undefined, signal),
  staleTime: Number.POSITIVE_INFINITY,
})

/** Whether the user has more than one screenshot library: only then do tiles, headers and the viewer name it. */
export const useManyLibraries = () => useQuery({ ...shotSummaryQuery, select: (s) => s.libraries.length > 1 }).data ?? false

/** Whether the user may change this library's screenshots (owner or editor): set apps, pick monitors. */
export const useEditable = (libraryId: number) =>
  useQuery({ ...shotSummaryQuery, select: (s) => !!s.libraries.find((l) => l.id === libraryId)?.editable }).data ?? false

/** A device filter's words: "phone" → "Phones". */
export const DEVICE_LABELS: Record<string, string> = {
  phone: 'Phones',
  tablet: 'Tablets',
  computer: 'Computers',
  monitors: 'Several monitors',
}

/** 1080, 2400 → "1080 × 2400". */
export const fmtResolution = (width: number | string, height: number | string) => `${width} × ${height}`

/** The aspect a screenshot's tile has: the monitor it shows, of a capture of several; else its own. */
export function shotAspect(s: Shot) {
  const m = s.monitors[s.monitor]
  return m ? (m[2] * s.aspect) / m[3] : s.aspect
}

export const shotsQuery = (f: ShotFilters) =>
  infiniteQueryOptions({
    queryKey: [...KEY, 'list', f],
    queryFn: ({ pageParam, signal }) => get<ShotPage>('photos/screenshots', { limit: PAGE, ...f, ...pageParam }, signal),
    initialPageParam: {} as { before?: string; before_id?: string },
    getNextPageParam: (last) => (last.next_before ? { before: last.next_before, before_id: last.next_before_id ?? undefined } : undefined),
  })

export const shotQuery = (id: string) =>
  queryOptions({
    queryKey: [...KEY, 'one', id],
    queryFn: ({ signal }) => get<ShotDetail>(`photos/screenshots/${encodeURIComponent(id)}`, undefined, signal),
    staleTime: 10 * 60_000,
  })

export const reviewQuery = queryOptions({
  queryKey: [...KEY, 'review'],
  queryFn: ({ signal }) => get<Candidate[]>('photos/screenshots/review', undefined, signal),
})

type Moved = { moved: string[]; failed: Record<string, string> }

/** Run an action on screenshots (or review-list photos), toast the outcome (with its undo) and refresh the pages. */
async function act<T>(qc: QueryClient, run: () => Promise<T>, done: (r: T) => string, undo?: { label: string; run: () => void }) {
  try {
    const r = await run()
    toast.show(done(r), { action: undo })
    await qc.invalidateQueries({ queryKey: ['photos'] }) // moves change photo pages too
    return r
  } catch (e) {
    toast.fail(e)
    return null
  }
}

const failures = (r: Moved) => (Object.keys(r.failed).length ? ` (${Object.values(r.failed)[0]})` : '')

export const hideShots = (qc: QueryClient, ids: string[], hidden: boolean) =>
  act(
    qc,
    () => post<{ changed: number }>('photos/screenshots/hide', { ids, hidden }),
    (r) => (hidden ? `${plural(r.changed, 'screenshot')} hidden. Show hidden items to see them.` : 'Visible again'),
  )

export const setShotApp = (qc: QueryClient, ids: string[], app: string) =>
  act(
    qc,
    () => post<{ changed: number; app: string }>('photos/screenshots/app', { ids, app }),
    (r) =>
      !r.changed
        ? 'Nothing changed (already set, or in a library you can only view)'
        : r.app
          ? `${plural(r.changed, 'screenshot')} now in ${r.app}`
          : `App taken off ${plural(r.changed, 'screenshot')}`,
  )

/** Show another monitor of a capture of several (`monitor`: its index, or monitors.length for all of it): at once
 *  in every list it's in, then saved when the user may change it (else it lasts until the list reloads). */
export async function showMonitor(qc: QueryClient, shot: Shot, monitor: number, save: boolean) {
  const put = (m: number) =>
    qc.setQueriesData<InfiniteData<ShotPage>>(
      { queryKey: [...KEY, 'list'] },
      (d) =>
        d && {
          ...d,
          pages: d.pages.map((p) => ({ ...p, items: p.items.map((s) => (s.id === shot.id ? { ...s, monitor: m } : s)) })),
        },
    )
  put(monitor)
  if (!save) return
  try {
    await post(`photos/screenshots/${encodeURIComponent(shot.id)}/monitor`, { monitor })
  } catch (e) {
    put(shot.monitor)
    toast.fail(e)
  }
}

export const deleteShots = (qc: QueryClient, ids: string[]) =>
  act(
    qc,
    () => post<{ deleted: number }>('photos/screenshots/delete', { ids }),
    (r) => `Moved ${plural(r.deleted, 'screenshot')} to Trash`,
    undoTrash(qc, ids),
  )

export const moveToPhotos = (qc: QueryClient, ids: string[]) =>
  act(
    qc,
    () => post<Moved>('photos/screenshots/move-to-photos', { ids }),
    (r) => `${plural(r.moved.length, 'item')} moved to Photos${failures(r)}`,
  )

export const moveToScreenshots = (qc: QueryClient, ids: string[]) =>
  act(
    qc,
    () => post<Moved>('photos/screenshots/review/move', { ids }),
    (r) => `${plural(r.moved.length, 'photo')} moved to Screenshots${failures(r)}`,
  )

export const keepAsPhotos = (qc: QueryClient, ids: string[]) =>
  act(
    qc,
    () => post<{ kept: number }>('photos/screenshots/review/keep', { ids }),
    (r) => `${plural(r.kept, 'photo')} kept as photos`,
  )
