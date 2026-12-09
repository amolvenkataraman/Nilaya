// Photos › People › one person: a banner (face, name or "Name this person", the linked contact, counts; name,
// merge, hide) over their photos as the usual stream, or their faces to check (?view=faces).
import { useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import { Icon } from '../../components/Icon'
import { Button, buttonClass, chipClass, Menu, MenuItem, pageClass, PageHead, Segmented } from '../../components/ui'
import { plural } from '../../lib/format'
import { FaceThumb } from './FaceThumb'
import { FacesReview } from './FacesReview'
import { personName, useMergePerson, usePeople, useUpdatePerson } from './people'
import { NameDialog, PersonPicker } from './PersonDialogs'
import { PhotoStream, type Zoom } from './PhotoStream'

/** Button labels give way to icons on phones. */
const label = 'max-md:hidden'

export function PersonPage({ zoom }: { zoom: Zoom }) {
  const id = Number(useParams().id)
  const people = usePeople()
  const person = people.data?.people.find((p) => p.id === id)
  const [params, setParams] = useSearchParams()
  const view = params.get('view') === 'faces' ? 'faces' : 'photos'
  const [naming, setNaming] = useState(false)
  const [merging, setMerging] = useState(false)
  const hide = useUpdatePerson(id)
  const merge = useMergePerson()
  const navigate = useNavigate()
  if (!person)
    return (
      <div className={pageClass(true)}>
        <PageHead back="/photos/people" title={people.isPending ? 'Person' : 'Not found'} />
        {!people.isPending && <p className="text-sm text-muted">This person isn't one of yours, or was merged into someone else.</p>}
      </div>
    )
  const name = personName(person)
  return (
    <div className={pageClass(true)}>
      <header className="mb-4 flex items-center gap-3.5 rounded-md border border-border bg-surface p-3 max-md:flex-wrap max-md:gap-2.5 max-md:p-2.5">
        <Link
          to="/photos/people"
          className={buttonClass({ variant: 'ghost', icon: true, className: 'max-md:hidden' })}
          aria-label="Back to people"
          title="Back to people"
        >
          <Icon name="chevronLeft" size={18} />
        </Link>
        {person.cover ? (
          <FaceThumb
            src={person.cover.thumb_url}
            box={person.cover.box}
            aspect={person.cover.aspect}
            lazy={false}
            className="size-18 rounded-full border border-border max-md:size-14"
          />
        ) : (
          <span className="grid size-18 flex-none place-items-center rounded-full bg-surface-2 text-muted max-md:size-14">
            <Icon name="user" size={28} />
          </span>
        )}
        <div className="grid min-w-0 flex-1 gap-0.75">
          <div className="flex min-w-0 items-center gap-2 max-md:flex-wrap max-md:gap-y-1">
            <h1 className="m-0 min-w-0 overflow-hidden text-ellipsis whitespace-nowrap">
              {person.name ? (
                person.name
              ) : (
                <button
                  type="button"
                  className="cursor-pointer border-0 bg-transparent p-0 text-muted hover:text-accent"
                  onClick={() => setNaming(true)}
                >
                  Name this person
                </button>
              )}
            </h1>
            {person.contact_id && (
              <Link
                className={chipClass({ tone: 'accent', interactive: true })}
                to={`/contacts?person=${person.contact_id}`}
                title="Open the contact"
              >
                <Icon name="user" size={12} />
                Contact
              </Link>
            )}
            {person.hidden && <span className={chipClass({ tone: 'warning' })}>Hidden from People</span>}
          </div>
          <p className="m-0 text-xs text-muted tabular-nums">
            {plural(person.photos, 'photo')} · {plural(person.faces, 'face')}
          </p>
        </div>
        <div className="flex flex-none items-center gap-1.5 max-md:basis-full">
          <Segmented
            label="Show"
            value={view}
            onChange={(v) => setParams(v === 'faces' ? { view: 'faces' } : {}, { replace: true })}
            options={[
              { value: 'photos', icon: 'photo', label: <span className={label}>Photos</span>, title: 'Photos' },
              { value: 'faces', icon: 'user', label: <span className={label}>Faces</span>, title: 'Check their faces' },
            ]}
          />
          <Button size="sm" onClick={() => setNaming(true)} aria-label={person.name ? 'Rename' : 'Name'}>
            <Icon name="edit" size={14} />
            <span className={label}>{person.name ? 'Rename' : 'Name'}</span>
          </Button>
          <Menu
            align="end"
            label="More person actions"
            trigger={(p) => (
              <button
                {...p}
                type="button"
                className={buttonClass({ variant: 'ghost', size: 'sm', icon: true })}
                aria-label="More person actions"
                title="More"
              >
                <Icon name="more" size={16} />
              </button>
            )}
          >
            {(close) => (
              <>
                <MenuItem
                  icon="users"
                  onClick={() => {
                    close()
                    setMerging(true)
                  }}
                >
                  Merge with someone…
                </MenuItem>
                <MenuItem
                  icon={person.hidden ? 'eye' : 'eyeOff'}
                  onClick={() => {
                    close()
                    hide.mutate({ hidden: !person.hidden })
                  }}
                >
                  {person.hidden ? 'Show on People' : 'Hide from People'}
                </MenuItem>
              </>
            )}
          </Menu>
        </div>
      </header>
      {view === 'faces' ? (
        <FacesReview person={person} />
      ) : (
        <PhotoStream
          queryKey={['photos', 'person', id]}
          path={`photos/people/${id}/photos`}
          zoom={zoom}
          empty="No photos of this person in your libraries."
        />
      )}
      {naming && <NameDialog person={person} onClose={() => setNaming(false)} />}
      {merging && (
        <PersonPicker
          title={`Merge ${name} with…`}
          exclude={person.id}
          action="Merge"
          pending={merge.isPending}
          onPick={(t) =>
            'id' in t &&
            merge.mutate(
              { id: person.id, into: t.id },
              {
                onSuccess: (p) => {
                  setMerging(false)
                  navigate(`/photos/people/${p.id}`, { replace: true })
                },
              },
            )
          }
          onClose={() => setMerging(false)}
        />
      )}
    </div>
  )
}
