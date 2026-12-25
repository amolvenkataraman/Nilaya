// Trash (/api/v3/photos/trash): what's in it, and putting photos back or deleting them for good. Deleting anywhere
// in Photos puts things here first, with an Undo on the toast. Photos and screenshots share it.
import { infiniteQueryOptions, type QueryClient, useQuery } from '@tanstack/react-query'
import { dayDiff, type DayRule, get, plural, post, type Schemas, toast, userDay } from '@nilaya/sdk'
import { photoTrashQuery } from './photoQueries'
import { createSelection } from './store'

export type TrashItem = Schemas['TrashItemOut']

export const trashSelection = createSelection<TrashItem>((p) => p.id)

/** How many, how big and how many days things stay. */
export const useTrash = () => useQuery(photoTrashQuery<Schemas['TrashSummaryOut']>()).data

export const trashQuery = infiniteQueryOptions({
  queryKey: ['photos', 'trash', 'list'],
  queryFn: ({ pageParam, signal }) => get<Schemas['TrashPageOut']>('photos/trash', { offset: pageParam, limit: 120 }, signal),
  initialPageParam: 0,
  getNextPageParam: (last) => last.next_offset ?? undefined,
})

/** "30 days left", by the user's days; "Last day" at the end. */
export function daysLeft(trashedAt: string, keep: number, rule: DayRule): string {
  const left = keep - dayDiff(userDay(trashedAt, rule), userDay(new Date(), rule))
  return left > 0 ? `${plural(left, 'day')} left` : 'Last day'
}

/** Put photos back where they were: albums, places, people and all. Whether any were. */
export async function restoreFromTrash(qc: QueryClient, ids: string[]) {
  try {
    const { restored } = await post<{ restored: number }>('photos/trash/restore', { ids })
    if (restored) toast.show(`Restored ${plural(restored, 'item')}`)
    else toast.error('Nothing was restored. It may be gone for good, or back already.')
    void qc.invalidateQueries({ queryKey: ['photos'] }) // not waited for: the viewer moves on first
    return restored > 0
  } catch (e) {
    toast.fail(e)
    return false
  }
}

/** The toast's Undo right after deleting. */
export const undoTrash = (qc: QueryClient, ids: string[]) => ({ label: 'Undo', run: () => void restoreFromTrash(qc, ids) })

/** Delete for good these, or everything in Trash (null). The server takes some per request, so this asks until none
 *  are left, telling `onProgress` how many went. */
export async function deleteForGood(qc: QueryClient, ids: string[] | null, onProgress: (gone: number) => void) {
  let gone = 0
  try {
    for (;;) {
      const r = await post<Schemas['PurgeOut']>('photos/trash/delete', { ids })
      gone += r.deleted
      onProgress(gone)
      if (r.left && r.deleted) continue
      if (r.left) toast.error(`${plural(r.left, 'item')} couldn't be deleted: the disk may be offline. Still in Trash.`)
      else toast.show(`Deleted ${plural(gone, 'item')} for good`)
      break
    }
  } catch (e) {
    toast.fail(e)
  }
  void qc.invalidateQueries({ queryKey: ['photos'] })
  return gone > 0
}
