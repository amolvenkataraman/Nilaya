// Select mode on the Screenshots page: its selection (the photo grids' model: Shift ranges, one store the tiles
// subscribe to) and its action bar, the photo grids' SelectBar with screenshots' own actions: download, set the
// app, hide/unhide, move to Photos, delete. Screenshots can't join albums or be shared.
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { plural, safeHref } from '@nilaya/sdk'
import { Button, Confirm, Icon } from '@nilaya/sdk/ui'
import { downloadFiles, useHiddenMode } from '../actions'
import { label, SelectBar } from '../SelectionBar'
import { createSelection } from '../store'
import { useTrash } from '../trash'
import { AppDialog } from './AppDialog'
import { deleteShots, hideShots, moveToPhotos, type Shot } from './api'

export const shotSelection = createSelection<Shot>((s) => s.id)

export function ShotsBar() {
  const s = shotSelection.use()
  const qc = useQueryClient()
  const hiddenMode = useHiddenMode().data?.show ?? false
  const [del, setDel] = useState(false)
  const [naming, setNaming] = useState(false)
  const days = useTrash()?.keep_days ?? 30
  if (!s.mode) return null
  const picked = [...s.picked.values()]
  const ids = picked.map((p) => p.id)
  /** Leaves select mode once an action has gone through. */
  const then = (r: unknown) => r && shotSelection.setMode(false)
  return (
    <SelectBar noun="screenshots" picked={picked} onCancel={() => shotSelection.setMode(false)} onDelete={() => setDel(true)}>
      <Button size="sm" onClick={() => downloadFiles(picked.map((p) => safeHref(p.url)))}>
        <Icon name="arrowDown" size={14} />
        <span className={label}>Download</span>
      </Button>
      <Button size="sm" onClick={() => setNaming(true)} title="Say which app these were taken in (or rename an app)">
        <Icon name="apps" size={14} />
        <span className={label}>App…</span>
      </Button>
      <Button size="sm" onClick={() => hideShots(qc, ids, true).then(then)} title="Hide (shown only in show-hidden mode)">
        <Icon name="ban" size={14} />
        <span className={label}>Hide</span>
      </Button>
      {hiddenMode && (
        <Button size="sm" onClick={() => hideShots(qc, ids, false).then(then)} title="Make hidden screenshots visible again">
          <Icon name="refresh" size={14} />
          <span className={label}>Unhide</span>
        </Button>
      )}
      <Button
        size="sm"
        onClick={() => moveToPhotos(qc, ids).then((r) => then(r?.moved.length))}
        title="These aren't screenshots: move them to the photo library that sends screenshots here"
      >
        <Icon name="photo" size={14} />
        <span className={label}>Move to Photos</span>
      </Button>
      <Button size="sm" variant="danger" onClick={() => setDel(true)} title="Delete (Del)">
        <Icon name="trash" size={14} />
        <span className={label}>Delete</span>
      </Button>
      <Button variant="ghost" size="sm" onClick={shotSelection.clear}>
        Clear
      </Button>
      {naming && (
        <AppDialog
          ids={ids}
          current={new Set(picked.map((p) => p.app)).size === 1 ? picked[0].app : ''}
          onClose={() => setNaming(false)}
          onDone={() => shotSelection.setMode(false)}
        />
      )}
      <Confirm
        open={del}
        onClose={() => setDel(false)}
        title={`Move ${plural(ids.length, 'screenshot')} to Trash?`}
        confirmLabel="Move to Trash"
        body={`You can restore them from Trash for ${plural(days, 'day')}; then the files are deleted from the server. The devices they came from keep their own copies.`}
        onConfirm={() => deleteShots(qc, ids).then(then)}
      />
    </SelectBar>
  )
}
