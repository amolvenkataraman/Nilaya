// Photos › People: the account's people, named ones first, then the ones still to name, hidden ones folded
// away. Before faces are switched on it explains what switching them on does (biometric data: opt-in).
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { Button, buttonClass, Confirm, EmptyState, Menu, MenuItem, pageClass, PageHead } from '../../components/ui'
import { cn } from '../../lib/cn'
import { plural } from '../../lib/format'
import { type People, type PhotoPerson, usePeople, useSwitchFaces } from './people'
import { peopleGrid, PersonTile } from './PersonTile'
import { pulse } from './skeleton'

const section = 'mb-2 mt-5 text-xs font-semibold text-muted first:mt-0'

export function PeoplePage() {
  const q = usePeople()
  const turn = useSwitchFaces()
  const [stopping, setStopping] = useState(false)
  const [showHidden, setShowHidden] = useState(false)
  const all = q.data?.people ?? []
  const shown = all.filter((p) => !p.hidden)
  const hidden = all.filter((p) => p.hidden)
  const named = shown.filter((p) => p.name)
  const unnamed = shown.filter((p) => !p.name)
  const on = q.data?.enabled
  return (
    <div className={pageClass(true)}>
      <PageHead title="People" sub={on ? plural(shown.length, 'person', 'people') : undefined}>
        {on && (
          <>
            {hidden.length > 0 && (
              <Button size="sm" pressed={showHidden} aria-pressed={showHidden} onClick={() => setShowHidden((s) => !s)}>
                <Icon name={showHidden ? 'eye' : 'eyeOff'} size={14} />
                <span className="max-md:hidden">Hidden</span> ({hidden.length})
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
                  icon="trash"
                  danger
                  onClick={() => {
                    close()
                    setStopping(true)
                  }}
                >
                  Turn off faces and delete my face data
                </MenuItem>
              )}
            </Menu>
          </>
        )}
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
      ) : !on ? (
        <Intro data={q.data} pending={turn.isPending} onStart={() => turn.mutate(true)} />
      ) : !shown.length && !showHidden ? (
        <EmptyState icon="users" className="mt-6">
          <p className="max-w-[34rem]">
            No people yet. Faces are looked for in your photos in the background; someone becomes a person here once they're in three or
            more of them.
          </p>
          {q.data?.unavailable && <p className="mt-1 text-xs">This server can't look for faces right now: {q.data.unavailable}.</p>}
        </EmptyState>
      ) : (
        <>
          <Group title={unnamed.length ? 'Named' : undefined} people={named} />
          <Group title={named.length ? 'Not named yet' : undefined} people={unnamed} />
          {showHidden && <Group title="Hidden" people={hidden} />}
        </>
      )}
      <Confirm
        open={stopping}
        onClose={() => setStopping(false)}
        title="Turn off faces?"
        confirmLabel="Turn off and delete"
        body="Your people, their names and links to contacts, and every face only you had on are deleted. Your photos stay as they are. You can switch faces on again later; they're then looked for from scratch."
        onConfirm={() => turn.mutate(false)}
      />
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

/** What switching faces on does, and the switch. */
function Intro({ data, pending, onStart }: { data?: People; pending: boolean; onStart: () => void }) {
  return (
    <div className="mt-2 flex max-w-[40rem] items-start gap-4 rounded-md border border-border bg-surface px-5 py-4.5">
      <Icon name="users" size={24} className="mt-0.5 flex-none text-accent" />
      <div className="grid gap-2 text-sm leading-[1.5]">
        <strong className="text-base">Find the people in your photos</strong>
        <p className="text-muted">
          Nilaya looks for faces in the photos of your libraries and groups them by person, here on this server. You name people or link
          them to your contacts, then search for them alongside places and things.
        </p>
        <p className="text-muted">
          Faces are biometric data, so this stays off until you switch it on, and it's yours alone: nobody else sees your people or the
          names you give them, not even people you share albums with. Switching it off deletes all of your face data.
        </p>
        {data?.unavailable && <p className="text-xs text-warning">This server can't look for faces right now: {data.unavailable}.</p>}
        <div>
          <Button variant="primary" size="sm" onClick={onStart} disabled={pending || !!data?.unavailable}>
            <Icon name="users" size={14} />
            Switch faces on
          </Button>
        </div>
      </div>
    </div>
  )
}
