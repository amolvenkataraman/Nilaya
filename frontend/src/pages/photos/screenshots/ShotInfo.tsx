// The screenshot viewer's details panel: when, the file (and what it was when it arrived, before compression), and
// the device and app it came from. No camera, place or objects: screenshots have none.
import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { chipClass } from '../../../components/ui'
import { fmtDate, fmtTime } from '../../../lib/dates'
import { fmtBytes } from '../../../lib/format'
import { badges, DetailsAside, row } from '../InfoPanel'
import { fmtDuration } from '../util'
import { type Shot, type ShotDetail, shotQuery } from './api'
import { shotsHref } from './ShotsToolbar'

export function ShotInfo({ shot, onClose }: { shot: Shot; onClose: () => void }) {
  const q = useQuery(shotQuery(shot.id))
  const d: Shot & Partial<ShotDetail> = { ...shot, ...(q.data ?? {}) }
  const when = d.date_taken ? new Date(d.date_taken) : null
  const filter = (key: 'device' | 'app', value: string) => shotsHref(new URLSearchParams({ [key]: value }))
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
            {[
              d.width && d.height ? `${d.width} × ${d.height}` : '',
              d.size_kb ? fmtBytes(d.size_kb) : '',
              d.video && d.length ? fmtDuration(d.length) : '',
            ]
              .filter(Boolean)
              .join(' · ')}
          </div>
          {d.arrived_kb && d.size_kb && d.arrived_kb > d.size_kb && (
            <div className="text-xs text-muted">
              Arrived as {d.source_name} ({fmtBytes(d.arrived_kb)}), compressed without loss
            </div>
          )}
          <div className={badges}>
            {d.library && <span className={chipClass()}>{d.library}</span>}
            {d.mimetype && <span className={chipClass()}>{d.mimetype.replace(/^\w+\//, '').toUpperCase()}</span>}
          </div>
        </>,
        'file',
      )}
      {row(
        'smartphone',
        <div className={badges}>
          <Link className={chipClass({ interactive: true })} to={filter('device', d.device)} onClick={onClose}>
            {d.device}
          </Link>
          {d.app && (
            <Link className={chipClass({ interactive: true })} to={filter('app', d.app)} onClick={onClose}>
              {d.app}
            </Link>
          )}
        </div>,
        'dev',
      )}
      {d.hidden && row('ban', <span className={chipClass({ tone: 'warning' })}>Hidden: shown only in show-hidden mode</span>, 'hid')}
    </DetailsAside>
  )
}
