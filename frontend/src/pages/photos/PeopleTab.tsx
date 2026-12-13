// Photos › Browse › People: the account's people, named ones first, then the ones still to name, with "Same
// person?" pairs over them; hidden people and hidden faces folded away (Hidden), where a hidden face can be shown
// again. Pick people (the check on a face, a long-press, or Select) to merge them. ⋯ › Face scanning: which
// libraries faces are looked for in (their owners and editors switch it).
import { useQuery } from '@tanstack/react-query'
import { type ReactNode, useState } from 'react'
import { Icon } from '../../components/Icon'
import { toast } from '../../components/toast'
import { Button, buttonClass, Confirm, Dialog, EmptyState, Menu, MenuItem, PanelRow, QueryView, Switch } from '../../components/ui'
import { cn } from '../../lib/cn'
import { plural } from '../../lib/format'
import type { Library } from '../../lib/types'
import { useLibraries } from './actions'
import { FacePicker, FacePickerSkeleton } from './FacePicker'
import { hiddenFacesQuery, type PhotoPerson, usePeople, useLibraryFaces, usePlaceFaces } from './people'
import { MergeDialog } from './PersonDialogs'
import { peopleGrid, PersonTile } from './PersonTile'
import { SamePeople } from './SamePeople'
import { pulse } from './skeleton'

const section = 'mb-2 text-xs font-semibold text-muted'

/** `filter` (lower case) narrows people by name; `search` is the box typing it, shown with the actions. */
export function PeopleTab({ filter, search }: { filter: string; search: ReactNode }) {
  const q = usePeople()
  const [scanning, setScanning] = useState(false)
  const [showHidden, setShowHidden] = useState(false)
  const [selecting, setSelecting] = useState(false)
  const [picked, setPicked] = useState<number[]>([])
  const [merging, setMerging] = useState<PhotoPerson[] | null>(null)
  const all = q.data?.people ?? []
  const match = all.filter((p) => !filter || p.name.toLowerCase().includes(filter))
  const shown = match.filter((p) => !p.hidden)
  const hidden = match.filter((p) => p.hidden)
  const named = shown.filter((p) => p.name)
  const unnamed = shown.filter((p) => !p.name)
  const hiddenCount = all.filter((p) => p.hidden).length + (q.data?.hidden_faces ?? 0)
  const select = selecting || picked.length > 0
  const toggle = (id: number) => setPicked((ids) => (ids.includes(id) ? ids.filter((i) => i !== id) : [...ids, id]))
  const stop = () => {
    setSelecting(false)
    setPicked([])
  }
  const group = (title: string | undefined, people: PhotoPerson[]) => (
    <Group title={title} people={people} picked={picked} selecting={select} onSelect={toggle} />
  )
  return (
    <>
      {select ? (
        <div
          className="sticky top-[calc(var(--topbar-h)+0.25rem)] z-20 mb-3 flex items-center gap-1.5 rounded-md border border-border bg-surface px-2 py-1.5 shadow-pop"
          role="toolbar"
          aria-label="Selected people"
        >
          <Button variant="ghost" size="sm" icon onClick={stop} aria-label="Cancel selection" title="Cancel">
            <Icon name="x" />
          </Button>
          <strong className="tabular-nums">{picked.length ? `${picked.length} selected` : 'Pick people to merge'}</strong>
          <span className="flex-1" />
          <Button
            size="sm"
            variant="primary"
            disabled={picked.length < 2}
            onClick={() => setMerging(picked.flatMap((id) => all.find((p) => p.id === id) ?? []))}
            title="Merge them into one person"
          >
            <Icon name="users" size={14} />
            Merge
          </Button>
        </div>
      ) : (
        <div className="mb-3 flex items-center gap-1.5">
          {search}
          <span className="flex-1" />
          {all.length > 1 && (
            <Button size="sm" onClick={() => setSelecting(true)} title="Pick people to merge">
              <Icon name="check" size={14} />
              <span className="max-md:hidden">Select</span>
            </Button>
          )}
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
        </div>
      )}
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
      ) : !all.length ? (
        <EmptyState icon="users" className="mt-6">
          <p className="max-w-[34rem]">
            No people yet. Faces are looked for in your libraries' photos and videos in the background, here on this server; someone becomes
            a person here once they're in three or more of them. Your people and the names you give them are yours alone.
          </p>
          {q.data?.unavailable && <p className="mt-1 text-xs">This server doesn't look for faces right now: {q.data.unavailable}.</p>}
        </EmptyState>
      ) : !shown.length && !showHidden ? (
        <p className="p-4 text-sm text-muted">{filter ? 'No matches.' : 'Everyone is hidden: Hidden shows them.'}</p>
      ) : (
        <>
          {!filter && !select && <SamePeople pairs={q.data?.same ?? []} people={all} />}
          {group(unnamed.length ? 'Named' : undefined, named)}
          {group(named.length ? 'Not named yet' : undefined, unnamed)}
          {showHidden && (
            <>
              {group('Hidden people', hidden)}
              {(q.data?.hidden_faces ?? 0) > 0 && !filter && <HiddenFaces />}
            </>
          )}
        </>
      )}
      {scanning && <ScanningDialog onClose={() => setScanning(false)} />}
      {merging && <MergeDialog people={merging} onClose={() => setMerging(null)} onMerged={stop} />}
    </>
  )
}

function Group({
  title,
  people,
  picked,
  selecting,
  onSelect,
}: {
  title?: string
  people: PhotoPerson[]
  picked: number[]
  selecting: boolean
  onSelect: (id: number) => void
}) {
  if (!people.length) return null
  return (
    <section className="mb-6">
      {title && <h2 className={section}>{title}</h2>}
      <div className={peopleGrid}>
        {people.map((p) => (
          <PersonTile
            key={p.id}
            person={p}
            to={`/photos/people/${p.id}`}
            picked={picked.includes(p.id)}
            selecting={selecting}
            onSelect={() => onSelect(p.id)}
          />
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
