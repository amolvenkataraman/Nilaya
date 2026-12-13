// The full-screen viewer's frame, shared by photos (Viewer) and screenshots (screenshots/ShotViewer): arrows or
// swipe to move, Esc to close, "i" for details, wheel/pinch/keys to zoom (useZoom), the next original prefetched.
// What differs (the title, actions, details panel, extra zoom tools and keys) comes in as props.
// Always dark, whatever the app theme, so its colours are fixed values, not tokens.
// The root keeps the class `viewer`: dialogs opened from it check `body:has(.viewer)` to stack above it.
// useViewerList is the other half both viewers share: where the open item sits in the loaded list.
import { type QueryKey, type UseQueryOptions, useQuery } from '@tanstack/react-query'
import { type PointerEvent as ReactPointerEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import { Icon } from '../../components/Icon'
import { useLayer } from '../../components/layers'
import { isTyping } from '../../components/ui'
import { safeHref } from '../../lib/api'
import { cn } from '../../lib/cn'
import { fmtDate } from '../../lib/dates'
import { useLatest } from '../../lib/useLatest'
import { type Fit, useZoom, type ZoomOptions } from './useZoom'
import { roundBtn } from './ViewerActions'
import { dim, Media, type MediaItem, naturalSize, spin, useFit } from './ViewerMedia'

export type Zoom = ReturnType<typeof useZoom>

/** The title's date: "Wed, Sep 2", with the year only when it isn't this one, so it fits a phone's top bar
 *  next to the actions. */
export const viewerDate = (d: Date) =>
  fmtDate(d, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric',
  })

/** Where `id` sits in the loaded `items`: the item (fetched on its own when it isn't there, as from a deep link),
 *  its neighbours, its position ("3 of 120+", the + while more can load) and `leave` for when it goes from the list
 *  (hidden, moved, deleted): on to a neighbour, or close. Near the end of the list it asks for the next page. */
export function useViewerList<T extends MediaItem, D extends T, K extends QueryKey>(
  id: string,
  items: T[],
  single: UseQueryOptions<D, Error, D, K>,
  { onGo, onClose, onNeedMore }: { onGo: (id: string) => void; onClose: () => void; onNeedMore?: () => void },
) {
  const index = items.findIndex((x) => x.id === id)
  const one = useQuery({ ...single, enabled: index < 0 })
  const prev = index > 0 ? items[index - 1] : null
  const next = index >= 0 && index < items.length - 1 ? items[index + 1] : null
  useEffect(() => {
    if (index >= 0 && index >= items.length - 3) onNeedMore?.()
  }, [index, items.length, onNeedMore])
  return {
    item: index >= 0 ? items[index] : one.data,
    prev,
    next,
    missing: one.isError,
    position: index >= 0 ? `${index + 1} of ${items.length}${onNeedMore ? '+' : ''}` : '',
    leave: () => (next ? onGo(next.id) : prev ? onGo(prev.id) : onClose()),
  }
}

export function ViewerFrame({
  item,
  prevId,
  nextItem,
  onGo,
  onClose,
  missing,
  label,
  title,
  position,
  actions,
  info,
  infoOpen,
  onToggleInfo,
  zoomOptions,
  tools,
  onKey,
  onOpen,
}: {
  item: MediaItem | undefined
  prevId: string | null
  nextItem: MediaItem | null
  onGo: (id: string) => void
  onClose: () => void
  /** The item couldn't be loaded (a deep link to something gone). */
  missing: boolean
  label: string
  title: ReactNode
  position: string
  actions: ReactNode
  info: ReactNode
  infoOpen: boolean
  onToggleInfo: () => void
  zoomOptions?: (fit: Fit | null) => ZoomOptions
  /** Extra buttons in the top bar that act on the zoom (Screenshots: fit width, 100%). */
  tools?: (zoom: Zoom, fit: Fit | null) => ReactNode
  /** Extra keys; return true when handled. Called after the viewer's own (Esc, arrows, +, -, 0, i). */
  onKey?: (e: KeyboardEvent, zoom: Zoom, fit: Fit | null) => boolean
  /** Once per item, when its fit box is known: an opening zoom (Screenshots: a tall capture opens at width). */
  onOpen?: (zoom: Zoom, fit: Fit) => void
}) {
  const isTop = useLayer('viewer', true)
  const root = useRef<HTMLDivElement>(null)
  const stage = useRef<HTMLDivElement>(null)
  // The image is laid out at its natural pixel size and scaled down to fit, so zooming in
  // rasterises from the full-resolution pixels instead of upscaling a screen-sized bitmap.
  const [natural, setNatural] = useState<{ id: string; w: number; h: number } | null>(null)
  const dims = item && !item.video ? naturalSize(item, natural) : null
  const fit = useFit(stage, dims?.w ?? 0, dims?.h ?? 0)
  const zoom = useZoom(stage, !!item && !item.video, item?.id ?? '', fit, zoomOptions?.(fit))
  const nextId = nextItem?.id ?? null

  const opened = useRef<string | null>(null)
  const openRef = useLatest(onOpen)
  useEffect(() => {
    if (!item || item.video || !fit || opened.current === item.id) return
    opened.current = item.id
    openRef.current?.(zoom, fit)
  }, [item, fit, zoom, openRef])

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

  // One listener for the viewer's life; it reads the current item, neighbours and zoom through a ref.
  const keys = useLatest({ prevId, nextId, onGo, onClose, onToggleInfo, zoom, isTop, onKey, fit })
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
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
      } else if (e.key === 'ArrowLeft' && k.prevId) {
        handled()
        k.onGo(k.prevId)
      } else if (e.key === 'ArrowRight' && k.nextId) {
        handled()
        k.onGo(k.nextId)
      } else if (e.key === 'i') {
        handled()
        k.onToggleInfo()
      } else if (k.onKey?.(e, k.zoom, k.fit)) {
        handled()
      }
    }
    window.addEventListener('keydown', handler, true)
    return () => window.removeEventListener('keydown', handler, true)
  }, [keys])

  // Prefetch only the next original, when idle and on a fast connection; never more than one.
  const prefetch = useRef<HTMLImageElement | null>(null)
  const currentSrc = item && !item.video ? safeHref(item.view_url) : null
  useEffect(() => {
    const src = nextItem && !nextItem.video ? safeHref(nextItem.view_url) : null
    const old = prefetch.current
    if (old && old.src !== (src && new URL(src, location.href).href)) {
      // Cancel an unfinished prefetch we no longer need (unless it is the item now on screen).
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
  }, [nextItem, currentSrc])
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
      if (dx < 0 && nextId) onGo(nextId)
      if (dx > 0 && prevId) onGo(prevId)
    } else if (dy > 90 && Math.abs(dy) > Math.abs(dx) * 1.5) onClose()
  }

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
      aria-label={label}
      tabIndex={-1}
    >
      {/* The zoomed image stays inside its stage (clipped, own stacking context): it never paints over the info panel. */}
      <div
        ref={stage}
        className={cn(
          'group/stage relative isolate flex min-h-0 min-w-0 flex-1 items-center justify-center overflow-hidden data-zoomed:cursor-grab data-zoomed:data-dragging:cursor-grabbing',
          // A photo takes every touch gesture itself (useZoom: pinch, pan, double tap; swipes here); a video leaves
          // vertical pans to the browser for its controls.
          item?.video ? 'touch-pan-y' : 'touch-none',
        )}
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
          <div className="grid min-w-0 flex-1 px-2 text-sm font-medium [&>span]:truncate">{title}</div>
          {/* Phones swipe between items and need the room for the title: the position is desktop-only. */}
          <span className={cn('px-2 text-xs tabular-nums max-md:hidden', dim)} aria-live="polite">
            {position}
          </span>
          {item && !item.video && tools?.(zoom, fit)}
          {actions}
          <button
            type="button"
            className={cn(roundBtn, infoOpen && 'bg-white/12')}
            onClick={onToggleInfo}
            aria-pressed={infoOpen}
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
        {item ? (
          <Media key={item.id} item={item} view={zoom.state} fit={fit} onNatural={(w, h) => setNatural({ id: item.id, w, h })} />
        ) : missing ? (
          <p className={dim}>This {label.replace(/ viewer$/, '').toLowerCase()} isn't available.</p>
        ) : (
          <span className={cn(spin, 'top-1/2 left-1/2 -m-3.5 size-7')} />
        )}
        {prevId && (
          <button
            type="button"
            data-viewer-chrome
            className={cn(nav, 'left-3')}
            onClick={() => onGo(prevId)}
            aria-label="Previous (Left arrow)"
          >
            <Icon name="chevronLeft" size={26} />
          </button>
        )}
        {nextId && (
          <button
            type="button"
            data-viewer-chrome
            className={cn(nav, 'right-3')}
            onClick={() => onGo(nextId)}
            aria-label="Next (Right arrow)"
          >
            <Icon name="chevronRight" size={26} />
          </button>
        )}
      </div>
      {infoOpen && info}
    </div>,
    document.body,
  )
}

/** Prefetching a full original is skipped on Save-Data or anything slower than 4G. Unknown = fast. */
function fastConnection(): boolean {
  const c = (navigator as Navigator & { connection?: { saveData?: boolean; effectiveType?: string } }).connection
  return !c || (!c.saveData && (!c.effectiveType || c.effectiveType === '4g'))
}
