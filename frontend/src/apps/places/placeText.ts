// Small pieces of Places text and links: a visit date ("Jul 26, 2026") and the timeline of photos taken near a
// spot (the same 150 m the server uses for "Photos here"; the link is Photos', through its exports).
import { boxAround, enabled, fmtDate, parseDayKey, useExport } from '@nilaya/sdk'

export const PHOTO_RADIUS_M = 150
/** Photos near places, visits, suggestions and the heat map (places/api_photos.py): only with Photos on. */
export const WITH_PHOTOS = enabled('places.photos')

export const fmtDay = (iso: string | null | undefined) =>
  iso ? fmtDate(parseDayKey(iso.slice(0, 10)), { month: 'short', day: 'numeric', year: 'numeric' }) : ''

/** The photo timeline near a spot; no link while Photos is off. */
export function usePhotosNearLink(): (lat: number, lng: number, r?: number) => string | undefined {
  const photosInArea = useExport('photos', 'photosInArea')
  return (lat, lng, r = PHOTO_RADIUS_M) => {
    const b = boxAround(lat, lng, r)
    return photosInArea?.(b.north, b.south, b.east, b.west)
  }
}
