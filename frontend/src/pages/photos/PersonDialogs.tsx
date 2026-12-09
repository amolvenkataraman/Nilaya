// The dialogs of a person in Photos › People: naming (typed, or one of your contacts, whose name it then
// follows) and picking another person (merge into them, or move faces to them or to someone new).
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { Avatar, Button, Dialog, DialogCancel, Input, useDebounced } from '../../components/ui'
import { avatarSrc, usePeopleSearch } from '../contacts/api'
import { type PhotoPerson, personName, usePeople, useUpdatePerson } from './people'
import { peopleGrid, PersonTile } from './PersonTile'

const row =
  'flex w-full items-center gap-2 rounded-sm border-0 bg-transparent px-2 py-1.25 text-left text-sm text-fg hover:bg-hover disabled:opacity-60'

export function NameDialog({ person, onClose }: { person: PhotoPerson; onClose: () => void }) {
  const save = useUpdatePerson(person.id)
  const [name, setName] = useState(person.contact_id ? '' : person.name)
  const q = useDebounced(name.trim(), 250)
  const contacts = usePeopleSearch(q)
  const done = { onSuccess: onClose }
  return (
    <Dialog
      open
      onClose={onClose}
      title={person.name ? `Rename ${person.name}` : 'Name this person'}
      width="28rem"
      footer={
        <>
          <DialogCancel />
          <Button
            variant="primary"
            disabled={save.isPending || !name.trim()}
            onClick={() => save.mutate({ name: name.trim(), contact_id: null }, done)}
          >
            Save name
          </Button>
        </>
      }
    >
      <form
        className="grid gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          if (name.trim()) save.mutate({ name: name.trim(), contact_id: null }, done)
        }}
      >
        {person.contact_id && (
          <p className="flex items-center gap-2 rounded-sm bg-surface-2 px-2.5 py-1.5 text-sm">
            <Icon name="link" size={14} className="text-muted" />
            <span className="min-w-0 flex-1 truncate">
              Linked to your contact <strong>{person.name}</strong>
            </span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => save.mutate({ contact_id: null, name: person.name })}
              disabled={save.isPending}
            >
              Unlink
            </Button>
          </p>
        )}
        <Input
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="A name, or search your contacts"
          aria-label="Name"
          autoFocus
          autoComplete="off"
          maxLength={128}
        />
        <p className="text-xs text-muted">
          Linked to a contact, the person goes by the contact's name, and the contact shows their photos.
        </p>
        {q.length >= 2 && (
          <ul className="grid max-h-60 gap-px overflow-y-auto">
            {contacts.isFetching && !contacts.data ? (
              <li className="px-2 py-1.5 text-sm text-muted">Searching contacts…</li>
            ) : contacts.data?.items.length ? (
              contacts.data.items.map((c) => (
                <li key={c.id}>
                  <button type="button" className={row} disabled={save.isPending} onClick={() => save.mutate({ contact_id: c.id }, done)}>
                    <Avatar name={c.name} src={avatarSrc(c)} size={1.5} />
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
