// Photos › People: the account's people, named ones first, then the ones still to name; hidden people and hidden
// faces folded away (Hidden), where a hidden face can be shown again. ⋯ › Face scanning: which libraries faces are
// looked for in (their owners and editors switch it).
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { toast } from '../../components/toast'
import {
  Button,
  buttonClass,
  Confirm,
  Dialog,
  EmptyState,
  Menu,
  MenuItem,
  pageClass,
  PageHead,
  PanelRow,
  QueryView,
  Switch,
} from '../../components/ui'
import { cn } from '../../lib/cn'
import { plural } from '../../lib/format'
import type { Library } from '../../lib/types'
import { useLibraries } from './actions'
import { FacePicker, FacePickerSkeleton } from './FacePicker'
import { hiddenFacesQuery, type PhotoPerson, usePeople, useLibraryFaces, usePlaceFaces } from './people'
import { peopleGrid, PersonTile } from './PersonTile'
import { pulse } from './skeleton'

const section = 'mb-2 mt-5 text-xs font-semibold text-muted first:mt-0'

export function PeoplePage() {
  const q = usePeople()
  const [scanning, setScanning] = useState(false)
  const [showHidden, setShowHidden] = useState(false)
  const all = q.data?.people ?? []
  const shown = all.filter((p) => !p.hidden)
  const hidden = all.filter((p) => p.hidden)
  const named = shown.filter((p) => p.name)
  const unnamed = shown.filter((p) => !p.name)
  const hiddenCount = hidden.length + (q.data?.hidden_faces ?? 0)
  return (
    <div className={pageClass(true)}>
      <PageHead title="People" sub={q.data ? plural(shown.length, 'person', 'people') : undefined}>
        {hiddenCount > 0 && (
          <Button size="sm" pressed={showHidden} aria-pressed={showHidden} onClick={() => setShowHidden((s) => !s)}>
            <Icon name={showHidden ? 'eye' : 'eyeOff'} size={14} />
            <span className="max-md:hidden">Hidden</span> ({hiddenCount})
          </Button>
        )}
        <Menu
          align="end"
          label="More"
          trigger={(p) => (
            <button
              {...p}
              type="button"
              className={buttonClass({ variant: 'ghost', size: 'sm', icon: true })}
              aria-label="More"
              title="More"
            >
              <Icon name="more" size={16} />
            </button>
          )}
        >
          {(close) => (
            <MenuItem
              icon="layers"
              onClick={() => {
                close()
                setScanning(true)
              }}
            >
              Face scanning…
            </MenuItem>
          )}
        </Menu>
      </PageHead>
      {q.isPending ? (
        <div className={peopleGrid}>
          {Array.from({ length: 8 }, (_, i) => (
            // biome-ignore lint/suspicious/noArrayIndexKey: placeholders have no identity
            <span key={i} className="grid justify-items-center gap-2 p-1">
              <span className={cn(pulse, 'aspect-square w-full max-w-36 rounded-full')} />
              <span className={cn(pulse, 'h-3 w-3/5 rounded-xs')} />
            </span>
          ))}
        </div>
      ) : !shown.length && !showHidden ? (
        <EmptyState icon="users" className="mt-6">
          <p className="max-w-[34rem]">
            No people yet. Faces are looked for in your libraries' photos and videos in the background, here on this server; someone becomes
            a person here once they're in three or more of them. Your people and the names you give them are yours alone.
          </p>
          {q.data?.unavailable && <p className="mt-1 text-xs">This server doesn't look for faces right now: {q.data.unavailable}.</p>}
        </EmptyState>
      ) : (
        <>
          <Group title={unnamed.length ? 'Named' : undefined} people={named} />
          <Group title={named.length ? 'Not named yet' : undefined} people={unnamed} />
          {showHidden && (
            <>
              <Group title="Hidden people" people={hidden} />
              {(q.data?.hidden_faces ?? 0) > 0 && <HiddenFaces />}
            </>
          )}
        </>
      )}
      {scanning && <ScanningDialog onClose={() => setScanning(false)} />}
    </div>
  )
}

function Group({ title, people }: { title?: string; people: PhotoPerson[] }) {
  if (!people.length) return null
  return (
    <section>
      {title && <h2 className={section}>{title}</h2>}
      <div className={peopleGrid}>
        {people.map((p) => (
          <PersonTile key={p.id} person={p} to={`/photos/people/${p.id}`} />
        ))}
      </div>
    </section>
  )
}

/** Faces you hid (nobody: never grouped). Pick some to show them again: they're grouped like new ones. */
function HiddenFaces() {
  const q = useQuery(hiddenFacesQuery)
  const place = usePlaceFaces()
  return (
    <section>
      <h2 className={section}>Hidden faces</h2>
      <QueryView query={q} skeleton={<FacePickerSkeleton />}>
        {(faces) => (
          <FacePicker
            groups={[{ key: 'hidden', faces }]}
            hint="Faces you hid are nobody and never suggested. Pick some to show them again."
            actions={(ids, clear) => (
              <Button
                size="sm"
                disabled={place.isPending}
                onClick={() =>
                  place.mutate(
                    { ids, action: 'show', person: null, name: '' },
                    {
                      onSuccess: (r) => {
                        clear()
                        toast.show(`${plural(r.count, 'face')} shown again`)
                      },
                    },
                  )
                }
              >
                <Icon name="eye" size={14} />
                Show again
              </Button>
            )}
          />
        )}
      </QueryView>
    </section>
  )
}

/** Which libraries faces are looked for in: switched by their owners and editors, shown to everyone. */
function ScanningDialog({ onClose }: { onClose: () => void }) {
  const libs = useLibraries().data ?? []
  const set = useLibraryFaces()
  const [stopping, setStopping] = useState<Library | null>(null)
  return (
    <Dialog open onClose={onClose} title="Face scanning" width="28rem">
      <p className="mb-3 text-sm text-muted">
        Faces are looked for in the photos and videos of these libraries. Switch off one that doesn't need it (landscapes, documents): its
        faces are deleted, for everyone who sees it.
      </p>
      {libs.map((l) => {
        const manages = l.role === 'owner' || l.role === 'editor'
        return (
          <PanelRow key={l.id} label={l.name} help={manages ? undefined : `Its owners and editors switch this (you're a ${l.role}).`}>
            <Switch
              checked={l.faces}
              disabled={!manages || set.isPending}
              ariaLabel={`Look for faces in ${l.name}`}
              onChange={(faces) => (faces ? set.mutate({ id: l.id, faces }) : setStopping(l))}
            />
          </PanelRow>
        )
      })}
      <Confirm
        open={!!stopping}
        onClose={() => setStopping(null)}
        title={`Stop looking for faces in ${stopping?.name}?`}
        confirmLabel="Stop and delete its faces"
        body="The faces found in it are deleted for everyone who sees it, with who they were; people seen only there go unless they have a name. Your photos stay as they are. Switching it on again looks for its faces afresh."
        onConfirm={() => stopping && set.mutate({ id: stopping.id, faces: false })}
      />
    </Dialog>
  )
}
