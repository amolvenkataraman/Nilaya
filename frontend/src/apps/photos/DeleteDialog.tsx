// Deleting photos: DeleteDialog moves them to Trash, where they can be restored for a while (and right away, from
// the toast). DeleteForGoodDialog, on the Trash page, is for good: typing DELETE confirms, since it can't be undone.
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { plural, post, toast } from '@nilaya/sdk'
import { Button, Confirm, Dialog, Field, Input } from '@nilaya/sdk/ui'
import { undoTrash, useTrash } from './trash'

export function DeleteDialog({ ids, onClose, onDone }: { ids: string[]; onClose: () => void; onDone: () => void }) {
  const qc = useQueryClient()
  const days = useTrash()?.keep_days ?? 30
  const n = ids.length
  const run = async () => {
    try {
      const { deleted } = await post<{ deleted: number }>('photos/delete', { ids })
      if (!deleted) toast.error('Nothing was deleted. You can only delete from libraries you own or edit.')
      else
        toast.show(
          `Moved ${plural(deleted, 'item')} to Trash${deleted < n ? ` (${n - deleted} skipped: libraries you can only view)` : ''}`,
          { action: undoTrash(qc, ids) },
        )
      onDone()
    } catch (e) {
      toast.fail(e)
    }
  }
  return (
    <Confirm
      open
      onClose={onClose}
      title={`Move ${plural(n, 'item')} to Trash?`}
      confirmLabel="Move to Trash"
      body={
        <>
          You can restore {n === 1 ? 'it' : 'them'} from Trash for {plural(days, 'day')}, albums and all. After that the files are deleted
          for good, including originals, RAW files and Live Photo clips.
        </>
      }
      onConfirm={run}
    />
  )
}

export function DeleteForGoodDialog({ title, onClose, onConfirm }: { title: string; onClose: () => void; onConfirm: () => void }) {
  const [typed, setTyped] = useState('')
  return (
    <Dialog
      open
      onClose={onClose}
      title={title}
      width="28rem"
      footer={
        <>
          <span className="flex-1" />
          <Button onClick={onClose}>Cancel</Button>
          <Button
            variant="solid-danger"
            disabled={typed !== 'DELETE'}
            onClick={() => {
              onConfirm()
              onClose()
            }}
          >
            Delete for good
          </Button>
        </>
      }
    >
      <p className="text-sm">This removes the files from disk, including originals, RAW files and Live Photo clips. It can't be undone.</p>
      <Field
        label={
          <>
            Type <strong>DELETE</strong> to confirm
          </>
        }
      >
        <Input value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus autoComplete="off" />
      </Field>
    </Dialog>
  )
}
