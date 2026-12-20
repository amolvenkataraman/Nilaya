// SPDX-License-Identifier: MIT
// The "Add a bookmark" form: an address, then an optional title, tags (the page's tag filled in) and a note. Closing
// with something typed asks first (the SDK's Dialog); the server's refusal (not an http(s) address, a bad tag) shows
// as the shell's error toast.
import { type FormEvent, useEffect, useState } from 'react'
import { toast } from '@nilaya/sdk'
import { Button, Dialog, DialogCancel, Field, Input, Textarea } from '@nilaya/sdk/ui'
import { parseTags, useAddBookmark } from './api'

export function AddDialog({ open, onClose, tag }: { open: boolean; onClose: () => void; tag: string | null }) {
  const add = useAddBookmark()
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [tags, setTags] = useState('')
  const [note, setNote] = useState('')
  useEffect(() => {
    if (!open) return
    setUrl('')
    setTitle('')
    setTags(tag ?? '')
    setNote('')
  }, [open, tag])

  const submit = (e: FormEvent) => {
    e.preventDefault()
    add.mutate(
      { url: url.trim(), title: title.trim(), note: note.trim(), tags: parseTags(tags) },
      {
        onSuccess: (b) => {
          toast.show(`Added "${b.title}"`)
          onClose()
        },
      },
    )
  }

  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Add a bookmark"
      dirty={!!(url.trim() || note.trim())}
      footer={
        <>
          <span className="bookmarks-grow" />
          <DialogCancel />
          <Button variant="primary" type="submit" form="bookmarks-add" disabled={!url.trim() || add.isPending}>
            Add
          </Button>
        </>
      }
    >
      <form id="bookmarks-add" className="bookmarks-form" onSubmit={submit}>
        <Field label="Address">
          <Input type="url" required placeholder="https://" value={url} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        <Field label="Title" hint="The address, when left empty">
          <Input value={title} maxLength={200} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label="Tags" hint="Words separated by spaces: letters, digits, - and _">
          <Input value={tags} onChange={(e) => setTags(e.target.value)} />
        </Field>
        <Field label="Note">
          <Textarea size="sm" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  )
}
