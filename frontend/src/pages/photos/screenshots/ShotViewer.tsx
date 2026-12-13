// The screenshot viewer: the photo viewer's frame (ViewerFrame), zoom included, with a screenshot's actions. Copy
// puts the image on the clipboard; download, hide, move to Photos and delete are in the bar. Keys: C copy.
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Icon } from '../../../components/Icon'
import { toast } from '../../../components/toast'
import { Confirm, Menu, MenuItem, MenuSeparator } from '../../../components/ui'
import { safeHref } from '../../../lib/api'
import { canCopyImages, copyImage } from '../../../lib/clipboard'
import { cn } from '../../../lib/cn'
import { fmtTime } from '../../../lib/dates'
import { usePref } from '../../../lib/storage'
import { roundBtn } from '../ViewerActions'
import { useViewerList, ViewerFrame, viewerDate } from '../ViewerFrame'
import { dim } from '../ViewerMedia'
import { deleteShots, hideShots, moveToPhotos, type Shot, shotQuery, useManyLibraries } from './api'
import { ShotInfo } from './ShotInfo'

export function ShotViewer({
  id,
  items,
  onGo,
  onClose,
  onNeedMore,
}: {
  id: string
  items: Shot[]
  onGo: (id: string) => void
  onClose: () => void
  onNeedMore?: () => void
}) {
  const qc = useQueryClient()
  const { item: shot, prev, next, missing, position, leave } = useViewerList(id, items, shotQuery(id), { onGo, onClose, onNeedMore })
  const [info, setInfo] = usePref<boolean>('app.photos.info', false)
  const [del, setDel] = useState(false)
  const href = shot ? safeHref(shot.url) : null

  const copy = () => {
    const src = shot && safeHref(shot.view_url)
    if (!src) return
    copyImage(src).then(
      () => toast.show('Image copied'),
      (e) => toast.fail(e),
    )
  }
  const when = shot?.date_taken ? new Date(shot.date_taken) : null
  const many = useManyLibraries()
  return (
    <>
      <ViewerFrame
        item={shot}
        prevId={prev?.id ?? null}
        nextItem={next}
        onGo={onGo}
        onClose={onClose}
        missing={missing}
        label="Screenshot viewer"
        title={
          <>
            {when && <span>{viewerDate(when)}</span>}
            <span className={cn('text-xs font-normal', dim)}>
              {[when && fmtTime(when), many && shot?.library, shot?.app].filter(Boolean).join(' · ')}
            </span>
          </>
        }
        position={position}
        onKey={(e) => {
          if (e.key !== 'c' || !canCopyImages() || shot?.video) return false
          copy()
          return true
        }}
        actions={
          shot && (
            <>
              {canCopyImages() && !shot.video && (
                <button type="button" className={roundBtn} onClick={copy} aria-label="Copy image (C)" title="Copy image (C)">
                  <Icon name="copy" size={18} />
                </button>
              )}
              {href && (
                <a className={cn(roundBtn, 'max-md:hidden')} href={href} download aria-label="Download" title="Download">
                  <Icon name="arrowDown" size={20} />
                </a>
              )}
              <button
                type="button"
                className={cn(roundBtn, shot.hidden && 'bg-white/12')}
                onClick={() => hideShots(qc, [shot.id], !shot.hidden).then((r) => r && !shot.hidden && leave())}
                aria-label={shot.hidden ? 'Unhide' : 'Hide'}
                title={shot.hidden ? 'Unhide' : 'Hide (shown only in show-hidden mode)'}
              >
                <Icon name="ban" size={18} />
              </button>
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
                    <MenuItem
                      icon="photo"
                      onClick={() => {
                        close()
                        moveToPhotos(qc, [shot.id]).then((r) => r?.moved.length && leave())
                      }}
                    >
                      Move to Photos (not a screenshot)
                    </MenuItem>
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
              </Menu>
            </>
          )
        }
        info={shot && <ShotInfo shot={shot} onClose={() => setInfo(false)} />}
        infoOpen={info}
        onToggleInfo={() => setInfo((v) => !v)}
      />
      <Confirm
        open={del}
        onClose={() => setDel(false)}
        title="Delete this screenshot?"
        body="Its file is deleted from the server, with any copy of it still waiting in Ingest. The device it came from keeps its own copy."
        onConfirm={() => shot && deleteShots(qc, [shot.id]).then((r) => r && leave())}
      />
    </>
  )
}
