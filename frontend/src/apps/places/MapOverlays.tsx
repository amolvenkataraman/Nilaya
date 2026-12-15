// What floats over the places map: the photo heat map's filters, the add-place hint (or "Click the map to place
// the pin" with Cancel while adding), and the link to the photos taken in the visible area.
import { Link } from 'react-router'
import { cn, useExport } from '@nilaya/sdk'
import { buttonClass, Icon } from '@nilaya/sdk/ui'
import type { PhotoHeat } from './usePhotoHeat'
import { WITH_PHOTOS } from './placeText'

/** A label that gives way to its icon on phones. */
const label = 'max-md:hidden'

export function MapOverlays({
  heat,
  addMode,
  onCancelAdd,
  hint,
}: {
  heat: PhotoHeat
  addMode: boolean
  onCancelAdd: () => void
  /** The line shown when not adding. */
  hint: string
}) {
  // Photos' heat filters and its timeline link for an area (its exports); with Photos off, heat.on stays false.
  const HeatFilterControls = useExport('photos', 'HeatFilterControls')
  const photosInArea = useExport('photos', 'photosInArea')
  return (
    <>
      {heat.on && heat.filter && HeatFilterControls && (
        <fieldset
          className="absolute top-3 left-3 z-500 m-0 grid min-w-52 gap-1.5 rounded-md border-0 bg-[color-mix(in_srgb,var(--app-surface)_94%,transparent)] px-3 py-2 shadow-pop max-md:top-2 max-md:right-12 max-md:left-2"
          aria-label="Photo heat map"
        >
          <strong className="text-xs">Photo heat map</strong>
          {heat.fetching && <span className="spinner absolute top-2 right-2" role="status" aria-label="Loading" />}
          <HeatFilterControls f={heat.filter} set={heat.setFilter} enabled={heat.on} />
          <span className="text-xs text-muted tabular-nums">{heat.total.toLocaleString()} photos in view</span>
        </fieldset>
      )}
      <p
        className={cn(
          'absolute bottom-13 left-1/2 z-500 -translate-x-1/2 rounded-full px-2.5 py-1 text-xs whitespace-nowrap shadow-pop max-md:hidden',
          addMode
            ? 'bg-accent font-medium text-accent-fg'
            : 'pointer-events-none bg-[color-mix(in_srgb,var(--app-surface)_90%,transparent)] text-muted',
        )}
      >
        {addMode ? (
          <>
            Click the map to place the pin ·{' '}
            <button type="button" className="cursor-pointer border-0 bg-transparent p-0 text-inherit underline" onClick={onCancelAdd}>
              Cancel (Esc)
            </button>
          </>
        ) : (
          hint
        )}
      </p>
      {WITH_PHOTOS && heat.box && photosInArea && (
        <Link
          className={buttonClass({
            size: 'sm',
            className: cn(
              'absolute top-3 right-3 z-500 bg-surface shadow-pop hover:no-underline max-md:w-8 max-md:justify-center max-md:px-0',
              heat.on && 'max-md:top-auto max-md:bottom-3',
            ),
          })}
          to={photosInArea(heat.box.north, heat.box.south, heat.box.east, heat.box.west)}
          title="Photos taken in the visible area"
        >
          <Icon name="photo" size={14} />
          <span className={label}>Photos in this area</span>
        </Link>
      )}
    </>
  )
}
