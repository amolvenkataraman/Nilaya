// Full-screen photo/video viewer: arrows or swipe to move, Esc to close, "i" for details, wheel/pinch/keys to
// zoom (useZoom). Always dark, whatever the app theme, so its colours are fixed values, not tokens.
// The root keeps the class `viewer`: dialogs opened from it check `body:has(.viewer)` to stack above it.
import { useQuery } from '@tanstack/react-query'
import { type PointerEvent as ReactPointerEvent, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Icon } from '../../components/Icon'
import { useLayer } from '../../components/layers'
import { isTyping } from '../../components/ui'
import { safeHref } from '../../lib/api'
import { cn } from '../../lib/cn'
import { fmtDate, fmtTime } from '../../lib/dates'
import { placeText } from '../../lib/format'
import { usePref } from '../../lib/storage'
import type { Photo } from '../../lib/types'
import { InfoPanel } from './InfoPanel'
import { photoQuery } from './queries'
import { useZoom } from './useZoom'
import { roundBtn, ViewerActions } from './ViewerActions'
import { dim, spin, Media, naturalSize, useFit } from './ViewerMedia'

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
  const isTop = useLayer('viewer', true)
  const index = items.findIndex((p) => p.id === id)
  // Deep link to a photo that isn't in the loaded pages: fetch it on its own.
  const single = useQuery({ ...photoQuery(id), enabled: index < 0 })
  const photo = index >= 0 ? items[index] : single.data
  const prev = index > 0 ? items[index - 1] : null
  const next = index >= 0 && index < items.length - 1 ? items[index + 1] : null
  const [info, setInfo] = usePref<boolean>('app.photos.info', false)
  const root = useRef<HTMLDivElement>(null)
  const stage = useRef<HTMLDivElement>(null)
  // The image is laid out at its natural pixel size and scaled down to fit, so zooming in
  // rasterises from the full-resolution pixels instead of upscaling a screen-sized bitmap.
  const [natural, setNatural] = useState<{ id: string; w: number; h: number } | null>(null)
  const dims = photo && !photo.video ? naturalSize(photo, natural) : null
  const fit = useFit(stage, dims?.w ?? 0, dims?.h ?? 0)
  const zoom = useZoom(stage, !!photo && !photo.video, photo?.id ?? '', fit)
  const toggleInfo = () => setInfo((v) => !v)

  // Near the end of what's loaded: ask the stream for the next page.
  useEffect(() => {
    if (index >= 0 && index >= items.length - 3) onNeedMore?.()
  }, [index, items.length, onNeedMore])

  useEffect(() => {
    const prevFocus = document.activeElement as HTMLElement | null
    root.current?.focus()
    const overflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
    return () => {
      document.body.style.overflow = overflow
      prevFocus?.focus?.({ preventScroll: true })
    }
  }, [])

  // One listener for the viewer's life; it reads the current photo, neighbours and zoom through a ref.
  const keys = useRef({ prev, next, onGo, onClose, toggleInfo, zoom, isTop })
  keys.current = { prev, next, onGo, onClose, toggleInfo, zoom, isTop }
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const k = keys.current
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (isTyping(e) || !k.isTop()) return // a dialog or menu on top of the viewer owns the keys
      if ((e.target as HTMLElement)?.tagName === 'VIDEO' && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) return
      const z = k.zoom.get()
      const handled = () => e.preventDefault()
      if (e.key === 'Escape') {
        handled()
        e.stopPropagation()
        if (z.s > 1) k.zoom.reset()
        else k.onClose()
      } else if (z.s > 1 && e.key.startsWith('Arrow')) {
        handled()
        const d = 80
        k.zoom.panBy(e.key === 'ArrowLeft' ? d : e.key === 'ArrowRight' ? -d : 0, e.key === 'ArrowUp' ? d : e.key === 'ArrowDown' ? -d : 0)
      } else if (e.key === '+' || e.key === '=') {
        handled()
        k.zoom.step(1.5)
      } else if (e.key === '-' || e.key === '_') {
        handled()
        k.zoom.step(1 / 1.5)
      } else if (e.key === '0') {
        handled()
        k.zoom.reset()
      } else if (e.key === 'ArrowLeft' && k.prev) {
        handled()
        k.onGo(k.prev.id)
      } else if (e.key === 'ArrowRight' && k.next) {
        handled()
        k.onGo(k.next.id)
      } else if (e.key === 'i') {
        handled()
        k.toggleInfo()
      }
    }
    window.addEventListener('keydown', onKey, true)
    return () => window.removeEventListener('keydown', onKey, true)
  }, [])

  // Prefetch only the next original, when idle and on a fast connection; never more than one.
  const prefetch = useRef<HTMLImageElement | null>(null)
  const currentSrc = photo && !photo.video ? safeHref(photo.view_url) : null
  useEffect(() => {
    const src = next && !next.video ? safeHref(next.view_url) : null
    const old = prefetch.current
    if (old && old.src !== (src && new URL(src, location.href).href)) {
      // Cancel an unfinished prefetch we no longer need (unless it is the photo now on screen).
      if (!old.complete && old.src !== (currentSrc && new URL(currentSrc, location.href).href)) old.src = ''
      prefetch.current = null
    }
    if (!src || prefetch.current || !fastConnection()) return
    const run = () => {
      const im = new Image()
      im.decoding = 'async'
      im.src = src
      prefetch.current = im
    }
    const idle = 'requestIdleCallback' in window // not in older Safari
    const handle = idle ? window.requestIdleCallback(run, { timeout: 2000 }) : window.setTimeout(run, 300)
    return () => (idle ? window.cancelIdleCallback(handle) : window.clearTimeout(handle))
  }, [next, currentSrc])
  useEffect(
    () => () => {
      if (prefetch.current && !prefetch.current.complete) prefetch.current.src = ''
      prefetch.current = null
    },
    [],
  )

  // Swipe left/right on touch screens; down closes.
  const touch = useRef<{ x: number; y: number } | null>(null)
  const onPointerDown = (e: ReactPointerEvent) => {
    if (e.pointerType !== 'mouse' && e.isPrimary) touch.current = { x: e.clientX, y: e.clientY }
  }
  const onPointerUp = (e: ReactPointerEvent) => {
    const t = touch.current
    touch.current = null
    if (!t || zoom.get().s > 1 || zoom.wasPinching()) return
    const dx = e.clientX - t.x
    const dy = e.clientY - t.y
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) {
      if (dx < 0 && next) onGo(next.id)
      if (dx > 0 && prev) onGo(prev.id)
    } else if (dy > 90 && Math.abs(dy) > Math.abs(dx) * 1.5) onClose()
  }

  const when = photo?.date_taken ? new Date(photo.date_taken) : null
  const position = index >= 0 ? `${index + 1} of ${items.length}${onNeedMore ? '+' : ''}` : ''
  const nav =
    'absolute top-1/2 z-2 grid size-12 -translate-y-1/2 place-items-center rounded-full border-0 bg-[rgba(32,33,36,0.55)] text-[#e8eaed] opacity-75 ' +
    'transition-[opacity,background] duration-150 hover:bg-[rgba(60,64,67,0.8)] hover:opacity-100 focus-visible:rounded-full focus-visible:outline-[#8ab4f8] ' +
    'group-data-zoomed/stage:pointer-events-none group-data-zoomed/stage:opacity-0 max-md:hidden touch:hidden'

  return createPortal(
    <div
      ref={root}
      className="viewer fixed inset-0 z-85 flex animate-[fade-in_0.15s_ease] bg-black text-[#e8eaed] outline-none max-md:flex-col"
      role="dialog"
      aria-modal="true"
      aria-label={photo?.video ? 'Video viewer' : 'Photo viewer'}
      tabIndex={-1}
    >
      {/* The zoomed photo stays inside its stage (clipped, own stacking context): it never paints over the info panel. */}
      <div
        ref={stage}
        className="group/stage relative isolate flex min-h-0 min-w-0 flex-1 touch-pan-y items-center justify-center overflow-hidden data-zoomed:cursor-grab data-zoomed:touch-none data-zoomed:data-dragging:cursor-grabbing"
        onPointerDown={onPointerDown}
        onPointerUp={onPointerUp}
      >
        <div
          data-viewer-chrome
          className="absolute inset-x-0 top-0 z-2 flex items-center gap-1 bg-[linear-gradient(rgba(0,0,0,0.6),transparent)] px-2 pt-[max(0.5rem,env(safe-area-inset-top,0px))] pb-6"
        >
          <button type="button" className={roundBtn} onClick={onClose} aria-label="Close (Esc)" title="Close (Esc)">
            <Icon name="x" size={20} />
          </button>
          <div className="grid min-w-0 flex-1 px-2 text-sm font-medium [&>span]:truncate">
            {when && <span>{fmtDate(when, { weekday: 'short', month: 'short', day: 'numeric', year: 'numeric' })}</span>}
            {when && (
              <span className={cn('text-xs font-normal', dim)}>
                {fmtTime(when)}
                {photo?.city ? ` · ${placeText(photo.city)}` : ''}
              </span>
            )}
          </div>
          <span className={cn('px-2 text-xs tabular-nums', dim)} aria-live="polite">
            {position}
          </span>
          {photo && <ViewerActions photo={photo} onLeave={() => (next ? onGo(next.id) : prev ? onGo(prev.id) : onClose())} />}
          <button
            type="button"
            className={cn(roundBtn, info && 'bg-white/12')}
            onClick={toggleInfo}
            aria-pressed={info}
            aria-label="Details (I)"
            title="Details (I)"
          >
            <Icon name="info" size={20} />
          </button>
        </div>
        {zoom.badge && (
          <span
            ref={zoom.badgeEl}
            className="pointer-events-none absolute bottom-5 left-1/2 z-5 -translate-x-1/2 animate-[fade-in_0.1s_ease] rounded-full bg-black/60 px-2.5 py-1 text-xs text-white tabular-nums"
            aria-live="polite"
          >
            {Math.round(zoom.state.s * 100)}%
          </span>
        )}
        {photo ? (
          <Media key={photo.id} photo={photo} view={zoom.state} fit={fit} onNatural={(w, h) => setNatural({ id: photo.id, w, h })} />
        ) : single.isError ? (
          <p className={dim}>This photo isn't available.</p>
        ) : (
          <span className={cn(spin, 'top-1/2 left-1/2 -m-3.5 size-7')} />
        )}
        {prev && (
          <button
            type="button"
            data-viewer-chrome
            className={cn(nav, 'left-3')}
            onClick={() => onGo(prev.id)}
            aria-label="Previous (Left arrow)"
          >
            <Icon name="chevronLeft" size={26} />
          </button>
        )}
        {next && (
          <button
            type="button"
            data-viewer-chrome
            className={cn(nav, 'right-3')}
            onClick={() => onGo(next.id)}
            aria-label="Next (Right arrow)"
          >
            <Icon name="chevronRight" size={26} />
          </button>
        )}
      </div>
      {info && photo && <InfoPanel photo={photo} onClose={toggleInfo} />}
    </div>,
    document.body,
  )
}

/** Prefetching a full original is skipped on Save-Data or anything slower than 4G. Unknown = fast. */
function fastConnection(): boolean {
  const c = (navigator as Navigator & { connection?: { saveData?: boolean; effectiveType?: string } }).connection
  return !c || (!c.saveData && (!c.effectiveType || c.effectiveType === '4g'))
}
