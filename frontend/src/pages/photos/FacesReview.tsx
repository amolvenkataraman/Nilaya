// A person's faces, to check what grouping did: suggested ones (placed automatically), confirmed ones and the
// ones rejected ("not this person": never put back by grouping). Pick faces to confirm them, reject them, move
// them to someone else (or someone new), hide them (nobody: someone in the background) or make one the cover.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { toast } from '../../components/toast'
import { Button, QueryView } from '../../components/ui'
import { plural } from '../../lib/format'
import { FacePicker, FacePickerSkeleton } from './FacePicker'
import { type PersonFace, type PhotoPerson, personFacesQuery, personName, usePlaceFaces, useUpdatePerson } from './people'
import { PersonPicker } from './PersonDialogs'

const GROUPS: [PersonFace['source'], string][] = [
  ['auto', 'Suggested'],
  ['confirmed', 'Confirmed'],
  ['rejected', 'Not this person'],
]
const DONE = { confirm: 'confirmed', reject: 'taken off', hide: 'hidden' } as const

export function FacesReview({ person }: { person: PhotoPerson }) {
  const q = useQuery(personFacesQuery(person.id))
  const place = usePlaceFaces()
  const cover = useUpdatePerson(person.id)
  const [moving, setMoving] = useState<{ ids: number[]; clear: () => void } | null>(null)
  const name = personName(person)
  const act = (
    action: keyof typeof DONE,
    ids: number[],
    clear?: () => void,
    target: { person?: number; name?: string } = { person: person.id },
  ) =>
    place.mutate(
      { ids, action, person: target.person ?? null, name: target.name ?? '' },
      {
        onSuccess: (r) => {
          clear?.()
          setMoving(null)
          toast.show(`${plural(r.count, 'face')} ${action === 'reject' ? `taken off ${name}` : DONE[action]}`)
        },
      },
    )
  return (
    <QueryView query={q} skeleton={<FacePickerSkeleton />}>
      {(faces) => {
        const suggested = faces.filter((f) => f.source === 'auto').map((f) => f.id)
        return (
          <div className="pb-16">
            <FacePicker
              groups={GROUPS.map(([source, title]) => ({
                key: source,
                title,
                faces: faces.filter((f) => f.source === source),
                dim: source === 'rejected',
              }))}
              hint="Pick faces to confirm them, take them off this person, move them to someone else or hide them."
              idle={
                suggested.length > 0 && (
                  <Button size="sm" disabled={place.isPending} onClick={() => act('confirm', suggested)}>
                    <Icon name="check" size={14} />
                    Confirm all {suggested.length} suggested
                  </Button>
                )
              }
              actions={(ids, clear) => (
                <>
                  <Button size="sm" variant="primary" disabled={place.isPending} onClick={() => act('confirm', ids, clear)}>
                    <Icon name="check" size={14} />
                    This is {name}
                  </Button>
                  <Button size="sm" disabled={place.isPending} onClick={() => act('reject', ids, clear)}>
                    <Icon name="x" size={14} />
                    Not {name}
                  </Button>
                  <Button size="sm" disabled={place.isPending} onClick={() => setMoving({ ids, clear })}>
                    <Icon name="arrowRight" size={14} />
                    Move to…
                  </Button>
                  <Button
                    size="sm"
                    disabled={place.isPending}
                    onClick={() => act('hide', ids, clear)}
                    title="Nobody: left out of People and never suggested again (Browse › People › Hidden shows them)"
                  >
                    <Icon name="eyeOff" size={14} />
                    Hide
                  </Button>
                  {ids.length === 1 && (
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={cover.isPending || faces.find((f) => f.id === ids[0])?.source === 'rejected'}
                      onClick={() => cover.mutate({ cover_id: ids[0] }, { onSuccess: clear })}
                    >
                      <Icon name="photo" size={14} />
                      Use as cover
                    </Button>
                  )}
                </>
              )}
            />
            {moving && (
              <PersonPicker
                title={`Move ${plural(moving.ids.length, 'face')} to…`}
                exclude={person.id}
                action="Move"
                allowNew
                pending={place.isPending}
                onPick={(t) => act('confirm', moving.ids, moving.clear, 'id' in t ? { person: t.id } : { name: t.name })}
                onClose={() => setMoving(null)}
              />
            )}
          </div>
        )
      }}
    </QueryView>
  )
}
