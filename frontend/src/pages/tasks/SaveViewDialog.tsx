// Save the current list's filters as a saved view, or rename one; viewFilters is what a view stores.
import { useState } from 'react'
import { Button, Dialog, DialogCancel, Field, Input } from '../../components/ui'
import type { TaskQuery } from '../../lib/queries'
import type { SavedView } from '../../lib/types'
import { useOpenCount } from '../../lib/useOpenCount'
import { useSaveView } from './api'

interface SaveViewProps {
  open: boolean
  params: TaskQuery | null
  view?: SavedView | null
  position?: number
  onClose: () => void
  onSaved: (v: SavedView) => void
}

/** Save the current list's filters as a new view, or rename `view`. Each opening starts from the view's name. */
export function SaveViewDialog(props: SaveViewProps) {
  return <SaveViewForm key={useOpenCount(props.open)} {...props} />
}

function SaveViewForm({ open, params, view, position, onClose, onSaved }: SaveViewProps) {
  const save = useSaveView()
  const [name, setName] = useState(view?.name ?? '')
  const dirty = !save.isPending && name.trim() !== (view?.name ?? '')
  const filters = viewFilters(params)
  const submit = () => {
    const n = name.trim()
    if (!n) return
    save.mutate(view ? { id: view.id, body: { name: n } } : { body: { name: n, filters, position: position ?? 0 } }, {
      onSuccess: (v) => {
        onClose()
        onSaved(v)
      },
    })
  }
  return (
    <Dialog
      open={open}
      onClose={onClose}
      dirty={dirty}
      title={view ? 'Rename view' : 'Save view'}
      width="26rem"
      footer={
        <>
          <span className="flex-1" />
          <DialogCancel />
          <Button variant="primary" disabled={!name.trim() || save.isPending} onClick={submit}>
            {view ? 'Save' : 'Save view'}
          </Button>
        </>
      }
    >
      <form
        className="grid gap-2"
        onSubmit={(e) => {
          e.preventDefault()
          submit()
        }}
      >
        <Field label="Name">
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} autoFocus />
        </Field>
        {!view && (
          <p className="text-xs text-muted">
            Saves the current list, search, filters and sort:{' '}
            {Object.entries(filters)
              .map(([k, v]) => `${k}=${v}`)
              .join(', ') || 'none'}
            .
          </p>
        )}
      </form>
    </Dialog>
  )
}

/** The list params worth storing in a saved view (no paging, no empties). */
export function viewFilters(params: TaskQuery | null): Record<string, string | number | boolean> {
  return Object.fromEntries(Object.entries(params ?? {}).filter(([k, v]) => v !== undefined && v !== '' && k !== 'limit')) as Record<
    string,
    string | number | boolean
  >
}
