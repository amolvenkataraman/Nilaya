// The small label on thumbnails (time, city, camera, …; chosen per device) and the full tooltip of a tile.
// labelPref makes such a choice; Screenshots has its own (screenshots/shotLabel.ts) with the same menu.
import { fmtBytes, fmtStamp, fmtTime, type Photo, placeText, readPref, writePref } from '@nilaya/sdk'
import { createStore } from './store'
import { takenDate } from './taken'

export type TileLabel = 'none' | 'time' | 'city' | 'camera' | 'mp' | 'size' | 'blur'
export const TILE_LABELS: [TileLabel, string][] = [
  ['none', 'None'],
  ['time', 'Time taken'],
  ['city', 'City'],
  ['camera', 'Camera'],
  ['mp', 'Megapixels'],
  ['size', 'Size'],
  ['blur', 'Blur score'],
]

export type LabelPref<L extends string> = { labels: readonly [L, string][]; use: () => L; set: (l: L) => void }

/** A per-device choice of thumbnail label. A store, not state: every tile reads it, and changing it shouldn't
 *  re-render the page. */
export function labelPref<L extends string>(key: string, labels: readonly [L, string][], fallback: L): LabelPref<L> {
  const v = readPref<string>(key, fallback)
  const store = createStore<L>(labels.some(([k]) => k === v) ? (v as L) : fallback)
  return {
    labels,
    use: store.use,
    set: (l) => {
      store.set(l)
      writePref(key, l)
    },
  }
}

export const tileLabel = labelPref<TileLabel>('app.photos.label', TILE_LABELS, 'time')

export function labelText(p: Photo, l: TileLabel): string {
  switch (l) {
    case 'time':
      return p.date_taken ? fmtTime(takenDate(p.date_taken)) : ''
    case 'city':
      return placeText(p.city ?? '')
    case 'camera':
      return p.camera ?? ''
    case 'mp':
      return p.megapixels ? `${p.megapixels.toFixed(1)} MP` : ''
    case 'size':
      return p.size_kb ? fmtBytes(p.size_kb) : ''
    case 'blur':
      return p.blur != null ? `Blur ${p.blur}` : ''
    default:
      return ''
  }
}

/** What a photo's total size has beyond the photo: the files kept next to it. */
export const keptWith = (p: Photo) => (p.live_url && !p.has_raw && !p.has_orig ? 'its Live clip' : 'originals')

/** Everything about a tile, for its tooltip. */
export function tileTitle(p: Photo): string {
  const lines: string[] = p.caption ? [p.caption] : []
  if (p.date_taken) lines.push(fmtStamp(takenDate(p.date_taken)))
  if (p.city || p.country) lines.push(placeText([p.city, p.country].filter(Boolean).join(', ')))
  if (p.camera) lines.push(p.camera)
  const tech = [
    p.width && p.height ? `${p.width}×${p.height}` : '',
    p.megapixels ? `${p.megapixels.toFixed(1)} MP` : '',
    p.size_kb ? fmtBytes(p.size_kb) : '',
    p.size_total_kb && p.size_kb && p.size_total_kb > p.size_kb ? `${fmtBytes(p.size_total_kb)} with ${keptWith(p)}` : '',
  ]
    .filter(Boolean)
    .join(' · ')
  if (tech) lines.push(tech)
  if (p.blur != null) lines.push(`Blur score ${p.blur}`)
  if (p.live_url) lines.push('Live Photo')
  if (p.has_raw || p.has_orig) lines.push(`${[p.has_raw && 'RAW', p.has_orig && 'Original'].filter(Boolean).join(' + ')} kept`)
  return lines.join('\n')
}
