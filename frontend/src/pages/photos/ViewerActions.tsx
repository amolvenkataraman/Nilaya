// The viewer's top-bar actions: copy link, download, hide, and the "more" menu (open original, set as album
// cover, delete original, delete). Always dark, like the viewer.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Icon } from '../../components/Icon'
import { toast } from '../../components/toast'
import { Confirm, Menu, MenuItem, MenuSeparator } from '../../components/ui'
import { safeHref } from '../../lib/api'
import { cn } from '../../lib/cn'
import { fmtBytes } from '../../lib/format'
import type { Photo } from '../../lib/types'
import { copyLinks, deleteOriginal, downloadFiles, setAlbumCover, setPhotosHidden, undoHide, useHiddenMode, useLibraries } from './actions'
import { DeleteDialog } from './DeleteDialog'
import { type PhotoDetails, photoDetailsQuery } from './queries'
import { albumContext } from './selection'

export const roundBtn =
  'inline-grid size-10 place-items-center rounded-full border-0 bg-transparent text-[#e8eaed] hover:bg-white/12 hover:no-underline ' +
  'focus-visible:rounded-full focus-visible:outline-[#8ab4f8]'
/** Share, download, hide and the "more" menu (open original, set as cover, delete original, delete). */
export function ViewerActions({ photo, onLeave }: { photo: Photo; onLeave: () => void }) {
  const qc = useQueryClient()
  const album = albumContext.use()
  const hiddenMode = useHiddenMode().data?.show ?? false
  const libs = useLibraries().data
  const role = libs?.find((l) => l.id === photo.library_id)?.role
  const canEdit = role === 'owner' || role === 'editor'
  // Only hidden mode needs to know whether this photo is hidden (the info panel fills the same cache entry).
  const details = useQuery({ ...photoDetailsQuery(photo.id), enabled: hiddenMode }).data
  const isHidden = hiddenMode && !!details?.hidden
  const [del, setDel] = useState(false)
  const [delOrig, setDelOrig] = useState(false)
  const href = safeHref(photo.url)
  const freed = photo.size_total_kb && photo.size_kb && photo.size_total_kb > photo.size_kb ? photo.size_total_kb - photo.size_kb : 0
  const refresh = () => qc.invalidateQueries({ queryKey: ['photos'] })

  const hide = async () => {
    const hidden = !isHidden
    try {
      if (!(await setPhotosHidden([photo.id], hidden))) return toast.error('You can only hide your own photos.')
      // Outside hidden mode the photo leaves the timeline: move on first.
      if (hidden && !hiddenMode) onLeave()
      qc.setQueryData<PhotoDetails>(photoDetailsQuery(photo.id).queryKey, (old) => (old ? { ...old, hidden } : old))
      toast.show(hidden ? 'Hidden. Only you can reveal hidden items.' : 'Visible again', { action: undoHide(qc, [photo.id], hidden) })
      refresh()
    } catch (e) {
      toast.fail(e)
    }
  }
  const removeOriginal = async () => {
    try {
      const r = await deleteOriginal(photo.id)
      toast.show(r.freed_kb ? `Original deleted, ${fmtBytes(r.freed_kb)} freed` : 'Original removed')
      refresh()
    } catch (e) {
      toast.fail(e)
    }
  }
  return (
    <>
      <button type="button" className={roundBtn} onClick={() => copyLinks([href])} aria-label="Copy link" title="Copy link">
        <Icon name="link" size={18} />
      </button>
      {href && (
        <a className={cn(roundBtn, 'max-md:hidden')} href={href} download aria-label="Download original" title="Download">
          <Icon name="arrowDown" size={20} />
        </a>
      )}
      {role === 'owner' && (
        <button
          type="button"
          className={cn(roundBtn, isHidden && 'bg-white/12')}
          onClick={hide}
          aria-label={isHidden ? 'Unhide' : 'Hide'}
          title={isHidden ? 'Unhide' : 'Hide (only you can reveal it)'}
        >
          <Icon name="ban" size={18} />
        </button>
      )}
      <Menu
        align="end"
        label="More actions"
        trigger={(p) => (
          <button {...p} type="button" className={roundBtn} aria-label="More actions" title="More">
            <Icon name="moreV" size={20} />
          </button>
        )}
      >
        {(close) => (
          <>
            {href && (
              <MenuItem icon="external" href={href} onClick={close}>
                Open original
              </MenuItem>
            )}
            {href && (
              <MenuItem
                icon="arrowDown"
                onClick={() => {
                  close()
                  downloadFiles([href])
                }}
              >
                Download
              </MenuItem>
            )}
            <MenuItem
              icon="link"
              onClick={() => {
                close()
                copyLinks([href])
              }}
            >
              Copy link
            </MenuItem>
            {album?.mine && (
              <MenuItem
                icon="photo"
                onClick={() => {
                  close()
                  setAlbumCover(qc, album, photo.id)
                }}
              >
                Set as album cover
              </MenuItem>
            )}
            {canEdit && photo.has_orig && (
              <MenuItem
                icon="layers"
                onClick={() => {
                  close()
                  setDelOrig(true)
                }}
                end={freed ? fmtBytes(freed) : undefined}
              >
                Delete original
              </MenuItem>
            )}
            {canEdit && (
              <>
                <MenuSeparator />
                <MenuItem
                  icon="trash"
                  danger
                  onClick={() => {
                    close()
                    setDel(true)
                  }}
                >
                  Delete…
                </MenuItem>
              </>
            )}
          </>
        )}
      </Menu>
      <Confirm
        open={delOrig}
        onClose={() => setDelOrig(false)}
        title={photo.video ? 'Delete the original video?' : 'Delete the original file?'}
        confirmLabel="Delete original"
        body={
          <>
            This frees {freed ? <strong>about {fmtBytes(freed)}</strong> : 'disk space'} and keeps the optimized{' '}
            {photo.video ? 'video' : 'photo'} ({photo.size_kb ? fmtBytes(photo.size_kb) : 'smaller copy'}) in your library. It can't be
            undone.
          </>
        }
        onConfirm={removeOriginal}
      />
      {del && (
        <DeleteDialog
          ids={[photo.id]}
          onClose={() => setDel(false)}
          onDone={() => {
            onLeave()
            refresh()
          }}
        />
      )}
    </>
  )
}
