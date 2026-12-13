// The photo viewer: ViewerFrame (navigation, zoom, keys, prefetch) with a photo's date and place, its actions and
// its details panel. A deep link to a photo that isn't in the loaded pages fetches it on its own.
import { cn } from '../../lib/cn'
import { fmtTime } from '../../lib/dates'
import { placeText } from '../../lib/format'
import { usePref } from '../../lib/storage'
import type { Photo } from '../../lib/types'
import { InfoPanel } from './InfoPanel'
import { photoQuery } from './queries'
import { ViewerActions } from './ViewerActions'
import { useViewerList, ViewerFrame, viewerDate } from './ViewerFrame'
import { dim } from './ViewerMedia'

export function Viewer({
  id,
  items,
  onGo,
  onClose,
  onNeedMore,
}: {
  id: string
  items: Photo[]
  onGo: (id: string) => void
  onClose: () => void
  onNeedMore?: () => void
}) {
  const { item: photo, prev, next, missing, position, leave } = useViewerList(id, items, photoQuery(id), { onGo, onClose, onNeedMore })
  const [info, setInfo] = usePref<boolean>('app.photos.info', false)
  const when = photo?.date_taken ? new Date(photo.date_taken) : null
  return (
    <ViewerFrame
      item={photo}
      prevId={prev?.id ?? null}
      nextItem={next}
      onGo={onGo}
      onClose={onClose}
      missing={missing}
      label={photo?.video ? 'Video viewer' : 'Photo viewer'}
      title={
        when && (
          <>
            <span>{viewerDate(when)}</span>
            <span className={cn('text-xs font-normal', dim)}>
              {fmtTime(when)}
              {photo?.city ? ` · ${placeText(photo.city)}` : ''}
            </span>
          </>
        )
      }
      position={position}
      actions={photo && <ViewerActions photo={photo} onLeave={leave} />}
      info={photo && <InfoPanel photo={photo} onClose={() => setInfo(false)} />}
      infoOpen={info}
      onToggleInfo={() => setInfo((v) => !v)}
    />
  )
}
