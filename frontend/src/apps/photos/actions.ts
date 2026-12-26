// Photos: shared queries and write actions (albums, libraries/Sources, hidden mode, ingest, originals, hiding,
// downloading and copying links: the action bar and the viewer use the same ones).
import { useMutation, useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { photoAlbumsQuery, photoHiddenModeQuery, photoLibrariesQuery } from './photoQueries'
import { type Album, api, ApiError, type Library, patch, type Photo, post, toast } from '@nilaya/sdk'

export type HiddenMode = { show: boolean; minutes: number }
export type AlbumMember = { id: number; username: string; name: string; role: 'editor' | 'viewer' }

export const useAlbums = () => useQuery(photoAlbumsQuery<Album[]>())
export const useLibraries = () => useQuery(photoLibrariesQuery<Library[]>())
export const useHiddenMode = () => useQuery(photoHiddenModeQuery<HiddenMode>())

/** Your role in the photo's library (undefined for one from a shared album only). */
export const useRole = (photo: Photo) => useLibraries().data?.find((l) => l.id === photo.library_id)?.role
export const useCanEdit = (photo: Photo) => ['owner', 'editor'].includes(useRole(photo) ?? '')

// Keys whose data depends on which libraries are visible / whether hidden photos show, or that an ingest changes
// (screenshots: photo ingest routes them to their own library; Trash: adding a photo again restores it).
const LISTING = new Set([
  'timeline',
  'summary',
  'stats',
  'storage',
  'browse',
  'superlatives',
  'days',
  'on-this-day',
  'libraries',
  'counts',
  'screenshots',
  'trash',
])
/** Refetch everything that lists the library (timeline, totals, stats…), not albums or single photos. */
export function refreshListings(qc: QueryClient) {
  return qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === 'photos' && LISTING.has(String(q.queryKey[1])) })
}
/** Everything photo-related except the hidden-mode flag itself. */
export function refreshAll(qc: QueryClient) {
  return qc.invalidateQueries({ predicate: (q) => q.queryKey[0] === 'photos' && q.queryKey[1] !== 'hidden-mode' })
}

// ---------------------------------------------------------------- hidden mode
export function useToggleHidden() {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (show: boolean) => post<{ show: boolean }>('photos/hidden-mode', { show }),
    onSuccess: (r) => {
      qc.setQueryData<HiddenMode>(['photos', 'hidden-mode'], (old) => ({ minutes: old?.minutes ?? 30, show: r.show }))
      refreshAll(qc)
      toast.show(r.show ? 'Showing hidden photos (turns off after 30 minutes)' : 'Hidden photos are out of sight again')
    },
    meta: { errorMessage: (e) => (e as Error).message || "Couldn't change hidden-photo mode." },
  })
}

// ---------------------------------------------------------------- libraries (Sources)
export function useLibraryVisibility() {
  const qc = useQueryClient()
  const done = () => refreshListings(qc)
  const setVisible = useMutation({
    mutationFn: ({ id, visible }: { id: number; visible: boolean }) =>
      patch<{ id: number; visible: boolean }>(`photos/libraries/${id}`, { visible }),
    onSettled: done,
  })
  const only = useMutation({
    mutationFn: (id: number) => post<{ id: number }>(`photos/libraries/${id}/only`),
    onMutate: (id) => {
      const before = qc.getQueryData<Library[]>(['photos', 'libraries'])
      qc.setQueryData<Library[]>(['photos', 'libraries'], (old) => old?.map((l) => ({ ...l, visible: l.id === id })))
      return { before }
    },
    onSuccess: (_r, id, ctx) => {
      const name = ctx?.before?.find((l) => l.id === id)?.name ?? 'this library'
      const restore = ctx?.before?.filter((l) => l.visible) ?? []
      toast.show(
        `Showing only ${name}`,
        restore.length
          ? {
              action: {
                label: 'Undo',
                run: () =>
                  Promise.all((ctx?.before ?? []).map((l) => patch(`photos/libraries/${l.id}`, { visible: l.visible }))).then(
                    () => {
                      qc.setQueryData(['photos', 'libraries'], ctx?.before)
                      done()
                    },
                    (e) => toast.fail(e),
                  ),
              },
            }
          : {},
      )
    },
    onSettled: done,
  })
  /** Optimistic: update the cached list before the request goes out. */
  const toggle = (id: number, visible: boolean) => {
    qc.setQueryData<Library[]>(['photos', 'libraries'], (old) => old?.map((l) => (l.id === id ? { ...l, visible } : l)))
    setVisible.mutate({ id, visible })
  }
  return { toggle, only }
}

// ---------------------------------------------------------------- ingest
/** Photos and screenshot libraries alike. Refreshes Photos once the server has it (where ingest runs inline,
 *  as locally, that already shows what came in; otherwise the notification says when it's done). */
export async function startIngest(qc: QueryClient) {
  try {
    await post('photos/ingest')
    toast.show('Ingest started. New photos and screenshots appear once it finishes.')
    qc.invalidateQueries({ queryKey: ['photos'] })
  } catch (e) {
    const err = e as ApiError
    toast.error(err.status === 403 ? "Ingest needs a library you own or edit. Ask the library's owner to run it." : err.message)
  }
}

// ---------------------------------------------------------------- originals
/** POST /photos/{id}/delete-original (owners/editors of the library; a viewer gets 403). */
export function deleteOriginal(id: string): Promise<{ freed_kb: number; size_kb: number; size_total_kb: number }> {
  return post<{ freed_kb: number; size_kb: number; size_total_kb: number }>(`photos/${encodeURIComponent(id)}/delete-original`).catch(
    (e) => {
      if (e instanceof ApiError && e.status === 403)
        throw new ApiError(403, 'Only owners and editors of this library can delete originals.')
      throw e
    },
  )
}

// ---------------------------------------------------------------- albums
export function useAlbumMutations() {
  const qc = useQueryClient()
  const refreshAlbums = () => qc.invalidateQueries({ queryKey: ['photos', 'albums'] })
  const create = useMutation({
    mutationFn: (body: { name: string; description: string; public: boolean }) => post<Album>('photos/albums', body),
    onSuccess: (a) => {
      qc.setQueryData<Album[]>(['photos', 'albums'], (old) => (old ? [...old, a].sort((x, y) => x.name.localeCompare(y.name)) : old))
      refreshAlbums()
    },
  })
  const update = useMutation({
    mutationFn: ({ id, ...body }: { id: string; name?: string; description?: string; public?: boolean; cover_photo_id?: string }) =>
      patch<Album>(`photos/albums/${id}`, body),
    onSuccess: (a) => {
      qc.setQueryData<Album[]>(['photos', 'albums'], (old) => old?.map((x) => (x.id === a.id ? { ...x, ...a } : x)))
      refreshAlbums()
    },
  })
  return { create, update }
}

/** Delete an album (owner; the photos stay). Not tied to a component: the album page has already been left. */
export async function deleteAlbum(qc: QueryClient, album: Album) {
  await api<void>(`photos/albums/${album.id}`, { method: 'DELETE' })
  qc.setQueryData<Album[]>(['photos', 'albums'], (old) => old?.filter((x) => x.id !== album.id))
  qc.removeQueries({ queryKey: ['photos', 'album', album.id] })
  qc.invalidateQueries({ queryKey: ['photos', 'albums'] })
}

/** Remove photos from an album (owner/editor); with Undo. */
export async function removeFromAlbum(qc: QueryClient, album: Album, ids: string[]) {
  try {
    const r = await api<{ removed: number }>(`photos/albums/${album.id}/photos`, { method: 'DELETE', body: { ids } })
    const refresh = () => {
      qc.invalidateQueries({ queryKey: ['photos', 'album', album.id] })
      qc.invalidateQueries({ queryKey: ['photos', 'albums'] })
    }
    refresh()
    toast.show(
      `Removed ${r.removed} from "${album.name}"`,
      r.removed
        ? {
            action: {
              label: 'Undo',
              run: () => post(`photos/albums/${album.id}/photos`, { ids }).then(refresh, (e) => toast.fail(e)),
            },
          }
        : {},
    )
    return true
  } catch (e) {
    const err = e as ApiError
    toast.error(err.status === 404 ? 'You can only remove photos from albums you own or edit.' : err.message)
    return false
  }
}

export async function setAlbumCover(qc: QueryClient, album: Album, photoId: string) {
  try {
    const a = await patch<Album>(`photos/albums/${album.id}`, { cover_photo_id: photoId })
    qc.setQueryData<Album[]>(['photos', 'albums'], (old) => old?.map((x) => (x.id === a.id ? { ...x, ...a } : x)))
    toast.show(`Cover set for "${album.name}"`)
  } catch (e) {
    toast.fail(e)
  }
}

/** Absolute link(s) to photos, for the clipboard. */
export function copyLinks(urls: (string | null)[]) {
  const links = urls.filter(Boolean).map((u) => new URL(u!, location.origin).href)
  if (!links.length) return
  toast.copy(links.join('\n'), links.length === 1 ? 'Link copied' : `Copied ${links.length} links`)
}

// ---------------------------------------------------------------- hide, download
/** Hide or unhide photos (only your own change; the server skips the rest). Returns how many changed. */
export async function setPhotosHidden(ids: string[], hidden: boolean): Promise<number> {
  const r = await post<{ changed: number }>('photos/hide', { ids, hidden })
  return r.changed
}

/** Toast action that reverts a hide/unhide. */
export const undoHide = (qc: QueryClient, ids: string[], hidden: boolean) => ({
  label: 'Undo',
  run: () => setPhotosHidden(ids, !hidden).then(() => qc.invalidateQueries({ queryKey: ['photos'] })),
})

/** Download originals through the browser, spaced out: browsers throttle bursts of downloads. */
export function downloadFiles(urls: (string | null)[]) {
  urls.forEach((href, i) => {
    if (!href) return
    setTimeout(() => {
      const a = document.createElement('a')
      a.href = href
      a.download = ''
      a.rel = 'noopener'
      document.body.append(a)
      a.click()
      a.remove()
    }, i * 350)
  })
}
