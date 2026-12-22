// Photos › Libraries: the types, queries and actions behind managing libraries (/api/v3/photos/libraries/...):
// every library of either kind with its folder, the folder picker for a new one (staff), making one, and where a
// photo library's screenshots go, and how long each library's Ingest keeps files it holds. Changes refresh all of
// Photos: libraries, counts and the review list follow them.
import { keepPreviousData, type QueryClient, queryOptions } from '@tanstack/react-query'
import { api, get, post, type Schemas, toast } from '@nilaya/sdk'
import { startIngest } from './actions'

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

export async function addLibrary(qc: QueryClient, body: Schemas['LibraryIn']) {
  const made = await post<ManagedLibrary>('photos/libraries', body)
  toast.show(`Added ${made.name}. Put new files in its Ingest folder, then ingest.`, {
    action: { label: 'Ingest now', run: () => startIngest(qc) },
  })
  await qc.invalidateQueries({ queryKey: ['photos'] })
  return made
}

export type KeepDays = Schemas['KeepDays']

/** A library's own days in Ingest per kind (null: the server's default). Throws, for the dialog to show. */
export async function setKeepInIngest(qc: QueryClient, lib: ManagedLibrary, days: KeepDays) {
  await api<ManagedLibrary>(`photos/libraries/${lib.id}/keep-in-ingest`, { method: 'PUT', body: days })
  toast.show(`Saved how long ${lib.name}'s Ingest keeps files`)
  await qc.invalidateQueries({ queryKey: ['photos', 'library-admin'] })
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
