// The sticky action bar of select mode: count and size, then set as cover / remove from album (on an album
// page), favourite, add to album, share, download, hide/unhide, delete. Delete key opens the delete confirmation.
// Its frame (SelectBar) is shared with the Screenshots pages, which have their own actions.
import { useQueryClient } from '@tanstack/react-query'
import { type ReactNode, useEffect, useState } from 'react'
import { fmtBytes, layerOpen, safeHref, toast, useLatest } from '@nilaya/sdk'
import { Button, Icon, isTyping } from '@nilaya/sdk/ui'
import { copyLinks, downloadFiles, removeFromAlbum, setAlbumCover, setPhotosHidden, undoHide, useHiddenMode } from './actions'
import { AlbumPicker } from './AlbumPicker'
import { DeleteDialog } from './DeleteDialog'
import { setFavourites } from './favourites'
import { albumContext, selection } from './selection'

/** Button labels give way to icons on phones. */
export const label = 'max-md:hidden'

/** The select-mode bar's frame: sticky under the top bar (People's merge bar uses it too). */
export const selectBarClass =
  'sticky top-[calc(var(--topbar-h)+0.25rem)] z-20 mb-3 flex flex-wrap items-center gap-1.5 rounded-md border border-border bg-surface px-2 py-1.5 shadow-pop'

/** The bar itself, shared with the Screenshots pages: cancel, how many and how big, then (from the first pick)
 *  the page's actions. The Delete key asks to delete what's picked. */
export function SelectBar({
  noun,
  picked,
  onCancel,
  onDelete,
  children,
}: {
  /** Plural, for the prompt and the toolbar's name: "photos", "screenshots". */
  noun: string
  picked: readonly { size_kb?: number | null }[]
  onCancel: () => void
  onDelete: () => void
  children: ReactNode
}) {
  const n = picked.length
  const del = useLatest(onDelete)
  useEffect(() => {
    if (!n) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== 'Delete' || isTyping(e) || layerOpen(['dialog', 'viewer', 'menu'])) return
      e.preventDefault()
      del.current()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [n, del])
  return (
    <div className={selectBarClass} role="toolbar" aria-label={`Selected ${noun}`}>
      <Button variant="ghost" size="sm" icon onClick={onCancel} aria-label="Cancel selection" title="Cancel (Esc)">
        <Icon name="x" />
      </Button>
      <strong className="tabular-nums">{n ? `${n} selected` : `Select ${noun}`}</strong>
      {n > 0 && <span className="text-xs text-muted">{fmtBytes(picked.reduce((t, p) => t + (p.size_kb ?? 0), 0))}</span>}
      <span className="flex-1" />
      {n > 0 && children}
    </div>
  )
}

export function SelectionBar() {
  const s = selection.use()
  const album = albumContext.use()
  const hiddenMode = useHiddenMode().data?.show ?? false
  const qc = useQueryClient()
  const [albumPick, setAlbumPick] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(false)
  const photos = [...s.picked.values()]
  const ids = photos.map((p) => p.id)
  const n = ids.length
  const allFavourite = photos.every((p) => p.favourite)
  if (!s.mode) return null
  const refresh = () => qc.invalidateQueries({ queryKey: ['photos'] })

  const hide = async (hidden: boolean) => {
    try {
      const changed = await setPhotosHidden(ids, hidden)
      if (!changed)
        toast.error(hidden ? 'Nothing to hide: you can only hide your own photos.' : "None of these were hidden (or they aren't yours).")
      else
        toast.show(
          `${hidden ? 'Hid' : 'Unhid'} ${changed} item${changed === 1 ? '' : 's'}${changed < n ? ` (${n - changed} skipped)` : ''}`,
          { action: undoHide(qc, ids, hidden) },
        )
      selection.setMode(false)
      refresh()
    } catch (e) {
      toast.fail(e)
    }
  }
  return (
    <SelectBar noun="photos" picked={photos} onCancel={() => selection.setMode(false)} onDelete={() => setConfirmDelete(true)}>
      {album?.mine && n === 1 && (
        <Button
          size="sm"
          onClick={() => setAlbumCover(qc, album, ids[0]).then(() => selection.setMode(false))}
          title="Use this photo as the album cover"
        >
          <Icon name="photo" size={14} />
          <span className={label}>Set as cover</span>
        </Button>
      )}
      {album && (
        <Button
          size="sm"
          onClick={() => removeFromAlbum(qc, album, ids).then((ok) => ok && selection.setMode(false))}
          title="Remove from this album (the photos stay in your library)"
        >
          <Icon name="x" size={14} />
          <span className={label}>Remove from album</span>
        </Button>
      )}
      <Button
        size="sm"
        onClick={() => setFavourites(qc, photos, !allFavourite).then((ok) => ok && selection.setMode(false))}
        title={allFavourite ? 'Take the heart off these' : 'Give these a heart (only you see it)'}
      >
        <Icon name="heart" size={14} />
        <span className={label}>{allFavourite ? 'Unfavourite' : 'Favourite'}</span>
      </Button>
      <Button size="sm" onClick={() => setAlbumPick(true)}>
        <Icon name="album" size={14} />
        <span className={label}>Add to album</span>
      </Button>
      <Button size="sm" onClick={() => copyLinks(photos.map((p) => safeHref(p.url)))}>
        <Icon name="link" size={14} />
        <span className={label}>Share</span>
      </Button>
      <Button size="sm" onClick={() => downloadFiles(photos.map((p) => safeHref(p.url)))}>
        <Icon name="arrowDown" size={14} />
        <span className={label}>Download</span>
      </Button>
      <Button size="sm" onClick={() => hide(true)} title="Hide from everyone (only you can reveal them)">
        <Icon name="ban" size={14} />
        <span className={label}>Hide</span>
      </Button>
      {hiddenMode && (
        <Button size="sm" onClick={() => hide(false)} title="Make hidden photos visible again">
          <Icon name="refresh" size={14} />
          <span className={label}>Unhide</span>
        </Button>
      )}
      <Button size="sm" variant="danger" onClick={() => setConfirmDelete(true)} title="Delete (Del)">
        <Icon name="trash" size={14} />
        <span className={label}>Delete</span>
      </Button>
      <Button variant="ghost" size="sm" onClick={selection.clear}>
        Clear
      </Button>
      {albumPick && <AlbumPicker ids={ids} onClose={() => setAlbumPick(false)} />}
      {confirmDelete && (
        <DeleteDialog
          ids={ids}
          onClose={() => setConfirmDelete(false)}
          onDone={() => {
            selection.setMode(false)
            refresh()
          }}
        />
      )}
    </SelectBar>
  )
}
