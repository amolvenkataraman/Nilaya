// One person as a round face with the name and photo count under it: the People grid, and the pickers that
// choose a person (merge, move faces). A link when given `to`, a button when given `onClick`. A link given `onSelect`
// can be picked too (to merge): its check on hover, a long-press, or any click while `selecting`.
import { Link } from 'react-router'
import { Icon } from '../../components/Icon'
import { cn } from '../../lib/cn'
import { plural } from '../../lib/format'
import { useLongPress } from '../../lib/useLongPress'
import { FaceThumb } from './FaceThumb'
import { type PhotoPerson, personName } from './people'

const tile = 'group/person grid min-w-0 justify-items-center gap-1 rounded-md p-1 text-center text-fg no-underline'
const face =
  'aspect-square w-full max-w-36 rounded-full border border-border transition-transform duration-200 ease-out group-hover/person:scale-[1.03]'
const ring = 'outline-3 outline-offset-2 outline-accent outline-solid'

export function PersonTile({
  person,
  to,
  onClick,
  picked = false,
  onSelect,
  selecting = false,
}: {
  person: PhotoPerson
  to?: string
  onClick?: () => void
  picked?: boolean
  onSelect?: () => void
  selecting?: boolean
}) {
  const press = useLongPress(() => onSelect?.())
  const body = (
    <>
      {person.cover ? (
        <FaceThumb src={person.cover.thumb_url} box={person.cover.box} aspect={person.cover.aspect} className={cn(face, picked && ring)} />
      ) : (
        <span className={cn(face, picked && ring, 'grid place-items-center bg-surface-2 text-muted')}>
          <Icon name="user" size={28} />
        </span>
      )}
      <span className={cn('mt-0.5 w-full truncate text-sm font-semibold', !person.name && 'font-normal text-muted')}>
        {person.name || 'Add a name'}
      </span>
      <span className="text-xs text-muted tabular-nums">{plural(person.photos, 'photo')}</span>
    </>
  )
  if (to)
    return (
      <Link
        to={to}
        className={cn(tile, 'relative select-none [-webkit-touch-callout:none]')}
        title={personName(person)}
        aria-pressed={selecting ? picked : undefined}
        onClick={(e) => {
          if (press.consumed()) return e.preventDefault() // the long-press picked it
          if (selecting && onSelect) {
            e.preventDefault()
            onSelect()
          }
        }}
        {...(onSelect ? press.handlers : {})}
      >
        {body}
        {onSelect && (
          <span
            className={cn(
              'absolute top-1.5 left-1.5 z-1 grid size-6 cursor-pointer place-items-center rounded-full border-2 shadow-[0_1px_3px_rgba(0,0,0,0.35)] transition-opacity duration-120',
              picked ? 'border-accent bg-accent text-white' : 'border-[rgba(255,255,255,0.9)] bg-[rgba(0,0,0,0.25)] text-transparent',
              selecting ? 'opacity-100' : 'opacity-0 group-hover/person:opacity-100 group-focus-visible/person:opacity-100',
            )}
            aria-hidden="true"
            onClick={(e) => {
              e.preventDefault()
              e.stopPropagation()
              onSelect()
            }}
          >
            <Icon name="check" size={13} />
          </span>
        )}
      </Link>
    )
  return (
    <button
      type="button"
      className={cn(tile, 'cursor-pointer border-0 bg-transparent hover:bg-hover', picked && 'bg-accent-soft hover:bg-accent-soft')}
      onClick={onClick}
      aria-pressed={picked}
      title={personName(person)}
    >
      {body}
    </button>
  )
}

/** The grid PersonTiles sit in. */
export const peopleGrid = 'grid grid-cols-[repeat(auto-fill,minmax(8.5rem,1fr))] gap-x-3 gap-y-4 max-md:grid-cols-3 max-md:gap-x-2'
