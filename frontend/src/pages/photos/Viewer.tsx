// The photo viewer: ViewerFrame (navigation, zoom, keys, prefetch) with a photo's date and place, its actions and
// its details panel. A deep link to a photo that isn't in the loaded pages fetches it on its own.
import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { cn } from '../../lib/cn'
import { fmtTime } from '../../lib/dates'
import { placeText } from '../../lib/format'
import { usePref } from '../../lib/storage'
import type { Photo } from '../../lib/types'
import { InfoPanel } from './InfoPanel'
import { photoQuery } from './queries'
import { ViewerActions } from './ViewerActions'
import { ViewerFrame, viewerDate } from './ViewerFrame'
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
  const index = items.findIndex((p) => p.id === id)
  const single = useQuery({ ...photoQuery(id), enabled: index < 0 })
  const photo = index >= 0 ? items[index] : single.data
  const prev = index > 0 ? items[index - 1] : null
  const next = index >= 0 && index < items.length - 1 ? items[index + 1] : null
  const [info, setInfo] = usePref<boolean>('app.photos.info', false)

  // Near the end of what's loaded: ask the stream for the next page.
  useEffect(() => {
    if (index >= 0 && index >= items.length - 3) onNeedMore?.()
  }, [index, items.length, onNeedMore])

  const when = photo?.date_taken ? new Date(photo.date_taken) : null
  return (
    <ViewerFrame
      item={photo}
      prevId={prev?.id ?? null}
      nextItem={next}
      onGo={onGo}
      onClose={onClose}
      missing={single.isError}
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
      position={index >= 0 ? `${index + 1} of ${items.length}${onNeedMore ? '+' : ''}` : ''}
      actions={photo && <ViewerActions photo={photo} onLeave={() => (next ? onGo(next.id) : prev ? onGo(prev.id) : onClose())} />}
      info={photo && <InfoPanel photo={photo} onClose={() => setInfo(false)} />}
      infoOpen={info}
      onToggleInfo={() => setInfo((v) => !v)}
    />
  )
}
