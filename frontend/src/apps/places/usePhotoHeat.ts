// The Places photo heat layer: on/off remembered per device, and from Photos (its exports) the heat filters and the
// points for the visible box. Off, or with Photos off (places.photos), nothing is fetched or drawn.
import { usePref, useExport } from '@nilaya/sdk'
import { WITH_PHOTOS } from './placeText'

const none = () => ({ filter: null, setFilter: () => {}, box: null, setBox: () => {}, points: null, total: 0, fetching: false })

export function usePhotoHeat() {
  const [pref, setOn] = usePref<boolean>('app.places.heat', false)
  const on = WITH_PHOTOS && pref
  const heat = (useExport('photos', 'usePhotoHeat') ?? none)(on)
  return { on, toggle: () => setOn((v) => !v), ...heat }
}

export type PhotoHeat = ReturnType<typeof usePhotoHeat>
