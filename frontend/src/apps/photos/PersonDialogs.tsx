// The dialogs of people in Photos › Browse › People: naming (typed, or one of your contacts, whose name it then
// follows, while the photos.contacts integration is on), picking another person (merge with them, or move faces to
// them or to someone new) and merging some (which one is kept, and so which name).
import { useState } from 'react'
import { enabled, useExport } from '@nilaya/sdk'
import { Avatar, Button, Dialog, DialogCancel, Icon, Input, useDebounced } from '@nilaya/sdk/ui'
import { keeper, type FacePerson, personName, useMergePeople, usePeople, useUpdatePerson } from './people'
import { peopleGrid, PersonTile } from './PersonTile'

const LINKS = enabled('photos.contacts')
/** While Contacts is off (and so photos.contacts): no contacts to pick. */
const noPeople = () => ({ data: undefined, isFetching: false })
const row =
  'flex w-full items-center gap-2 rounded-sm border-0 bg-transparent px-2 py-1.25 text-left text-sm text-fg hover:bg-hover disabled:opacity-60'

export function NameDialog({ person, onClose }: { person: FacePerson; onClose: () => void }) {
  const save = useUpdatePerson(person.id)
  const [name, setName] = useState(person.contact_ref ? '' : person.name)
  const q = useDebounced(name.trim(), 250)
  // Contacts' name search and avatars (its exports).
  const contacts = (useExport('contacts', 'usePeopleSearch') ?? noPeople)(LINKS ? q : '')
  const avatarSrc = useExport('contacts', 'avatarSrc')
  const done = { onSuccess: onClose }
  // A typed name replaces a contact link; with the integration off there's none to see, so a link is left alone.
  const saveName = () => save.mutate({ name: name.trim(), ...(LINKS && { contact_ref: null }) }, done)
  return (
    <Dialog
      open
      onClose={onClose}
      title={person.name ? `Rename ${person.name}` : 'Name this person'}
      width="28rem"
      footer={
        <>
          <span className="flex-1" />
          <DialogCancel />
          <Button variant="primary" disabled={save.isPending || !name.trim()} onClick={saveName}>
            Save name
          </Button>
        </>
      }
    >
      <form
        className="grid gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim()) saveName()
        }}
      >
        {person.contact_ref && (
          <p className="flex items-center gap-2 rounded-sm bg-surface-2 px-2.5 py-1.5 text-sm">
            <Icon name="link" size={14} className="text-muted" />
            <span className="min-w-0 flex-1 truncate">
              Linked to your contact <strong>{person.name}</strong>
            </span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => save.mutate({ contact_ref: null, name: person.name })}
              disabled={save.isPending}
            >
              Unlink
            </Button>
          </p>
        )}
        <Input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder={LINKS ? 'A name, or search your contacts' : 'A name'}
          aria-label="Name"
          autoFocus
          autoComplete="off"
          maxLength={128}
        />
        {LINKS && (
          <p className="text-xs text-muted">
            Linked to a contact, the person goes by the contact's name, and the contact shows their photos.
          </p>
        )}
        {LINKS && q.length >= 2 && (
          <ul className="grid max-h-60 gap-px overflow-y-auto">
            {contacts.isFetching && !contacts.data ? (
              <li className="px-2 py-1.5 text-sm text-muted">Searching contacts…</li>
            ) : contacts.data?.items.length ? (
              contacts.data.items.map((c) => (
                <li key={c.id}>
                  <button type="button" className={row} disabled={save.isPending} onClick={() => save.mutate({ contact_ref: c.id }, done)}>
                    <Avatar name={c.name} src={avatarSrc?.(c)} size={1.5} />
                    <span className="min-w-0 flex-1 truncate">{c.name}</span>
                    <span className="text-xs text-muted">Link contact</span>
                  </button>
                </li>
              ))
            ) : (
              <li className="px-2 py-1.5 text-sm text-muted">No contact matches; save it as a name.</li>
            )}
          </ul>
        )}
      </form>
    </Dialog>
  )
}

/** Pick one of your other people (or, with `allowNew`, someone new with a name). */
export function PersonPicker({
  title,
  exclude,
  action,
  allowNew = false,
  pending = false,
  onPick,
  onClose,
}: {
  title: string
  exclude?: number
  action: string
  allowNew?: boolean
  pending?: boolean
  onPick: (target: { id: number } | { name: string }) => void
  onClose: () => void
}) {
  const people = (usePeople().data?.people ?? []).filter((p) => p.id !== exclude)
  const [picked, setPicked] = useState<number | null>(null)
  const [text, setText] = useState('')
  const find = text.trim().toLowerCase()
  const shown = find ? people.filter((p) => personName(p).toLowerCase().includes(find)) : people
  const target = picked !== null ? { id: picked } : allowNew && text.trim() ? { name: text.trim() } : null
  return (
    <Dialog
      open
      onClose={onClose}
      title={title}
      width="40rem"
      footer={
        <>
          <span className="flex-1" />
          <DialogCancel />
          <Button variant="primary" disabled={!target || pending} onClick={() => target && onPick(target)}>
            {picked === null && target ? `${action} “${text.trim()}” (new)` : action}
          </Button>
        </>
      }
    >
      <div className="grid gap-3">
        <Input
          type="search"
          value={text}
          onChange={(e) => {
            setText(e.target.value)
            setPicked(null)
          }}
          placeholder={allowNew ? 'Find someone, or type a new name' : 'Find someone'}
          aria-label="Find a person"
          autoFocus
          autoComplete="off"
          maxLength={128}
        />
        <div className="max-h-[55vh] overflow-y-auto">
          {shown.length ? (
            <div className={peopleGrid}>
              {shown.map((p) => (
                <PersonTile key={p.id} person={p} picked={picked === p.id} onClick={() => setPicked(p.id)} />
              ))}
            </div>
          ) : (
            <p className="p-2 text-sm text-muted">
              {allowNew && text.trim() ? 'Nobody by that name yet: they become a new person.' : 'Nobody else yet.'}
            </p>
          )}
        </div>
      </div>
    </Dialog>
  )
}

/** Merge people into one of them, picked here: the named one with most faces unless you say otherwise (two names:
 *  which is right?). The others' faces move to it; it keeps its name, contact and cover. */
export function MergeDialog({
  people,
  onClose,
  onMerged,
}: {
  people: FacePerson[]
  onClose: () => void
  onMerged?: (kept: FacePerson) => void
}) {
  const merge = useMergePeople()
  const [kept, setKept] = useState(() => keeper(people).id)
  const into = people.find((p) => p.id === kept) ?? people[0]
  const names = new Set(people.map((p) => p.name.toLowerCase()).filter(Boolean))
  return (
    <Dialog
      open
      onClose={onClose}
      title={names.size > 1 ? 'They have different names' : `Merge ${people.length} people`}
      width="34rem"
      footer={
        <>
          <span className="flex-1" />
          <DialogCancel />
          <Button
            variant="primary"
            disabled={merge.isPending}
            onClick={() =>
              merge.mutate(
                { into: into.id, people: people.filter((p) => p !== into).map((p) => p.id) },
                {
                  onSuccess: (p) => {
                    onClose()
                    onMerged?.(p)
                  },
                },
              )
            }
          >
            {into.name ? `Merge as ${into.name}` : 'Merge'}
          </Button>
        </>
      }
    >
      <p className="mb-3 text-sm text-muted">
        {names.size > 1 ? 'Which is right? The one you pick keeps its name' : 'Pick the one to keep: it keeps its name'} and cover; the
        others' faces all move to it.
      </p>
      <div className={peopleGrid}>
        {people.map((p) => (
          <PersonTile key={p.id} person={p} picked={p.id === into.id} onClick={() => setKept(p.id)} />
        ))}
      </div>
      <p className="mt-3 text-xs text-muted">Wrong? Open them, pick faces under Faces and Move to… someone else or someone new.</p>
    </Dialog>
  )
}
