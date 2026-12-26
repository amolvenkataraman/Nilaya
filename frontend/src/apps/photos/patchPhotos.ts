// Changing a few photos inside whatever a query cached: a stream's pages, a list of years, one photo's details.
import type { Photo } from '@nilaya/sdk'

/** `data` with `change` applied to the photos in `ids`. Everything else keeps its identity (and `data` itself when
 *  none of them is in it), so only the tiles that changed render again. */
export function patchPhotos(data: unknown, ids: ReadonlySet<string>, change: Partial<Photo>): unknown {
  if (Array.isArray(data)) {
    const next = data.map((x) => patchPhotos(x, ids, change))
    return next.some((x, i) => x !== data[i]) ? next : data
  }
  if (!data || typeof data !== 'object') return data
  const o = data as Record<string, unknown>
  if ('favourite' in o) return ids.has(String(o.id)) ? { ...o, ...change } : data
  const key = 'pages' in o ? 'pages' : 'items' in o ? 'items' : null
  if (!key) return data
  const next = patchPhotos(o[key], ids, change)
  return next === o[key] ? data : { ...o, [key]: next }
}
