// A person's faces, to check what grouping did: suggested ones (placed automatically), confirmed ones and the
// ones rejected ("not this person": never put back by grouping). Pick faces to confirm them, reject them,
// move them to someone else (or someone new) or make one the cover.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { toast } from '../../components/toast'
import { Button, QueryView } from '../../components/ui'
import { cn } from '../../lib/cn'
import { fmtDate } from '../../lib/dates'
import { plural } from '../../lib/format'
import { FaceThumb } from './FaceThumb'
import { type PersonFace, type PhotoPerson, personFacesQuery, personName, usePlaceFaces, useUpdatePerson } from './people'
import { PersonPicker } from './PersonDialogs'
import { pulse } from './skeleton'

const GROUPS: [PersonFace['source'], string][] = [
  ['auto', 'Suggested'],
  ['confirmed', 'Confirmed'],
  ['rejected', 'Not this person'],
]
const grid = 'grid grid-cols-[repeat(auto-fill,minmax(6.5rem,1fr))] gap-2 max-md:grid-cols-4 max-md:gap-1.5'

export function FacesReview({ person }: { person: PhotoPerson }) {
  const q = useQuery(personFacesQuery(person.id))
  const place = usePlaceFaces()
  const cover = useUpdatePerson(person.id)
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [moving, setMoving] = useState(false)
  const name = personName(person)
  const toggle = (id: number) =>
    setPicked((s) => {
      const n = new Set(s)
      if (n.has(id)) n.delete(id)
      else n.add(id)
      return n
    })
  const act = (action: 'confirm' | 'reject', ids: number[], target: { person?: number; name?: string } = { person: person.id }) =>
    place.mutate(
      { ids, action, person: target.person ?? null, name: target.name ?? '' },
      {
        onSuccess: (r) => {
          setPicked(new Set())
          setMoving(false)
          toast.show(`${plural(r.count, 'face')} ${action === 'reject' ? `taken off ${name}` : 'confirmed'}`)
        },
      },
    )
  const ids = [...picked]
  return (
    <QueryView
      query={q}
      skeleton={
        <div className={grid}>
          {Array.from({ length: 12 }, (_, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: placeholders have no identity
            <span key={i} className={cn(pulse, 'aspect-square rounded-md')} />
          ))}
        </div>
      }
    >
      {(faces) => {
        const suggested = faces.filter((f) => f.source === 'auto').map((f) => f.id)
        return (
          <div className="grid gap-4 pb-16">
            <div className="flex flex-wrap items-center gap-2 text-sm text-muted">
              <span className="flex-1">
                {picked.size
                  ? `${plural(picked.size, 'face')} picked`
                  : 'Pick faces to confirm them, take them off this person or move them to someone else.'}
              </span>
              {picked.size > 0 ? (
                <>
                  <Button size="sm" variant="primary" disabled={place.isPending} onClick={() => act('confirm', ids)}>
                    <Icon name="check" size={14} />
                    This is {name}
                  </Button>
                  <Button size="sm" disabled={place.isPending} onClick={() => act('reject', ids)}>
                    <Icon name="x" size={14} />
                    Not {name}
                  </Button>
                  <Button size="sm" disabled={place.isPending} onClick={() => setMoving(true)}>
                    <Icon name="arrowRight" size={14} />
                    Move to…
                  </Button>
                  {picked.size === 1 && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={cover.isPending || faces.find((f) => f.id === ids[0])?.source === 'rejected'}
                      onClick={() => cover.mutate({ cover_id: ids[0] }, { onSuccess: () => setPicked(new Set()) })}
                    >
                      <Icon name="photo" size={14} />
                      Use as cover
                    </Button>
                  )}
                  <Button size="sm" variant="ghost" onClick={() => setPicked(new Set())}>
                    Clear
                  </Button>
                </>
              ) : (
                suggested.length > 0 && (
                  <Button size="sm" disabled={place.isPending} onClick={() => act('confirm', suggested)}>
                    <Icon name="check" size={14} />
                    Confirm all {suggested.length} suggested
                  </Button>
                )
              )}
            </div>
            {GROUPS.map(([source, title]) => {
              const list = faces.filter((f) => f.source === source)
              if (!list.length) return null
              return (
                <section key={source}>
                  <h2 className="mb-2 text-xs font-semibold text-muted">
                    {title} <span className="font-normal tabular-nums">{list.length}</span>
                  </h2>
                  <div className={grid}>
                    {list.map((f) => (
                      <button
                        key={f.id}
                        type="button"
                        className={cn(
                          'relative cursor-pointer rounded-md border-0 bg-transparent p-0 outline-offset-2',
                          picked.has(f.id) && 'outline-2 outline-accent outline-solid',
                        )}
                        aria-pressed={picked.has(f.id)}
                        onClick={() => toggle(f.id)}
                        title={f.date_taken ? fmtDate(new Date(f.date_taken), { dateStyle: 'medium' }) : undefined}
                      >
                        <FaceThumb
                          src={f.thumb_url}
                          box={f.box}
                          aspect={f.aspect}
                          className={cn('aspect-square w-full rounded-md', source === 'rejected' && 'opacity-45 grayscale')}
                        />
                        {picked.has(f.id) && (
                          <span className="absolute top-1 right-1 grid size-5 place-items-center rounded-full bg-accent text-white">
                            <Icon name="check" size={12} />
                          </span>
                        )}
                      </button>
                    ))}
                  </div>
                </section>
              )
            })}
            {moving && (
              <PersonPicker
                title={`Move ${plural(picked.size, 'face')} to…`}
                exclude={person.id}
                action="Move"
                allowNew
                pending={place.isPending}
                onPick={(t) => act('confirm', ids, 'id' in t ? { person: t.id } : { name: t.name })}
                onClose={() => setMoving(false)}
              />
            )}
          </div>
        )
      }}
    </QueryView>
  )
}
