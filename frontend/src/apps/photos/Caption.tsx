// The caption in the details panel: read by everyone who sees the photo, written there by the library's owner and
// editors. The viewer shows it under the photo too (ViewerFrame).
import { type KeyboardEvent, useState } from 'react'
import { type Photo, toast } from '@nilaya/sdk'
import { Button, Icon, Textarea } from '@nilaya/sdk/ui'
import { useSaveCaption } from './favourites'

const link = 'inline-flex items-center gap-1 justify-self-start border-0 bg-transparent p-0 text-sm text-accent hover:underline'

export function Caption({ photo, canEdit }: { photo: Photo; canEdit: boolean }) {
  const save = useSaveCaption(photo.id)
  const [draft, setDraft] = useState<string | null>(null)
  if (draft === null)
    return (
      <>
        {photo.caption && <div className="whitespace-pre-line">{photo.caption}</div>}
        {canEdit && (
          <button type="button" className={link} onClick={() => setDraft(photo.caption)}>
            {!photo.caption && <Icon name="plus" size={14} />}
            {photo.caption ? 'Edit caption' : 'Add a caption'}
          </button>
        )}
      </>
    )
  const submit = () => save.mutate(draft, { onSuccess: () => setDraft(null), onError: (e) => toast.fail(e) })
  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key === 'Escape') setDraft(null)
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) submit()
  }
  return (
    <>
      <Textarea
        value={draft}
        onChange={(e) => setDraft(e.target.value)}
        onKeyDown={onKeyDown}
        maxLength={2000}
        autoFocus
        aria-label="Caption"
        placeholder="What's happening here?"
      />
      <div className="mt-1 flex justify-end gap-1.5">
        <Button size="sm" onClick={() => setDraft(null)}>
          Cancel
        </Button>
        <Button size="sm" variant="primary" disabled={save.isPending} onClick={submit}>
          Save
        </Button>
      </div>
    </>
  )
}
