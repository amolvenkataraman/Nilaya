// Create or edit a group of places (name, description, public), or delete it with its places.
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { Button, Confirm, Dialog, DialogCancel, Field, Input, Switch } from '../../components/ui'
import { type Group, useDeleteGroup, useSaveGroup } from './api'

export function GroupDialog({
  group,
  onClose,
  onDeleted,
  onCreated,
}: {
  group: Partial<Group>
  onClose: () => void
  onDeleted: (id: number) => void
  onCreated: (g: Group) => void
}) {
  const [name, setName] = useState(group.name ?? '')
  const [description, setDescription] = useState(group.description ?? '')
  const [isPublic, setPublic] = useState(!!group.is_public)
  const [confirm, setConfirm] = useState(false)
  const save = useSaveGroup()
  const remove = useDeleteGroup()
  const editing = group.id != null
  const dirty =
    !save.isPending && (name !== (group.name ?? '') || description !== (group.description ?? '') || isPublic !== !!group.is_public)
  const submit = () => {
    if (!name.trim()) return
    save.mutate(
      { id: group.id, body: { name: name.trim(), description: description.trim(), is_public: isPublic } },
      {
        onSuccess: (g) => {
          onClose()
          if (!editing) onCreated(g)
        },
      },
    )
  }
  return (
    <>
      <Dialog
        open
        onClose={onClose}
        dirty={dirty}
        title={editing ? 'Edit group' : 'New group'}
        width="28rem"
        footer={
          <>
            {editing && (
              <Button variant="danger" onClick={() => setConfirm(true)}>
                <Icon name="trash" size={14} />
                Delete
              </Button>
            )}
            <span className="flex-1" />
            <DialogCancel />
            <Button variant="primary" disabled={!name.trim() || save.isPending} onClick={submit}>
              {editing ? 'Save' : 'Create group'}
            </Button>
          </>
        }
      >
        <form
          className="grid gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            submit()
          }}
        >
          {!editing && <p className="text-xs text-muted">Places live in groups, for example "Favourites" or "Food".</p>}
          <Field label="Name">
            <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={200} autoFocus required />
          </Field>
          <Field label="Description">
            <Input value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} />
          </Field>
          <Switch checked={isPublic} onChange={setPublic} label="Visible to everyone on this server" />
          <button type="submit" hidden />
        </form>
      </Dialog>
      <Confirm
        open={confirm}
        title={`Delete "${group.name}"?`}
        body={`This also deletes the ${group.count ?? 0} ${group.count === 1 ? 'place' : 'places'} in it.`}
        onClose={() => setConfirm(false)}
        onConfirm={() =>
          remove.mutate(group as Group, {
            onSuccess: () => {
              if (group.id != null) onDeleted(group.id)
              onClose()
            },
          })
        }
      />
    </>
  )
}
