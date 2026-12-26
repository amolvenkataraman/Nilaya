// Favourites (each person's own hearts) and captions. Both show at once wherever the photos are already loaded
// (the streams, On this day, the open photo), so a heart never refetches a page.
import { type QueryClient, useMutation, useQueryClient } from '@tanstack/react-query'
import { type Photo, plural, post, toast } from '@nilaya/sdk'
import { patchPhotos } from './patchPhotos'

/** Change these photos in every cached list and detail that has them. Their age stays: nothing was refetched. */
function patchCached(qc: QueryClient, ids: string[], change: Partial<Photo>) {
  const set = new Set(ids)
  for (const q of qc.getQueryCache().findAll({ queryKey: ['photos'] })) {
    const next = patchPhotos(q.state.data, set, change)
    if (next !== q.state.data) qc.setQueryData(q.queryKey, next, { updatedAt: q.state.dataUpdatedAt })
  }
}

/** Give these photos a heart, or take it off; false (and as before) when that failed. A list of favourites keeps what was just taken off (a second press
 *  puts it back) until it's opened again. */
export async function setFavourite(qc: QueryClient, photos: Photo[], on: boolean) {
  const ids = photos.filter((p) => p.favourite !== on).map((p) => p.id)
  if (!ids.length) return true
  patchCached(qc, ids, { favourite: on })
  try {
    await post('photos/favourite', { ids, favourite: on })
    qc.invalidateQueries({ queryKey: ['photos', 'timeline', { favourites: true }], refetchType: 'none' })
    qc.invalidateQueries({ queryKey: ['photos', 'search'], refetchType: 'none' })
    return true
  } catch (e) {
    patchCached(qc, ids, { favourite: !on })
    toast.fail(e)
    return false
  }
}

/** The same for a selection, saying what it did, with Undo. */
export async function setFavourites(qc: QueryClient, photos: Photo[], on: boolean) {
  const changed = photos.filter((p) => p.favourite !== on)
  if (!(await setFavourite(qc, changed, on))) return false
  toast.show(`${on ? 'Added' : 'Removed'} ${plural(changed.length, 'item')} ${on ? 'to' : 'from'} favourites`, {
    action: {
      label: 'Undo',
      run: () =>
        setFavourite(
          qc,
          changed.map((p) => ({ ...p, favourite: on })),
          !on,
        ),
    },
  })
  return true
}

export function useSaveCaption(id: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: (caption: string) => post<Photo>(`photos/${id}/caption`, { caption }),
    onSuccess: (p) => patchCached(qc, [id], { caption: p.caption }),
  })
}
