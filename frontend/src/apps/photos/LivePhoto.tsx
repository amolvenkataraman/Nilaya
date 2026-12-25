// A Live Photo or motion photo in the viewer: the photo (children, as Media draws it) with its clip over it while it
// plays. Resting the mouse on the Live button plays it without sound, clicking plays it with sound, and on a touch
// screen pressing and holding the photo plays it until the finger lifts. Nothing is fetched until it's played.
import { type PointerEvent as ReactPointerEvent, type ReactNode, useEffect, useRef, useState } from 'react'
import { cn } from '@nilaya/sdk'
import { Icon } from '@nilaya/sdk/ui'
import { type Fit, layerTransform, type ZoomState } from './useZoom'

const HOLD_MS = 250

export function LivePhoto({
  src,
  fit,
  view,
  className,
  children,
}: {
  src: string
  fit: Fit | null
  view: ZoomState
  className: string
  children: ReactNode
}) {
  const video = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const [failed, setFailed] = useState(false)
  /** Clicked rather than hovered: it plays to its end though the mouse leaves. */
  const clicked = useRef(false)
  const hold = useRef<{ timer: number; x: number; y: number; on: boolean } | null>(null)

  const play = (sound: boolean) => {
    const v = video.current
    if (!v) return
    clicked.current = sound
    v.muted = !sound
    v.currentTime = 0
    v.play().catch((e: DOMException) => {
      if (e.name !== 'NotAllowedError') return // stopped before it began, or `error` says why
      v.muted = true // the browser wants a click before it plays sound
      v.play().catch(() => undefined)
    })
  }
  const stop = () => {
    clicked.current = false
    video.current?.pause()
    setPlaying(false)
  }

  const letGo = () => {
    const h = hold.current
    hold.current = null
    clearTimeout(h?.timer)
    if (h?.on) stop()
  }
  useEffect(() => () => clearTimeout(hold.current?.timer), [])
  const press = (e: ReactPointerEvent) => {
    if (e.pointerType === 'mouse') return
    if (!e.isPrimary) return letGo() // a second finger: a pinch
    const h = { x: e.clientX, y: e.clientY, on: false, timer: 0 }
    h.timer = window.setTimeout(() => {
      h.on = true
      play(true)
    }, HOLD_MS)
    hold.current = h
  }
  const move = (e: ReactPointerEvent) => {
    const h = hold.current
    if (h && !h.on && Math.hypot(e.clientX - h.x, e.clientY - h.y) > 10) letGo() // a swipe
  }

  return (
    // biome-ignore lint/a11y/noStaticElementInteractions: holding the photo is a shortcut for the Live button below
    <div
      className={cn(className, '[-webkit-touch-callout:none]')}
      onPointerDown={press}
      onPointerMove={move}
      onPointerUp={letGo}
      onPointerCancel={letGo}
      onContextMenu={(e) => hold.current && e.preventDefault()}
    >
      {children}
      {fit && (
        <video
          ref={video}
          src={src}
          preload="none"
          playsInline
          onPlaying={() => setPlaying(true)}
          onEnded={stop}
          onError={() => setFailed(true)}
          data-zoom-layer="thumb"
          className={cn(
            'pointer-events-none absolute top-0 left-0 max-w-none origin-top-left object-cover',
            playing ? 'opacity-100' : 'opacity-0 transition-opacity duration-200',
          )}
          style={{ width: fit.w, height: fit.h, transform: layerTransform('thumb', fit, view) }}
        />
      )}
      <button
        type="button"
        data-viewer-chrome
        aria-label={failed ? "Live: this browser can't play the clip" : playing ? 'Stop the Live Photo' : 'Play the Live Photo'}
        title={failed ? undefined : 'Rest here to play, click to play with sound'}
        disabled={failed}
        className={cn(
          'absolute top-[calc(3.75rem+env(safe-area-inset-top,0px))] left-4 z-2 inline-flex h-7 items-center gap-1.5 rounded-full border-0 bg-[rgba(32,33,36,0.6)] pr-3 pl-2 text-xs font-medium text-[#e8eaed]',
          'group-data-zoomed/stage:hidden hover:not-disabled:bg-[rgba(60,64,67,0.85)] focus-visible:rounded-full focus-visible:outline-[#8ab4f8]',
          playing && 'bg-white! text-black!',
        )}
        onPointerDown={(e) => e.stopPropagation()}
        onPointerEnter={(e) => {
          if (e.pointerType === 'mouse' && !window.matchMedia('(prefers-reduced-motion: reduce)').matches) play(false)
        }}
        onPointerLeave={(e) => e.pointerType === 'mouse' && !clicked.current && stop()}
        onClick={() => (playing && clicked.current ? stop() : play(true))}
      >
        <Icon name="live" size={16} />
        {failed ? "This browser can't play the clip" : 'Live'}
      </button>
    </div>
  )
}
