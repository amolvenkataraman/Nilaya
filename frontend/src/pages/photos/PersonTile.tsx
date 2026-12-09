// One person as a round face with the name and photo count under it: the People grid, and the pickers that
// choose a person (merge, move faces). A link when given `to`, a button when given `onClick`.
import { Link } from 'react-router'
import { Icon } from '../../components/Icon'
import { cn } from '../../lib/cn'
import { plural } from '../../lib/format'
import { FaceThumb } from './FaceThumb'
import { type PhotoPerson, personName } from './people'

const tile = 'group/person grid min-w-0 justify-items-center gap-1 rounded-md p-1 text-center text-fg hover:no-underline'
const face =
  'aspect-square w-full max-w-36 rounded-full border border-border transition-transform duration-200 ease-out group-hover/person:scale-[1.03]'

export function PersonTile({
  person,
  to,
  onClick,
  picked = false,
}: {
  person: PhotoPerson
  to?: string
  onClick?: () => void
  picked?: boolean
}) {
  const body = (
    <>
      {person.cover ? (
        <FaceThumb src={person.cover.thumb_url} box={person.cover.box} aspect={person.cover.aspect} className={face} />
      ) : (
        <span className={cn(face, 'grid place-items-center bg-surface-2 text-muted')}>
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
      <Link to={to} className={tile} title={personName(person)}>
        {body}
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
