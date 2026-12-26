// The viewer's stage content: the photo (preview, then the full size, under the zoom transform) or the video,
// and how big it is drawn (natural size, fit box in the stage). Always dark: fixed colours, not tokens.
import { type CSSProperties, type RefObject, useLayoutEffect, useMemo, useState } from 'react'
import { cn, type Photo, placeText, safeHref } from '@nilaya/sdk'
import { PHONE_QUERY } from '@nilaya/sdk/ui'
import { LivePhoto } from './LivePhoto'
import { type Fit, layerTransform, type ZoomState } from './useZoom'

/** What the viewer needs of a photo or a screenshot (screenshots have no place: alt says "Screenshot"). */
export type MediaItem = Pick<Photo, 'id' | 'view_url' | 'thumb_url' | 'aspect' | 'video' | 'width' | 'height'> & {
  city?: Photo['city']
  live_url?: Photo['live_url']
}

export const dim = 'text-[rgba(232,234,237,0.7)]'
export const spin = 'absolute inline-block animate-[spin_0.7s_linear_infinite] rounded-full border-2 border-white/20 border-t-white'

export function Media({
  item: photo,
  view,
  fit,
  onNatural,
}: {
  item: MediaItem
  view: ZoomState
  fit: Fit | null
  onNatural: (w: number, h: number) => void
}) {
  const full = safeHref(photo.view_url) // a HEIF photo comes as a JPEG; downloads keep the original
  const thumb = safeHref(photo.thumb_url)
  const [loaded, setLoaded] = useState(false)
  const ratio = photo.aspect > 0 ? photo.aspect : 1
  const media = 'absolute inset-0 grid place-items-center px-18 pt-14 pb-6 [container-type:size] max-md:px-0 max-md:pb-4'
  if (photo.video) {
    return (
      <div className={media}>
        {full ? (
          <video
            className="relative grid aspect-[var(--ar,1)] w-[min(100cqw,100cqh*var(--ar,1))] overflow-hidden bg-black"
            src={full}
            poster={thumb ?? undefined}
            controls
            autoPlay
            playsInline
            preload="metadata"
            style={{ '--ar': ratio } as CSSProperties}
          />
        ) : (
          <p className={dim}>This video isn't available.</p>
        )}
      </div>
    )
  }
  // No permanent will-change: a promoted layer keeps its first raster scale and goes soft when zoomed.
  const layer = cn(
    'absolute top-0 left-0 max-w-none origin-top-left select-none [-webkit-user-drag:none]',
    view.animate && 'transition-transform duration-200 ease-out',
  )
  const live = safeHref(photo.live_url)
  const picture = (
    <>
      {fit && (
        <>
          {/* Blurred placeholder at fit size (a filter on a natural-size layer would be costly). */}
          {/* Kept until the original has decoded, then swapped in one frame (no fade, no black gap). */}
          {thumb && !loaded && (
            <img
              className={cn(layer, 'object-cover blur-[8px]')}
              data-zoom-layer="thumb"
              src={thumb}
              alt=""
              aria-hidden="true"
              draggable={false}
              style={{ width: fit.w, height: fit.h, transform: layerTransform('thumb', fit, view) }}
            />
          )}
          {full && (
            <img
              className={cn(layer, 'group-data-dragging/stage:will-change-transform', !loaded && 'opacity-0')}
              data-zoom-layer="img"
              src={full}
              alt={photo.city === undefined ? 'Screenshot' : photo.city ? `Photo in ${placeText(photo.city)}` : 'Photo'}
              draggable={false}
              decoding="async"
              style={{ width: fit.W, height: fit.H, transform: layerTransform('img', fit, view) }}
              onLoad={(e) => {
                const im = e.currentTarget
                if (im.naturalWidth && im.naturalHeight) onNatural(im.naturalWidth, im.naturalHeight)
                // Decode off the main thread before showing, so the swap doesn't jank.
                im.decode()
                  .catch(() => undefined)
                  .then(() => setLoaded(true))
              }}
            />
          )}
        </>
      )}
      {!loaded && <span className={cn(spin, 'right-4 bottom-4 size-4')} role="status" aria-label="Loading full size" />}
    </>
  )
  return live ? (
    <LivePhoto src={live} fit={fit} view={view} className={media}>
      {picture}
    </LivePhoto>
  ) : (
    <div className={media}>{picture}</div>
  )
}

/** Natural pixel size: the decoded image's once loaded, else the API's (swapped if it disagrees with aspect). */
export function naturalSize(photo: MediaItem, natural: { id: string; w: number; h: number } | null): { w: number; h: number } {
  if (natural && natural.id === photo.id) return natural
  const ar = Math.max(photo.aspect, 0)
  let w = photo.width ?? 0
  let h = photo.height ?? 0
  if (w > 0 && h > 0) {
    if (ar && Math.abs(h / w - ar) < Math.abs(w / h - ar)) [w, h] = [h, w]
    return { w, h }
  }
  return { w: 2048, h: Math.round(2048 / (ar || 1)) }
}

/** Fit box of a W×H image inside the stage (minus the chrome padding), in stage pixels. */
export function useFit(stage: RefObject<HTMLDivElement | null>, W: number, H: number): Fit | null {
  const [size, setSize] = useState<{ w: number; h: number } | null>(null)
  useLayoutEffect(() => {
    const st = stage.current
    if (!st) return
    const measure = () =>
      setSize((o) => (o && o.w === st.clientWidth && o.h === st.clientHeight ? o : { w: st.clientWidth, h: st.clientHeight }))
    measure()
    const ro = new ResizeObserver(measure)
    ro.observe(st)
    return () => ro.disconnect()
  }, [stage])
  return useMemo(() => {
    if (!size || !W || !H) return null
    // Same padding as the media box (3.5rem top; 4.5rem sides and 1.5rem bottom, or 0 and 1rem on phones).
    const rem = Number.parseFloat(getComputedStyle(document.documentElement).fontSize) || 16
    const phone = window.matchMedia(PHONE_QUERY).matches
    const top = 3.5 * rem
    const side = phone ? 0 : 4.5 * rem
    const bottom = (phone ? 1 : 1.5) * rem
    const aw = Math.max(1, size.w - 2 * side)
    const ah = Math.max(1, size.h - top - bottom)
    const f = Math.min(aw / W, ah / H)
    const w = W * f
    const h = H * f
    return { ox: side + (aw - w) / 2, oy: top + (ah - h) / 2, w, h, f, W, H }
  }, [size, W, H])
}
