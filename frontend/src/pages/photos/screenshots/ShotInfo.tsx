// The screenshot viewer's details panel: when, the file and its resolution, its library, the device and the app it
// came from (named or renamed here). No camera, place or objects: screenshots have none.
import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { Icon } from '../../../components/Icon'
import { Button, chipClass } from '../../../components/ui'
import { fmtDate, fmtTime } from '../../../lib/dates'
import { fmtBytes } from '../../../lib/format'
import { badges, DetailsAside, row } from '../InfoPanel'
import { fmtDuration } from '../../../lib/format'
import { AppDialog } from './AppDialog'
import { DEVICE_LABELS, fmtResolution, type Shot, type ShotDetail, shotQuery, useEditable } from './api'
import { shotsHref } from './ShotsToolbar'

export function ShotInfo({ shot, onClose }: { shot: Shot; onClose: () => void }) {
  const q = useQuery(shotQuery(shot.id))
  const d: Shot & Partial<ShotDetail> = { ...shot, ...(q.data ?? {}) }
  const when = d.date_taken ? new Date(d.date_taken) : null
  const filter = (key: 'library' | 'app' | 'device' | 'resolution', value: string) => shotsHref(new URLSearchParams({ [key]: value }))
  const editable = useEditable(d.library_id)
  const [naming, setNaming] = useState(false)
  const device = d.monitors.length ? 'monitors' : d.device
  const chip = chipClass({ interactive: true })
  return (
    <DetailsAside onClose={onClose}>
      {when &&
        row(
          'calendar',
          <>
            <div>{fmtDate(when, { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' })}</div>
            <div className="text-muted">{fmtTime(when)}</div>
          </>,
        )}
      {row(
        d.video ? 'video' : 'photo',
        <>
          <div className="truncate" title={d.filename}>
            {d.filename || 'Screenshot'}
          </div>
          <div className="text-muted tabular-nums">
            {[d.size_kb ? fmtBytes(d.size_kb) : '', d.video && d.duration_s ? fmtDuration(d.duration_s) : ''].filter(Boolean).join(' · ')}
          </div>
          <div className={badges}>
            {d.width && d.height && (
              <Link className={chip} to={filter('resolution', `${d.width}x${d.height}`)} onClick={onClose} title="Screenshots of this size">
                {fmtResolution(d.width, d.height)}
              </Link>
            )}
            {d.mimetype && <span className={chipClass()}>{d.mimetype.replace(/^\w+\//, '').toUpperCase()}</span>}
          </div>
        </>,
        'file',
      )}
      {row(
        'folder',
        <div className={badges}>
          <Link className={chip} to={filter('library', String(d.library_id))} onClick={onClose}>
            {d.library}
          </Link>
          {device && (
            <Link className={chip} to={filter('device', device)} onClick={onClose}>
              {DEVICE_LABELS[device]}
            </Link>
          )}
        </div>,
        'lib',
      )}
      {row(
        'apps',
        <div className="flex flex-wrap items-center gap-1.5">
          {d.app ? (
            <Link className={chip} to={filter('app', d.app)} onClick={onClose} title={`Every screenshot from ${d.app}`}>
              {d.app}
            </Link>
          ) : (
            <span className="text-muted">No app</span>
          )}
          {editable && (
            <Button size="sm" variant="ghost" onClick={() => setNaming(true)}>
              <Icon name="edit" size={13} />
              {d.app ? 'Change' : 'Name the app'}
            </Button>
          )}
          {naming && <AppDialog ids={[d.id]} current={d.app} onClose={() => setNaming(false)} />}
        </div>,
        'app',
      )}
      {d.hidden && row('ban', <span className={chipClass({ tone: 'warning' })}>Hidden: shown only in show-hidden mode</span>, 'hid')}
    </DetailsAside>
  )
}
