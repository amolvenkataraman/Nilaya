// Select mode's look on a grid tile, shared by the photo stream and the Screenshots grid so picking looks and
// works the same in both: the hover shade, the accent tint, the thumbnail shrinking into it, the corner circle
// (always shown in select mode, on hover otherwise; clicking it picks the tile) and a section's pick-all circle.
import type { MouseEvent } from 'react'
import { cn } from '@nilaya/sdk'
import { Icon } from '@nilaya/sdk/ui'

/** A faint shade from the top on hover, so the corner circle reads on a light thumbnail. */
export const tileShade =
  "after:pointer-events-none after:absolute after:inset-0 after:bg-[linear-gradient(180deg,rgba(0,0,0,0.18),transparent_35%)] after:opacity-0 after:transition-opacity after:duration-150 after:content-[''] hover:after:opacity-100"

/** The tile's background: tinted with the accent while picked. */
export const tileBg = (picked: boolean) => (picked ? 'bg-[color-mix(in_srgb,var(--app-accent)_18%,var(--app-surface-2))]' : 'bg-surface-2')

/** The picked thumbnail shrinks into the tint. */
export const pickedImg = 'scale-[0.88] rounded-[6px]'

/** The corner circle's colours: the accent while picked, a light ring on a dark wash otherwise. */
export const checkTone = (picked: boolean) =>
  picked ? 'border-accent bg-accent text-white' : 'border-[rgba(255,255,255,0.9)] bg-[rgba(0,0,0,0.25)] text-transparent'

export function TileCheck({ picked, mode, onPick }: { picked: boolean; mode: boolean; onPick: (e: MouseEvent) => void }) {
  return (
    <span
      className={cn(
        'absolute top-1.5 left-1.5 z-2 grid size-5 place-items-center rounded-full border-2 shadow-[0_1px_3px_rgba(0,0,0,0.35)] transition-opacity duration-120',
        checkTone(picked),
        mode ? 'opacity-100' : 'opacity-0 group-hover/tile:opacity-100 group-focus-visible/tile:opacity-100',
      )}
      aria-hidden="true"
      onClick={(e) => {
        e.stopPropagation()
        onPick(e)
      }}
    >
      <Icon name="check" size={12} />
    </span>
  )
}

/** A favourite's heart in the bottom-right corner. Pointing at any tile offers it; clicking it gives or takes it
 *  (with a mouse only, and not in select mode: a tap there opens or picks the photo). */
export function TileHeart({ on, mode, onToggle }: { on: boolean; mode: boolean; onToggle: () => void }) {
  if (!on && mode) return null
  return (
    <span
      className={cn(
        'absolute right-0.5 bottom-0.5 z-2 grid size-7 place-items-center text-white [&_svg]:drop-shadow-[0_1px_2px_rgba(0,0,0,0.6)]',
        on ? '[&_svg]:fill-current' : 'opacity-0 group-hover/tile:opacity-100 touch:hidden',
        mode ? 'pointer-events-none' : 'touch:pointer-events-none',
      )}
      aria-hidden="true"
      onClick={(e) => {
        e.stopPropagation()
        onToggle()
      }}
    >
      <Icon name="heart" size={15} />
    </span>
  )
}

/** Picks (or unpicks) a whole section; shown on hover of its `group/day` section, and always on touch screens. */
export function PickAll({ all, label, onClick }: { all: boolean; label: string; onClick: () => void }) {
  return (
    <button
      type="button"
      className={cn(
        'grid size-4.5 flex-none place-items-center rounded-full border-[1.5px] p-0 transition-opacity duration-120',
        all
          ? 'border-accent bg-accent text-white opacity-100'
          : 'border-muted bg-transparent text-transparent opacity-0 group-hover/day:opacity-100 focus-visible:opacity-100 touch:opacity-100',
      )}
      aria-pressed={all}
      aria-label={label}
      onClick={onClick}
    >
      <Icon name="check" size={11} />
    </button>
  )
}
