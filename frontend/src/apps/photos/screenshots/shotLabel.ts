// The label on screenshot thumbnails (time, resolution, size or app; chosen per device, like the photos' label,
// with the same menu) and the full tooltip of a tile.
import { fmtBytes, fmtStamp, fmtTime } from '@nilaya/sdk'
import { labelPref } from '../tileLabel'
import { fmtResolution, type Shot } from './api'
import { takenDate } from '../taken'

export type ShotLabel = 'none' | 'time' | 'resolution' | 'size' | 'app'

export const shotLabel = labelPref<ShotLabel>(
  'app.photos.screenshots.label',
  [
    ['none', 'None'],
    ['time', 'Time taken'],
    ['resolution', 'Resolution'],
    ['size', 'Size'],
    ['app', 'App'],
  ],
  'time',
)

const resolution = (s: Shot) => (s.width && s.height ? fmtResolution(s.width, s.height) : '')

export function shotLabelText(s: Shot, l: ShotLabel): string {
  switch (l) {
    case 'time':
      return s.date_taken ? fmtTime(takenDate(s.date_taken)) : ''
    case 'resolution':
      return resolution(s)
    case 'size':
      return s.size_kb ? fmtBytes(s.size_kb) : ''
    case 'app':
      return s.app ?? ''
    default:
      return ''
  }
}

/** Everything about a tile, for its tooltip. */
export function shotTitle(s: Shot, library: boolean): string {
  return [
    s.date_taken ? fmtStamp(takenDate(s.date_taken)) : '',
    s.app ?? '',
    library ? s.library : '',
    [resolution(s), s.size_kb ? fmtBytes(s.size_kb) : ''].filter(Boolean).join(' · '),
  ]
    .filter(Boolean)
    .join('\n')
}
