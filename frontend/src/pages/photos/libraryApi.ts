// Photos › Libraries: the types, queries and actions behind managing libraries (/api/v2/photos/libraries/...):
// every library of either kind with its folder, the folder picker for a new one (staff), making one, and where a
// photo library's screenshots go. Changes refresh all of Photos: libraries, counts and the review list follow them.
import { keepPreviousData, type QueryClient, queryOptions } from '@tanstack/react-query'
import { toast } from '../../components/toast'
import { api, get, post } from '../../lib/api'
import type { Schemas } from '../../lib/types'

export type ManagedLibrary = Schemas['ManagedLibraryOut']
export type Libraries = Schemas['LibrariesOut']
export type Folders = Schemas['FoldersOut']
export type LibraryKind = ManagedLibrary['kind']

export const librariesQuery = queryOptions({
  queryKey: ['photos', 'library-admin'],
  queryFn: ({ signal }) => get<Libraries>('photos/libraries/manage', undefined, signal),
})

/** One folder's subfolders, for the picker; the last one stays on screen while the next loads. */
export const foldersQuery = (path: string) =>
  queryOptions({
    queryKey: ['photos', 'library-admin', 'folders', path],
    queryFn: ({ signal }) => get<Folders>('photos/libraries/folders', { path }, signal),
    placeholderData: keepPreviousData,
  })

export async function addLibrary(qc: QueryClient, body: { name: string; kind: LibraryKind; path: string }) {
  const made = await post<ManagedLibrary>('photos/libraries', body)
  toast.show(`Added “${made.name}”. New files go in its Ingest folder.`)
  await qc.invalidateQueries({ queryKey: ['photos'] })
  return made
}

export async function setScreenshotsTo(qc: QueryClient, lib: ManagedLibrary, target: ManagedLibrary | null) {
  try {
    await api<ManagedLibrary>(`photos/libraries/${lib.id}/screenshots-to`, { method: 'PUT', body: { library_id: target?.id ?? null } })
    toast.show(target ? `Screenshots in ${lib.name} now go to ${target.name}` : `Screenshots in ${lib.name} stay with its photos`)
  } catch (e) {
    toast.fail(e)
  }
  await qc.invalidateQueries({ queryKey: ['photos'] })
}
