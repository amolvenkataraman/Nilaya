// The screenshot viewer: the photo viewer's frame (ViewerFrame) tuned for reading. "Width" fills the screen's width
// and "1:1" shows one image pixel per screen pixel, both from the top; a tall scrolling capture opens at width,
// and a plain wheel scrolls a zoomed screenshot like a page (Ctrl+wheel and pinch zoom). Copy puts the image on
// the clipboard; download, hide, move to Photos and delete are in the bar. Keys: W width, 1 for 1:1, C copy.
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Icon } from '../../../components/Icon'
import { toast } from '../../../components/toast'
import { Confirm, Menu, MenuItem, MenuSeparator } from '../../../components/ui'
import { safeHref } from '../../../lib/api'
import { canCopyImages, copyImage } from '../../../lib/clipboard'
import { cn } from '../../../lib/cn'
import { fmtTime } from '../../../lib/dates'
import { usePref } from '../../../lib/storage'
import type { Fit } from '../useZoom'
import { roundBtn } from '../ViewerActions'
import { ViewerFrame, viewerDate } from '../ViewerFrame'
import { dim } from '../ViewerMedia'
import { deleteShots, hideShots, moveToPhotos, type Shot, shotQuery, useManyLibraries } from './api'
import { ShotInfo } from './ShotInfo'

/** Scale (relative to fit) that shows the image's pixels 1:1 on this screen. */
const actual = (fit: Fit) => 1 / (fit.f * (window.devicePixelRatio || 1))
/** Scale that fills the stage's width (the fit box is centred, so the stage is w + 2·ox wide), never past 1:1. */
const widthScale = (fit: Fit) => Math.max(1, Math.min((fit.w + 2 * fit.ox) / fit.w, Math.max(1, actual(fit))))
const TALL = 2.5

const textBtn = cn(roundBtn, 'w-auto px-2.5 text-xs font-semibold')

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
  const index = items.findIndex((s) => s.id === id)
  const single = useQuery({ ...shotQuery(id), enabled: index < 0 })
  const shot = index >= 0 ? items[index] : single.data
  const prev = index > 0 ? items[index - 1] : null
  const next = index >= 0 && index < items.length - 1 ? items[index + 1] : null
  const [info, setInfo] = usePref<boolean>('app.photos.info', false)
  const [del, setDel] = useState(false)
  const leave = () => (next ? onGo(next.id) : prev ? onGo(prev.id) : onClose())
  const href = shot ? safeHref(shot.url) : null

  useEffect(() => {
    if (index >= 0 && index >= items.length - 3) onNeedMore?.()
  }, [index, items.length, onNeedMore])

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
        missing={single.isError}
        label="Screenshot viewer"
        title={
          <>
            {when && <span>{viewerDate(when)}</span>}
            <span className={cn('text-xs font-normal', dim)}>
              {[when && fmtTime(when), many && shot?.library, shot?.app].filter(Boolean).join(' · ')}
            </span>
          </>
        }
        position={index >= 0 ? `${index + 1} of ${items.length}${onNeedMore ? '+' : ''}` : ''}
        // A double click or tap goes to the width (never past 1:1), and at least 2.5×: readable in one step.
        zoomOptions={(fit) => ({
          max: fit ? Math.max(8, actual(fit) * 2) : 8,
          wheelPans: true,
          tap: fit ? Math.max(2.5, widthScale(fit)) : undefined,
        })}
        // A tall scrolling capture opens at the screen's width, from its top.
        onOpen={(zoom, fit) => shot && shot.aspect > 0 && 1 / shot.aspect > TALL && zoom.zoomTo(widthScale(fit))}
        tools={(zoom, fit) =>
          fit && (
            <span className="flex max-md:hidden">
              <button type="button" className={textBtn} onClick={() => zoom.reset()} title="Fit (0)">
                Fit
              </button>
              <button type="button" className={textBtn} onClick={() => zoom.zoomTo(widthScale(fit))} title="Fit width (W)">
                Width
              </button>
              <button type="button" className={textBtn} onClick={() => zoom.zoomTo(actual(fit))} title="Actual pixels (1)">
                1:1
              </button>
            </span>
          )
        }
        onKey={(e, zoom, fit) => {
          if (e.key === 'c') copy()
          else if (fit && e.key === 'w') zoom.zoomTo(widthScale(fit))
          else if (fit && e.key === '1') zoom.zoomTo(actual(fit))
          else return false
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
