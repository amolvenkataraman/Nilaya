// Uploading photos from this device (drag and drop onto Photos): which library this device uploads into, what the
// server takes (upload-rules: its size limit and file types), and sending the files one at a time
// (POST photos/libraries/{id}/upload, the file as the raw body). The library is never guessed: until this device has
// one (chosen in Photos › Libraries, kept only on this device), a drop says where to choose it.
import type { QueryClient } from '@tanstack/react-query'
import { api, type ApiError, get, readPref, type Schemas, toast, writePref } from '@nilaya/sdk'
import { librariesQuery } from './libraryApi'

export type UploadRules = Schemas['UploadRulesOut']
export type UploadResult = Schemas['UploadOut']

/** This device's upload library (0: none chosen). */
export const UPLOAD_LIBRARY = 'app.photos.uploadLibrary'
export const uploadLibrary = () => readPref(UPLOAD_LIBRARY, 0)
export const setUploadLibrary = (id: number | null) => writePref(UPLOAD_LIBRARY, id)

export const uploadRulesQuery = {
  queryKey: ['photos', 'upload-rules'],
  queryFn: ({ signal }: { signal?: AbortSignal }) => get<UploadRules>('photos/upload-rules', undefined, signal),
  staleTime: Number.POSITIVE_INFINITY,
} as const

const extension = (name: string) => (name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : '')

/** Why the server won't take this file, before sending it, or null. */
export function refusal(file: File, rules: UploadRules): string | null {
  if (!rules.extensions.includes(extension(file.name))) return `${file.name} isn't a photo, video or RAW file`
  if (file.size > rules.max_bytes) return `${file.name} is over 1 GB: copy it into the library's Ingest folder instead`
  if (file.size === 0) return `${file.name} is empty`
  return null
}

const plural = (n: number, one: string) => `${n} ${one}${n === 1 ? '' : 's'}`

/** Upload dropped files into this device's library, one at a time, and say how it went. `choose`: go to where the
 *  upload library is picked (when none is, or the chosen one is gone or no longer yours to add to). */
export async function uploadFiles(qc: QueryClient, files: File[], choose: () => void) {
  if (!files.length) return
  const [libs, rules] = await Promise.all([qc.fetchQuery(librariesQuery), qc.fetchQuery(uploadRulesQuery)]).catch((e) => {
    toast.fail(e)
    return [null, null] as const
  })
  if (!libs || !rules) return
  const lib = libs.libraries.find((l) => l.id === uploadLibrary() && l.role !== 'viewer')
  if (!lib) {
    toast.show('Choose which library this device uploads into first', { action: { label: 'Choose', run: choose } })
    return
  }
  const refused = files.map((f) => refusal(f, rules)).filter((r): r is string => r !== null)
  const sending = files.filter((f) => refusal(f, rules) === null)
  if (refused.length) toast.error(refused.length === 1 ? refused[0]! : `${plural(refused.length, 'file')} skipped: ${refused[0]}`)
  if (!sending.length) return
  toast.show(`Uploading ${plural(sending.length, 'file')} to ${lib.name}…`)
  const counts = { new: 0, in: 0, waiting: 0, broken: 0, failed: 0 }
  let lastError = ''
  let lastBroken = ''
  for (const file of sending) {
    try {
      const r = await api<UploadResult>(`photos/libraries/${lib.id}/upload`, {
        method: 'POST',
        body: file,
        query: { name: file.name, modified: file.lastModified || undefined },
      })
      counts[r.status] += 1
      if (r.status === 'broken') lastBroken = r.message
    } catch (e) {
      counts.failed += 1
      lastError = (e as ApiError).message
    }
  }
  const said = [
    counts.new && `${plural(counts.new, 'new item')} in ${lib.name}`,
    counts.in && `${counts.in} already there`,
    counts.waiting && `${counts.waiting} waiting in its Ingest folder`,
  ].filter(Boolean)
  if (said.length) toast.show(said.join(', '))
  if (counts.broken) {
    toast.error(counts.broken === 1 ? lastBroken : `${counts.broken} files can't be opened: Photos › Libraries says why`)
    qc.invalidateQueries({ queryKey: librariesQuery.queryKey })
  }
  if (counts.failed) toast.error(`${plural(counts.failed, 'upload')} failed: ${lastError}`)
  if (counts.new) qc.invalidateQueries({ queryKey: ['photos'] })
}
